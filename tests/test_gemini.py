"""What Google's program says of its models, limits and account, in the shapes version 1.6.7 gives them."""
import asyncio
import json

from server import acp
from server.providers import Providers

MODELS = """Fetching available models...
gemini-4-neon-high\tGemini Neon (High)
gemini-4-neon-xhigh\tGemini Neon (XHigh)
gemini-4-neon-low\tGemini Neon (Low)
gemini-4-carbon-medium\tGemini Carbon (Medium)
gemini-4-carbon-high\tGemini Carbon (High)
gemini-pro-orchestrator-neon\tOrchestrator (Neon)
gemini-pro-orchestrator\tOrchestrator (Carbon)
"""


def usage(used=0):
    rows = lambda k: [{"id": f"{k}-weekly", "name": "Weekly Limit Remaining", "window": "weekly", "remaining_fraction": 1 - used, "reset_time": "2027-01-07T20:53:19Z"},
                      {"id": f"{k}-5h", "name": "Five Hour Limit Remaining", "window": "5h", "remaining_fraction": 1}]
    return {"response": "Gemini Models\tWeekly", "command": {"name": "usage", "data": {"groups": [
        {"name": "Gemini Models", "description": "x", "buckets": rows("gemini")}, {"name": "Claude and GPT models", "description": "x", "buckets": rows("3p")}]}}}


def test_a_model_is_listed_once_with_its_efforts():
    got = acp.models(MODELS)
    assert [(m["value"], m["displayName"], m["supportedEffortLevels"], m["default"]) for m in got] == [
        ("gemini-4-neon", "Gemini Neon", ["low", "high", "xhigh"], True), ("gemini-4-carbon", "Gemini Carbon", ["medium", "high"], False),
        ("gemini-pro-orchestrator-neon", "Orchestrator (Neon)", [], False), ("gemini-pro-orchestrator", "Orchestrator (Carbon)", [], False)]
    assert [m.get("effort") for m in got] == ["high", "medium", None, None]


def test_a_chat_names_the_same_models_and_keeps_their_efforts():
    g, told = acp.Gemini({"model": "", "effort": "", "mode": "manual"}), []
    g.out = told.append
    rows = [line.split("\t") for line in MODELS.splitlines()[1:]]
    option = {"id": "model", "category": "model", "currentValue": "gemini-4-carbon", "options": [{"value": "gemini-4-carbon", "name": "Gemini Carbon"}]}
    g.learn({"models": {"availableModels": [{"modelId": v, "name": n} for v, n in rows]}, "configOptions": [option]})
    g.learn({"configOptions": [option]})                                # a change of model says less, and must not replace the list
    assert [t["models"] for t in told] == [acp.models(MODELS)]


def test_limits_of_other_makers_models_show_once_used_and_say_whose():
    assert [(x["name"], x["used"]) for x in acp.quota(usage())] == [("Weekly", 0), ("5-hour", 0)]
    assert [(x["name"], x["used"]) for x in acp.quota(usage(.25))] == [("Weekly", 25), ("5-hour", 0), ("Weekly, Claude and GPT", 25)]


def test_the_account_has_its_address_and_plan(monkeypatch):
    asked = []

    async def run(argv, env, timeout=25):
        return 0, {"login": "Signed in as someone@example.com (Google OAuth).\n", "models": MODELS, "usage": json.dumps(usage())}[argv[1]]

    async def plan(argv, env):
        asked.append(1)
        return "Google AI Pro"
    monkeypatch.setattr(acp, "_run", run)
    monkeypatch.setattr(acp, "plan", plan)
    monkeypatch.setattr(acp, "PLANS", {})
    got = [asyncio.run(acp.look(["agy", "acp"], {})) for _ in range(2)][1]
    assert (got["email"], got["plan"], len(got["limits"]), len(got["models"]), len(asked)) == ("someone@example.com", "Google AI Pro", 2, 4, 1)


def test_the_sign_in_is_called_by_its_address_unless_named(monkeypatch):
    class Mgr:
        def __init__(self, name):
            self.kv = {"logins": {"gemini": [{"id": "main", "name": name, "dir": ""}]}}
            self.db = type("Db", (), {"get": lambda s, k: self.kv.get(k), "set": lambda s, k, v: self.kv.update({k: v})})()
            self.hub = type("Hub", (), {"send": lambda s, **k: None})()

        def tell_settings(self):
            pass

    async def look(argv, env):
        return {"signed_in": True, "email": "new@example.com", "plan": "", "limits": [], "models": []}
    monkeypatch.setattr(acp, "look", look)
    monkeypatch.setattr("server.providers.find", lambda p: "agy")
    for was, now in (("Google", "new@example.com"), ("old@example.com", "new@example.com"), ("Mine", "Mine")):
        m = Mgr(was)
        asyncio.run(Providers(m)._look("gemini", "main"))
        assert m.kv["logins"]["gemini"][0]["name"] == now
