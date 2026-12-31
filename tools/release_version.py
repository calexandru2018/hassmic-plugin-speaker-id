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
    pattern = rf"{component}\.{component}\.{component}(?:-(?:alpha|beta|rc)\.{component})?"
    # hassmic's plugin_store.h reserves 25 bytes including the string terminator.
    if not isinstance(name, str) or len(name) > 24 or not re.fullmatch(pattern, name):
        sys.exit("manifest version_name must be X.Y.Z optionally followed by -alpha.N, -beta.N or -rc.N "
                 "(24 characters maximum, no leading zeros)")
    return name


if __name__ == "__main__":
    with open("manifest.json", encoding="utf-8") as f:
        print(release_version(json.load(f)))
