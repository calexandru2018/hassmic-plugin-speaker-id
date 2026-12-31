# Speaker ID tests

Run `make test` with GCC, Zig, NumPy and qemu-arm. Both architectures use
the same tests, bundled LibriSpeech clips and synthetic inputs. No device,
network access or ONNX download is needed for the suite.

- `correctness.c` exercises valid and malformed SPK inputs, exact tensor
  shapes, BatchNorm checks, fbank framing and CMN, ECAPA's minimum frame
  count and the 32-bit workspace overflow guard.
- `main_logic.c` compiles the original file-local functions into the test
  program. An in-memory store, synthetic embedding and controlled clock
  allow exact tests of rounded thresholds, raw score margins, deduplication,
  sample and pool eviction, cluster formation, rejection, speech bounds,
  request timing, mode changes, statistics and action expiration. Enrollment
  checks cover rejected samples, threshold changes, the two-minute deadline,
  interrupted requests, replacement and failed writes.
- `tools/broker_test.py` runs the real plugin and SDK over local sockets.
  It covers automatic learning, competing voices, ignored audio, persistence,
  migration of V1 through V3, V4 reload, malformed records, model changes and
  two-press actions. It checks the speaker sensor, enrollment progress,
  restart recovery and busy writes. Storage cases compare startup with a clean store.
- [Model parity checks](../models/SOURCE.md) compare C decoding, Kaldi
  features and ONNX embeddings independently of the broker.

Run `make release-test` to check workflow triggers, sign reproducible packages with
a throwaway key and verify the dotted installer and index copy are identical.
It tests invalid tags and manifest versions, plus the index URL and tag used
for provenance checks with a stand-in index. A simulated GitHub CLI checks
the release title and flags for final, alpha, beta and release candidate builds.

## V3 and V4 error bound

For a unit embedding with peak absolute component `m`, signed int8 codes
represent multiples of `m/127`. Rounding introduces at most `m/254` error
per component before normalization, or `sqrt(192) * m/254` in L2. Returning
the decoded vector to unit length adds at most the initial L2 error again.
The round-trip checks use this bound plus 1e-5 for floating-point arithmetic
and check ages, counts and all 24 stored samples and 8 pooled embeddings.
The all-zero input is checked separately.
