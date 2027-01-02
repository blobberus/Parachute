"""Local management and usage in the isolated browser server."""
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
