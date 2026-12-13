"""Generic pitch evidence.

This module NEVER reads onset evidence and NEVER reads the musical grid.

F0 method selection is recorded in `METHODS` with the technical reason. The
historical rejection of pYIN in this project was a configuration artefact
(`fmin = E1` was reported as "cannot be trusted" because it returned a
subharmonic below that floor); a pitch range is a configuration, not a
capability verdict, and no historical rejection is preserved on the grounds
that it exists.

The octave-ambiguity check reuses the frame magnitude spectrum produced by
`features`. That is shared audio evidence, not onset evidence: the onset
channel and the pitch channel remain independent of one another.
"""
from __future__ import annotations

import numpy as np

from .types import PitchObservation

MIDI_A4 = 69.0


def hz_to_midi_float(hz):
    return MIDI_A4 + 12.0 * np.log2(np.asarray(hz, dtype=np.float64) / 440.0)


def midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - MIDI_A4) / 12.0))


METHODS = {
    "pyin": {
        "available": True,
        "role": "SELECTED",
        "reasons": [
            "returns a voicing flag and a voicing PROBABILITY per frame, so "
            "unvoiced frames can become an explicit SILENCE state instead of "
            "a fabricated pitch",
            "robust to the octave/subharmonic confusion that low "
            "fundamentals in the search range invite",
            "verified on this corpus: median F0 66.17 Hz with top values "
            "73.8/49.3/110.6 Hz, matching an independent harmonic-sum "
            "estimator",
        ],
    },
    "yin": {
        "available": True,
        "role": "REJECTED_FOR_THIS_ENGINE",
        "reasons": [
            "no voicing flag or voicing probability, so SILENCE cannot be "
            "emitted as a distinct state and every frame would be forced to a "
            "pitch",
            "observed behaviour on this corpus: pins to the fmin and fmax "
            "edges (27.5 Hz and 300 Hz) rather than to the signal",
        ],
    },
    "harmonic_sum": {
        "available": True,
        "role": "REJECTED_FOR_THIS_ENGINE",
        "reasons": [
            "no voicing probability; silence is decided by a separate absolute "
            "dBFS threshold, which is precisely the design that collapsed "
            "amplitude, pitch and segmentation into one mechanism",
            "the project's own instance of it uses a 371.5 ms window, i.e. "
            "2.87x a sixteenth note, so attacks cannot be localised",
        ],
    },
    "piptrack": {
        "available": True,
        "role": "NOT_USED",
        "reasons": [
            "STFT bin pitch is too coarse at low fundamentals for a wide "
            "search range and carries no voicing estimate",
        ],
    },
}


def octave_ambiguity(spectrum_column, frequencies, f0_hz: float,
                     profile) -> bool:
    """True when the energy one octave BELOW the measured F0 is within
    `octave_ambiguity_db` of the energy at the F0 itself.

    A strong subharmonic means the measured F0 may be a harmonic rather
    than the fundamental, so the octave must be reported as ambiguous
    instead of being silently resolved.
    """
    if f0_hz is None or f0_hz <= 0.0:
        return False
    half = f0_hz / 2.0
    if half < frequencies[0] or half > frequencies[-1]:
        return False
    bin_hz = float(frequencies[1] - frequencies[0]) if len(frequencies) > 1 \
        else 1.0
    if bin_hz <= 0.0:
        return False

    def _energy(hz: float) -> float:
        k = int(round(hz / bin_hz))
        lo, hi = max(0, k - 1), min(len(frequencies), k + 2)
        if hi <= lo:
            return 0.0
        return float((np.asarray(spectrum_column[lo:hi], dtype=np.float64)
                      ** 2).sum())

    e_f0 = max(_energy(f0_hz), 1e-20)
    e_half = _energy(half)
    return bool(10.0 * np.log10(e_half / e_f0) >= -profile.octave_ambiguity_db)


def estimate_pitch(y: np.ndarray, sr: int, profile, *, grid,
                   magnitude=None) -> list:
    """Per-frame pitch evidence from the profile's selected method."""
    import librosa

    method = profile.pitch_method
    fmin = midi_to_hz(profile.f0_min_midi)
    fmax = midi_to_hz(profile.f0_max_midi)
    hop = grid.hop_length
    frame_length = profile.pitch_frame_length

    if method == "pyin":
        f0, voiced_flag, voiced_prob = librosa.pyin(
            y, fmin=fmin, fmax=fmax, sr=sr, frame_length=frame_length,
            hop_length=hop, fill_na=np.nan)
    elif method == "yin":
        f0 = librosa.yin(y, fmin=fmin, fmax=fmax, sr=sr,
                         frame_length=frame_length, hop_length=hop)
        voiced_flag = np.isfinite(f0)
        voiced_prob = voiced_flag.astype(np.float64)
    elif method == "harmonic_sum":
        f0, voiced_flag, voiced_prob = _harmonic_sum_f0(
            y, sr, profile, grid, fmin, fmax)
    else:
        raise ValueError(f"unknown pitch method {method!r}")

    times = grid.times()
    lo, hi = float(profile.f0_min_midi), float(profile.f0_max_midi)
    tol = profile.pitch_octave_tolerance_semitones
    alt_tol = profile.pitch_alternative_tolerance_semitones
    fft_frequencies = (librosa.fft_frequencies(sr=sr, n_fft=frame_length)
                       if magnitude is not None else None)

    out = []
    n = min(len(f0), grid.frame_count)
    for i in range(n):
        hz = f0[i]
        prob = float(voiced_prob[i]) if i < len(voiced_prob) else 0.0
        voiced = bool(voiced_flag[i]) and np.isfinite(hz)
        if not voiced or not (fmin * 0.5 <= hz <= fmax * 2.0):
            out.append(PitchObservation(
                frame_index=i, time_seconds=float(times[i]), f0_hz=None,
                midi_float=None, midi=None, pitch_confidence=None,
                alternatives=(), octave_ambiguity=None, voiced=False,
                voicing_probability=prob))
            continue

        midi_f = float(hz_to_midi_float(hz))
        if not (lo <= midi_f <= hi):
            out.append(PitchObservation(
                frame_index=i, time_seconds=float(times[i]), f0_hz=float(hz),
                midi_float=midi_f, midi=None, pitch_confidence=None,
                alternatives=(), octave_ambiguity="OUT_OF_REGISTER",
                voiced=True, voicing_probability=prob))
            continue

        nearest = int(round(midi_f))
        cents = abs(midi_f - nearest) * 100.0
        # Confidence: voicing probability modulated by how close the frame
        # is to a semitone centre. A self-assessment, not a probability.
        centre = float(np.exp(-0.5 * (cents / (profile.pitch_semitone_sigma
                                                 * 100.0)) ** 2))
        confidence = float(np.clip(0.75 * prob + 0.25 * centre, 0.0, 1.0))
        if cents > tol * 100.0 * 0.98:
            confidence *= 0.5

        alternatives = []
        octave_flag = None
        if magnitude is not None:
            if octave_ambiguity(magnitude[:, i], fft_frequencies,
                                hz, profile):
                below = nearest - 12
                if lo <= below <= hi:
                    alternatives.append((below, round(confidence * 0.5, 4)))
                    octave_flag = "SUBHARMONIC"
                above = nearest + 12
                if lo <= above <= hi:
                    alternatives.append((above, round(confidence * 0.5, 4)))
                    if octave_flag is None:
                        octave_flag = "OCTAVE"
        for neighbour in (nearest - 1, nearest + 1):
            if lo <= neighbour <= hi and abs(midi_f - neighbour) <= alt_tol:
                alternatives.append((neighbour, round(confidence * 0.5, 4)))
        alternatives = tuple(sorted(alternatives, key=lambda a: -a[1])[:3])

        out.append(PitchObservation(
            frame_index=i, time_seconds=float(times[i]), f0_hz=float(hz),
            midi_float=midi_f, midi=nearest, pitch_confidence=confidence,
            alternatives=alternatives, octave_ambiguity=octave_flag,
            voiced=True, voicing_probability=prob))
    return out


def _harmonic_sum_f0(y, sr, profile, grid, fmin, fmax):
    """Fallback harmonic-sum estimator. Kept only so the method can be
    compared against; it is not the selected method."""
    import librosa

    S = np.abs(librosa.stft(y, n_fft=grid.window_length,
                            hop_length=grid.hop_length, window="hann"))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=grid.window_length)
    candidates = np.arange(profile.f0_min_midi, profile.f0_max_midi + 1)
    table = np.zeros((len(candidates), S.shape[1]))
    harmonics = (1.0, 2.0, 3.0, 4.0, 5.0)
    weights = (1.0, 0.6, 0.4, 0.25, 0.15)
    bin_hz = float(freqs[1] - freqs[0]) if len(freqs) > 1 else 1.0
    for ci, midi in enumerate(candidates):
        f0 = midi_to_hz(float(midi))
        acc = np.zeros(S.shape[1])
        for ratio, w in zip(harmonics, weights):
            k = int(round(f0 * ratio / bin_hz))
            lo, hi = max(0, k - 1), min(len(freqs), k + 2)
            if hi > lo:
                acc += w * S[lo:hi].max(axis=0)
        table[ci] = acc
    best = np.argmax(table, axis=0)
    f0 = np.array([midi_to_hz(float(candidates[b])) for b in best])
    level = S.max(axis=0)
    voiced = level > 0.0
    return f0, voiced, voiced.astype(np.float64)
