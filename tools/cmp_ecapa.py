"""Compare the C fbank + CMN + ECAPA pipeline with Kaldi features and the original ONNX."""
import argparse
import itertools
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from reference import DATA, SR, clips, fbank, session


def eer(embeddings, labels):
    target, other = [], []
    for i, j in itertools.combinations(range(len(labels)), 2):
        scores = target if labels[i] == labels[j] else other
        scores.append(float(embeddings[i] @ embeddings[j]))
    target, other = np.array(target), np.array(other)
    for th in np.sort(np.concatenate([target, other])):
        fr, fa = (target < th).mean(), (other >= th).mean()
        if fr >= fa:
            return (fr + fa) / 2 * 100
    return 0.0


def norm(e):
    return e / np.linalg.norm(e, axis=1, keepdims=True)


def compare(tag, files, args, sess, tmp):
    output = tmp / f"{tag}.f32"
    subprocess.run([args.runner, args.spk, output, *files], check=True)
    c = norm(np.fromfile(output, np.float32).reshape(len(files), 192))
    ref = norm(np.stack([sess.run(None, {"feats": fbank(np.fromfile(f, np.int16))[None]})[0][0]
                         for f in files]))
    cos = (ref * c).sum(1)
    print(f"{tag}: {len(files)} clips, cos C/ORT min {cos.min():.7f} mean {cos.mean():.7f}")
    labels = [f.name.split("_")[0] for f in files]
    if 1 < len(set(labels)) < len(files):
        print(f"EER ORT {eer(ref, labels):.2f}% C {eer(c, labels):.2f}%")
    for path, score in zip(files, cos):
        if not score > 0.999:
            raise SystemExit(f"{tag} {path}: cosine {score} must exceed 0.999")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("runner")
    ap.add_argument("spk")
    ap.add_argument("limit", nargs="?", type=int, default=0)
    ap.add_argument("--onnx", default=os.environ.get("ONNX"))
    ap.add_argument("--data", default=DATA)
    args = ap.parse_args()
    if not args.onnx:
        ap.error("provide --onnx or set ONNX")
    files = clips(args.data)
    if args.limit > 0:
        files = files[::max(1, len(files) // args.limit)][:args.limit]
    sess = session(args.onnx)
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        if not os.environ.get("SPK_ONLY_CROP"):
            compare("whole", files, args, sess, tmp)
        crops = []
        for f in files:
            pcm = np.fromfile(f, np.int16)
            start = max(0, len(pcm) // 2 - SR)
            crop = tmp / f.name
            pcm[start:start + 2 * SR].tofile(crop)
            crops.append(crop)
        compare("2s", crops, args, sess, tmp)
    print("OK (every cosine > 0.999)")


if __name__ == "__main__":
    main()
