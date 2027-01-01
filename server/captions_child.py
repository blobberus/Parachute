"""Reads the captions of one YouTube video, in a process of its own started by reach.py:

    python -I captions_child.py <yt-dlp wheel> <video id> <language or "">

Prints one JSON object. It sends no sign-in and no cookies, reads no settings file and keeps nothing.
"""
import json
import sys


def pick(info, lang):
    """(its formats, its language, written by a person?). The language asked for, else the video's own, else English."""
    own = {k: v for k, v in (info.get("subtitles") or {}).items() if k != "live_chat"}
    auto = info.get("automatic_captions") or {}
    spoken = next((k for k in auto if k.endswith("-orig")), "")
    first = lambda k: k.split("-")[0]
    for want in [lang] if lang else [x for x in (info.get("language"), spoken.removesuffix("-orig"), "en") if x]:
        for tracks, human in ((own, True), (auto, False)):
            k = next((k for k in (want + "-orig", want) if k in tracks), None) or next((k for k in tracks if first(k) == first(want)), None)
            if k:
                return tracks[k], k.removesuffix("-orig"), human
    k = "" if lang else next(iter(own), "")
    return (own[k], k, True) if k else (None, "", False)


def lines(events):
    """[second, text] for each caption. Automatic ones come with empty events between them."""
    return [[(e.get("tStartMs") or 0) // 1000, t] for e in events
            if (t := " ".join("".join(s.get("utf8") or "" for s in e.get("segs") or []).split()))]


def main(wheel, video, lang):
    sys.path.insert(0, wheel)
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import YoutubeDLError
    said = []

    class Log:
        def debug(self, m): pass
        info = debug
        def warning(self, m): said.append(m)
        error = warning

    opts = {"logger": Log(), "skip_download": True, "cachedir": False, "noplaylist": True, "socket_timeout": 15, "retries": 1,
            "ignore_no_formats_error": True, "allowed_extractors": ["youtube"]}       # only the words are wanted, not the video
    try:
        with YoutubeDL(opts) as y:
            info = y.extract_info("https://www.youtube.com/watch?v=" + video, download=False)
            formats, used, human = pick(info, lang)
            out = {"title": info.get("title") or "", "channel": info.get("channel") or "", "seconds": info.get("duration") or 0,
                   "languages": sorted(k for k in info.get("subtitles") or {} if k != "live_chat"), "lang": used, "human": human, "lines": []}
            if url := next((f["url"] for f in formats or [] if f.get("ext") == "json3"), None):
                out["lines"] = lines(json.loads(y.urlopen(url).read().decode("utf-8", "replace")).get("events") or [])
            elif not info.get("duration"):                         # YouTube did not show the video at all: say why
                out = {"error": next((m for m in said if "not a bot" in m), None) or
                       next((m for m in said if "[youtube]" in m and "JavaScript" not in m and "No title" not in m), "YouTube did not show this video.")}
    except (YoutubeDLError, OSError, ValueError) as e:
        out = {"error": str(e)}
    if "error" in out:
        out["error"] = out["error"].replace("’", "'")[:300]
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main(*sys.argv[1:4])
