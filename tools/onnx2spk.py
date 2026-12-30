"""Convert WeSpeaker ONNX weights, or verify the pinned fp16 rebuild with --check."""
import argparse
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

import onnx
from onnx import numpy_helper
import spkfile

# See models/SOURCE.md. Check the input before parsing it.
ONNX_SHA256 = "f901ae3571912bad4e11e157744cb8b7d77a0b46923b83c410bdbb6c77d69736"
SPK_SHA256 = "d9e820a42abe7326b67f46e280412c796477973fe1208498923dcac63c66e4a1"


def convert(source, output, mode, model_id):
    big_dt = {"int8": spkfile.DT_I8, "fp16": spkfile.DT_F16, "f32": spkfile.DT_F32}[mode]
    tensors = []
    for init in onnx.load(source).graph.initializer:
        if init.data_type != onnx.TensorProto.FLOAT:
            continue
        arr = numpy_helper.to_array(init).astype("float32")
        dt = big_dt if arr.ndim >= 2 and arr.size >= 1000 else spkfile.DT_F32
        tensors.append((init.name, arr, dt))
    crc = spkfile.write(output, tensors, model_id)
    nq = sum(dt != spkfile.DT_F32 for _, _, dt in tensors)
    print(f"{output}: {len(tensors)} tensors ({nq} {mode}), {output.stat().st_size} bytes, crc32 {crc:08x}")


def verify(path, expected):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != expected:
        raise SystemExit(f"{path}: SHA-256 {digest}, expected {expected}")
    print(f"{path}: SHA-256 {digest}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("onnx", type=Path)
    ap.add_argument("out", type=Path, help="output file, or the read-only reference with --check")
    ap.add_argument("--mode", choices=["int8", "fp16", "f32"])
    ap.add_argument("--model-id", default="wespeaker-voxceleb-ecapa-tdnn512")
    ap.add_argument("--check", action="store_true", help="check both digests and compare a temporary rebuild")
    args = ap.parse_args()
    if not args.check:
        convert(args.onnx, args.out, args.mode or "int8", args.model_id)
        return
    if args.mode not in (None, "fp16"):
        ap.error("--check requires fp16")
    verify(args.onnx, ONNX_SHA256)
    verify(args.out, SPK_SHA256)
    with TemporaryDirectory() as tmp:
        rebuilt = Path(tmp) / "rebuilt.spk"
        convert(args.onnx, rebuilt, "fp16", args.model_id)
        if rebuilt.read_bytes() != args.out.read_bytes():
            raise SystemExit("Rebuilt SPK differs from the committed model")
        print("Rebuilt SPK is byte-identical")


if __name__ == "__main__":
    main()
