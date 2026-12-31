"""Sign-in codes, paired devices, and the phone link over Tailscale."""
import hashlib
import json
import secrets
import shutil
import subprocess
import time

from .config import LAUNCH_KEY, NO_WINDOW, PORT

CODE_LIFE = 300
SERVE_PORT = 8831
WINDOW = "Parachute window"


def h(s):
    return hashlib.sha256(s.encode()).hexdigest()


class Auth:
    """Every request needs a device cookie. A device gets one by redeeming a single-use code."""

    def __init__(self, db):
        self.db, self.codes, self.known = db, {}, {}
        self.visits = {}                         # device -> the account it switched to, until Parachute restarts
        if not LAUNCH_KEY.exists():
            LAUNCH_KEY.write_text(secrets.token_urlsafe(32))
        self.key = LAUNCH_KEY.read_text().strip()

    def code(self, name, life=CODE_LIFE, role="full", account=""):
        now = time.time()
        self.codes = {c: v for c, v in self.codes.items() if v[0] > now}
        c = secrets.token_urlsafe(24)
        self.codes[c] = (now + life, name, role, account)
        return c

    def redeem(self, code, role="full", called=""):
        """A code for looking on is refused where a full one is asked for, and stays usable."""
        exp, name, kind, account = self.codes.get(code, (0, "", "", ""))
        if exp < time.time() or kind != role:
            return None
        del self.codes[code]
        token = secrets.token_urlsafe(32)
        if name == WINDOW:                       # each start signs in afresh, so drop the last one
            self.known.clear()
            self.db.run("delete from devices where name=?", name)
        self.db.run("insert into devices(hash,name,created,seen,role,account) values(?,?,?,?,?,?)",
                    h(token), called[:60] or name, time.time(), time.time(), role, account)
        return token

    def check(self, token):
        """The device a token belongs to, or None. Asked on every request, so remembered for 5 minutes."""
        if not token:
            return None
        k = h(token)
        at, d = self.known.get(k, (0, None))
        if time.time() - at < 300:
            return self.seen_as(d)
        d = self.db.one("select hash, name, role, account from devices where hash=?", k)
        if d:
            self.known[k] = time.time(), d
            self.db.run("update devices set seen=? where hash=?", time.time(), k)
        return self.seen_as(d)

    def seen_as(self, d):
        """The device with the account it looks at now. One that belongs to an account may visit another."""
        return {**d, "account": self.visits[d["hash"]]} if d and d["account"] and d["hash"] in self.visits else d

    def visit(self, k, account):
        self.visits[k] = account

    def revoke(self, k):
        self.known.pop(k, None)
        self.visits.pop(k, None)
        self.db.run("delete from devices where hash=?", k)

    def change(self, k, **f):
        self.known.pop(k, None)
        if "account" in f:
            self.visits.pop(k, None)
        for col in ("name", "account"):
            if col in f:
                self.db.run(f"update devices set {col}=? where hash=?", f[col], k)


def kind(agent):
    """What to call a device, from its browser's own description."""
    return next((n for n in ("iPhone", "iPad", "Android") if n in agent), "Mac" if "Macintosh" in agent else
                "Windows browser" if "Windows" in agent else "Phone")


def _ts(*a, timeout=20):
    exe = shutil.which("tailscale")
    if not exe:
        raise RuntimeError("Tailscale is not installed on this computer.")
    r = subprocess.run([exe, *a], capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[-300:] or "Tailscale failed.")
    return r.stdout.decode("utf-8", "replace")


def link():
    """State of the phone link: this computer's tailnet name and whether our port is served."""
    try:
        st = json.loads(_ts("status", "--json"))
        name = st["Self"]["DNSName"].rstrip(".")
        serve = json.loads(_ts("serve", "status", "--json") or "{}")
    except (RuntimeError, KeyError, ValueError, subprocess.TimeoutExpired) as e:
        return {"available": False, "on": False, "why": str(e)}
    port = (serve.get("TCP") or {}).get(str(SERVE_PORT)) or {}
    host = f"{name}:{SERVE_PORT}"
    return {"available": bool(name), "url": f"{'https' if port.get('HTTPS') else 'http'}://{host}",
            "others": {p["DNSName"].rstrip("."): bool(p.get("Online")) for p in (st.get("Peer") or {}).values() if p.get("DNSName")},
            "on": str(SERVE_PORT) in (serve.get("TCP") or {}),
            "host": host, "https": port.get("HTTPS", False),
            "certs": bool(st.get("CertDomains"))}


def enable(on):
    """Serve inside the tailnet only (never Funnel). Other Tailscale routes are left alone."""
    st = link()
    if on:
        kind = "https" if st.get("certs") else "http"        # browsers allow the microphone on https only
        _ts("serve", "--bg", f"--{kind}={SERVE_PORT}", f"http://127.0.0.1:{PORT}")
    elif st.get("on"):
        _ts("serve", f"--{'https' if st.get('https') else 'http'}={SERVE_PORT}", "off")
    return link()


def qr(text):
    import io
    import segno
    b = io.BytesIO()
    segno.make(text, error="m").save(b, kind="svg", scale=6, border=2, dark="#000", light="#fff", xmldecl=False)
    return b.getvalue().decode()
