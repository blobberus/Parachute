"""What can be tuned in a local model: each setting's limits, its explanation, and how it reaches llama.cpp.

The page draws what `sheet` returns, so a new setting is one entry here and its use in `load` or `request`.
A model keeps only what was changed. Anything else follows the model file, or else llama.cpp's own default."""
import math

GIB, MIB = 1 << 30, 1 << 20
CONTEXT, BATCH = 4096, 512
COMPUTE = GIB                              # the graphics card's own working space, measured at 0.6 GB for a 9B model
SPARE = GIB // 2                           # graphics memory that "Automatic" leaves to other programs
KV = {"f16": 1, "q8_0": .54, "q4_0": .29}  # size of the conversation memory beside 16 bit
DRAFT = GIB // 2                          # what guessing ahead adds, measured at 0.35 GB for a 9B model
NO_GPU = "Needs graphics card support. Add it on the Local models page."
# Sampling a maker recommends inside the model file, which llama.cpp then uses by itself.
ADVISED = {"temperature": "temp", "top_k": "top_k", "top_p": "top_p", "min_p": "min_p", "repeat_penalty": "penalty_repeat",
           "repeat_last_n": "penalty_last_n"}
SAMPLING = (*ADVISED, "presence_penalty", "frequency_penalty", "seed", "stop")
TEMPLATES = [("chatml", "ChatML (Qwen, Yi, many others)"), ("llama2", "Llama 2"), ("llama3", "Llama 3"), ("llama4", "Llama 4"), ("gemma", "Gemma"),
             ("mistral-v1", "Mistral v1"), ("mistral-v3", "Mistral v3"), ("mistral-v7", "Mistral v7"), ("deepseek2", "DeepSeek 2"),
             ("deepseek3", "DeepSeek 3"), ("command-r", "Command R"), ("gpt-oss", "GPT-OSS"), ("granite", "Granite"), ("falcon3", "Falcon 3"),
             ("minicpm", "MiniCPM"), ("chatglm4", "GLM 4")]


def _n(key, label, short, help, lo, hi, step, default, **more):
    return dict(key=key, type="number", label=label, short=short, help=help, min=lo, max=hi, step=step, default=default, **more)


def _pick(key, label, short, help, default, options, **more):
    return dict(key=key, type="choice", label=label, short=short, help=help, default=default,
                options=[dict(zip(("value", "label", "help"), o)) for o in options], **more)


def sheet(info, cpus, gpu):
    """Every setting as it applies to this model. `gpu` says whether the engine can use a graphics card."""
    layers, experts = info.layers, info.experts
    card = {"off": "" if gpu else NO_GPU}
    groups = [
        dict(name="Most used", items=[
            dict(key="instructions", type="text", label="Instructions", default="", short="What the model is told before every chat.",
                 help="A standing note the model reads first: who it is, how to answer, which language to use. It applies to every chat with this model and uses up some of the context.",
                 more="Example: “Answer in short sentences and say when you are unsure.”", aka="System prompt"),
            _n("context", "Context length", "How much of the chat the model can see at once.",
               "Measured in tokens, about three quarters of a word each. Your messages, the replies and the instructions all have to fit.", 1024, max(1024, info.context or 131072), 1024, min(CONTEXT, info.context or CONTEXT),
               log=True, unit="tokens", load=True, more="Raise it when the model forgets the start of a long chat, or for long texts. It takes more memory.",
               less="Lower it when the model does not fit in memory.", aka="Context Length"),
            _n("max_tokens", "Longest reply", "Where a reply is cut off.", "A safety stop for models that ramble. Thinking counts too.", 64, 32768, 64, 1024, log=True, unit="tokens",
               auto="No limit", none=-1, more="Raise it when replies break off in the middle.", less="Lower it when the model goes on and on.", aka="Limit Response Length"),
            _n("temperature", "Temperature", "From predictable to inventive.", "How freely the model picks less likely words. At 0 it always takes the likeliest one.", 0, 2, .05, .8,
               more="Raise it for ideas and stories, to about 1.0 to 1.3.", less="Lower it for facts and code, to about 0.1 to 0.4.", aka="Temperature"),
            _pick("thinking", "Thinking", "Whether it reasons before it answers.", "Models made for it can work a problem out first. That helps with hard questions and takes longer. Other models ignore this.", "auto",
                  [("auto", "As the model likes", "Follows the model’s own habit."), ("on", "On", "Thinks before every reply."), ("off", "Off", "Answers at once.")],
                  aka="Enable Thinking", off="" if info.thinks else "This model has no thinking mode."),
            info.effort and _pick("effort", "Reasoning effort", "How hard it thinks before it answers.", "Only counts while it thinks.", "",
                  [("", "As the model likes", "Follows the model’s own habit."), ("low", "Low", "Short thinking, for everyday use."), ("medium", "Medium", "In between."),
                   ("high", "High", "Thorough and slow, for hard problems. Give it room in Longest reply.")], aka="Reasoning Effort")]),
        dict(name="Speed and memory", about="Where the model runs and how much room it takes.", items=[
            _n("gpu_layers", "Layers on the graphics card", "More layers there means faster replies.",
               f"A model is a stack of layers. This one has {layers}. Each can sit in graphics memory, which is fast, or in ordinary memory, which is slower. Automatic fits as many as the free graphics memory holds.",
               0, layers, 1, None, auto="Automatic", load=True, more="Raise it for speed while graphics memory is free.", less="Lower it when the model does not load, or when games and other programs need the card. 0 uses only the processor.",
               aka="GPU Offload", off=card["off"] or ("" if layers else "The model file does not say how many layers it has.")),
            experts and _n("cpu_experts", "Expert layers kept on the processor", "Lets a large mixture-of-experts model fit a smaller card.",
               "This model is made of many small experts and uses a few at a time. Keeping the experts of some layers in ordinary memory frees a lot of graphics memory for little speed. Automatic keeps back only as many as needed.",
               0, layers, 1, None, auto="Automatic", load=True, more="Raise it when graphics memory runs out.", less="Lower it for speed when graphics memory is left over.", aka="Force Model Expert Weights onto CPU", **card),
            dict(key="offload_kv", type="switch", label="Chat memory on the graphics card", default=True, load=True, short="Keeps the model’s notes on the chat beside its layers.",
                 help="The model keeps notes on everything said so far. On is faster. Off frees graphics memory, which helps with a very long context.", aka="Offload KV Cache to GPU Memory", **card),
            _pick("cache_type", "Chat memory precision", "Smaller notes leave room for a longer context.", "How exactly the model’s notes on the chat are stored. Compressed notes need Flash Attention, which is then switched on.", "f16",
                  [("f16", "Full", "Best quality, most memory."), ("q8_0", "Half size", "About half the memory. The difference is rarely noticeable."), ("q4_0", "Quarter size", "About a third of the memory. Long chats may lose detail.")],
                  load=True, aka="K Cache and V Cache Quantization Type"),
            _pick("flash", "Flash Attention", "A faster way to do the same work.", "Gives the same answers with less memory and time on most models.", "auto",
                  [("auto", "Automatic", "On where the model supports it."), ("on", "On", "Always."), ("off", "Off", "Only if replies come out garbled.")], load=True, aka="Flash Attention"),
            info.ahead and _n("ahead", "Guess ahead", "Writes faster by guessing the next words and checking them.",
               "This model comes with a small helper that guesses the next few words. Right guesses save time and wrong ones are thrown away, so the wording does not suffer. It takes about half a GB more memory.", 1, 8, 1, None, auto="Off", load=True, unit="words",
               more="Raise it for text that repeats itself, such as code. Start with 2.", less="Lower it when replies get slower: too many wrong guesses cost more than they save.", aka="Speculative Decoding (MTP)"),
            _n("threads", "Processor threads", "How much of the processor it may use.", f"This computer has {cpus}. Half of them is usually fastest, because two threads share one core.", 1, cpus, 1, max(1, cpus // 2), load=True,
               more="Raise it if the model runs on the processor and replies are slow, then compare.", less="Lower it when other programs stutter while it answers.", aka="CPU Thread Pool Size"),
            _n("batch", "Reading batch", "How much of your message it reads at a time.", "Only changes how soon a reply begins, not its content.", 32, 4096, 32, BATCH, log=True, unit="tokens", load=True,
               more="Raise it when long messages take long to start, mainly on a graphics card.", less="Lower it to save a little memory.", aka="Evaluation Batch Size"),
            _pick("load_mode", "Loading the file", "How the model gets from disk into memory.", "Does not change replies once the model is loaded.", "none",
                  [("none", "Copy into memory", "Steady speed."), ("mmap", "Read from disk as needed", "May start sooner. Windows can drop parts and read them again, which slows replies."),
                   ("mlock", "Copy and hold in memory", "Windows may not move it out to disk. Other programs get less room.")], load=True, aka="Try mmap() and Keep Model in Memory"),
            _n("unload", "Unload after", "Frees the memory when you stop using it.", "How long the model stays loaded after its last reply. The next message loads it again.", 1, 240, 1, None, log=True, unit="minutes", auto="Never",
               more="Raise it to avoid waiting for it to load.", less="Lower it to get memory back sooner.", aka="Auto Unload (Idle TTL)")]),
        dict(name="Choice of words", about="How the next word is picked. Change one at a time. The temperature matters most.", items=[
            _n("top_k", "Top K", "Picks only from the K likeliest words.", "A short list means safe wording. 0 switches the limit off.", 0, 200, 1, 40, more="Raise it for more variety.", less="Lower it if odd words slip in.", aka="Top K Sampling"),
            _n("top_p", "Top P", "Keeps the likeliest words until they add up to this share.", "At 0.9 the words making up the top 90% of the odds stay. 1 switches it off.", 0, 1, .01, .95, more="Raise it for more variety.", less="Lower it for more focus.", aka="Top P Sampling"),
            _n("min_p", "Min P", "Drops words far less likely than the best one.", "At 0.05 a word needs at least 5% of the best word’s odds. 0 switches it off.", 0, 1, .01, .05, more="Raise it to around 0.1 if a high temperature gives nonsense.", less="Lower it for more surprise.", aka="Min P Sampling"),
            _n("repeat_penalty", "Repeat penalty", "Discourages words it has just used.", "1 switches it off. Small steps are enough.", 1, 2, .01, 1, more="Raise it to about 1.1 when the model loops.", less="Lower it when code or names come out wrong, as those have to repeat.", aka="Repeat Penalty"),
            _n("repeat_last_n", "Repeat window", "How far back the repeat penalties look.", "Used by the repeat, presence and frequency penalties. 0 looks at nothing.", 0, 4096, 16, 64, unit="tokens", more="Raise it when whole paragraphs come back.", less="Lower it when normal words start to go missing."),
            _n("presence_penalty", "Presence penalty", "Nudges it towards new subjects.", "Counts against every word already used, once. 0 is off.", -2, 2, .05, 0, more="Raise it when it stays on one point.", less="Below 0 it sticks to the subject.", aka="Presence Penalty"),
            _n("frequency_penalty", "Frequency penalty", "Counts against a word each time it was used.", "Like the presence penalty, but it grows with every repeat. 0 is off.", -2, 2, .05, 0, more="Raise it against favourite phrases.", less="Below 0 it repeats itself more."),
            _n("seed", "Seed", "Makes replies repeatable.", "With the same number, message and settings, you get nearly the same reply again. Good for comparing settings.", 0, 2147483647, 1, None, auto="Random", plain=True, aka="Seed")]),
        dict(name="Long chats and stopping", items=[
            _pick("overflow", "When the chat is too long", "What gives way once the context is full.", "Your chat itself is never changed, only what the model is shown.", "rolling",
                  [("rolling", "Forget the oldest", "Drops the earliest messages first."), ("middle", "Keep the start", "Keeps the first exchange and the newest ones, and drops what lies between."), ("stop", "Stop and tell me", "Sends nothing until you raise the context or start a new chat.")], aka="Context Overflow"),
            _n("think_limit", "Longest thinking", "Cuts thinking short and has it answer.", "Counts towards the longest reply too.", 16, 32768, 16, None, log=True, unit="tokens", auto="No limit",
               more="Raise it for hard problems.", less="Lower it when it thinks too long about simple things.", off="" if info.thinks else "This model has no thinking mode."),
            dict(key="stop", type="lines", label="Stop words", default=[], short="Ends the reply when one of these would appear.", help="One on each line, up to 8. The word itself is left out.",
                 more="Useful when a model starts to write your side of the chat, for example “User:”.", aka="Stop Strings")]),
        dict(name="Expert", about="A wrong value here can turn replies into nonsense. The model file nearly always knows best.", items=[
            _pick("template", "Chat format", "How messages are laid out for the model.", "Each model family was trained on its own layout. Change it only if replies are garbled or the model answers as both sides.", "",
                  [("", "From the model file", "Right for almost every model."), *((v, n, "") for v, n in TEMPLATES)], load=True, aka="Prompt Template"),
            _n("rope_base", "RoPE frequency base", "How the model tells positions in the text apart.", "Only for fine-tuned models whose page names a value.", 1, 100000000, 1, None, auto="From the model file", plain=True, load=True, aka="RoPE Frequency Base"),
            _n("rope_scale", "RoPE frequency scale", "Stretches the model beyond the context it was trained for.", "0.5 doubles the reach and 0.25 makes it four times as long, at a cost in quality.", .05, 4, .05, None, auto="From the model file", load=True, aka="RoPE Frequency Scale")])]
    for g in groups:
        g["items"] = [i for i in g["items"] if i]
        for i in g["items"]:
            told = info.meta.get("general.sampling." + ADVISED.get(i["key"], "-"))
            if told is not None and valid(i, told := round(told, 3)):
                i.update(default=told, advised=True)
    return groups


def valid(item, v):
    kind = item["type"]
    if kind == "number":
        return (type(v) in (int, float) and math.isfinite(v) and (item["min"] <= v <= item["max"] or v == item.get("none", item["min"]))
                and (item["step"] < 1 or v == int(v)))
    if kind == "choice":
        return any(v == o["value"] for o in item["options"])
    if kind == "switch":
        return type(v) is bool
    if kind == "lines":
        return isinstance(v, list) and len(v) <= 8 and all(isinstance(x, str) and 0 < len(x) <= 100 for x in v)
    return isinstance(v, str) and len(v) <= 20000


def changed(groups, saved):
    """The changes that still fit: another file may have taken this one's place."""
    return {i["key"]: saved[i["key"]] for g in groups for i in g["items"]
            if i["key"] in saved and not i.get("off") and valid(i, saved[i["key"]]) and saved[i["key"]] != i["default"]}


def change(groups, saved, wanted):
    """`saved` with the changes in `wanted`. None goes back to the default."""
    items = {i["key"]: i for g in groups for i in g["items"]}
    out = dict(saved)
    for k, v in wanted.items():
        if k not in items:
            raise ValueError(f"Not a setting of this model: {k}")
        if v is not None and not valid(items[k], v):
            raise ValueError(f"{items[k]['label']} cannot be set to that.")
        if v is None or v == items[k]["default"]:
            out.pop(k, None)
        else:
            out[k] = v
    return out


def setups(groups, saved, wanted):
    """`saved` after one of its named setups was kept, used or removed: sets of settings to change between."""
    if not (isinstance(wanted, list) and len(wanted) == 2 and all(isinstance(x, str) for x in wanted)):
        raise ValueError("Name a setup.")
    what, name = wanted[0], wanted[1].strip()
    kept = dict(saved.get("setups", {}))
    if what == "save":
        if not 0 < len(name) <= 40:
            raise ValueError("Give the setup a name of up to 40 letters.")
        if name not in kept and len(kept) >= 12:
            raise ValueError("A model keeps up to 12 setups. Remove one first.")
        kept[name] = changed(groups, saved)
    elif name not in kept:
        raise ValueError("That setup is gone.")
    elif what == "use":
        return {**kept[name], "setups": kept}
    elif what == "remove":
        del kept[name]
    else:
        raise ValueError("Setups can be saved, used or removed.")
    out = {k: v for k, v in saved.items() if k != "setups"}
    return {**out, "setups": kept} if kept else out


def settle(groups, saved):
    """Every setting with the value that counts."""
    return {**{i["key"]: i["default"] for g in groups for i in g["items"]}, **changed(groups, saved)}


def loads(groups, v):
    """What needs the model to be loaded again when it changes."""
    return tuple(v[i["key"]] if i["key"] in v else None for g in groups for i in g["items"] if i.get("load"))


def plan(info, v, free):
    """Where the model goes and what it takes, in bytes. `free` is graphics memory, None without a card.
    The allowance for ordinary memory is generous on purpose: a computer that runs out of it takes every other program along."""
    notes = lambda ctx: info.kv * ctx
    wide = max(0, v["batch"] - BATCH) * (512 << 10) + (DRAFT if v.get("ahead") else 0)
    kv = notes(v["context"]) * KV[v["cache_type"]]
    top = info.layers

    def card(n, back):
        """Graphics memory for the last n layers, with the experts of the first `back` layers left out."""
        if not n:
            return 0
        rows = range(top - n, top)
        weights = info.output + sum(info.blocks[i] - (info.moe[i] if i < back else 0) for i in rows)
        return weights + (kv * n / top if v["offload_kv"] else 0) + COMPUTE + wide

    n, back = v["gpu_layers"], v.get("cpu_experts")
    if free is None or not top:
        n, back = 0, 0
    else:
        room = max(0, free - SPARE)
        backs = [back] if back is not None else range(top + 1) if info.experts else [0]
        counts = [n] if n is not None else range(top, -1, -1)
        # As many layers as fit, and of those ways the one that holds back the fewest experts. Else what was asked for.
        n, back = next(((a, b) for a in counts for b in backs if card(a, b) <= room), (counts[0], backs[-1]))
    gpu = card(n, back)
    moved = gpu - COMPUTE - wide if n else 0
    rest = max(0, info.size - (moved - (kv * n / top if v["offload_kv"] else 0) if n else 0))
    more = max(0, kv - notes(CONTEXT)) + wide                     # the allowance already covers the notes of a short chat
    allow = lambda size: size + max(3 * GIB, size // 3)
    ram = allow(rest) + (more * (1 - n / top) if n and v["offload_kv"] else more)
    return dict(layers=n, experts=back, gpu=int(gpu), ram=int(ram), total=int(allow(info.size) + more + (COMPUTE if n else 0)))


def arguments(v, p, device):
    """The command line, from values that `valid` has passed."""
    quant = v["cache_type"] != "f16"
    args = ["--ctx-size", v["context"], "--threads", v["threads"], "--threads-batch", v["threads"], "--load-mode", v["load_mode"],
            "--ubatch-size", v["batch"], "--batch-size", max(2048, v["batch"]), "--flash-attn", "on" if quant else v["flash"],
            "--n-gpu-layers", p["layers"] + 1 if p["layers"] else 0, "--fit", "off"]      # one more: the output layer
    if quant:
        args += ["--cache-type-k", v["cache_type"], "--cache-type-v", v["cache_type"]]
    if p["layers"]:
        args += ["--device", device]
        if p["experts"]:
            args += ["--n-cpu-moe", p["experts"]]
        if not v["offload_kv"]:
            args += ["--no-kv-offload"]
    if v.get("ahead"):
        args += ["--spec-type", "draft-mtp", "--spec-draft-n-max", v["ahead"]]
    for key, flag in (("template", "--chat-template"), ("rope_base", "--rope-freq-base"), ("rope_scale", "--rope-freq-scale")):
        if v[key]:
            args += [flag, v[key]]
    return [str(a) for a in args]


def request(v, mine):
    """What goes along with each message. Sampling that was not changed is left to the engine, which knows the model's advice."""
    out = {k: mine[k] for k in SAMPLING if k in mine}
    if v["max_tokens"] > 0:
        out["max_tokens"] = v["max_tokens"]
    told = {} if v["thinking"] == "auto" else {"enable_thinking": v["thinking"] == "on"}
    if v.get("effort") and v["thinking"] != "off":
        told["reasoning_effort"] = v["effort"]
    if told:
        out["chat_template_kwargs"] = told
    if v["thinking"] == "off":
        out["thinking_budget_tokens"] = 0
    elif v["think_limit"]:
        out["thinking_budget_tokens"] = v["think_limit"]
    return out


def shorten(messages, how):
    """Fewer messages for a context that is full, or None when nothing may go."""
    if how == "stop" or len(messages) <= 2:
        return None
    head, rest = (messages[:2], messages[2:]) if how == "middle" and len(messages) > 4 else ([], messages)
    return head + rest[2 * max(1, len(rest) // 4):]
