#!/usr/bin/env python3
"""speaker-id against a stand-in broker on a socketpair, written from sdk/PROTOCOL.md (not hassmic itself).

    tools/broker_test.py PROGRAM MODEL.spk [--qemu QEMU [--judge] | --launcher LAUNCHER] [--quick] [--seconds S] [--data DIR]

Voices of LibriSpeech (CC BY 4.0; DIR, default tests/data: <speaker>_<id>.s16, 4 s each) talk to it with no learning
step: three of them must become Voice 1..3 by themselves, a fourth must stay unknown while the places are taken,
Forget (two presses) must free a place, the statistics row must count, everything must survive a restart, and the
stored voices of 0.1 (DIR/v1_profile.f32: a learned voice as 0.1 kept it) and of 0.2/0.3 must be kept."""
import argparse, array, glob, json, os, re, select, socket, struct, subprocess, sys, tempfile, time, zlib
import numpy as np

HELLO, WELCOME, CONFIG, READY, STOP, OK, ERR = 1, 2, 4, 5, 8, 10, 11
FILES, FILE_OPEN = 20, 21
STORE_GET, STORE_VALUE, STORE_PUT, STORE_DEL = 40, 41, 42, 43
ENTITY_STATE, EVENT, ACTION = 90, 91, 93
REQ_START, REQ_END = 110, 111
REQEND_HA, REQEND_MUTED = 1, 7
PING, PONG = 6, 7

def s(t): b = t if isinstance(t, bytes) else t.encode(); return struct.pack("<H", len(b)) + b
def msg(kind, mid, body=b""): return struct.pack("<HHI", kind, 0, mid) + body
def rs(b, at): n, = struct.unpack_from("<H", b, at); return b[at + 2:at + 2 + n], at + 2 + n

ap = argparse.ArgumentParser()
ap.add_argument("program"); ap.add_argument("model")
runner = ap.add_mutually_exclusive_group()
runner.add_argument("--qemu")
runner.add_argument("--launcher")
ap.add_argument("--judge", action="store_true", help="judge QEMU guest syscalls against filter.def")
ap.add_argument("--quick", action="store_true")
ap.add_argument("--data", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "data"))
ap.add_argument("--seconds", type=float, default=4.0)
a = ap.parse_args()
if a.judge:
    if not a.qemu:
        ap.error("--judge needs --qemu")
    from arm_trace import check_trace
manifest = json.load(open(os.path.join(os.path.dirname(__file__), "..", "manifest.json")))
REQUIRES = list(manifest["requires"].items())
assert set(manifest["requires"]) == {"core", "files", "storage", "request.audio", "ha.entities", "ha.actions"}
cap = manifest["capabilities"]
assert set(cap) == set(manifest["requires"]) - {"core"}
assert {e["name"]: e["kind"] for e in cap["ha.entities"]} == {
    "speaker": "text_sensor", "statistics": "text_sensor",
    **{f"voice_{i}": "binary_sensor" for i in range(1, 4)}}
assert {a["name"] for a in cap["ha.actions"]} == {"reset"} | {
    f"{verb}_{i}" for i in range(1, 4) for verb in ("enroll", "forget")}
assert all(not action.get("calls") for action in cap["ha.actions"])
mode_setting = next(v for v in manifest["settings"] if v["name"] == "mode")
assert mode_setting["type"] == "select" and mode_setting["default"] == "automatic"
assert mode_setting["options"] == ["automatic", "enrolled"]

def clip(path, sec):
    x = np.fromfile(path, np.int16); n = int(sec * 16000); st = max(0, len(x) // 2 - n // 2)
    return x[st:st + n]

def competing_speech(target, background, snr_db):
    # Fixed crops, matched by RMS before setting the target-to-background ratio.
    x, y = (clip(path, 2).astype(np.float64) for path in (target, background))
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    mix = x / np.linalg.norm(x) + y / np.linalg.norm(y) * 10 ** (-snr_db / 20)
    return np.rint(mix * (30000 / np.max(np.abs(mix)))).astype(np.int16)

def profiles(record):
    # SPV4 has a mutable statistics header and trailing unknown pool. Compare
    # every byte of the three voice records, including ages and sample counts.
    magic, version, _, slots, samples, pool = struct.unpack_from("<6I", record)
    assert (magic, version, slots, samples) == (0x34565053, 4, 3, 8)
    end = 44 + slots * (16 + samples * (4 + 4 + 192))
    assert len(record) == end + pool * (4 + 192)
    return record[44:end]

by = {}
for f in sorted(glob.glob(os.path.join(a.data, "*.s16"))):
    by.setdefault(int(os.path.basename(f).split("_")[0]), []).append(f)
spk = sorted(by)
A, B, C, D = spk[0], spk[1], spk[2], spk[3]
NAMES = [("voice_1_name", "Anna"), ("voice_2_name", "Ben"), ("voice_3_name", "Carl")]
ok_all = True
def say(good, what):
    global ok_all
    print(("ok   " if good else "FAIL ") + what); ok_all = ok_all and bool(good)

class Plugin:
    def __init__(self, store, mode=None):
        self.refuse_next = 0
        self.store = store; self.states = {}; self.log = []
        self.b, p = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        fd = p.fileno()
        runner = a.qemu or a.launcher
        argv = [runner] if runner else []
        if a.judge:
            self.trace = tempfile.NamedTemporaryFile()
            argv.extend(["-D", self.trace.name, "-strace"])
        argv.append(a.program)
        # the plugin's end as its descriptor 3, as the launcher gives it (bash: sh redirects only 0..9)
        self.proc = subprocess.Popen(["bash", "-c", f'exec "$@" 3<&{fd} {fd}<&-', "bash"] + argv, pass_fds=(fd,),
                                     stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        p.close(); self.b.settimeout(30); os.set_blocking(self.proc.stderr.fileno(), False)
        k, mid, body = self.recv(); assert k == HELLO, k
        self.b.send(msg(WELCOME, mid, struct.pack("<I", 1) + s("Echo Dot (5th Gen)") + s("echo-test") + s("Test Echo") + s("Europe/Istanbul")
                        + struct.pack("<H", len(REQUIRES)) + b"".join(s(n) + struct.pack("<H", v) for n, v in REQUIRES)))
        sets = NAMES + [("threshold", "50"), ("learn_threshold", "60"), ("max_seconds", "4"), ("unknown", "unknown")]
        if mode:
            sets.append(("mode", mode))
        self.b.send(msg(CONFIG, 0, struct.pack("<H", len(sets)) + b"".join(s(k) + s(v) for k, v in sets)))
        item = s("ecapa512_fp16") + bytes([1]) + s("ECAPA TDNN 512 fp16") + struct.pack("<HH", 0, 1) + s(".spk") + struct.pack("<I", os.path.getsize(a.model))
        self.b.send(msg(FILES, 0, s("model") + struct.pack("<H", 1) + item))
        self.wait(lambda k, b: k == READY, 20, "READY")

    def recv(self):
        data, _, _, _ = self.b.recvmsg(40000, socket.CMSG_SPACE(4))
        if not data: raise EOFError
        k, _, mid = struct.unpack_from("<HHI", data); return k, mid, data[8:]

    def drain_log(self):
        try:
            x = self.proc.stderr.read()
            if x: self.log += x.decode(errors="replace").splitlines()
        except Exception: pass

    def handle(self, k, mid, body):
        if k == STORE_GET:
            key, _ = rs(body, 0); v = self.store.get(key.decode())
            self.b.send(msg(STORE_VALUE, mid, s(v)) if v is not None else msg(ERR, mid, struct.pack("<H", 6)))
        elif k == STORE_PUT:
            if self.refuse_next:
                self.b.send(msg(ERR, mid, struct.pack("<H", self.refuse_next)))
                self.refuse_next = 0
                return
            key, at = rs(body, 0); v, _ = rs(body, at); self.store[key.decode()] = v; self.b.send(msg(OK, mid))
        elif k == STORE_DEL:
            key, _ = rs(body, 0); self.store.pop(key.decode(), None); self.b.send(msg(OK, mid))
        elif k == FILE_OPEN:
            fd = os.open(a.model, os.O_RDONLY)
            self.b.sendmsg([msg(OK, mid)], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [fd]))]); os.close(fd)
        elif k == ENTITY_STATE:
            n, at = rs(body, 0); v, _ = rs(body, at); self.states[n.decode()] = v.decode()
        elif k == EVENT:
            raise AssertionError("0.2 sends no events")

    def wait(self, pred, timeout, what):
        end = time.time() + timeout
        while time.time() < end:
            r, _, _ = select.select([self.b], [], [], max(0.01, end - time.time()))
            self.drain_log()
            if not r: continue
            k, mid, body = self.recv(); self.handle(k, mid, body)
            if pred(k, body): return
        raise TimeoutError(what)

    def settle(self, sec=0.3):
        try: self.wait(lambda k, b: False, sec, "")
        except TimeoutError: pass

    def count(self):
        m = re.match(r"(\d+) requests", self.states.get("statistics", "")); return int(m.group(1)) if m else -1

    def voice(self):
        on = [i + 1 for i in range(3) if self.states.get(f"voice_{i + 1}") == "on"]
        return on[0] if len(on) == 1 else (0 if not on else on)

    def action(self, act):
        self.b.send(msg(ACTION, 0, s(act) + bytes([2]) + s("") + struct.pack("<H", 0))); self.settle(0.3)

    def request(self, pcm, run, timeout, *, end=REQEND_HA, dropped=0, leadin=0, progress=None):
        x, y = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.b.sendmsg([msg(REQ_START, 0, struct.pack("<IBB", run, 1, 0) + s("Alexa"))],
                       [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [y.fileno()]))]); y.close()
        audio = np.concatenate([np.full(12800, leadin, np.int16), pcm.astype(np.int16)])
        x.setblocking(False)                  # a plugin that waits for an answer (a storage write) reads no audio meanwhile
        for off in range(0, len(audio), 2048):
            pkt = struct.pack("<II", run, off) + audio[off:off + 2048].tobytes()
            while True:
                try: x.send(pkt); break
                except BlockingIOError: self.settle(0.01)
            self.settle(0)
        x.close()
        n0 = self.count()
        self.b.send(msg(REQ_END, 0, struct.pack("<IBII", run, end, len(audio), dropped)))
        if progress:
            self.wait(lambda k, b: k == ENTITY_STATE and progress in self.states["statistics"], timeout, progress)
            return self.voice()
        if end == REQEND_MUTED or dropped:
            # No result is expected. Synchronize on the next control message.
            self.b.send(msg(PING, run))
            self.wait(lambda k, b: k == PONG, timeout, "PONG after unjudged request")
            return self.voice()
        self.wait(lambda k, b: self.count() > n0, timeout, f"result of run {run}")
        self.settle(0.05)
        voice = self.voice()
        expected = NAMES[voice-1][1] if voice else "unknown"
        assert self.states.get("speaker") == expected
        return voice

    def stop(self):
        self.b.send(msg(STOP, 0))
        try: self.wait(lambda k, b: False, 5, "")
        except (TimeoutError, EOFError, ConnectionError, OSError): pass
        try: rc = self.proc.wait(5)
        except subprocess.TimeoutExpired: self.proc.kill(); rc = "killed"
        self.drain_log()
        if a.judge:
            with self.trace:
                check_trace(line.decode("ascii", "replace") for line in self.trace)
        return rc

per = 60 if a.qemu else 15
sec = a.seconds
t0 = time.time()
run = 1
def req(p, f):
    global run
    v = p.request(clip(f, sec), run, per); run += 1; return v

# ---- 1: an empty plugin learns three voices by itself
store = {}
p = Plugin(store)
p.wait(lambda k, b: p.states.get("statistics", "").startswith("0 requests"), 120 if a.qemu else 20, "model loaded")
empty = "0 requests · 0 known · 0 unknown · 0 too short | Anna free · Ben free · Carl free"
say(p.states["statistics"] == empty, f"started: '{p.states['statistics']}'")
if not a.quick:
    signal = np.tile(np.array([300, -300], np.int16), 8000)
    p.request(signal, run, per, end=REQEND_MUTED); run += 1
    say(p.states["statistics"] == empty and p.voice() == 0, "muted audio is not judged")
    p.request(signal, run, per, dropped=37); run += 1
    say(p.states["statistics"] == empty + " | last request incomplete (37 samples missed): not judged"
        and p.voice() == 0 and not store, "dropped audio is not judged or saved")
    p.request(signal[:6400], run, per, leadin=300); run += 1
    say(p.states["statistics"].startswith("1 requests · 0 known · 0 unknown · 1 too short |")
        and p.states["statistics"].endswith("last request too short (0.4 s)"),
        "nonzero 800 ms lead-in discarded before duration check")
for slot, (spkr, name) in enumerate([(A, "Anna"), (B, "Ben"), (C, "Carl")], 1):
    got = [req(p, f) for f in by[spkr][:3]]
    say(got[:2] == [0, 0] and got[2] == slot, f"{name}: first two unknown, the third makes Voice {slot}: {got}")
st = p.states["statistics"]
say("Anna 3" in st and "Ben 3" in st and "Carl 3" in st, f"statistics: '{st}'")

hits = wrong = unknowns = false_accepts = total = 0
ntest = 1 if a.quick else 4
for slot, spkr in [(1, A), (2, B), (3, C)]:
    for f in by[spkr][3:3 + ntest]:
        v = req(p, f); total += 1; hits += v == slot
        wrong += v not in (slot, 0); unknowns += v == 0
        print(f"     voice {slot} -> {v}   ({p.states['statistics'].split('| last: ')[-1]})")
say(wrong == 0 and hits >= total - (0 if a.quick else 2), f"told apart: {hits} of {total} right, {wrong} wrong")

if not a.quick:
    got = [req(p, f) for f in by[D][:3]]
    false_accepts += sum(v != 0 for v in got)
    say(got == [0, 0, 0], f"a fourth voice while all places are taken stays unknown: {got}")
    p.action("forget_2")
    say("press Forget Ben again" in p.states["statistics"], f"Forget voice 2, first press: '{p.states['statistics'].split('| ')[-1]}'")
    p.action("forget_2")
    say("Ben forgotten" in p.states["statistics"] and "Ben free" in p.states["statistics"], f"second press: '{p.states['statistics']}'")
    say("unknown kept" not in p.states["statistics"], "Forget clears the unknown kept too")
    got = [req(p, f) for f in by[D][3:6]]
    say(got == [0, 0, 2], f"the fourth voice takes the free place after three requests of its own: {got}")

v = p.request((np.random.default_rng(1).standard_normal(16000) * 3).astype(np.int16), run, per); run += 1
say(v == 0 and "last request too short" in p.states["statistics"], f"silence: all off, '{p.states['statistics']}'")
probe = by[A][-1]
v0 = req(p, probe)
stats0 = p.states["statistics"].split(" | last")[0]
rc = p.stop(); say(rc == 0, f"STOP: exit {rc}")

p = Plugin(store)
p.wait(lambda k, b: p.states.get("statistics", "")[:1].isdigit(), 120 if a.qemu else 20, "model loaded again")
say(p.states["statistics"].split(" | last")[0] == stats0, f"after a restart the statistics are the same: '{stats0}'")
v = req(p, probe)
say(v == v0 == 1, f"the same Anna request before and after the restart: Voice {v0} -> Voice {v}")
if not a.quick:
    # The first request after loading triggers an immediate save. Compare within
    # this process so a quantization round trip cannot affect the comparison.
    def saved():
        return struct.unpack_from("<I", store["voices"], 24)[0] == p.count()

    if not saved():
        p.wait(lambda k, b: saved(), 5, "baseline profile save")
    before = profiles(store["voices"])
    rejected = struct.unpack_from("<I", store["voices"], 32)[0]
    # B was forgotten and all slots are occupied. B alone is background speech.
    v = req(p, by[B][5])
    false_accepts += v != 0
    say(v == 0, f"background only -> {v}")
    count = p.count()
rc = p.stop(); say(rc == 0, f"STOP: exit {rc}")

if not a.quick:
    total_saved, _, unknown_saved = struct.unpack_from("<3I", store["voices"], 24)
    say(total_saved == count and unknown_saved == rejected + 1 and profiles(store["voices"]) == before,
        "rejected background request persisted without changing any voice profile")

    p = Plugin(store)
    p.wait(lambda k, b: p.count() == count, 120 if a.qemu else 20, "profiles for competing speech")
    for db, expected in ((18, 1), (12, 1), (0, 0)):
        pcm = competing_speech(by[A][5], by[B][5], db)
        v = p.request(pcm, run, per); run += 1
        wrong += v not in (0, 1)
        unknowns += v == 0
        say(v == expected, f"voice 1 with competing speech at {db} dB -> {v}")
    rc = p.stop(); say(rc == 0, f"STOP: exit {rc}")

say(false_accepts == wrong == 0,
    f"false accepts: {false_accepts}, wrong speaker: {wrong}, unknowns on known speech: {unknowns}")

# ---- 2: the learned voice of 0.1.0 becomes Voice 1
# (the sum of the voice prints of B's first three requests, as 0.1 kept a learned voice)
summ = np.fromfile(os.path.join(a.data, "v1_profile.f32"), np.float32)
assert summ.shape == (192,)
crc = int.from_bytes(open(a.model, "rb").read()[24:28], "little")
v1 = struct.pack("<IIII", 0x50504b53, 1, crc, 1) + bytes([5]) + b"user1" + struct.pack("<H", 3) + summ.tobytes()
store2 = {"profiles": v1}
p = Plugin(store2)
p.wait(lambda k, b: p.states.get("statistics", "")[:1].isdigit(), 120 if a.qemu else 20, "model loaded (0.1 data)")
say("Anna 3" in p.states["statistics"] and "profiles" not in store2 and "voices" in store2, f"0.1's user1 became Voice 1: '{p.states['statistics']}'")
v = req(p, by[B][3])
say(v == 1, f"a request of that voice -> Voice {v}")
rc = p.stop(); say(rc == 0, f"STOP: exit {rc}")

# ---- 3: the voices of 0.2/0.3 (one center each, "SPV2") are kept: each center becomes the voice's first sample
z = np.zeros(192, np.float32).tobytes()
v2 = struct.pack("<9I", 0x32565053, 2, crc, 3, 0, 5, 3, 2, 0) + struct.pack("<II", 3, 3) + summ.tobytes() + (struct.pack("<II", 0, 0) + z) * 2
store3 = {"voices": v2}
p = Plugin(store3)
p.wait(lambda k, b: p.states.get("statistics", "")[:1].isdigit(), 120 if a.qemu else 20, "model loaded (0.3 data)")
say(p.states["statistics"].startswith("5 requests") and "Anna 3" in p.states["statistics"], f"0.3's voices kept: '{p.states['statistics']}'")
v = req(p, by[B][3])
say(v == 1, f"a request of that voice -> Voice {v}")
rc = p.stop(); say(rc == 0, f"STOP: exit {rc}")
say(store3["voices"][:4] == b"SPV4", "saved again in the new form (SPV4) at STOP")
if not a.quick:
    # V4 saved from a live session. Ensure the fixture actually contains both
    # profiles and pending unknowns before checking the model binding.
    def loaded_plugin(values, mode=None):
        plugin = Plugin(values, mode)
        plugin.wait(lambda k, b: plugin.count() >= 0, 120 if a.qemu else 20, "model and storage")
        return plugin

    def change_word(data, offset, value):
        return data[:offset] + struct.pack("<I", value) + data[offset + 4:]

    live = store["voices"]
    assert any(profiles(live)) and struct.unpack_from("<I", live, 20)[0] > 0
    mismatch = {"voices": change_word(live, 8, 1 if crc != 1 else 2)}
    p = loaded_plugin(mismatch)
    saved = mismatch["voices"]
    say("Anna free · Ben free · Carl free" in p.states["statistics"]
        and not any(profiles(saved)) and struct.unpack_from("<4I", saved, 8) == (crc, 3, 8, 0),
        "different model CRC clears saved profiles and unknown pool and binds the new CRC")
    say(p.stop() == 0, "STOP after model mismatch")

    reset_store = {"voices": live}
    p = loaded_plugin(reset_store)
    p.action("reset")
    say("press Forget all again" in p.states["statistics"] and reset_store["voices"] == live,
        "first reset press preserves storage")
    p.action("reset")
    say(p.states["statistics"] == empty + " | all voices forgotten"
        and not any(profiles(reset_store["voices"])) and p.voice() == 0, "confirmed reset clears profiles and counts")
    p.action("forget_1")
    say(p.states["statistics"] == empty + " | Anna is free already", "already-free action")
    say(p.stop() == 0, "STOP after reset")
    p = loaded_plugin(reset_store)
    say(p.states["statistics"] == empty, "reset persisted across restart")
    say(p.stop() == 0, "STOP after restart")

    legacy = b"SPV3" + struct.pack("<I", 3) + live[8:]
    migrated = {"voices": legacy}
    p = loaded_plugin(migrated)
    say(p.stop() == 0 and migrated["voices"][:4] == b"SPV4"
        and all(not struct.unpack_from("<I", migrated["voices"], 56+i*1616)[0] for i in range(3)),
        "V3 voices migrated as automatic")
    p = loaded_plugin(migrated, "enrolled")
    say(req(p, probe) == 0 and p.stop() == 0 and len(migrated["voices"]) == 44+3*1616,
        "enrolled ignores automatic voices and clears the old pool")

    # Compare against a fresh startup, including the statistics and every slot.
    # A two-entry legacy record has one complete entry and a truncated second.
    entry = v1[16:]
    second = bytes([5]) + b"user2" + entry[6:]
    partial = change_word(v1, 12, 2) + second[:-1]
    cases = [
        ("v4 short", "voices", live[:-1]),
        ("v4 invalid flags", "voices", change_word(live, 56, 2)),
        ("v4 invalid count", "voices", change_word(live, 52, 9)),
        ("v2 short", "voices", v2[:-1]),
        ("v2 trailing data", "voices", v2 + b"x"),
        ("v2 wrong NV", "voices", change_word(v2, 12, 4)),
        ("v3 short", "voices", legacy[:-1]),
        ("v3 trailing data", "voices", legacy + b"x"),
        ("v3 wrong magic", "voices", change_word(legacy, 0, 0)),
        ("v3 wrong NV", "voices", change_word(legacy, 12, 2)),
        ("v3 wrong NEX", "voices", change_word(legacy, 16, 7)),
        ("v3 invalid pool count", "voices", change_word(legacy, 20, 9)),
        ("v1 truncated second entry", "profiles", partial),
        ("v3 slot sample count exceeds NEX", "voices", change_word(legacy, 44 + 8, 9)),
    ]
    for label, key, blob in cases:
        values = {key: blob}
        p = loaded_plugin(values)
        actual = p.states["statistics"]
        rc = p.stop()
        say(rc == 0 and actual == empty and p.voice() == 0,
            f"{label} starts empty (exit {rc}, keys {sorted(values)}, state '{actual}')")

    # Explicit enrollment never persists partial samples or learns from a
    # rejected capture. Use different complete two-second LibriSpeech crops.
    enrolled = {}
    p = loaded_plugin(enrolled, "enrolled")
    p.action("enroll_1")
    say("Voice 1: 0/3" in p.states["statistics"], "armed voice 1")
    p.action("enroll_1")
    say("cancelled" in p.states["statistics"], "second press cancels enrollment")
    p.action("enroll_1")
    for status, audio, extra in [
            ("muted", signal, {"end": REQEND_MUTED}),
            ("missing audio", signal, {"dropped": 1}),
            ("too short", signal[:3200], {}),
            ("incomplete request", signal, {"end": 3}),
            ("clipped", np.full(16000, 32767, np.int16), {})]:
        p.request(audio, run, per, progress=status, **extra)
        run += 1
        say("0/3" in p.states["statistics"] and not enrolled, "capture rejected: " + status)
    # The second crop scores only 0.43 against the first. Keep the first,
    # then complete with two mutually consistent utterances (all pairs >0.60).
    for i, status in [(0, "1/3"), (1, "inconsistent voice"), (4, "2/3"), (5, "enrolled (3/3)")]:
        p.request(clip(by[A][i], 2), run, per, progress=status)
        run += 1
        say(bool(enrolled) == (i == 5) and p.states["speaker"] == "unknown" and not p.voice(),
            "training is separate from identification: " + status)
    committed = enrolled["voices"]
    assert struct.unpack_from("<4I", committed, 44) == (3, 0, 3, 1)
    assert len(committed) == 44 + 3*1616
    p.action("enroll_2")
    p.request(clip(by[A][0], 2), run, per, progress="another enrolled voice")
    run += 1
    p.request(clip(by[B][0], 2), run, per, progress="1/3")
    run += 1
    say(p.stop() == 0 and enrolled["voices"] == committed, "restart discards staging")

    p = loaded_plugin(enrolled, "enrolled")
    say("Enrolling" not in p.states["statistics"], "restart disarmed")
    p.action("enroll_1")
    for i, status in enumerate(("1/3", "2/3", "not saved")):
        if i == 2:
            p.refuse_next = 4  # BUSY: a normal SDK write would retry at STOP
        p.request(clip(by[B][i], 2), run, per, progress=status)
        run += 1
    say(p.stop() == 0 and enrolled["voices"] == committed, "busy replacement never queued or committed")
    p = loaded_plugin(enrolled, "enrolled")
    say(p.request(clip(by[A][0], 2), run, per) == 1 and p.states["speaker"] == NAMES[0][1],
        "saved enrollment recognized after failed replacement")
    run += 1
    # Reload normalizes each int8 print. Its scale becomes 127 / ||codes||.
    # Check that rounding independently, then compare every byte within this run.
    def recognized_saved():
        return struct.unpack_from("<I", enrolled["voices"], 24)[0] == 1

    if not recognized_saved():
        p.wait(lambda k, b: recognized_saved(), 5, "recognized voice saved")
    recognized = enrolled["voices"]
    expected = bytearray(committed)
    struct.pack_into("<I", expected, 48, 1)  # heard
    for offset in (64, 264, 464):
        codes = np.frombuffer(committed, np.int8, 192, offset+4).astype(float)
        scale = struct.unpack_from("<f", recognized, offset)[0]
        assert abs(scale - 127 / np.linalg.norm(codes)) < 1e-6
        struct.pack_into("<f", expected, offset, scale)
    assert profiles(recognized) == profiles(expected) and recognized[40:44] == committed[40:44]
    say(p.request(clip(by[B][0], 2), run, per) == 0 and p.states["speaker"] == "unknown",
        "unenrolled speaker unknown")
    run += 1
    say(p.stop() == 0 and enrolled["voices"][40:] == recognized[40:]
        and struct.unpack_from("<I", enrolled["voices"], 20)[0] == 0,
        "ordinary requests never adapt, fill spares or pool in enrolled mode")
    mismatch = {"voices": change_word(committed, 8, crc ^ 1)}
    p = loaded_plugin(mismatch, "enrolled")
    say(p.stop() == 0 and not any(profiles(mismatch["voices"])), "model change clears enrolled flags and prints")


print("plugin log:"); [print("   ", l) for l in p.log[-6:]]
print("-> OK" if ok_all else "-> FAIL", f"({time.time() - t0:.0f} s)")
sys.exit(0 if ok_all else 1)