"""Compare C mel weights and log energies with Kaldi, optionally checking ONNX embeddings."""
import argparse
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import kaldi_native_fbank as knf
import numpy as np
from reference import SR, fbank, options, session

rng = np.random.default_rng(1234)

def speechlike(sec):
    n = int(sec * SR); t = np.arange(n) / SR
    f0 = 120 + 40 * np.sin(2 * np.pi * 3 * t)
    ph = 2 * np.pi * np.cumsum(f0) / SR
    x = sum(np.sin(k * ph) / k for k in range(1, 30))
    env = (0.5 + 0.5 * np.sin(2 * np.pi * 4 * t)) ** 2
    x = x * env + 0.05 * rng.standard_normal(n)
    return x / np.abs(x).max() * 12000

sigs = {
    "noise_2s": rng.standard_normal(2 * SR) * 3000,
    "quiet_noise_1.3s": rng.standard_normal(int(1.3 * SR) + 37) * 20,
    "sweep_3s": 10000 * np.sin(2 * np.pi * np.cumsum(np.linspace(50, 7900, 3 * SR)) / SR),
    "speechlike_2.5s": speechlike(2.5),
    "speechlike_6s": speechlike(6.0),
    "silence_1s": np.zeros(SR),
    "clipped_1s": np.clip(rng.standard_normal(SR) * 40000, -32768, 32767),
}


def check_mel(runner):
    opts = options()
    bank = knf.MelBanks(opts.mel_opts, opts.frame_opts)
    ref = bank.get_matrix()
    # Test the reference on isolated FFT bins. A windowed sinusoid would also
    # excite neighboring bins, so it cannot establish the Nyquist weight alone.
    if ref.shape != (80, 257) or np.any(ref[:, 256]) or ref[-1, 255] <= 0:
        raise SystemExit("Unexpected Kaldi mel filter endpoints")
    impulse = np.zeros(257, np.float32)
    impulse[256] = 1
    if np.any(bank.compute(impulse)):
        raise SystemExit("Nyquist-only power changed Kaldi mel energies")
    impulse[256], impulse[255] = 0, 1
    if not bank.compute(impulse)[-1] > 0:
        raise SystemExit("Kaldi ignored the adjacent FFT bin")
    raw = subprocess.check_output([runner, "--mel"])
    c = np.frombuffer(raw, np.float64).reshape(80, 256)
    diff = np.abs(c - ref[:, :256]).max()
    print(f"Kaldi bin 256 all zero, last band bin 255 {ref[-1, 255]:.8f}, max filter difference {diff:.2e}")
    if not diff < 2e-5:
        raise SystemExit("C and Kaldi mel filters differ")


def embedding(sess, features):
    x = features - features.mean(0, keepdims=True)
    return sess.run(None, {"feats": x[None]})[0][0]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("runner")
    ap.add_argument("--onnx", default=os.environ.get("ONNX"))
    args = ap.parse_args()
    check_mel(args.runner)
    sess = session(args.onnx) if args.onnx else None
    with TemporaryDirectory() as tmp:
        raw, out = Path(tmp) / "in.s16", Path(tmp) / "out.f32"
        for name, signal in sigs.items():
            pcm = np.round(signal).astype(np.int16)
            pcm.tofile(raw)
            nf = int(subprocess.check_output([args.runner, raw, out]))
            c = np.fromfile(out, dtype=np.float32).reshape(nf, 80)
            ref = fbank(pcm, cmn=False)
            if ref.shape != c.shape:
                raise SystemExit(f"{name}: different frame counts {ref.shape}, {c.shape}")
            diff = np.abs(ref - c)
            print(f"{name:18} {nf} frames, max {diff.max():.2e}, mean {diff.mean():.2e}", end="")
            if not diff.max() <= 1e-3:
                raise SystemExit(f"{name}: log mel error exceeds tolerance")
            if sess is not None and name != "silence_1s":
                a, b = embedding(sess, ref), embedding(sess, c)
                cos = a @ b / (np.linalg.norm(a) * np.linalg.norm(b))
                print(f", embedding cosine {cos:.7f}", end="")
                if not cos >= 0.99999:
                    raise SystemExit(f"{name}: embedding mismatch")
            print()


if __name__ == "__main__":
    main()
