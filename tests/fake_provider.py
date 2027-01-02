"""Stands in for the programs of the three providers, so tests spend no tokens: python fake_provider.py claude|chatgpt|gemini LOG
It answers "<provider> heard: <message>". Words in the last line of a message make it do more: LIMIT, RUN, EDIT, PLAN, SLOW."""
import json
import os
import sys
import threading
import time

who, log = sys.argv[1], sys.argv[2]
lock = threading.Lock()


def out(o):
    with lock:
        sys.stdout.write(json.dumps(o) + "\n")
        sys.stdout.flush()


def note(**k):
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"who": who, "home": os.environ.get("CODEX_HOME", ""), **k}) + "\n")


def full():
    return os.path.exists(log + "." + who + ".full")


halt = threading.Event()
calls = {}


def request(**r):
    """Asks Parachute something and waits for its answer."""
    i = f"call-{len(calls)}"
    calls[i] = threading.Event()
    out({"type": "control_request", "request_id": i, "request": r})
    calls[i].wait(60)


def scripted(text):
    """LOG.script is a list of [words in the message, answer, files to write, seconds to take]; the first that fits is used."""
    if not os.path.exists(log + ".script"):
        return None
    for want, say, files, wait in json.load(open(log + ".script", encoding="utf-8")):
        if want in text:
            for name, body in files.items():
                with open(name, "w", encoding="utf-8", newline="\n") as f:
                    f.write(body)
            return None if halt.wait(wait) else say
    return None


def claude(m):
    if m["type"] == "control_response":
        calls[m["response"]["request_id"]].set()
        return
    if m["type"] == "user" and os.path.exists(log + ".script"):      # so that it can be interrupted
        halt.clear()
        return threading.Thread(target=claude_, args=(m,), daemon=True).start()
    if (m.get("request") or {}).get("subtype") == "interrupt":
        halt.set()
    claude_(m)


def claude_(m):
    if m["type"] == "control_request":
        r = m.get("request") or {}
        if r.get("subtype") == "side_question":
            q = r.get("question", "")
            note(side_question=q)
            return out({"type": "control_response", "response": {"subtype": "success", "request_id": m["request_id"], "response": {
                "response": scripted(q) or "side heard: " + (q.splitlines()[-1] if q else "")}}})
        out({"type": "control_response", "response": {"subtype": "success", "request_id": m["request_id"], "response": {
            "models": [{"value": "opus", "displayName": "Opus", "description": "", "supportedEffortLevels": ["low", "high"]}], "commands": [], "agents": [],
            "rate_limits": {"limits": [{"group": "session", "kind": "x", "percent": 41, "resets_at": None}]}}}})
    elif m["type"] == "user":
        c = m["message"]["content"]
        text = c if isinstance(c, str) else c[0]["text"]
        note(text=text)
        out({"type": "system", "subtype": "init"})
        if full():
            out({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": time.time() + 600}})
            out({"type": "assistant", "message": {"model": "<synthetic>", "content": [{"type": "text", "text": "You've hit your limit"}]}})
            return out({"type": "result", "is_error": True, "result": "You've hit your 5-hour limit", "modelUsage": {}})
        said = scripted(text)
        if said == "FAIL" or halt.is_set():
            return out({"type": "result", "is_error": True, "result": "It broke", "modelUsage": {}})
        if said and said.startswith("CALL "):                       # CALL tool {its input}, then what it says: one of Parachute's own tools, or Bash, for which the user is asked
            _, tool, rest = said.split(" ", 2)
            args, end = json.JSONDecoder().raw_decode(rest)
            if tool == "Bash":
                request(subtype="can_use_tool", tool_name=tool, input=args)
            else:
                request(subtype="mcp_message", server_name="parachute", message={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}})
            said = rest[end:].strip()
        out({"type": "assistant", "message": {"id": "m", "model": "haiku", "content": [{"type": "text", "text": said or "claude heard: " + text[-40:]}], "usage": {"input_tokens": 1, "output_tokens": 1}}})
        out({"type": "result", "is_error": False, "result": "ok", "modelUsage": {"haiku": {"inputTokens": 1, "outputTokens": 1, "costUSD": 0.01}}})


waits, threads, turns, steered = {}, [0], [0], threading.Event()


def ask(method, params):
    i = 1000 + len(waits)
    waits[i] = [threading.Event(), None]
    out({"id": i, "method": method, "params": params})
    waits[i][0].wait(10)
    return waits[i][1]


def chatgpt(m):
    k, p, i = m.get("method"), m.get("params") or {}, m.get("id")
    if k is None:
        waits[i][1] = m.get("result")
        return waits[i][0].set()
    ok = lambda r: out({"id": i, "result": r})
    if k == "account/read":
        ok({"account": {"type": "chatgpt", "email": "a@example.com", "planType": "plus"}})
    elif k == "account/rateLimits/read":
        ok({"rateLimits": {"primary": {"usedPercent": 100 if full() else 12, "windowDurationMins": 300, "resetsAt": int(time.time()) + 9999}, "secondary": None}})
    elif k == "model/list":
        ok({"data": [{"model": "gpt-big", "displayName": "GPT-Big", "description": "", "supportedReasoningEfforts": [{"reasoningEffort": e} for e in ("low", "medium", "ultra")],
                      "defaultReasoningEffort": "low", "isDefault": True, "hidden": False}]})
    elif k == "skills/list":
        ok({"data": []})
    elif k in ("thread/start", "thread/resume"):
        note(call=k, model=p.get("model"), thread=p.get("threadId"))
        threads[0] += 1
        ok({"thread": {"id": p.get("threadId") or f"thread-{os.getpid()}-{threads[0]}"}})
    elif k == "turn/start":
        text = p["input"][-1]["text"]
        note(text=text, model=p.get("model"), effort=p.get("effort"), mode=p["approvalPolicy"])
        turns[0] += 1
        steered.clear()
        t, turn = p["threadId"], {"id": f"turn-{turns[0]}", "status": "inProgress"}
        ok({"turn": turn})
        threading.Thread(target=turn_, args=(t, turn, text, p["collaborationMode"]["mode"]), daemon=True).start()
    elif k == "turn/steer":
        note(steer=p["input"][-1]["text"], turn=p["expectedTurnId"])
        ok({"turnId": p["expectedTurnId"]})
        steered.set()
    elif k == "turn/interrupt":
        ok({})
        out({"method": "turn/completed", "params": {"threadId": p["threadId"], "turn": {"id": p["turnId"], "status": "interrupted", "durationMs": 1}}})
    elif i is not None:
        ok({})


def turn_(t, turn, text, mode):
    tell = lambda k, **p: out({"method": k, "params": {"threadId": t, "turnId": turn["id"], **p}})
    last = text.splitlines()[-1]
    tell("turn/started", turn=turn)
    end = lambda s, **k: tell("turn/completed", turn={"id": turn["id"], "status": s, "durationMs": 5, **k})
    if full():
        return end("failed", error={"message": "You've hit your usage limit.", "codexErrorInfo": "usageLimitExceeded"})
    if "SLOW" in last:
        return
    if "ASK_ASYNC" in last:
        tell("item/completed", item={"type": "agentMessage", "id": "q1", "delivery": "async", "phase": "final_answer",
                                     "text": "How to install?\n- One-click\n- Manual\n\nCount tokens?\n- Lifetime\n- Current chat",
                                     "questions": [{"title": "How to install?", "options": ["One-click", "Manual"]},
                                                   {"title": "Count tokens?", "options": ["Lifetime", "Current chat"]}]})
        if "WAIT_STEER" in last:
            steered.wait(5)
    if "RUN" in last:
        item = {"type": "commandExecution", "id": "c1", "command": "\"C:\\\\pwsh.exe\" -Command 'echo hi'", "cwd": ".", "status": "inProgress"}
        tell("item/started", item=item)
        r = ask("item/commandExecution/requestApproval", {"threadId": t, "turnId": turn["id"], "itemId": "c1", "command": item["command"], "reason": "because"})
        good = r["decision"].startswith("accept")
        note(decision=r["decision"])
        tell("item/completed", item={**item, "status": "completed" if good else "declined", "exitCode": 0 if good else None, "aggregatedOutput": "hi" if good else None})
    if "EDIT" in last:
        item = {"type": "fileChange", "id": "f1", "status": "inProgress", "changes": [{"path": os.path.join(os.getcwd(), "x.txt"), "kind": {"type": "update"}, "diff": "@@ -1 +1 @@\n-old\n+new"}]}
        tell("item/started", item=item)
        note(decision=ask("item/fileChange/requestApproval", {"threadId": t, "turnId": turn["id"], "itemId": "f1"})["decision"])
        tell("item/completed", item={**item, "status": "completed"})
    if mode == "plan":
        tell("item/completed", item={"type": "plan", "id": "p1", "text": "1. do it"})
        return end("completed")
    tell("item/started", item={"type": "agentMessage", "id": "a", "text": ""})
    tell("item/agentMessage/delta", itemId="a", delta="chatgpt ")
    tell("item/completed", item={"type": "agentMessage", "id": "a", "text": "chatgpt heard: " + last})
    tell("thread/tokenUsage/updated", tokenUsage={"last": {"inputTokens": 100, "cachedInputTokens": 60, "outputTokens": 7, "totalTokens": 107}, "modelContextWindow": 1000})
    end("completed")


def gemini(m):
    k, p, i = m.get("method"), m.get("params") or {}, m.get("id")
    if k is None:
        waits[i][1] = m.get("result")
        return waits[i][0].set()
    ok = lambda r: out({"jsonrpc": "2.0", "id": i, "result": r})
    if k == "initialize":
        ok({"protocolVersion": 1, "agentCapabilities": {}})
    elif k in ("session/new", "session/resume"):
        note(call=k, mcp=p["mcpServers"][0]["url"])
        ok({"sessionId": p.get("sessionId") or f"g-{os.getpid()}", "configOptions": [{"id": "model", "category": "model", "currentValue": "gemini-pro", "options": [
            {"value": "gemini-pro", "name": "Gemini Pro"}, {"value": "gemini-flash", "name": "Gemini Flash"}]}]})
    elif k == "session/set_config_option":
        note(set=p["value"])
        ok({"configOptions": []})
    elif k == "session/prompt":
        threading.Thread(target=prompt_, args=(i, p), daemon=True).start()
    elif i is not None:
        ok({})


def prompt_(i, p):
    text, s = p["prompt"][0]["text"], p["sessionId"]
    note(text=text)
    say = lambda **u: out({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": s, "update": u}})
    if full():
        notice = open(log + ".gemini.full", encoding="utf-8").read()
        if not notice:
            return out({"jsonrpc": "2.0", "id": i, "error": {"code": -32603, "message": "Quota exceeded (429)"}})
        for part in ["half of it"] * ("HALF" in text) + [notice]:          # as 1.6.7 does: an ordinary reply, and no error
            say(sessionUpdate="agent_message_chunk", content={"type": "text", "text": part})
        return out({"jsonrpc": "2.0", "id": i, "result": {"stopReason": "end_turn"}})
    if "RUN" in text.splitlines()[-1]:
        call = {"toolCallId": "t1", "title": "echo hi", "kind": "execute", "rawInput": {"command": "echo hi"}, "status": "pending"}
        say(sessionUpdate="tool_call", **call)
        r = ask("session/request_permission", {"sessionId": s, "toolCall": call, "options": [{"optionId": "y", "name": "Yes", "kind": "allow_once"}, {"optionId": "n", "name": "No", "kind": "reject_once"}]})
        note(decision=r["outcome"].get("optionId"))
        say(sessionUpdate="tool_call_update", toolCallId="t1", status="completed", content=[{"type": "content", "content": {"type": "text", "text": "hi"}}])
    for part in (("Which one?\n", "1. Red\n2. Blue") if text.endswith("CHOICES") else ("gemini heard: ", text.splitlines()[-1])):
        say(sessionUpdate="agent_message_chunk", content={"type": "text", "text": part})
    say(sessionUpdate="usage_update", used=50, size=1000)
    out({"jsonrpc": "2.0", "id": i, "result": {"stopReason": "end_turn", "usage": {"inputTokens": 40, "outputTokens": 10, "thoughtTokens": 4, "cachedReadTokens": 600, "totalTokens": 650}}})


sys.stdin.reconfigure(encoding="utf-8")
for line in sys.stdin:
    {"claude": claude, "chatgpt": chatgpt, "gemini": gemini}[who](json.loads(line))
