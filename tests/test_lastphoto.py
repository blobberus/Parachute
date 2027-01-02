"""The newest photo of an iPhone: a Shortcut without a sign-in posts it to an address that works once."""
import http.client

from conftest import PORT

HEIC = b"\0\0\0\x18ftypheic" + b"\0" * 20


def post(path, body):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    c.request("POST", path, body)
    r = c.getresponse()
    r.read()
    c.close()
    return r.status


def test_photo_goes_through_once(api):
    t = api("POST", "/api/lastphoto", {}).json["token"]
    assert api("GET", "/api/lastphoto/" + t).status == 204
    assert post("/photo/" + t, b"Latest Photos") == 400                 # a shortcut set up wrongly may be put right
    assert post("/photo/" + t, HEIC) == 200
    assert post("/photo/" + t, HEIC) == 404
    r = api("GET", "/api/lastphoto/" + t)
    assert r.status == 200 and r.headers["Content-Type"] == "image/heic"
    assert api("GET", "/api/lastphoto/" + t).status == 404


def test_only_the_device_that_asked_gets_it(api, anon, code):
    t = api("POST", "/api/lastphoto", {}).json["token"]
    assert post("/photo/guess", HEIC) == 404 and post("/photo/" + t, HEIC) == 200
    assert anon("GET", "/api/lastphoto/" + t).status == 401 and anon("POST", "/api/lastphoto", {}).status == 401
    other = {"Cookie": anon("GET", "/pair?code=" + code()).headers["Set-Cookie"].split(";")[0]}
    assert anon("GET", "/api/lastphoto/" + t, **other).status == 404
    assert api("GET", "/api/lastphoto/" + t).status == 200


def test_a_new_request_ends_the_last(api):
    a = api("POST", "/api/lastphoto", {}).json["token"]
    b = api("POST", "/api/lastphoto", {}).json["token"]
    assert post("/photo/" + a, HEIC) == 404 and post("/photo/" + b, HEIC) == 200
