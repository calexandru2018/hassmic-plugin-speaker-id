"""Validate the public release tag before using it as a filename or git ref."""
import json
import re
import sys


def release_version(manifest):
    version = manifest.get("version")
    if type(version) is not int or not 1 <= version <= 1_000_000_000:
        sys.exit("manifest version must be an integer from 1 to 1000000000")
    name = manifest.get("version_name")
    component = r"(?:0|[1-9][0-9]*)"
    if not isinstance(name, str) or not re.fullmatch(rf"{component}\.{component}\.{component}", name):
        sys.exit("manifest version_name must be X.Y.Z with no prefix, suffix or leading zeros")
    return name


if __name__ == "__main__":
    with open("manifest.json", encoding="utf-8") as f:
        print(release_version(json.load(f)))
