"""The estimated cost of ChatGPT and Gemini."""
import asyncio
import json
import time

import pytest

from server import rates
from server.db import Store

LIST = {"openai": {"models": {"gpt-new": {"cost": {"input": 2, "output": 10, "cache_read": .5, "cache_write": 3}}, "gpt-free": {}}},
        "google": {"models": {"gemini-new": {"cost": {"input": 1, "output": 4}}, "gemini-odd": {"cost": {"input": "1", "output": 4}}}},
        "anthropic": {"models": {}}}


@pytest.fixture(autouse=True)
def own(tmp_path, monkeypatch):
    monkeypatch.setattr(rates, "FILE", tmp_path / "rates.json")
    monkeypatch.setattr(rates, "now", {"at": 0, "models": rates.LISTED})


def test_a_price_for_each_kind_of_token():
    assert rates.cost("gpt-6.3-astra", 1e6, 0, 0, 0) == 8 and rates.cost("gpt-6.3-astra", 0, 1e6, 1e6, 1e6) == pytest.approx(50.4)
    assert rates.cost("gemini-pro-orchestrator", 0, 0, 0, 1e6) == rates.cost("gemini-4-carbon", 0, 0, 0, 1e6) == 20
    assert rates.cost("local:x", 1e6, 0, 0, 1e6) == 0


def test_the_list_is_read_with_care():
    assert rates.parse(LIST) == {"gpt-new": [2, .5, 3, 10], "gemini-new": [1, 1, 1, 4]}       # without a cache price it is the input's
    with pytest.raises(ValueError):
        rates.parse({**LIST, "google": {"models": {}}})


def test_a_damaged_file_leaves_the_prices_at_hand():
    rates.FILE.write_text("{", "utf-8")
    rates.load()
    assert rates.now["models"] is rates.LISTED
    rates.FILE.write_text(json.dumps({"at": 5, "models": {"gpt-new": [1, 1, 1, 1]}}), "utf-8")
    rates.load()
    assert rates.now["at"] == 5 and {"gpt-new", "gpt-6.3-astra"} <= set(rates.now["models"])


def test_turns_get_a_price_once_and_keep_it(tmp_path, monkeypatch):
    db, asked = Store(tmp_path / "t.db"), []
    used = lambda **k: {"inputTokens": 1000000, "outputTokens": 0, **k}

    async def fetch():
        asked.append(1)
        rates.now.update(at=time.time(), models={**rates.LISTED, "gpt-new": [2, .5, 3, 10], "gpt-6.3-astra": [99, 9, 9, 99]})
    monkeypatch.setattr(rates, "fetch", fetch)

    async def check():
        t = asyncio.ensure_future(rates.keep(db))
        await asyncio.sleep(.05)
        t.cancel()
    db.add_turn("a", "main", "chat", {"claude-opus-5-5": used(costUSD=0)})
    asyncio.run(check())
    assert not asked                                                    # nobody used the others: nothing is fetched
    db.add_turn("a", "chatgpt:main", "chat", {"gpt-6.3-astra": used(), "gpt-new": used(), "gpt-unknown": used()})
    db.add_turn("a", "main", "chat", {"local:x": used()})
    asyncio.run(check())
    asyncio.run(check())
    assert len(asked) == 1                                              # once a day
    got = {r["model"]: r["cost"] for r in db.all("select model, cost from turns")}
    assert got == {"claude-opus-5-5": 0, "gpt-6.3-astra": 8, "gpt-new": 2, "gpt-unknown": 0, "local:x": 0}
