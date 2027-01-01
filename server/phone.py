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
SECURE_PORT = 8832                               # HTTPS beside it, so that devices paired with the first address keep working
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
    tcp, sites = serve.get("TCP") or {}, serve.get("Web") or {}

    def ours(n):
        return (((sites.get(f"{name}:{n}") or {}).get("Handlers") or {}).get("/") or {}).get("Proxy") == f"http://127.0.0.1:{PORT}"
    first = (tcp.get(str(SERVE_PORT)) or {}).get("HTTPS", False)
    second = not first and (tcp.get(str(SECURE_PORT)) or {}).get("HTTPS", False) and ours(SECURE_PORT)
    certs, on = bool(st.get("CertDomains")), str(SERVE_PORT) in tcp
    plain = f"{'https' if first else 'http'}://{name}:{SERVE_PORT}"
    use = bool(on and second and certs)          # without certificates the second address answers nobody
    host = f"{name}:{SECURE_PORT if use else SERVE_PORT}"
    return {"available": bool(name), "url": f"https://{host}" if use else plain, "plain": plain,
            "others": {p["DNSName"].rstrip("."): bool(p.get("Online")) for p in (st.get("Peer") or {}).values() if p.get("DNSName")},
            "on": on, "host": host, "hosts": [f"{name}:{SERVE_PORT}"] + [f"{name}:{SECURE_PORT}"] * bool(second) if on else [],
            "https": first or use, "certs": certs, "second": bool(second),
            "can_secure": on and certs and not first and not second and ours(SERVE_PORT) and str(SECURE_PORT) not in tcp}


def secure():
    """The link, with its HTTPS address added once the tailnet has certificates. Phones notify and record on HTTPS only."""
    st = link()
    if not st.get("can_secure"):
        return st
    try:
        _ts("serve", "--bg", f"--https={SECURE_PORT}", f"http://127.0.0.1:{PORT}")
    except (RuntimeError, subprocess.TimeoutExpired) as e:
        return {**st, "note": f"Tailscale could not add the HTTPS address: {e}"}
    return link()


def enable(on):
    """Serve inside the tailnet only (never Funnel). Other Tailscale routes are left alone."""
    st = link()
    if on and not st.get("on"):
        _ts("serve", "--bg", f"--http={SERVE_PORT}", f"http://127.0.0.1:{PORT}")
    elif not on:
        if st.get("second"):
            _ts("serve", f"--https={SECURE_PORT}", "off")
        if st.get("on"):
            _ts("serve", f"--{st['plain'].split(':')[0]}={SERVE_PORT}", "off")
    return secure() if on else link()


def qr(text):
    import io
    import segno
    b = io.BytesIO()
    segno.make(text, error="m").save(b, kind="svg", scale=6, border=2, dark="#000", light="#fff", xmldecl=False)
    return b.getvalue().decode()
