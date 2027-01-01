"""Telling the user something while they look elsewhere: a Windows notification from the open window, and push to phones.

Nothing is sent about a chat that is being looked at, and no phone is told while any Parachute is: a line in it is enough. Push needs HTTPS, so Tailscale certificates. Its text
is encrypted for the phone (RFC 8291): Apple, Google or Mozilla carry it but cannot read it."""
import asyncio
import base64
import json
import os
import re
import ssl
import time
from urllib.parse import urlsplit

import aiohttp

from .config import DATA

KEY = DATA / "push.key"
SERVICES = re.compile(r"web\.push\.apple\.com|fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|[\w-]+\.notify\.windows\.com")
b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
unb64 = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def flat(text, n=160):
    """The start of a message as plain words, for a line or two."""
    text = re.sub(r"```.*?(```|$)", " ", text or "", flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", re.sub(r"^\s*[#>*-]+\s*|[*`]+", "", text, flags=re.M))
    text = " ".join(re.sub(r"</?(font|big|small)\b[^>]*>", "", text).split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


def asking(p):
    """What a request for permission or a question says in a notification."""
    i = p["input"]
    if p["tool"] == "AskUserQuestion":
        q = i.get("questions") or [{}]
        return flat(q[0].get("question", "Claude has a question")) + (f" (and {len(q) - 1} more)" if len(q) > 1 else "")
    if p["tool"] == "ExitPlanMode":
        return "The plan is ready for you to read."
    what = i.get("command") or i.get("file_path") or i.get("url") or i.get("video") or i.get("description") or ""
    return f"Allow {p['tool'].split('__')[-1]}? {flat(str(what), 110)}".strip()


# ---- web push ------------------------------------------------------------------
def signer():
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, load_pem_private_key
    if not KEY.exists():
        KEY.write_bytes(ec.generate_private_key(ec.SECP256R1()).private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    return load_pem_private_key(KEY.read_bytes(), None)


def point(key):
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    return key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def token(endpoint):
    """Proves to the push service that the sender is the one the phone allowed (VAPID, RFC 8292)."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    k, u = signer(), urlsplit(endpoint)
    head = b64(b'{"typ":"JWT","alg":"ES256"}') + "." + b64(json.dumps(
        {"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 43200, "sub": "mailto:noreply@example.com"}).encode())
    r, s = decode_dss_signature(k.sign(head.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={head}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={b64(point(k.public_key()))}"


def seal(data, p256dh, auth, salt=None, own=None):
    """Encrypts for one phone, in one aes128gcm record."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    salt, own = salt or os.urandom(16), own or ec.generate_private_key(ec.SECP256R1())
    theirs, mine = unb64(p256dh), point(own.public_key())
    shared = own.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    kdf = lambda n, salt, info, key: HKDF(hashes.SHA256(), n, salt, info).derive(key)
    ikm = kdf(32, unb64(auth), b"WebPush: info\0" + theirs + mine, shared)
    box = AESGCM(kdf(16, salt, b"Content-Encoding: aes128gcm\0", ikm)).encrypt(
        kdf(12, salt, b"Content-Encoding: nonce\0", ikm), data + b"\2", None)
    return salt + (4096).to_bytes(4, "big") + bytes([len(mine)]) + mine + box


def checked(sub):
    """A subscription as the browser gives it, only for the known push services."""
    u = urlsplit(str(sub["endpoint"]))
    if u.scheme != "https" or not SERVICES.fullmatch(u.netloc):
        raise ValueError("Parachute does not know this phone's push service.")
    k = sub["keys"]
    if len(unb64(k["p256dh"])) != 65 or len(unb64(k["auth"])) != 16:
        raise ValueError("The phone's notification key is not valid.")
    return {"endpoint": sub["endpoint"], "keys": {"p256dh": k["p256dh"], "auth": k["auth"]}}


class Notifier:
    def __init__(self, db, hub):
        self.db, self.hub, self.tasks = db, hub, set()

    def tell(self, sid, kind, text):
        """kind: ask, done, or claude when Claude itself sends one. Returns how many phones were told, None when the user is
        looking at Parachute and reads it there, and False when nothing was sent."""
        if not self.db.get("notify").get(kind, True):
            return False
        # Claude's own are shown even while the chat is being read: the user asked for them.
        if kind != "claude" and self.hub.looking(sid):
            return False
        row = self.db.one("select title, account from sessions where id=?", sid)
        if not row:
            return False
        msg = {"sid": sid, "kind": kind, "title": row["title"], "body": text}
        seen = any(c.focus and c.account in ("", row["account"]) for c in self.hub.clients.values())
        self.hub.send(ch="notify", seen=seen, **msg)
        if seen:
            return None
        subs = self.db.all("select hash, push from devices where push<>'' and account=?", row["account"])
        if subs:
            t = asyncio.ensure_future(self.push(subs, msg))
            self.tasks.add(t)
            t.add_done_callback(self.tasks.discard)
        return len(subs)

    async def push(self, subs, msg):
        # Windows fetches a root certificate only when its own check first needs it. Python's check reads what is there
        # already, and so refused Apple on a PC that had never met Apple's root.
        import truststore
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)),
                                         cookie_jar=aiohttp.DummyCookieJar(), timeout=aiohttp.ClientTimeout(total=15)) as http:
            got = await asyncio.gather(*(self.one(http, s["hash"], json.loads(s["push"]), msg) for s in subs), return_exceptions=True)
        for s, r in zip(subs, got):
            if isinstance(r, Exception) or r >= 300:             # the address is not logged: it is the phone's own
                print(f"push to {urlsplit(json.loads(s['push'])['endpoint']).netloc}: {r if isinstance(r, int) else repr(r)}", flush=True)
        return got

    async def one(self, http, device, sub, msg):
        body = seal(json.dumps(msg, ensure_ascii=False).encode(), sub["keys"]["p256dh"], sub["keys"]["auth"])
        async with http.post(sub["endpoint"], data=body, allow_redirects=False, headers={
                "Authorization": token(sub["endpoint"]), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                "TTL": "14400", "Urgency": "normal" if msg["kind"] == "done" else "high"}) as r:
            if r.status in (404, 410):                              # turned off on the phone
                self.db.run("update devices set push='' where hash=?", device)
            return r.status
