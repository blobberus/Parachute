"""The whole app with made-up agents, for trying the page in a browser: no tokens are spent and no real data is touched.
python tests/fake_app.py with PARACHUTE_DATA, PARACHUTE_PORT and PARACHUTE_PROJECTS set, as for any second copy (see AGENTS.md).
What the agents say is in DATA/log.script, see `scripted` in fake_provider.py."""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if "AppData\\Local\\Parachute" in os.environ.get("PARACHUTE_DATA", "AppData\\Local\\Parachute"):
    raise SystemExit("Set PARACHUTE_DATA to a folder made for this.")

from server import app, limits, providers, runs, sessions  # noqa: E402
from server.config import DATA  # noqa: E402

LOG = str(DATA / "log")
runs.TICK = .1
sessions.Session.argv = lambda s, row: [sys.executable, str(Path(__file__).with_name("fake_provider.py")), "claude", LOG]
sessions.Manager.transcript = lambda s, row: Path(LOG)
providers.find = lambda p: None
app.find_claude = lambda: "claude"


async def nobody(*a, **k):
    """The plan limits of the real account are not asked for."""
    raise RuntimeError("no real Claude here")
limits.ask = nobody

if __name__ == "__main__":
    asyncio.run(app.main())
