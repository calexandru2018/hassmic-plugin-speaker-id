# Building & CI

Build, test, and the checks that run on every change. For installing and using the plugin, see the
[README](../README.md).

## Building

```sh
make            # build/speaker-id-<version>.hmp, signed with secrets/author.key
make host       # build/speaker-id-host: the same plugin for the PC
make test       # against a stand-in hassmic (tools/broker_test.py), with LibriSpeech voices
make model      # overwrite models/ecapa512_fp16.spk from WeSpeaker's ONNX
make parity-offline  # compare weights and Kaldi features without ONNX
make parity ONNX=build/voxceleb_ECAPA512.onnx  # verify rebuild and embeddings
```

See [model provenance and parity checks](../models/SOURCE.md) for the pinned download and Python dependencies.

| File | |
|---|---|
| `src/fbank.c` | Kaldi filter banks as WeSpeaker computes them |
| `src/ecapa.c` | ECAPA-TDNN 512 in plain C (cosine ≥ 0.999999 against onnxruntime) |
| `src/spkmodel.c` | the `.spk` format: named tensors (f32, f16, int8) with a CRC-32 |
| `src/main.c` | the plugin: the request's audio, the voices, the card, storage |
| `sdk/` | hassmic's plugin SDK, from [hassmic-plugin-template](https://github.com/Gamer92000/hassmic-plugin-template) |

## CI and local checks

Every branch push and pull request runs eight checks in [build.yml](../.github/workflows/build.yml).
Tag releases call the same workflow. The separate [compatibility workflow](../.github/workflows/compat.yml)
has read-only permissions and never publishes a package.

| Check | What to run locally |
|---|---|
| build-twice | Build `make build/speaker-id` in two clean directories with the same pinned Zig. Both builds run the ELF checks and their SHA-256 values must match. |
| test-PC | `make test-pc` runs the native unit and broker suites. |
| test-ARM | `make test-arm-traced` runs the ARM suite under QEMU. CI compares the tested program's SHA-256 with build-twice. |
| parity | `make parity-offline` checks decoded weights and Kaldi features. Full `make parity` still takes the ONNX. |
| sandbox | `make sandbox` runs the native broker under Linux seccomp on x86-64. |
| no-private-data | `make no-private-data` runs synthetic controls and scans tracked paths and text. |
| sdk-pin | `make drift HASSMIC=...` compares the SDK with the checkout identified by `sdk/VERSION`. |
| release-test | `make release-test` tests the workflows, deliberately broken copies and packaging with a throwaway key. |

Plain `make test` runs both architectures without downloading tools. The sandbox and traced targets fetch
`tools/mkfilter.py` from the SDK commit and verify its SHA-256 before use. For offline use, copy that file
into `build/` first. Review `FILTER_SHA` when updating the SDK. The native launcher uses the generated
filter's development mode, including a negative control that must raise SIGSYS. QEMU translates guest
calls into different host calls, so the ARM leg checks the guest trace with the upstream judge at each
broker stop. Unknown calls, unreadable policy arguments and incomplete traces fail. This cannot emulate
the kernel's ENOSYS fallback for newer ARM calls such as clock_gettime64.

The privacy check looks for full RFC1918 addresses, Echo and labelled serials, personal fields and Home
Assistant person IDs. It withholds matched values. Exact existing SDK example lines and the broker's
fictional labels are exempt by hash. Review free prose and binary assets manually, since these rules
cannot identify arbitrary names or private recordings.

### Latest hassmic Release

Every Monday at 05:17 UTC or by manual dispatch, CI resolves `refs/heads/release` with `git ls-remote`
and checks out that exact commit. [Upstream's build workflow](https://github.com/Gamer92000/echo-dot-assist/blob/809e4fed14749e7e0694a8ebf2aa0961cb0afa60/.github/workflows/build.yml#L1-L4)
identifies this branch as Release and main as beta. The job reports any SDK file differences, copies
the Release SDK into the disposable checkout and runs `make test`. Drift alone fails the run even when
both suites pass. A newer commit with identical SDK files passes. Updating the repository pin is a
separate reviewed change.
