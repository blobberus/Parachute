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
        if not LAUNCH_KEY.exists():
            LAUNCH_KEY.write_text(secrets.token_urlsafe(32))
        self.key = LAUNCH_KEY.read_text().strip()

    def code(self, name, life=CODE_LIFE):
        now = time.time()
        self.codes = {c: v for c, v in self.codes.items() if v[0] > now}
        c = secrets.token_urlsafe(24)
        self.codes[c] = (now + life, name)
        return c

    def redeem(self, code):
        exp, name = self.codes.pop(code, (0, ""))
        if exp < time.time():
            return None
        token = secrets.token_urlsafe(32)
        if name == WINDOW:                       # each start signs in afresh, so drop the last one
            self.known.clear()
            self.db.run("delete from devices where name=?", name)
        self.db.run("insert into devices values(?,?,?,?)", h(token), name, time.time(), time.time())
        return token

    def check(self, token):
        if not token:
            return False
        k = h(token)
        if time.time() - self.known.get(k, 0) < 300:
            return True
        if not self.db.one("select 1 x from devices where hash=?", k):
            return False
        self.known[k] = time.time()
        self.db.run("update devices set seen=? where hash=?", time.time(), k)
        return True

    def revoke(self, k):
        self.known.pop(k, None)
        self.db.run("delete from devices where hash=?", k)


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
    return {"available": bool(name), "on": str(SERVE_PORT) in (serve.get("TCP") or {}),
            "host": f"{name}:{SERVE_PORT}",
            "https": (serve.get("TCP") or {}).get(str(SERVE_PORT), {}).get("HTTPS", False),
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
