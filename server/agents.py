"""Subagents of one conversation, as a graph: who sent whom, what each did, and what came back.

Built from the recorded events, so it survives a restart. Three kinds matter here:
  tool   a call; `parent` is the Agent call it was made inside, so parents give the edges
  agent  start and end of a subagent, from the CLI's task_started and task_notification
  done   a call's result; for an agent that ran in the foreground, its report

`sent` in a turn is everything that passed between its agents, in order: {from, to, kind, ts, text}. None is the chat itself.
The kinds are what the map draws, and `KINDS` in agents.js names them for the legend.
"""
import re

CALLS = ("Agent", "Task")
EDITS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
LEAD = ("main", "lead", "team-lead", "parent")
CHECKER = re.compile(r"^(check|review|verif|test|audit|validat)|\b(checker|reviewer|verifier|tester|auditor|validator|critic|judge|qa)\b", re.I)
PLANNER = re.compile(r"^(plan|design|architect)|\b(planner|architect|designer|coordinator)\b", re.I)
SAID = {"plan": "plan", "task": "plan", "build": "build", "built": "build", "prototype": "build", "final": "final", "finished": "final",
        "review": "review", "verdict": "review", "question": "note", "answer": "note"}
TEAM = ("\n\nThey work together, so they need each other's agent IDs, which you only get when an agent starts. Send all of them with "
        "run_in_background: true, and tell each one to finish at once with 'ready' unless it can already begin. Then use SendMessage to give each agent the "
        "IDs and jobs of those it works with, and tell it to message them directly with SendMessage, not through you, and to finish its "
        "turn while it waits: a message wakes it. Every message between agents starts with one of these words, for what it carries: "
        "'Plan:', 'Prototype:', 'Final:' (finished work, for checking), 'Review:' or 'Question:'. Wait until the work is finished and checked.")
DEPLOY = ("Use the Agent tool to send {n}. Launch {them} in one message so they run at the same time. Do not do the work "
          "yourself. When they report back, give me a short summary of what each found.\n\n{jobs}")


def report(text):
    """An agent's own words, without the notes the CLI wraps around them."""
    text = re.sub(r"<([\w-]+)>.*?</\1>", "", text, flags=re.S)
    text = re.sub(r"^\s*\[Subagent hand-back\][^\n]*\n+", "", text)
    return re.sub(r"\n+agentId: .*$", "", text, flags=re.S).strip()


def is_role(role, a):
    return bool(a and (role.search(a["name"]) or role.search(a["type"])))


def kind(a, to, text, built):
    """What a message carries. The word it starts with decides, else who sends it to whom and what the sender did before."""
    m = re.match(r"\W*(\w+)\W{0,3}:", text)
    if m and m[1].lower() in SAID:
        return SAID[m[1].lower()]
    if a is None or is_role(PLANNER, a) and not built:
        return "plan"
    if is_role(CHECKER, a):
        return "review"
    if is_role(CHECKER, to):
        return "final"
    return "build" if built else "note"


def graph(events, running=()):
    """Turns that used agents, oldest first: [{prompt, ts, agents: [...], messages: [...], sent: [...]}]"""
    turns, turn, by = [], {"prompt": "", "ts": 0, "agents": [], "messages": [], "sent": []}, {}
    home, waiting, last = {}, {}, {}      # agent -> its turn; messages not confirmed; last reports
    built, spoke = set(), set()           # who changed files since it last sent something; who wrote to an agent since it last woke

    def task(tid):
        return next((a for a in by.values() if tid and a["task"] == tid), None)

    def send(src, dst, what, ts, text=""):
        x = {"from": src, "to": dst, "kind": what, "ts": ts, "text": text}
        home[dst or src]["sent"].append(x)
        return x

    for e in events:
        t = e["t"]
        if t == "user" and not e.get("ahead"):
            turn = {"prompt": e.get("text", ""), "ts": e["ts"], "agents": [], "messages": [], "sent": []}
        elif t == "tool" and e["name"] in CALLS:
            i = e["input"]
            a = by[e["id"]] = {
                "id": e["id"], "parent": e.get("parent"), "name": i.get("description") or i.get("name") or "Agent",
                "type": i.get("subagent_type") or "general-purpose", "model": i.get("model", ""), "handle": i.get("name", ""),
                "prompt": i.get("prompt", ""), "status": "running", "start": e["ts"], "end": None, "steps": [],
                "report": "", "tokens": 0, "tools": 0, "task": "", "background": bool(i.get("run_in_background"))}
            a["gives"] = "review" if is_role(CHECKER, a) else "final"      # what should come back from it
            if not turn["agents"]:
                turns.append(turn)
            turn["agents"].append(a)
            home[a["id"]] = turn
            send(a["parent"] if a["parent"] in by else None, a["id"], "plan", e["ts"])
        elif t == "tool" and e["name"] == "SendMessage":
            i = e["input"]
            to = next((a for a in by.values() if i.get("to") and i["to"] in (a["task"], a["handle"])), None)
            src, text = by.get(e.get("parent")), str(i.get("message", ""))[:2000]
            if to or src and i.get("to") in LEAD:
                waiting[e["id"]] = (src, to, text)
            if to:
                turn["messages"].append({"id": e["id"], "from": e.get("parent"), "to": to["id"], "text": text, "ts": e["ts"]})
                if turn not in turns:
                    turns.append(turn)
        elif t == "tool" and e.get("parent") in by:
            v = next((v for v in e["input"].values() if isinstance(v, str)), "")
            if e["name"] in EDITS:
                built.add(e["parent"])
            by[e["parent"]]["steps"].append({"id": e["id"], "name": e["name"], "arg": v.split("\n")[0][:200], "ok": None})
        elif t == "agent" and (e["id"] in by or task(e.get("task"))):
            a = by.get(e["id"]) or task(e["task"])                # woken by a message, it goes by the id of that message
            a["task"] = e.get("task") or a["task"]
            if e["status"] == "running":
                if a["id"] in last and last[a["id"]]["kind"] == "final":
                    last.pop(a["id"])["kind"] = "note"            # it was not the last word
                a["status"], a["end"] = "running", None          # a follow-up wakes a finished agent
                a["background"] = a["background"] or bool(e.get("background"))
            else:
                a.update(status=e["status"], end=e["ts"], tokens=e.get("tokens", 0), tools=e.get("tools", 0))
                a["report"] = (e.get("summary") if e.get("summary") != a["name"] else "") or a["report"]
                if e["status"] in ("completed", "failed"):
                    idle = a["id"] in spoke or not e.get("tools") and len(e.get("summary") or "") < 40      # it waits, or said "ready"
                    what = "fail" if e["status"] == "failed" else "note" if idle else "review" if is_role(CHECKER, a) else "final"
                    spoke.discard(a["id"])
                    last[a["id"]] = send(a["id"], a["parent"] if a["parent"] in by else None, what, e["ts"])
        elif t == "done":
            if e["id"] in waiting:
                src, to, text = waiting.pop(e["id"])
                if e["error"] or re.search(r'"success":\s*false', e["text"]):          # it never arrived
                    for x in turns:
                        x["messages"] = [y for y in x["messages"] if y["id"] != e["id"]]
                else:
                    me = src and src["id"]
                    send(me, to and to["id"], kind(src, to, text, me in built), e["ts"], text)
                    built.discard(me)
                    spoke.add(me)
            if e["id"] in by:
                a = by[e["id"]]
                if e["error"] and a["status"] == "running":
                    a.update(status="failed", end=e["ts"], report=e["text"])
                    send(a["id"], a["parent"] if a["parent"] in by else None, "fail", e["ts"])
                elif a["end"] and not a["background"] and e["text"]:
                    a["report"] = report(e["text"]) or a["report"]   # fuller than the summary
            else:
                p = by.get(e.get("parent"))
                s = next((s for s in p["steps"] if s["id"] == e["id"]), None) if p else None
                if s:
                    s["ok"] = not e["error"]
    for a in by.values():
        if a["status"] == "running" and a["id"] not in running and a["task"] not in running:
            a["status"] = "stopped"
    return turns


def deploy(jobs, team=False):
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
    text = DEPLOY.format(n="one subagent" if one else f"{len(out)} subagents", them="it" if one else "them all", jobs="\n\n".join(out))
    return text + TEAM if team and not one else text
