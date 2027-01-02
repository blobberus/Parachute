"""Local management and usage in the isolated browser server."""
from test_local_models import META, gguf
from test_run_panel import app, browser, page  # noqa: F401


def test_empty_folder_and_usage(app, page):
    g = page(app.chat())
    data = app("GET", "/api/local-models")
    folder = data.pop("folder")
    assert folder.endswith("models")
    assert data == {"models": [], "loaded": "", "engine": False, "gpu": False, "desktop": True}
    g.evaluate("async () => (await import('/js/panels.js')).openPage('settings', 'models')")
    g.get_by_text("No GGUF models found.").wait_for()
    assert g.get_by_role("button", name="Install engine").is_enabled()
    opened = []
    g.route("**/api/local-models/folder", lambda route: (opened.append(route.request.method), route.fulfill(json={})))
    with g.expect_response("**/api/local-models/folder"):
        g.get_by_role("link", name=folder, exact=True).click()
    assert opened == ["POST"]
    data["models"] = [dict(id="local:abc", name="Sample", parameters="7B", tokens=321, reason="")]
    g.route("**/api/local-models", lambda route: route.fulfill(json=data))
    g.get_by_text("Refresh", exact=True).click()
    g.get_by_text("Sample", exact=True).wait_for()
    g.evaluate("async () => (await import('/js/panels.js')).openPage('usage')")
    row = g.locator("tr", has_text="Sample")
    row.wait_for()
    assert row.locator("td").all_text_contents() == ["Sample", "7B", "321"]


def test_other_devices_are_told_where_the_folder_opens(app, page):
    g = page(app.chat())
    data = {"models": [], "loaded": "", "engine": False, "desktop": False, "folder": ""}
    g.route("**/api/local-models", lambda route: route.fulfill(json=data))
    g.evaluate("async () => { (await import('/js/panels.js')).openPage('settings', 'models'); await (await import('/js/local.js')).refreshLocal(); }")
    g.get_by_text("The folder opens only on the host computer").wait_for()
    assert g.get_by_role("link", name="model").count() == 0
    assert g.get_by_role("button", name="Install engine").count() == 0


def test_edit_a_model(app, page):
    """The real route and a real header. Without an engine the card's settings are off and say why."""
    gguf(app.data / "models" / "toy.gguf", META, {"blk.0.a": 1000, "output.weight": 10})
    for phone in (False, True):
        g = page(app.chat(), phone=phone)
        g.evaluate("async () => (await import('/js/panels.js')).openPage('settings', 'models')")
        g.get_by_role("button", name="Edit toy").click()
        row = g.locator("[data-key=context]")
        row.wait_for()
        assert not row.locator(".thelp").is_visible()
        row.locator(".tabout").click()                                      # the description drops down, and the box stays open while saving
        assert "about three quarters of a word" in row.locator(".thelp").inner_text()
        typed = row.locator("input[type=number]")
        assert typed.input_value() == "4096"
        typed.fill("999999")
        typed.press("Tab")
        g.locator("[data-key=context].mine").wait_for()
        assert typed.input_value() == "32768" and row.locator(".thelp").is_visible()       # no more than the model was trained for
        g.locator("[data-key=max_tokens] .tauto input").check()
        g.locator("[data-key=max_tokens].mine").wait_for()
        g.locator(".tgroup > summary", has_text="Speed and memory").click()
        assert g.locator("[data-key=gpu_layers] input[type=number]").is_disabled()
        assert "Needs graphics card support" in g.locator("[data-key=gpu_layers]").inner_text()
        ident = app("GET", "/api/local-models")["models"][0]["id"]
        assert app("GET", "/api/local-models/" + ident)["values"] == {"context": 32768, "max_tokens": -1}
        assert "local_tuning" not in app("GET", "/api/boot")["settings"]
        assert "error" in app("PATCH", "/api/settings", {"local_tuning": {}})
        assert g.evaluate("() => { const p = document.querySelector('.page:has(.tuner)'); return p.scrollWidth <= p.clientWidth; }")
        g.get_by_role("button", name="Save this setup").click()
        g.locator("dialog input").fill("Long")
        g.locator("dialog").get_by_role("button", name="Save").click()
        g.locator(".tsets .on", has_text="Long").wait_for()
        g.locator("[data-key=max_tokens] .tctl .ib").click()
        g.locator(".tsets button:not(.on)", has_text="Long").click()                       # changed since, so it can be brought back
        g.locator("[data-key=max_tokens].mine").wait_for()
        g.get_by_role("button", name="Remove Long").click()
        g.get_by_text("Keep several sets of settings").wait_for()
        g.get_by_role("button", name="Local models").last.click()
        g.get_by_text("2 settings changed").wait_for()
        g.get_by_role("button", name="Edit toy").click()
        g.get_by_role("button", name="Reset all").click()
        g.locator("[data-key=context]:not(.mine)").wait_for()
        assert app("GET", "/api/local-models/" + ident)["values"] == {}
