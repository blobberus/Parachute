"""What ChatGPT and Gemini would cost at API list prices. Claude's program reports a cost itself; theirs report only tokens.

The prices come once a day from models.dev, a public list, and only on a computer where one of the two has answered. Nothing
about the user is sent. Until then, or without a network, `LISTED` is used. A turn keeps the price it was booked with; one
whose model had no price yet gets it when the list has one (`fill`).
An estimate: OpenAI's higher price for requests above 272,000 tokens is left out, as Codex compacts a chat before that.
"""
import asyncio
import json
import ssl
import time

import aiohttp

from .config import DATA

URL = "https://models.dev/api.json"
FILE = DATA / "rates.json"
DAY = 86400
# Dollars per million tokens: input, read from cache, written to cache, output. From the list on 2027-01-02.
LISTED = {
    "gpt-6.3-astra": [8, .4, 10, 40], "gpt-6.2-astra": [8, .4, 10, 40], "gpt-6-astra": [10, 1, 12.5, 50],
    "gpt-6.2-sol": [2, .1, 2.5, 10], "gpt-6.1-sol": [2, .1, 2.5, 10], "gpt-6-sol": [2, .2, 2.5, 10],
    "gpt-6.1-terra": [1, .05, 1.25, 5], "gpt-6-luna": [.1, .01, .125, .5], "gpt-5.6-luna": [.2, .02, .25, 1.2],
    "gemini-4-carbon": [4, .2, 4, 20], "gemini-4-neon": [3, .15, 3, 15],
    "gemini-4-hydrogen": [1.5, .075, 1.5, 7.5], "gemini-helium": [1.5, .075, 1.5, 7.5],
    "claude-opus-5-5": [4, .2, 5, 20], "claude-sonnet-5-5": [2, .1, 2.5, 10],          # Google's program offers these too
}
SAME = {"gemini-pro-orchestrator": "gemini-4-carbon", "gemini-pro-orchestrator-neon": "gemini-4-neon"}       # Google's names for them as orchestrators
OTHERS = "(account like 'chatgpt:%' or account like 'gemini:%')"
now = {"at": 0, "models": LISTED}


def load():
    try:
        d = json.loads(FILE.read_text("utf-8"))
        now.update(at=d["at"], models={**LISTED, **d["models"]})
    except (OSError, ValueError, KeyError, TypeError):
        pass                                    # none yet, or damaged: the next check writes it again


def cost(model, fresh, read, write, output):
    """Dollars, 0 for a model without a known price."""
    p = now["models"].get(SAME.get(model, model))
    return sum(n * x for n, x in zip((fresh, read, write, output), p)) / 1e6 if p else 0


def parse(d):
    """{model: prices} of the makers' own models in the list."""
    out = {}
    for maker in ("anthropic", "google", "openai"):
        for name, m in d[maker]["models"].items():
            c = m.get("cost") or {}
            p = [c.get("input"), c.get("cache_read", c.get("input")), c.get("cache_write", c.get("input")), c.get("output")]
            if all(type(x) in (int, float) and 0 <= x < 1e4 for x in p):
                out[name] = p
    if not any(n.startswith("gpt-") for n in out) or not any(n.startswith("gemini-") for n in out):
        raise ValueError("The price list has changed its form.")
    return out


async def fetch():
    import truststore                           # as in notify.py: Windows' own certificates
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)),
                                     cookie_jar=aiohttp.DummyCookieJar(), timeout=aiohttp.ClientTimeout(total=60)) as http:
        async with http.get(URL, raise_for_status=True) as r:
            body = await r.read()
    models = await asyncio.to_thread(lambda: parse(json.loads(body)))
    at = time.time()
    part = FILE.with_suffix(".part")
    part.write_text(json.dumps({"at": at, "models": models}), "utf-8")
    part.replace(FILE)
    now.update(at=at, models={**LISTED, **models})


def fill(db):
    """Prices the turns that have none."""
    for r in db.all(f"select rowid id, model, input, cache_read, cache_write, output from turns where cost=0 and {OTHERS}"):
        if c := cost(r["model"], r["input"], r["cache_read"], r["cache_write"], r["output"]):
            db.run("update turns set cost=? where rowid=?", c, r["id"])


async def keep(db):
    """Runs as long as the server."""
    load()
    while True:
        try:
            if db.one(f"select 1 x from turns where {OTHERS} limit 1"):
                fill(db)
                if time.time() - now["at"] > DAY:
                    await fetch()
                    fill(db)
        except Exception as e:                  # no network, or the list is down: the prices at hand stay
            print(f"prices: {e!r}", flush=True)
        await asyncio.sleep(3600)
