"""Tests run a real server on a spare port with throwaway data. No Claude tokens are spent."""
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
DATA = tempfile.mkdtemp(prefix="parachute-test-")
os.environ.update(PARACHUTE_DATA=DATA, PARACHUTE_PORT=str(PORT), PARACHUTE_PROJECTS=DATA + "/projects")
sys.path.insert(0, str(ROOT))
(Path(DATA) / "vendor").mkdir()


class Client:
    cookie = ""

    def __call__(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
        h = {"Cookie": self.cookie, **{k.replace("_", "-"): v for k, v in headers.items()}}
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        r.text = raw.decode("utf-8", "replace")
        try:
            r.json = json.loads(raw)
        except ValueError:
            r.json = None
        return r


@pytest.fixture(scope="session")
def anon():
    p = subprocess.Popen([sys.executable, "-m", "server.app"], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    c, end = Client(), time.time() + 20
    while time.time() < end:
        try:
            if c("GET", "/api/health").status == 200:
                break
        except OSError:
            time.sleep(0.1)
    else:
        p.kill()
        pytest.fail(p.stdout.read().decode())
    yield c
    c("POST", "/api/launch", {"key": (Path(DATA) / "launch.key").read_text(), "stop": True})
    try:
        p.wait(15)
    except subprocess.TimeoutExpired:
        p.kill()


@pytest.fixture(scope="session")
def code(anon):
    return lambda **k: anon("POST", "/api/launch", {"key": (Path(DATA) / "launch.key").read_text(), **k}).json["code"]


@pytest.fixture(scope="session")
def api(anon, code):
    c = Client()
    c.cookie = anon("GET", "/pair?code=" + code()).headers["Set-Cookie"].split(";")[0]
    return c


@pytest.fixture
def repo(tmp_path):
    for a in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.com"], ["config", "user.name", "T"]):
        subprocess.run(["git", *a], cwd=tmp_path, check=True)
    (tmp_path / "a.txt").write_text("one\n")
    subprocess.run("git add -A && git commit -qm first", shell=True, cwd=tmp_path, check=True)
    return tmp_path
