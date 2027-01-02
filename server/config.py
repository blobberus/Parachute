"""Paths and constants. Private state lives outside the repo, in DATA."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
THEMES = ROOT / "themes"
DATA = Path(os.environ.get("PARACHUTE_DATA") or
            Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Parachute")
VENDOR = DATA / "vendor"
CACHE = DATA / "cache"
ACCOUNTS = DATA / "accounts"
USER_THEMES = DATA / "themes"
SKILL_PLUGIN = DATA / "skills-plugin"      # passed to claude with --plugin-dir
DB = DATA / "parachute.db"
KEPT = DATA / "kept"                        # transcripts of chats whose account was removed
FORKS = DATA / "forks"                      # transcript copies for parallel chats not yet started
RUNS = DATA / "runs"                        # copies of a folder for the agents of a run, see copies.py
UPLOADS = DATA / "uploads"                  # files attached in the chat bar, read by Claude from here
PLAIN = DATA / "plain"                     # the empty folder of chats without one, see projects.is_plain
LAUNCH_KEY = DATA / "launch.key"           # lets the desktop shell mint a login code
PORT = int(os.environ.get("PARACHUTE_PORT", "8830"))
NO_WINDOW = 0x08000000                     # CREATE_NO_WINDOW

NAMES = {"claude": "Claude", "chatgpt": "ChatGPT", "gemini": "Gemini", "local": "Local"}      # who can answer in a chat, see providers.py

DEFAULTS = {
    "theme": "iridium-night",
    "effects": {},
    "pattern": {"kind": "ripstop", "size": 10, "strength": 20, "line": 1, "color": ""},
    "accent": "",
    "colors": {},                          # theme id -> {kitty key: colour}, laid over the theme; its file never changes
    "style": {},                           # fonts, borders, spacing: `shape` in theme.js knows the defaults
    "model": "claude-opus-5-5",
    "effort": "medium",
    "mode": "manual",
    "lean": True,
    "autocontinue": False,                 # what a new chat starts with
    "ask_model": "haiku",
    "idle_minutes": 20,
    "voice_clean": True,
    "keep_running": False,
    "save_tokens": True,                   # new chats are given the rules in saving.py
    "reach": "off",                        # reading YouTube captions, see reach.py: off, or what new chats start with (ask, auto)
    "offer_runs": True,                    # Claude may suggest a red team or a swarm, see runs.py. The user decides each time
    "summaries": True,                     # write one summary of a big idle chat before its cache expires
    "autocompact": 0,                      # context at which a chat compacts by itself; 0 leaves it to Claude Code
    "notify": {"ask": True, "done": True, "claude": True},     # which kinds of notification to send
    "peer_control": False,                 # other computers may use this one, not only look at its chats
    "font_size": 13,
    "allowed_hosts": [],
    "recent_folders": [],
    "pinned_projects": [],
    "account": "main",
    "accounts": [{"id": "main", "name": "Main", "dir": ""}],
    "provider": "claude",                  # who answers in new chats: a key of NAMES in providers.py
    "models": {},                          # provider -> {model, effort} new chats start with; Claude's are `model` and `effort`
    "login": {},                           # provider -> id in `logins` that new chats use
    "logins": {"chatgpt": [{"id": "main", "name": "Main", "dir": ""}], "gemini": [{"id": "main", "name": "Google", "dir": ""}]},
}

# Each account keeps its own copy of these. The rest belongs to the computer: folders, pins, the phone link.
OWN = {"theme", "effects", "pattern", "accent", "colors", "style", "font_size", "model", "effort", "mode", "lean", "autocontinue", "ask_model", "voice_clean",
       "save_tokens", "reach", "offer_runs", "summaries", "autocompact", "provider", "models", "login"}

# Built-in tools a lean session keeps. Measured on CLI 2.1.358 with many claude.ai connectors, after
# three short turns: 23k context tokens with these, 33k with the full set, and 48k without
# ToolSearch, because connector tools are then loaded in full instead of on demand.
# SendMessage lets agents talk to each other: 23 tokens, as it is loaded on demand too.
LEAN_TOOLS = ("ToolSearch,Bash,Read,Edit,Write,Glob,Grep,WebSearch,WebFetch,Skill,Agent,"
              "AskUserQuestion,EnterPlanMode,ExitPlanMode,NotebookEdit,SendMessage")

# A chat without a folder: no commands, no writing. Read is there for what the user attaches, `projects.plain_limit` sees to that.
PLAIN_TOOLS = "ToolSearch,Read,WebSearch,WebFetch,AskUserQuestion"

for d in (DATA, CACHE, ACCOUNTS, USER_THEMES, PLAIN):
    d.mkdir(parents=True, exist_ok=True)


def child_env(account_dir=""):
    """Environment for a claude child: nothing inherited from an outer Claude session."""
    env = {k: v for k, v in os.environ.items()
           if k != "CLAUDECODE" and not k.startswith("CLAUDE_CODE_")}
    env.pop("CLAUDE_CONFIG_DIR", None)
    if account_dir:
        env["CLAUDE_CONFIG_DIR"] = account_dir
    return env
