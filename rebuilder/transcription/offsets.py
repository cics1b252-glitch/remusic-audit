"""Generic offset / release estimation.

An offset here is NOT "the next onset" and NOT "where the level crossed an
absolute silence threshold". Both of those are common and both are wrong:
a note that rings out under the next note would end prematurely under the
first rule, and a passage played at a low level would vanish under the
second.

Instead the sounding end is estimated from the NOTE'S OWN harmonic energy:
the release point is where the energy at that note's fundamental and its
first few harmonics has fallen `release_drop_db` below the note's own peak.
Every offset therefore carries its own confidence, which reflects how clean
that release actually was.
"""
from __future__ import annotations

import numpy as np

from .types import OffsetObservation

DESCRIPTION = ("Per-note harmonic release model: the sounding end is where the "
               "note's own fundamental-plus-harmonics energy falls "
               "release_drop_db below that note's own peak. Independent of "
               "the next onset and of any absolute silence threshold.")


def offset_description() -> str:
    return DESCRIPTION


def harmonic_envelope(features, f0_hz: float, profile) -> np.ndarray:
    """Energy of the fundamental and its first N harmonics, in dB."""
    freqs = features.frequencies
    total = np.zeros(features.magnitude.shape[1])
    bin_hz = freqs[1] if len(freqs) > 1 else 1.0
    for k in range(1, profile.harmonic_count + 1):
        target = f0_hz * k
        if target >= freqs[-1]:
            break
        idx = int(round(target / bin_hz))
        lo, hi = max(0, idx - 1), min(len(freqs), idx + 2)
        if hi > lo:
            total = total + features.magnitude[lo:hi].max(axis=0)
    with np.errstate(divide="ignore"):
        return 20.0 * np.log10(np.maximum(total, 1e-9))


def estimate_offset(features, profile, *, start_frame: int, search_end: int,
                    f0_hz: float | None, level_db: float | None = None,
                    silence_start: float | None = None) -> OffsetObservation:
    """Estimate when one note stops sounding, within [start_frame, search_end)."""
    grid = features.grid
    times = grid.times()
    end = min(search_end, grid.frame_count)
    if f0_hz is None or end <= start_frame:
        fallback = times[min(max(start_frame, 0), grid.frame_count - 1)]
        return OffsetObservation(offset_seconds=float(fallback),
                                 frame_index=int(start_frame),
                                 offset_confidence=profile.offset_confidence_floor,
                                 release_drop_db=0.0,
                                 bounded_by_silence=silence_start is not None)

    env = harmonic_envelope(features, f0_hz, profile)
    window = env[start_frame:end]
    if window.size == 0:
        return OffsetObservation(offset_seconds=float(times[start_frame]),
                                 frame_index=int(start_frame),
                                 offset_confidence=profile.offset_confidence_floor,
                                 release_drop_db=0.0,
                                 bounded_by_silence=False)

    peak_local = int(np.argmax(window))
    peak_value = float(window[peak_local])
    peak_frame = start_frame + peak_local
    threshold = peak_value - profile.release_drop_db

    # Last frame in the search window whose energy is at or above the
    # threshold, scanned forward from the peak. Everything after it has
    # released.
    release_local = peak_local
    for i in range(peak_local, window.size):
        if window[i] >= threshold:
            release_local = i
        elif window[i] < threshold and i - release_local > 2:
            break
    release_frame = start_frame + release_local
    offset_seconds = float(times[min(release_frame + 1, end - 1)])

    # Confidence from how decisively the release happened and how much of the
    # search window is actually released afterwards.
    measured_drop = peak_value - float(window[-1])
    decisiveness = float(np.clip(measured_drop / max(profile.release_drop_db, 1e-6),
                                 0.0, 1.0))
    tail = window[release_local:]
    released_fraction = (float(np.mean(tail < threshold)) if tail.size else 0.0)
    confidence = float(np.clip(
        profile.offset_confidence_floor
        + (1.0 - profile.offset_confidence_floor) * (0.6 * decisiveness
                                                    + 0.4 * released_fraction),
        0.0, 1.0))

    bounded = False
    if silence_start is not None:
        offset_seconds = min(offset_seconds, float(silence_start))
        bounded = True

    return OffsetObservation(
        offset_seconds=offset_seconds,
        frame_index=int(release_frame),
        offset_confidence=confidence,
        release_drop_db=round(measured_drop, 3),
        bounded_by_silence=bounded)