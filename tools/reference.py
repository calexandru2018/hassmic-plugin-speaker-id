"""Shared WeSpeaker inference settings for the host comparison tools."""
import os
from pathlib import Path

import kaldi_native_fbank as knf
import numpy as np

SR = 16000
DATA = Path(os.environ.get("SPK_DATA", Path(__file__).resolve().parents[1] / "tests" / "data"))


def clips(directory):
    files = sorted(Path(directory).glob("*.s16"))
    if not files:
        raise SystemExit(f"No .s16 clips in {directory}")
    return files


def options():
    opts = knf.FbankOptions()
    frame = opts.frame_opts
    frame.samp_freq = SR
    frame.frame_length_ms = 25
    frame.frame_shift_ms = 10
    frame.window_type = "hamming"
    frame.snip_edges = True
    frame.dither = 0.0
    frame.preemph_coeff = 0.97
    frame.remove_dc_offset = True
    frame.round_to_power_of_two = True
    opts.mel_opts.num_bins = 80
    opts.mel_opts.low_freq = 20
    opts.mel_opts.high_freq = 0
    opts.mel_opts.is_librosa = False
    opts.use_energy = False
    opts.use_power = True
    opts.use_log_fbank = True
    return opts


def fbank(pcm, cmn=True):
    fb = knf.OnlineFbank(options())
    fb.accept_waveform(SR, pcm.astype(np.float32))
    fb.input_finished()
    feats = np.stack([fb.get_frame(i) for i in range(fb.num_frames_ready)])
    return feats - feats.mean(0, keepdims=True) if cmn else feats


def session(model):
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    return ort.InferenceSession(model, opts, providers=["CPUExecutionProvider"])
