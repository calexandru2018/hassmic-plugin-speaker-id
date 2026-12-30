"""Compare the C and Python SPK decoders and check rejection of corrupted copies."""
import argparse
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import spkfile

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("runner")
ap.add_argument("spk", type=Path)
args = ap.parse_args()
with TemporaryDirectory() as tmp:
    dump, bad = Path(tmp) / "dump.f32", Path(tmp) / "bad.spk"
    subprocess.run([args.runner, args.spk, dump], check=True)
    _, _, tensors = spkfile.read(args.spk)
    ref = np.concatenate([a.reshape(-1) for _, a in tensors.values()])
    c = np.fromfile(dump, np.float32)
    if not np.array_equal(c, ref):
        raise SystemExit("C and Python decoded different weights")
    print(f"C and Python agree on {c.size} weights")
    for pos, what in [(100, "table"), (args.spk.stat().st_size - 5, "data"), (3, "magic")]:
        shutil.copyfile(args.spk, bad)
        with bad.open("r+b") as f:
            f.seek(pos)
            byte = f.read(1)
            f.seek(pos)
            f.write(bytes([byte[0] ^ 0x40]))
        result = subprocess.run([args.runner, bad], capture_output=True, text=True)
        if result.returncode != 1 or not result.stdout.startswith("ERROR "):
            raise SystemExit(f"Unexpected result for damaged {what}: {result}")
        print(f"damaged {what} rejected: {result.stdout.strip()}")
