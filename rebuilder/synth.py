"""M2 synthesis helpers: deterministic pad rendering, mixing, technical checks.

Only the authorized timed_chord_events drive the harmony layer. No reference
audio may enter these functions; callers are responsible for sourcing stems.
"""
from __future__ import annotations

import numpy as np

SEMITONES = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5,
             "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
PARTIALS = ((1.0, 1.0), (2.0, 0.30), (3.0, 0.10))
EDGE_FADE_SECONDS = 0.15


def _parse(chord: str):
    base = chord.split("/")[0]
    minor = base.endswith("m")
    root = base[:-1] if minor else base
    return SEMITONES[root], minor


def chord_pitch_classes(chord: str) -> list:
    root, minor = _parse(chord)
    return [(root + i) % 12 for i in ((0, 3, 7) if minor else (0, 4, 7))]


def midi_to_freq(midi: int) -> float:
    return 440.0 * 2.0 ** ((midi - 69) / 12.0)


def nearest_voicing(pcs: list, ref_voices: list | None) -> list:
    """One octave placement per pitch class, ranked-matched to ref voices."""
    order = sorted(range(len(pcs)), key=lambda k: pcs[k])
    if ref_voices is None:
        ref = [53.0, 55.0, 57.0][: len(pcs)]
    else:
        ref = sorted(ref_voices)
    voices = [0.0] * len(pcs)
    for rank, k in enumerate(order):
        target = ref[rank] if rank < len(ref) else ref[-1]
        pc = pcs[k]
        m = pc + 12 * round((target - pc) / 12.0)
        voices[k] = float(m)
    return voices


def _raised_cosine_fades(n: int, fade: int):
    env = np.ones(n)
    if fade > 0 and 2 * fade < n:
        t = np.arange(fade) / fade
        ramp = 0.5 - 0.5 * np.cos(np.pi * t)
        env[:fade] = ramp
        env[-fade:] = ramp[::-1]
    return env


def render_pad(events: list, sample_rate: int, total_samples: int,
               upper_level: float = 0.12, bass_level: float = 0.10) -> np.ndarray:
    """Render a stable additive pad following timed_chord_events exactly."""
    mono = np.zeros(total_samples, dtype=np.float64)
    fade = int(EDGE_FADE_SECONDS * sample_rate)
    ref = None
    for ev in events:
        pcs = chord_pitch_classes(ev["chord"])
        voices = nearest_voicing(pcs, ref)
        ref = voices
        root_semi, _ = _parse(ev["chord"])
        bass_midi = root_semi + 36
        start = int(round(ev["start_relative_seconds"] * sample_rate))
        stop = min(int(round(ev["end_relative_seconds"] * sample_rate)), total_samples)
        n = stop - start
        if n <= 0:
            continue
        t = np.arange(n) / sample_rate
        tone = np.zeros(n)
        for midi in voices:
            f = midi_to_freq(int(round(midi)))
            for mult, amp in PARTIALS:
                tone += upper_level * amp * np.sin(2.0 * np.pi * f * mult * t)
        f0 = midi_to_freq(bass_midi)
        for mult, amp in PARTIALS:
            tone += bass_level * amp * np.sin(2.0 * np.pi * f0 * mult * t)
        mono[start:stop] += tone * _raised_cosine_fades(n, min(fade, n // 4))
    stereo = np.stack([mono, mono], axis=1).astype(np.float32)
    return stereo


def to_stereo(y: np.ndarray) -> np.ndarray:
    y = np.asarray(y)
    if y.ndim == 1:
        return np.stack([y, y], axis=1)
    return y


def mix(stems: list, peak: float = 0.89) -> tuple[np.ndarray, float]:
    total = sum(to_stereo(s).astype(np.float64) for s in stems)
    pk = float(np.max(np.abs(total))) if total.size else 0.0
    gain = min(1.0, peak / pk) if pk > 0 else 1.0
    return (total * gain).astype(np.float32), gain


def block_rms_floor(y: np.ndarray, sample_rate: int, block_seconds: float = 0.5) -> float:
    mono = to_stereo(y).mean(axis=1)
    block = int(block_seconds * sample_rate)
    n = (len(mono) // block) * block
    rms = np.sqrt(np.mean(mono[:n].reshape(-1, block) ** 2, axis=1))
    return float(np.min(rms)) if rms.size else 0.0


def max_zero_run(y: np.ndarray) -> int:
    mono = to_stereo(y).mean(axis=1)
    zero = mono == 0.0
    best = cur = 0
    for z in zero:
        cur = cur + 1 if z else 0
        best = max(best, cur)
    return best


def validate_track(y: np.ndarray, sample_rate: int, expected_samples: int) -> dict:
    y = np.asarray(y)
    finite = bool(np.isfinite(y).all())
    peak = float(np.max(np.abs(y))) if y.size and finite else float("inf")
    return {
        "samples": int(y.shape[0]),
        "expected_samples": int(expected_samples),
        "channels": int(y.shape[1]) if y.ndim == 2 else 1,
        "duration_ok": bool(y.shape[0] == expected_samples),
        "finite": finite,
        "peak": peak,
        "clipping": bool(finite and peak >= 1.0),
        "max_zero_run": max_zero_run(y) if finite else -1,
        "block_rms_floor": block_rms_floor(y, sample_rate) if finite else 0.0,
    }


def max_abs_correlation(a: np.ndarray, b: np.ndarray) -> float:
    a = to_stereo(a).mean(axis=1).astype(np.float64)
    b = to_stereo(b).mean(axis=1).astype(np.float64)
    n = min(len(a), len(b))
    a, b = a[:n] - a[:n].mean(), b[:n] - b[:n].mean()
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    if denom <= 0:
        return 0.0
    return float(np.max(np.abs(np.correlate(a, b, mode="valid"))) / denom)
