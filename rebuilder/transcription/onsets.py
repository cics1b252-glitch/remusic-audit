"""Generic onset / attack evidence.

This module NEVER reads pitch and NEVER reads the musical grid.

A re-articulated note of the same pitch is an attack with no pitch change.
It is found here, from the audio, and only here.

Candidate proposals come from three independent channels; each is reported
separately so that a proposal's support can be inspected. A candidate is
proposed when at least one channel clears its own threshold, and its
confidence is a documented combination of the channel strengths.
"""
from __future__ import annotations

import numpy as np

from .features import FrameFeatures
from .types import OnsetObservation

# Documented confidence formula. This is a detector self-assessment, not a
# calibrated probability, and it is reported as such everywhere.
CONFIDENCE_FORMULA = (
    "onset_confidence = clip(0.55*w_flux_norm + 0.30*w_dip_norm "
    "+ 0.15*w_novelty_norm, 0, 1), where each w_*_norm is the channel's "
    "strength mapped through its own threshold: "
    "w = clip((value - threshold)/threshold, 0, 1) for the z channels and "
    "clip((dip_db - dip_threshold_db)/dip_threshold_db, 0, 1) for the dip. "
    "Channels that did not fire contribute 0."
)


def _local_maxima(x: np.ndarray, radius: int) -> np.ndarray:
    n = len(x)
    out = np.zeros(n, dtype=bool)
    for i in range(n):
        lo = max(0, i - radius)
        hi = min(n, i + radius + 1)
        window = x[lo:hi]
        if x[i] >= window.max() and (window.argmax() == i - lo):
            out[i] = True
    return out


def _channel_strength(values: np.ndarray, threshold: float,
                      indices: np.ndarray) -> dict:
    """Per-channel normalised strength at the candidate frames."""
    if len(indices) == 0:
        return {}
    picked = values[indices]
    if threshold <= 0:
        return {"norm": np.ones(len(indices))}
    return {"norm": np.clip((picked - threshold) / threshold, 0.0, 1.0)}


def detect_onsets(features: FrameFeatures, profile, *,
                  start_frame: int = 0,
                  end_frame: int | None = None) -> list:
    """Propose attacks from the three independent channels.

    Returns OnsetObservation objects sorted by time.
    """
    grid = features.grid
    n = grid.frame_count if end_frame is None else min(end_frame,
                                                        grid.frame_count)
    radius = max(1, int(round(profile.min_onset_separation_seconds
                              / grid.hop_seconds)))
    span = slice(start_frame, n)

    flux = features.flux_z[span]
    dip = features.dip_db[span]
    nov = features.novelty_z[span]

    flux_peaks = _local_maxima(flux, radius) & (flux >= profile.onset_z_threshold)
    dip_peaks = _local_maxima(dip, radius) & (dip >= profile.dip_threshold_db)
    nov_peaks = _local_maxima(nov, radius) & (nov >= profile.novelty_z_threshold)

    candidates = sorted(set(np.flatnonzero(flux_peaks).tolist())
                        | set(np.flatnonzero(dip_peaks).tolist())
                        | set(np.flatnonzero(nov_peaks).tolist()))

    flux_n = _channel_strength(flux, profile.onset_z_threshold,
                               np.asarray(candidates, dtype=int))
    dip_n = _channel_strength(dip, profile.dip_threshold_db,
                              np.asarray(candidates, dtype=int))
    nov_n = _channel_strength(nov, profile.novelty_z_threshold,
                              np.asarray(candidates, dtype=int))

    w_flux, w_dip, w_nov = profile.channel_weights
    times = grid.times()
    out = []
    for k, idx in enumerate(candidates):
        f_strength = float(flux_n["norm"][k]) if flux_n else 0.0
        d_strength = float(dip_n["norm"][k]) if dip_n else 0.0
        n_strength = float(nov_n["norm"][k]) if nov_n else 0.0
        confidence = float(np.clip(w_flux * f_strength
                                   + w_dip * d_strength
                                   + w_nov * n_strength, 0.0, 1.0))
        channels = []
        if flux_peaks[idx]:
            channels.append("attack_flux")
        if dip_peaks[idx]:
            channels.append("relative_dip")
        if nov_peaks[idx]:
            channels.append("spectral_novelty")
        out.append(OnsetObservation(
            onset_seconds=float(times[idx + start_frame]),
            frame_index=int(idx + start_frame),
            onset_confidence=confidence,
            evidence={"flux_z": float(flux[idx]),
                      "flux_z_threshold": profile.onset_z_threshold,
                      "dip_db": float(dip[idx]),
                      "dip_db_threshold": profile.dip_threshold_db,
                      "novelty_z": float(nov[idx]),
                      "novelty_z_threshold": profile.novelty_z_threshold},
            channels=tuple(channels),
        ))

    # Enforce a minimum separation, keeping the stronger candidate.
    kept: list = []
    for obs in out:
        if kept and (obs.onset_seconds
                     - kept[-1].onset_seconds) < profile.min_onset_separation_seconds:
            if obs.onset_confidence > kept[-1].onset_confidence:
                kept[-1] = obs
            continue
        kept.append(obs)
    return kept


def silent_intervals(features: FrameFeatures, profile, *,
                     level_db: float | None = None) -> list:
    """Intervals where the level is effectively at the noise floor.

    Used only to bound a note's sounding end, never to define an onset.
    """
    db = features.rms_db
    if level_db is None:
        floor = float(np.percentile(db, 10.0))
        level_db = floor + 12.0
    times = features.grid.times()
    out = []
    i = 0
    n = len(db)
    while i < n:
        if db[i] > level_db:
            i += 1
            continue
        j = i
        while j < n and db[j] <= level_db:
            j += 1
        if (j - i) * features.grid.hop_seconds >= 0.02:
            out.append((float(times[i]), float(times[min(j, n - 1)])))
        i = j
    return out