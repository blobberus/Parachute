"""Downloads the web libraries (pinned, integrity-checked) into DATA/vendor.

Run by install.ps1:  python -m server.bootstrap
"""
import base64
import hashlib
import io
import shutil
import tarfile
import urllib.request

from .config import VENDOR

# name, version, npm integrity, {path in package: path in vendor}
PACKAGES = [
    ("monaco-editor", "0.58.0",
     "sha512-Lj5hlfT4zdM5GSG9VxTHslWnwibGBvO6d9Mq/+9zmb1CkTZnib4+uAZUKl1zg+tMHRgY2OGax6hHKZNBtldR1g==",
     {"min/vs/": "monaco/vs/", "LICENSE": "monaco/LICENSE"}),
    ("@xterm/xterm", "6.0.0",
     "sha512-TQwDdQGtwwDt+2cgKDLn0IRaSxYu1tSUjgKarSDkUM0ZNiSRXFpjxEsvc/Zgc5kq5omJ+V0a8/kIM2WD3sMOYg==",
     {"lib/xterm.js": "xterm.js", "css/xterm.css": "xterm.css"}),
    ("@xterm/addon-fit", "0.11.0",
     "sha512-jYcgT6xtVYhnhgxh3QgYDnnNMYTcf8ElbxxFzX0IZo+vabQqSPAjC3c1wJrKB5E19VwQei89QCiZZP86DCPF7g==",
     {"lib/addon-fit.js": "addon-fit.js"}),
    ("marked", "18.4.5",
     "sha512-iabnNqolmUQPpe52I8bWvcPRrqf7Ytl5pxF1Yq3X0A1/+qiCQG0Oj4Pj63WwLuryY0E/Uc6hr852m0VfmKfjlA==",
     {"lib/marked.umd.js": "marked.js"}),
    ("dompurify", "3.5.2",
     "sha512-RvrJuC66vrhoj+qX7KJCM8b4831WYkav0NakRZhnAT283CIBYTfl87wAkqO6r9OPKJDoaNcMexNQRIDW94azOg==",
     {"dist/purify.min.js": "purify.js"}),
    ("@highlightjs/cdn-assets", "11.13.0",
     "sha512-MLjGCvvXhQmBPuCFA0UWl7FGwL8mAsHASG6XJ2PdEq2ZGy/bVwEZRejnUIWzvfbtxUFR0ULNYU0jaw6pHjYJPg==",
     {"highlight.min.js": "highlight.js"}),
    ("@fontsource-variable/public-sans", "6.0.1",
     "sha512-6A2JiIdb8PaBqPjeM024fi8WpLzuFtsXfydsGz3uUqZe59GdS+i1AWE3pBrCPwB7v6IvvY8d7vaAA35u47VvcQ==",
     {"files/public-sans-latin-wght-normal.woff2": "public-sans.woff2"}),
    ("@fontsource-variable/jetbrains-mono", "6.0.1",
     "sha512-pEUszzkFWBr/FrxImOcZTdfCiTFD1iZZzgQUfz78UpTJdCBpvJvixxseHjzBzlwPRW31JtKlJ8xT7jCurnUqOg==",
     {"files/jetbrains-mono-latin-wght-normal.woff2": "jetbrains-mono.woff2"}),
]


def fetch(name, version, integrity, files):
    stamp = VENDOR / (name.replace("/", "_") + ".version")
    if stamp.exists() and stamp.read_text() == version:
        return "ok"
    base = name.split("/")[-1]
    with urllib.request.urlopen(
            f"https://registry.npmjs.org/{name}/-/{base}-{version}.tgz", timeout=120) as r:
        blob = r.read()
    digest = "sha512-" + base64.b64encode(hashlib.sha512(blob).digest()).decode()
    if digest != integrity:
        raise SystemExit(f"{name}: integrity mismatch, refusing to install")
    found = set()
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        for m in tar:
            if not m.isfile():
                continue
            path = m.name.split("/", 1)[1]
            for src, dst in files.items():
                if path == src or (src.endswith("/") and path.startswith(src)):
                    out = (VENDOR / (dst + path[len(src):] if src.endswith("/") else VENDOR / dst)).resolve()
                    if not out.is_relative_to(VENDOR.resolve()):
                        raise SystemExit(f"{name}: unsafe path {path}")
                    out.parent.mkdir(parents=True, exist_ok=True)
                    with open(out, "wb") as f:
                        shutil.copyfileobj(tar.extractfile(m), f)
                    found.add(src)
    if missing := set(files) - found:
        raise SystemExit(f"{name}: missing {missing}")
    stamp.write_text(version)
    return "installed"


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    VENDOR.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(8) as ex:
        for p, r in zip(PACKAGES, ex.map(lambda p: fetch(*p), PACKAGES)):
            print(f"{p[0]} {p[1]}: {r}")
