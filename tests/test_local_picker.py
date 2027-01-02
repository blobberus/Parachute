"""A simulated catalog in the isolated browser fixture. No weights or inference required."""
from test_run_panel import app, browser, page  # noqa: F401


def test_local_picker(app, page):
    sid = app.chat()
    g = page(sid)
    catalog = {"loaded": "", "engine": True, "desktop": True, "models": [
        {"id": "local:" + "1" * 24, "name": "Small", "parameters": "3B", "reason": "", "tokens": 0},
        {"id": "local:" + "2" * 24, "name": "Large", "parameters": "70B", "reason": "Not enough RAM", "tokens": 0}]}
    g.route("**/api/local-models", lambda route: route.fulfill(json=catalog))
    box = g.locator(".inwrap textarea:visible").first
    box.fill("Keep my draft")
    g.keyboard.press("Control+Shift+m")
    g.locator(".pickmodel", has_text="Small").click()
    g.get_by_text("Local models", exact=True).first.wait_for()
    g.get_by_role("menuitem", name="Large", exact=False).click()
    g.locator(".modelblock", has_text="Not enough RAM").wait_for()
    assert g.locator(".inwrap .send").first.is_disabled()
    assert not g.locator(".loadring").count()
    g.keyboard.press("Control+Shift+m")
    g.locator(".chip.ai", has_text="Claude").wait_for()
    assert box.input_value() == "Keep my draft"
    g.keyboard.press("Control+Shift+m")
    g.locator(".pickmodel", has_text="Small").wait_for()
    g.evaluate("""async sid => {
        const {emit, S} = await import('/js/store.js');
        emit('local_progress', {sid, model: S.sessions.get(sid).model, progress: .42});
    }""", sid)
    assert g.locator(".loadring").get_attribute("aria-valuenow") == "42"
    assert g.locator(".loadring rect").evaluate("el => getComputedStyle(el).fill") == "none"
    assert not app("GET", f"/api/sessions/{sid}/events")["row"]["started"]
    g.evaluate("async () => (await import('/js/panels.js')).openPage('settings', 'chats')")
    g.get_by_role("button", name="Local", exact=True).click()
    g.wait_for_function("""async () => {
        const {settings} = (await import('/js/store.js')).S;
        return settings.provider === 'local' && settings.models.local?.model;
    }""")
    g.wait_for_function("""async () => {                 // the page shows the choice before the server has it
        const {settings} = await (await fetch('/api/boot')).json();
        return settings.provider === 'local' && settings.models.local?.model;
    }""")
    new = app.chat("From the default")
    row = app("GET", f"/api/sessions/{new}/events")["row"]
    assert row["provider"] == "local" and row["model"] == catalog["models"][0]["id"]
