from conftest import PORT


def test_nothing_without_pairing(anon):
    assert anon("GET", "/").status == 401
    for p in ("/api/boot", "/api/tree?path=C:/", "/js/main.js", "/ws"):
        assert anon("GET", p).status == 401, p


def test_code_works_once(anon, code):
    c = code()
    r = anon("GET", "/pair?code=" + c)
    assert r.status == 200 and "HttpOnly" in r.headers["Set-Cookie"] and "SameSite=Strict" in r.headers["Set-Cookie"]
    assert anon("GET", "/pair?code=" + c).status == 401


def test_launch_needs_the_key(anon):
    assert anon("POST", "/api/launch", {"key": "guess"}).status == 403


def test_other_hosts_and_origins_refused(api):
    assert api("GET", "/api/boot", Host="evil.example").status == 421
    assert api("PATCH", "/api/settings", {}, Origin="https://evil.example").status == 403
    assert api("PATCH", "/api/settings", {}, Origin=f"http://127.0.0.1:{PORT}").status == 200


def test_settings_are_checked(api):
    assert api("PATCH", "/api/settings", {"allowed_hosts": ["x"]}).status == 400
    assert api("PATCH", "/api/settings", {"lean": "yes"}).status == 400
    for bad in ({"colors": "red"}, {"style": []}, {"autocontinue": "on"}):
        assert api("PATCH", "/api/settings", bad).status == 400


def test_window_replaces_its_old_sign_in(anon, code, api):
    for _ in range(3):
        anon("GET", "/pair?code=" + code(window=True))
    names = [d["name"] for d in api("GET", "/api/devices").json["devices"]]
    assert names.count("Parachute window") == 1


def test_preview_is_sandboxed_and_stays_in_its_folder(api, tmp_path):
    (tmp_path / "in").mkdir()
    (tmp_path / "secret.txt").write_text("no")
    (tmp_path / "in" / "p.html").write_text("<p>hi")
    raw = api("GET", f"/api/file?path={tmp_path}/in/p.html".replace("\\", "/")).json["raw"]
    r = api("GET", raw)
    assert r.status == 200 and "sandbox" in r.headers["Content-Security-Policy"]
    assert "allow-same-origin" not in r.headers["Content-Security-Policy"]
    assert api("GET", raw.replace("p.html", "..%2Fsecret.txt")).status in (400, 403, 404)
    sig = raw.split("/")[2]
    assert api("GET", raw.replace(sig, "0" * len(sig))).status in (400, 403, 404)
