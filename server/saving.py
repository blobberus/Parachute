"""Spending fewer tokens: the rules every chat is given, what rebuilt a cache, and when to write a summary.

Checked against CLI 2.1.358:
- The CLI stores a chat in the prompt cache for an hour, or 5 minutes without a plan. Each read starts that time again.
- The system prompt is recorded with a chat's first message and sent as recorded from then on, so switching the rules on
  or off changes no running chat and rebuilds no cache.
- Subagents do not get text from --append-system-prompt.
- `side_question` reads the chat's cache, also from a process that was started again, and is not kept in the transcript.
"""

# Fixed text only: anything that changes (time, cost, context size) would rebuild every cache.
RULES = ("Save tokens where it costs no quality. Every round of tool calls rereads the whole chat, so send independent calls "
         "together. Search before reading, read only the parts you need, and filter long command output. Do small jobs "
         "yourself; use subagents only for independent parallel work or for reading many files, and give simple searches to a "
         "cheaper model. If the user starts an unrelated task in a long chat, suggest a new chat once. Never skip checks or "
         "needed context to save tokens.")

HOUR = 3600
BIG = 100_000                    # tokens of context from which a summary, or a word of warning, pays
NOISE = 2_000                    # less than this stored again is an ordinary message, not a rebuild
WAIT, LATEST = 50 * 60, 57 * 60  # when to write the summary, in seconds since the cache was last read
COMPACT_ROOM = 33_000            # --autocompact takes a window; the CLI compacts this far below it

SUMMARY = ("Write a handoff so that a fresh session can continue this work without this conversation. Cover: the goal, what is "
           "done, decisions and why, files that matter, what is left, known problems, and what the user asked for about how to "
           "work. Point to files, commits and documents instead of repeating them. Say which facts to check again, as they "
           "may have changed. Leave out keys, passwords and personal details. Be complete but brief: at most 1,200 words. "
           "Reply with only the handoff.")


def plain(model):
    """A model's name without the mark of its context size, as in claude-x[1m]."""
    return (model or "").split("[")[0]


def expired(row, now):
    return not row["cached"] or now - row["cached"] > (row["cache_ttl"] or HOUR)


def cause(row, model, now):
    """Why the cache a chat had cannot be read by a call to `model` now."""
    if row["compacted"]:
        return "compact"
    if row["cached"] and expired(row, now):
        return "idle"
    if row["cache_model"] and model and plain(model) != plain(row["cache_model"]):
        return "model"
    return "other"


def rebuild(row, usage, model, now):
    """(cause, tokens) when a call of the chat itself had to store context again, else None. `row` is from before the call.
    A first message stores all it has. Later, what counts is what was there before and was not read."""
    read, write = usage.get("cache_read_input_tokens") or 0, usage.get("cache_creation_input_tokens") or 0
    if not row["called"]:
        why, size, least = "first", write, NOISE
    elif row["compacted"]:
        why, size, least = "compact", write, NOISE
    else:
        why, size = cause(row, model, now), min(write, row["context"] - read)
        least = max(NOISE, row["context"] // 10)
    return (why, size) if size >= least else None


def due(row, now):
    """Whether a chat's record calls for a summary now: big, idle for 50 minutes, its cache still warm, and none yet for this
    idle period. Whether anything is open in it is for the caller to check."""
    return bool(row["started"] and row["called"] and not row["archived"] and not row["compacted"]
                and row["context"] >= BIG and (row["cache_ttl"] or HOUR) >= HOUR
                and WAIT <= now - row["cached"] < LATEST
                and row["summary_for"] != row["called"] and (row["limit_until"] or 0) <= now)


def minus(a, b):
    """Usage per model without what was booked already."""
    out = {}
    for m, u in a.items():
        v = {k: max(0, x - (b.get(m, {}).get(k) or 0)) if isinstance(x, (int, float)) and k not in ("contextWindow", "maxOutputTokens")
             else x for k, x in u.items()}
        if any(v.get(k) for k in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")):
            out[m] = v
    return out
