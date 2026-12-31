# Building & CI

Build, test, and the checks that run on every change. For installing and using the plugin, see the
[README](../README.md).

## Build a private test package

On Linux, install GNU Make, Python 3 and Zig 0.13.0. The CI compiler is pinned in
[zig.txt](../.github/zig.txt). Run these commands from a clean checkout. Use a fresh
key directory the first time and keep it outside the repository. **Skip the keygen
command on subsequent builds.** An Echo pins the signing key at first installation.

```sh
keydir="$HOME/.config/speaker-id-test"
mkdir -p -m 700 "$keydir"
python3 sdk/plugcheck.py keygen "$keydir/author.key" "$keydir/author.pub"
make -B KEY="$keydir/author.key"
python3 sdk/plugcheck.py show build/speaker-id-0.5.0.hmp
```

Compare the fingerprint printed by `show` with the one displayed on the Echo before
confirming installation. Keep your private key safe and back it up. Your private build
uses a different signing identity from the published fork. Switching identities requires
a fresh install and may lose stored voices. The repository's `make key` target writes
`keys/author.pub`, which is already tracked here. The commands above leave it intact.

The package filename uses `version_name` in [manifest.json](../manifest.json).
Upload the [model](../models/ecapa512_fp16.spk) separately on the plugin card.

## Publishing a release

Use [Semantic Versioning](https://semver.org/) for the public interface described
in the README and manifest, including Home Assistant entities, actions and settings.
A release tag must match `version_name` exactly. Use `X.Y.Z` for a final release.
For a preview, append `-alpha.N`, `-beta.N` or `-rc.N`. The components are decimal
integers without leading zeros. Omit the `v` prefix and build metadata. The Echo
allows up to 24 characters. A branch push only runs CI.

GitHub marks all three preview types as prereleases and excludes them from Latest.
The following example shows how the update counter progresses if you publish each
stage. You can skip any preview stage.

| Example tag and display version | Internal version | GitHub release |
| --- | ---: | --- |
| `0.6.0-alpha.1` | 7 | Prerelease |
| `0.6.0-beta.1` | 8 | Prerelease |
| `0.6.0-rc.1` | 9 | Prerelease |
| `0.6.0` | 10 | Final |

For each release, update both manifest fields and the changelog in a PR.

- `version_name` is the public version shown on the Echo. Increase the patch for
  fixes, the minor for features and the major for a breaking release.
- `version` is the integer hassmic checks for updates. Increase it on every
  published build, including previews and patches. Never reuse a published version.

Before tagging, configure the GitHub **release** environment with the
`PLUGIN_SIGNING_KEY` environment secret. Its value is the base64 encoding of the
64-byte author signing key corresponding to [keys/author.pub](../keys/author.pub).
Keep this value out of Git, logs and chat. A personal access token authenticates Git
operations and cannot sign a plugin.

[release.yml](../.github/workflows/release.yml) runs the full checks, rebuilds the ARM
program and compares its digest with CI. It verifies the tag, repository and public
key before publishing the signed installer and its provenance bundle. For `0.5.0`,
download `speaker-id-0.5.0.hmp`. The [hassmic index](https://github.com/Gamer92000/hassmic-plugins)
requires the integer in its asset URL, so the release includes a byte-identical
`speaker-id-6.hmp`. Both files have the same SHA-256 digest and signature.
Confirm the assets appear under Releases before directing users to download them.

## Development commands

```sh
make            # build/speaker-id-X.Y.Z.hmp, signed with secrets/author.key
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
| `src/client.c` | Uses the pinned client's synchronous write for enrollment. Recheck its queue handling on SDK updates. |
| `sdk/` | hassmic plugin SDK from the [pinned commit](../sdk/VERSION) of [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist) |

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
the Release SDK into the disposable checkout and runs `make test`. Because the job runs upstream code,
[`cache-mode: none`](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#cache-mode)
disables both reads and writes to the GitHub Actions cache.

Drift alone fails the run even when both suites pass. A newer commit with identical SDK files passes.
Updating the repository pin is a separate reviewed change.
