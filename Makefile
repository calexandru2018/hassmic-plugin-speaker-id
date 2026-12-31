# hassmic plugin speaker-id: one static ARMv7 musl program in a package (.hmp).
#
#   make                 build/speaker-id-<X.Y.Z>.hmp, signed with KEY (default secrets/author.key)
#   make key             your author key: secrets/author.key (never in git, back it up) and keys/author.pub
#   make host            build/speaker-id-host: the same plugin for the PC (tests)
#   make test            the plugin against a stand-in hassmic (tools/broker_test.py, tests/data/), on the PC and as
#                        the ARM program under qemu-arm
#   make sandbox         native broker under the real seccomp filter (Linux x86_64)
#   make test-arm-traced ARM suite with the hassmic syscall judge
#   make no-private-data scan tracked paths and text for private data
#   make release-test    the release's packing (tools/release.sh, as release.yml runs it) with a throwaway key, and the
#                        workflows read as data (tools/workflow_test.py, tools/workflow_breaks.py)
#   make index-check     the plugin index's checks on the package and the entry a pull request there would add
#                        (INDEX: a checkout of hassmic-plugins; RELEASED=<the release's asset, downloaded>)
#   make sync | drift    take the SDK from HASSMIC | say where sdk/ differs from it (tools/sync.sh)
#   make model           models/ecapa512_fp16.spk from WeSpeaker's ONNX (tools/onnx2spk.py; ONNX=...)
#   make model-repro     verify pinned digests and byte-compare a temporary rebuild (see models/SOURCE.md)
#   make parity-offline  compare decoded weights and Kaldi features without ONNX
#   make parity          check rebuild, weights, features and end-to-end cosine against ONNX
#   make clean
HASSMIC ?= ../echo-dot-assist
INDEX ?= ../hassmic-plugins
manifest = $(shell python3 -c 'import json; print(json.load(open("manifest.json"))["$(1)"])')
ID := $(call manifest,id)
VERSION_NAME := $(shell python3 tools/release_version.py)
ifeq ($(VERSION_NAME),)
$(error Invalid release version in manifest.json)
endif
ZIG := $(shell command -v zig 2>/dev/null)
PLUGIN_CC ?= $(if $(ZIG),$(ZIG) cc -target arm-linux-musleabihf -mcpu=cortex_a7,)
HOST_CC ?= gcc
KEY ?= secrets/author.key
PY ?= python3
QEMU ?= qemu-arm
ONNX ?= ../models/wespeaker-voxceleb-ecapa-tdnn512/voxceleb_ECAPA512.onnx

SPK := models/ecapa512_fp16.spk
SRC := $(wildcard src/*.c)
HDR := $(wildcard src/*.h) sdk/hassmic_plugin.h sdk/plugmsg.h
# -ffast-math: NEON for the float loops on ARMv7 (3.5x on an Echo Dot 5, the same voice prints)
CFLAGS := -O3 -ffast-math -Wall -Wextra -static -Wl,-z,noexecstack -Isdk -Isrc
PKG := build/$(ID)-$(VERSION_NAME).hmp

all: $(PKG)

build/$(ID): $(SRC) sdk/hmplugin.c $(HDR)
	@mkdir -p build
	$(if $(PLUGIN_CC),,$(error no musl toolchain: install zig, or set PLUGIN_CC))
	$(PLUGIN_CC) $(CFLAGS) -s $(SRC) -lm -o $@
	python3 sdk/plugcheck.py elf $@

build/$(ID)-host: $(SRC) sdk/hmplugin.c $(HDR)
	@mkdir -p build
	$(HOST_CC) $(CFLAGS) $(SRC) -lm -o $@
	python3 sdk/plugcheck.py elf $@ --arch x86_64

host: build/$(ID)-host

# What goes into the package as LICENSE: this plugin's, then the SDK's (hmplugin.c is compiled into the program, and
# its MIT licence asks for its notice to go with it)
build/LICENSE: LICENSE sdk/LICENSE
	@mkdir -p build
	{ cat LICENSE; printf '\n\n---- hassmic'"'"'s plugin SDK (sdk/hmplugin.c), compiled into this program:\n\n'; cat sdk/LICENSE; } > $@

$(PKG): build/$(ID) manifest.json build/LICENSE sdk/plugcheck.py
	$(if $(wildcard $(KEY)),,$(error $(KEY): no author key (make key, or KEY=<file>)))
	python3 sdk/plugcheck.py pack manifest.json build/$(ID) $(KEY) $@ --license build/LICENSE

key:
	$(if $(wildcard secrets/author.key),$(error secrets/author.key is there already: an Echo takes updates only from the key it was installed with))
	@mkdir -p secrets keys
	python3 sdk/plugcheck.py keygen secrets/author.key keys/author.pub

# main_logic.c includes main.c to reach its static helpers. Track it without linking it twice.
CHECK_SRC := tests/correctness.c tests/main_logic.c src/ecapa.c src/spkmodel.c src/fbank.c

build/correctness-host: $(CHECK_SRC) src/main.c $(HDR)
	@mkdir -p build
	$(HOST_CC) $(CFLAGS) $(CHECK_SRC) -lm -o $@

build/correctness: $(CHECK_SRC) src/main.c $(HDR)
	@mkdir -p build
	$(if $(PLUGIN_CC),,$(error no musl toolchain: install zig, or set PLUGIN_CC))
	$(PLUGIN_CC) $(CFLAGS) $(CHECK_SRC) -lm -o $@

test: test-pc test-arm

test-pc: build/$(ID)-host build/correctness-host $(SPK)
	build/correctness-host $(SPK)
	$(PY) tools/broker_test.py build/$(ID)-host $(SPK)

test-arm: build/$(ID) build/correctness $(SPK)
	$(QEMU) build/correctness $(SPK)
	$(PY) tools/broker_test.py build/$(ID) $(SPK) --qemu $(QEMU) $(ARM_FLAGS)

# The generator/judge lives outside upstream sdk/. Verify it before execution,
# including on a cached build or when supplied from a local hassmic checkout.
FILTER_SHA := 84c23c13f4e9e7c79cf202f3f6fa87b1ab30d91e2a3acf95a1981c4cca2bb8cf
FILTER_URL := https://raw.githubusercontent.com/Gamer92000/echo-dot-assist/$(shell awk '/^hassmic /{print $$2}' sdk/VERSION)/tools/mkfilter.py

build/mkfilter.py: sdk/VERSION
	@mkdir -p build
	curl -fsSL "$(FILTER_URL)" -o $@.tmp
	echo "$(FILTER_SHA)  $@.tmp" | sha256sum -c -
	mv $@.tmp $@

filter-check: build/mkfilter.py
	echo "$(FILTER_SHA)  $<" | sha256sum -c -

build/plugfilter.h: build/mkfilter.py sdk/filter.def | filter-check
	$(PY) $< sdk/filter.def $@

build/sandbox: tests/sandbox.c build/plugfilter.h
	$(HOST_CC) -O2 -Wall -Wextra -Ibuild $< -o $@

sandbox: build/sandbox build/$(ID)-host $(SPK)
	@ulimit -c 0; $(PY) -c 'import signal, subprocess, sys; sys.exit(subprocess.call(["build/sandbox", "--probe"]) != -signal.SIGSYS)'
	$(PY) tools/broker_test.py build/$(ID)-host $(SPK) --launcher build/sandbox

test-arm-traced: filter-check
	$(PY) tools/arm_trace.py
	$(MAKE) test-arm ARM_FLAGS=--judge

no-private-data:
	$(PY) tools/private_data_test.py
	$(PY) tools/private_data.py

# tools/release.sh as the release workflow runs it, with a throwaway key, and its refusals (tools/release_test.py);
# the workflows read as data (tools/workflow_test.py) and that test against broken copies of them (tools/workflow_breaks.py)
release-test:
	python3 tools/workflow_test.py
	python3 tools/workflow_breaks.py
	python3 tools/release_test.py
	python3 tools/indexcheck_test.py

# RELEASED: the release's own asset, downloaded (gh release download <X.Y.Z> -p '<id>-<X.Y.Z>.hmp'): the entry
# names its bytes, and its attestation is checked where gh is there.  Without it: this tree's build, a preview
index-check: $(if $(RELEASED),,$(PKG))
	python3 tools/indexcheck.py $(INDEX) $(or $(RELEASED),$(PKG)) $(if $(RELEASED),--released)

sync:
	tools/sync.sh $(HASSMIC)
drift:
	tools/sync.sh --check $(HASSMIC)

model:
	@mkdir -p models
	$(PY) tools/onnx2spk.py "$(ONNX)" $(SPK) --mode fp16

model-repro:
	$(PY) tools/onnx2spk.py "$(ONNX)" $(SPK) --mode fp16 --check

build/test_model: tools/test_model.c src/spkmodel.c
build/test_fbank: tools/test_fbank.c src/fbank.c
build/test_ecapa: tools/test_ecapa.c src/fbank.c src/ecapa.c src/spkmodel.c

build/test_model build/test_fbank build/test_ecapa: $(HDR)
	@mkdir -p build
	$(HOST_CC) $(CFLAGS) $(filter %.c,$^) -lm -o $@

parity-offline: build/test_model build/test_fbank
	$(PY) tools/cmp_model.py build/test_model $(SPK)
	$(PY) tools/cmp_fbank.py build/test_fbank --onnx ""

parity: model-repro build/test_model build/test_fbank build/test_ecapa
	$(PY) tools/cmp_model.py build/test_model $(SPK)
	$(PY) tools/cmp_fbank.py build/test_fbank --onnx "$(ONNX)"
	SPK_ONLY_CROP= $(PY) tools/cmp_ecapa.py build/test_ecapa $(SPK) --onnx "$(ONNX)"

clean:
	rm -rf build

.PHONY: all host key test test-pc test-arm test-arm-traced filter-check sandbox no-private-data release-test index-check sync drift model model-repro parity-offline parity clean