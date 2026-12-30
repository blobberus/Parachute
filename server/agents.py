"""Subagents of one conversation, as a graph: who sent whom, what each did, and what came back.

Built from the recorded events, so it survives a restart. Three kinds matter here:
  tool   a call; `parent` is the Agent call it was made inside, so parents give the edges
  agent  start and end of a subagent, from the CLI's task_started and task_notification
  done   a call's result; for an agent that ran in the foreground, its report
"""
import re

CALLS = ("Agent", "Task")
DEPLOY = ("Use the Agent tool to send {n}. Launch {them} in one message so they run at the same time. Do not do the work "
          "yourself. When they report back, give me a short summary of what each found.\n\n{jobs}")


def report(text):
    """An agent's own words, without the notes the CLI wraps around them."""
    text = re.sub(r"<([\w-]+)>.*?</\1>", "", text, flags=re.S)
    text = re.sub(r"^\s*\[Subagent hand-back\][^\n]*\n+", "", text)
    return re.sub(r"\n+agentId: .*$", "", text, flags=re.S).strip()


def graph(events, running=()):
    """Turns that used agents, oldest first: [{prompt, ts, agents: [...], messages: [...]}]"""
    turns, turn, by = [], {"prompt": "", "ts": 0, "agents": [], "messages": []}, {}
    for e in events:
        t = e["t"]
        if t == "user" and not e.get("ahead"):
            turn = {"prompt": e.get("text", ""), "ts": e["ts"], "agents": [], "messages": []}
        elif t == "tool" and e["name"] in CALLS:
            i = e["input"]
            a = by[e["id"]] = {
                "id": e["id"], "parent": e.get("parent"), "name": i.get("description") or i.get("name") or "Agent",
                "type": i.get("subagent_type") or "general-purpose", "model": i.get("model", ""), "handle": i.get("name", ""),
                "prompt": i.get("prompt", ""), "status": "running", "start": e["ts"], "end": None, "steps": [],
                "report": "", "tokens": 0, "tools": 0, "task": "", "background": bool(i.get("run_in_background"))}
            if not turn["agents"]:
                turns.append(turn)
            turn["agents"].append(a)
        elif t == "tool" and e["name"] == "SendMessage":
            i = e["input"]
            to = next((a for a in by.values() if i.get("to") and i["to"] in (a["task"], a["handle"])), None)
            if to:
                turn["messages"].append({"from": e.get("parent"), "to": to["id"], "text": str(i.get("message", ""))[:2000], "ts": e["ts"]})
                if turn not in turns:
                    turns.append(turn)
        elif t == "tool" and e.get("parent") in by:
            v = next((v for v in e["input"].values() if isinstance(v, str)), "")
            by[e["parent"]]["steps"].append({"id": e["id"], "name": e["name"], "arg": v.split("\n")[0][:200], "ok": None})
        elif t == "agent" and e["id"] in by:
            a = by[e["id"]]
            a["task"] = e.get("task") or a["task"]
            if e["status"] == "running":
                a["status"], a["end"] = "running", None          # a follow-up wakes a finished agent
                a["background"] = a["background"] or bool(e.get("background"))
            else:
                a.update(status=e["status"], end=e["ts"], tokens=e.get("tokens", 0), tools=e.get("tools", 0))
                a["report"] = (e.get("summary") if e.get("summary") != a["name"] else "") or a["report"]
        elif t == "done":
            if e["id"] in by:
                a = by[e["id"]]
                if e["error"] and a["status"] == "running":
                    a.update(status="failed", end=e["ts"], report=e["text"])
                elif a["end"] and not a["background"] and e["text"]:
                    a["report"] = report(e["text"]) or a["report"]   # fuller than the summary
            else:
                p = by.get(e.get("parent"))
                s = next((s for s in p["steps"] if s["id"] == e["id"]), None) if p else None
                if s:
                    s["ok"] = not e["error"]
    for a in by.values():
        if a["status"] == "running" and a["id"] not in running:
            a["status"] = "stopped"
    return turns


def deploy(jobs):
    """The message that asks Claude to send agents. Each job: {task, type, model}."""
    jobs = [j for j in jobs if str(j.get("task", "")).strip()][:10]
    if not jobs:
        raise ValueError("Say what the agent should do.")
    out = []
    for n, j in enumerate(jobs, 1):
        for k in ("type", "model"):
            if j.get(k) and not re.fullmatch(r"[\w:. -]{1,80}", j[k]):
                raise ValueError(f"Not a valid agent {k}.")
        how = [f"subagent_type: {j['type']}" if j.get("type") else "", f"model: {j['model']}" if j.get("model") else "",
               "run_in_background: true" if j.get("background") else ""]
        how = ", ".join(x for x in how if x)
        out.append(f"Agent {n}" + (f" ({how})" if how else "") + f":\n{j['task'].strip()}")
    one = len(out) == 1
    return DEPLOY.format(n="one subagent" if one else f"{len(out)} subagents", them="it" if one else "them all", jobs="\n\n".join(out))
