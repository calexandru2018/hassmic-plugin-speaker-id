# ECAPA-TDNN 512 model provenance

The [WeSpeaker VoxCeleb model](https://huggingface.co/Wespeaker/wespeaker-voxceleb-ecapa-tdnn512/tree/89426e111abc9ffcc40279baf808e087693c6e9b)
is Apache-2.0. The ONNX graph takes 80-channel features and returns a 192-dimensional embedding.
The revision below reproduces the committed weights.

| Artifact | Value |
|---|---|
| WeSpeaker revision | `89426e111abc9ffcc40279baf808e087693c6e9b` |
| [voxceleb_ECAPA512.onnx](https://huggingface.co/Wespeaker/wespeaker-voxceleb-ecapa-tdnn512/resolve/89426e111abc9ffcc40279baf808e087693c6e9b/voxceleb_ECAPA512.onnx) | 24,861,931 bytes |
| ONNX SHA-256 | `f901ae3571912bad4e11e157744cb8b7d77a0b46923b83c410bdbb6c77d69736` |
| [ecapa512_fp16.spk](ecapa512_fp16.spk) | 12,509,712 bytes |
| SPK SHA-256 | `d9e820a42abe7326b67f46e280412c796477973fe1208498923dcac63c66e4a1` |

## Reproduce from the repository root

The tested environment was CPython 3.14.4 on little-endian Linux x86-64.
[requirements.txt](requirements.txt) pins the converter and reference dependencies.
The following commands keep the virtual environment and download under the ignored build directory.

```sh
python3 -m venv build/model-env
. build/model-env/bin/activate
python -m pip install -r models/requirements.txt
export ONNX=build/voxceleb_ECAPA512.onnx
curl -fL 'https://huggingface.co/Wespeaker/wespeaker-voxceleb-ecapa-tdnn512/resolve/89426e111abc9ffcc40279baf808e087693c6e9b/voxceleb_ECAPA512.onnx' -o "$ONNX"
make parity
```

Alternatively set `ONNX` to an existing local file. The checks make no downloads.

- `make model-repro` checks both hashes, converts the ONNX in a temporary directory,
  then compares every byte with the tracked SPK. It leaves both inputs untouched.
  The converter preserves initializer order and writes 38 of 194 tensors as fp16
  (rank ≥ 2 and at least 1,000 values). The remaining tensors use fp32.
  Use `make model` only to deliberately overwrite the tracked SPK.
- `make parity-offline` needs no ONNX file. It compares all decoded C and Python
  weights, checks rejection of corrupted copies, compares mel filters, and checks
  synthetic log mel features against kaldi-native-fbank.
- `make parity` includes those checks and runs ONNX Runtime on CPU. Every full clip
  and centered crop (up to two seconds) must exceed 0.999 cosine between the C
  pipeline and the original fp32 ONNX with reference features. It uses the 32
  bundled LibriSpeech clips by default. Set `SPK_DATA` to use another directory of
  `<speaker>_<id>.s16` files (16 kHz, mono, signed 16-bit little-endian PCM).
  The synthetic suite also checks embedding cosine ≥ 0.99999 for nonsilent inputs.

## Inference features and Nyquist

[WeSpeaker's speaker extractor](https://github.com/wenet-e2e/wespeaker/blob/9fecd6cb4f47475d01761d87c826298dff4ef18c/wespeaker/cli/speaker.py#L42-L100)
uses 16 kHz audio, Hamming windows of 25 ms every 10 ms, 80 mel bands, and per-band
mean subtraction over the utterance. The [training recipe](https://huggingface.co/Wespeaker/wespeaker-voxceleb-ecapa-tdnn512/blob/89426e111abc9ffcc40279baf808e087693c6e9b/config.yaml)
lists dither 1.0. Inference uses [torchaudio's Kaldi defaults](https://github.com/pytorch/audio/blob/v2.5.1/src/torchaudio/compliance/kaldi.py#L514-L540)
including zero dither, DC removal, 0.97 pre-emphasis, complete frames, power
spectrum, and logarithmic energies from 20 Hz to Nyquist.

**Bin 256 contributes zero.** A 512-point real FFT yields 257 power values.
[Torchaudio](https://github.com/pytorch/audio/blob/v2.5.1/src/torchaudio/compliance/kaldi.py#L615-L630)
pads the 256 filter coefficients with one zero before multiplication.
[Kaldi](https://github.com/kaldi-asr/kaldi/blob/master/src/feat/mel-computations.cc#L35-L100)
and [kaldi-native-fbank in Kaldi mode](https://github.com/csukuangfj/kaldi-native-fbank/blob/v1.24.0/kaldi-native-fbank/csrc/mel-computations.cc#L129-L217)
construct weights only for bins 0–255. The plugin's `FB_NBIN = 256` is correct.
The regression checks all 80 × 256 C weights against the reference (maximum absolute
error below 2e-5), a positive last-band weight for bin 255, and exactly zero
reference mel energy from unit power at bin 256 alone. The SPK stores network
weights independently of feature extraction.

A separate stress probe used 16,000 samples alternating ±12,000 plus Gaussian
noise (NumPy default_rng seed 42, standard deviation 1,000, rounded to int16).
The largest C versus kaldi-native-fbank log-energy difference was 0.001117 in
zero-based band 1 at frame 43. There, the C result was 6.742477, a NumPy
float64 FFT with the reference filter matrix gave 6.742476, and kaldi-native-fbank
gave 6.741361. The last band's maximum difference was 0.00000382. A windowed
tone spreads into neighboring bins, so the regression isolates Nyquist in the
power spectrum directly.
