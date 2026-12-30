"""Scan tracked filenames and text without echoing suspected private values."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

IP = re.compile(r"(?<!\d)(?<!\d\.)(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?!\d|\.\d)")
# Echo DSNs in prose, or a labelled serial in a config, log or URL.
DEVICE = re.compile(r"(?i)(?<![a-z0-9])(?:G[0-9]|B0)[a-z0-9]{14}(?![a-z0-9])")
SERIAL = re.compile(r"""(?ix)\b(?:device[-_ ]?)?(?:serial(?:[-_ ]?(?:number|no))?|dsn|s/?n)
                         ["']?\s*[:=#]\s*["']?([a-z0-9-]{8,})\b""")
# Personal fields, including broker key/value pairs and Home Assistant IDs.
PERSON_FIELD = re.compile(r"""(?ix)
    \b(?:
        (?:voice[-_ ]?\d+[-_ ]?name|(?:first|last|full|owner|user|speaker|person|resident)[-_ ]?name|
           owner|resident|person)\b["']?\s*(?:[:=]|,\s*["'](?!\w+["']\s*:))
        |my\s+name\s+is\s+
    )\s*["']?\s*([^\W\d_][\w.'-]*(?:[ \t]+[\w.'-]+)*)""")
ENTITY = re.compile(r"\bperson\.([a-z][a-z0-9_]+)\b", re.I)
CONFIG_NAME = re.compile(r"""(?i)(?:^|[{,])\s*-?\s*["']?name["']?\s*[:=]\s*["']?([^\W\d_][\w.' -]*)""")
PLACEHOLDER = re.compile(r"(?:voice|speaker|test|example|sample|demo|fixture|unknown|redacted)(?:[ _-]?\d+)?", re.I)
# Exact pre-existing lines only. The SDK's PROPOSE example is reproduced in
# its generated docs and header. The broker assigns three fictional labels.
EXAMPLES = {
    "sdk/PROTOCOL.md": {
        "57089d7f2583c02c7ce50dac01a02c6659d2b8ab73779cb3567443664b437a71",
        "38a759b26dc24e5e1fd317829bb4b01748e15e4f14baf936a832a349d19389b7",
    },
    "sdk/messages.def": {
        "9b1ce1f9799d40bb58b9d4a3d54dbcf3622731c0c86d0a8d938c2025508fc07e",
    },
    "sdk/plugmsg.h": {
        "671e5d1afde88dd01fbc001e547c4296851de5af0a832c97da2dd83ad9bd2146",
    },
    "tools/broker_test.py": {
        "e3c02d675c556afb306701bf2e1a97391b731d97777d43d6de0b5e1f63c87672",
    },
}


def issues(path, line):
    if path in EXAMPLES and hashlib.sha256(line.encode()).hexdigest() in EXAMPLES[path]:
        return
    for match in IP.finditer(line):
        a, b, c, d = map(int, match[0].split("."))
        if max(a, b, c, d) > 255:
            continue
        if a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168):
            yield "private IPv4"
            break
    if DEVICE.search(line) or any(re.search(r"\d", m[1]) for m in SERIAL.finditer(line)):
        yield "device serial"
    patterns = [PERSON_FIELD, ENTITY]
    if Path(path).suffix.lower() in {".yaml", ".yml", ".json", ".toml", ".ini", ".env"}:
        if not path.startswith(".github/workflows/") and path != "manifest.json":
            patterns.append(CONFIG_NAME)
    for pattern in patterns:
        if any(not PLACEHOLDER.fullmatch(m[1].strip()) for m in pattern.finditer(line)):
            yield "personal name"
            break


def personal_defaults(manifest):
    for setting in manifest.get("settings", []):
        if re.fullmatch(r"voice_\d+_name", setting.get("name", "")):
            value = setting.get("default", "").strip()
            if value and not PLACEHOLDER.fullmatch(value):
                return True
    return False


def main():
    failed = False
    paths = subprocess.check_output(["git", "ls-files", "-z"]).split(b"\0")
    for raw in filter(None, paths):
        name = os.fsdecode(raw)
        path = Path(name)
        if any(issues(name, name)):
            print("Private data in a tracked filename (path withheld)")
            failed = True
            continue
        if path.is_symlink():
            data = os.readlink(raw)
        elif path.is_file():
            data = path.read_bytes()
        else:
            continue
        if b"\0" in data:
            continue
        if name == "manifest.json" and personal_defaults(json.loads(data)):
            print("manifest.json: possible personal voice default (value withheld)")
            failed = True
        for n, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            for issue in issues(name, line):
                print(f"{name!r}:{n}: possible {issue} (value withheld)")
                failed = True
    if not failed:
        print("No private data detected in tracked paths and text")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
