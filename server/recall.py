"""What a provider is told of a chat it did not take part in: the conversation as Parachute recorded it.

It goes in front of the first message after a switch, so a switch costs no model call and works when the provider left behind
has hit its limit. Newest first until the room is used up; the rest is in a file the model can search.
"""
import json

from .config import DATA, NAMES

ROOM = 120_000                   # characters, about 30k tokens
STEP, LAST_STEP = 700, 4000      # of a step's output: any, and the last few
FOLDER = DATA / "recall"


def _step(e, done, most):
    i = e.get("input") or {}
    what = i.get("command") or i.get("file_path") or i.get("query") or i.get("description") or json.dumps(i, ensure_ascii=False)
    if e["name"] == "Edit" and i.get("old_string") is not None:
        what += f"\n--- before\n{i['old_string'][:most]}\n+++ after\n{(i.get('new_string') or '')[:most]}"
    elif e["name"] == "Write":
        what += f"\n{(i.get('content') or '')[:most]}"
    out = (done or {}).get("text") or ""
    cut = f"\n[{len(out) - most} more characters]" if len(out) > most else ""
    return f"[{e['name']}{' failed' if (done or {}).get('error') else ''}] {what[:max(most, 2000)]}" + (f"\n=> {out[:most]}{cut}" if out else "")


def lines(events, most=STEP):
    """The conversation as paragraphs, oldest first."""
    events = [e for e in events if not e.get("local")]  # also covers partial history and copied chats
    dones = {e["id"]: e for e in events if e["t"] == "done"}
    gone = {e["of"] for e in events if e["t"] == "unsent"}
    steps = [e["id"] for e in events if e["t"] == "tool" and not e.get("parent")]
    late, out, who = set(steps[-6:]), [], next((e["was"] for e in events if e["t"] == "turned"), "assistant")
    refused = False
    for e in events:
        t = e["t"]
        if t == "user":
            refused = e["seq"] in gone
        if t == "turned":
            who, refused = e["provider"], False
        elif refused:                    # a limit's notice was the only answer
            continue
        elif t == "user":
            refs = "".join(f"\n(about: {r['text']})" for r in e.get("refs") or [])
            pics = f"\n({len(e['images'])} picture(s), not carried over)" if e.get("images") else ""
            out.append(f"USER: {e['text']}{refs}{pics}")
        elif t == "text":
            out.append(f"{NAMES.get(who, who).upper()}: {e['text']}")
        elif t == "tool" and not e.get("parent"):
            out.append(_step(e, dones.get(e["id"]), max(most, LAST_STEP) if e["id"] in late else most))
    return out


def text(events, sid, first=True):
    """The block for the model, or "" when there is nothing to tell. `first`: it knows nothing of the chat yet."""
    all_ = lines(events)
    if not all_:
        return ""
    kept, room = [], ROOM
    for x in reversed(all_):
        x = x if len(x) <= ROOM // 3 else x[:ROOM // 3] + "\n[cut]"
        if len(x) > room:
            break
        kept.append(x)
        room -= len(x)
    more = ""
    if len(kept) < len(all_) or any(len((e.get("text") or "")) > STEP for e in events if e["t"] == "done"):
        FOLDER.mkdir(exist_ok=True)
        f = FOLDER / f"{sid}.md"
        f.write_text("\n\n".join(lines(events, 20_000)), "utf-8")
        more = f" Older or longer parts were cut; the full record is in {f}. Search it if you need something, do not read it whole."
    what = "This chat was held with another model until now" if first else "Another model answered in this chat since your last reply"
    return (f"<conversation_so_far>\n{what}. Here is the record, with the commands and edits that were already carried out.{more} It is background: "
            "carry on from it, and answer the message after it.\n\n" + "\n\n".join(reversed(kept)) + "\n</conversation_so_far>\n\n")


def forget(sid):
    (FOLDER / f"{sid}.md").unlink(missing_ok=True)
