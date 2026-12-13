"""Generic frame features.

Everything here is computed WITHOUT knowledge of pitch and WITHOUT knowledge
of the musical grid. This module produces raw evidence; interpreting it is
the job of `onsets`, `pitch` and `decoders`.

Three onset channels are produced, and they are independent of one another:

  FLUX     per-band rectified spectral flux (a broadband attack transient)
  DIP      relative amplitude minimum against a local running maximum
           (a re-articulation dips, but rarely to silence)
  NOVELTY  cosine distance between consecutive normalised spectra
           (a re-attack changes the attack spectrum even if the decay repeats)

The historical design collapsed amplitude, pitch and segmentation into one
absolute dBFS threshold. These three channels deliberately do not.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .types import FrameGrid


def robust_normalise(x: np.ndarray) -> np.ndarray:
    """Median/MAD standardisation. Immune to the few frames that dominate."""
    x = np.asarray(x, dtype=np.float64)
    med = float(np.median(x))
    mad = float(np.median(np.abs(x - med)))
    scale = 1.4826 * mad
    if scale < 1e-12:
        scale = float(np.std(x)) or 1.0
    return (x - med) / scale


@dataclass(frozen=True)
class FrameFeatures:
    """Raw per-frame evidence. No musical interpretation whatsoever."""

    grid: FrameGrid
    rms_db: np.ndarray
    flux_z: np.ndarray              # combined band flux, robust z
    band_flux_z: tuple              # per band
    dip_db: np.ndarray              # running max minus current level
    novelty_z: np.ndarray
    magnitude: np.ndarray           # (freq, frame), for the offset model
    frequencies: np.ndarray

    @property
    def times(self) -> np.ndarray:
        return self.grid.times()


def _band_slices(frequencies: np.ndarray, bands):
    slices = []
    for lo, hi in bands:
        idx = np.where((frequencies >= lo) & (frequencies < hi))[0]
        slices.append(idx)
    return slices


def compute_features(y: np.ndarray, sr: int, profile, *,
                     hop_length: int = 256, window_length: int = 2048,
                     start_seconds: float = 0.0) -> FrameFeatures:
    """Frame-domain features. Contains no instrument-specific musical rule:
    every band edge and weight is read from the profile."""
    import librosa

    n_fft = window_length
    S = librosa.stft(y, n_fft=n_fft, hop_length=hop_length, window="hann",
                     center=True, pad_mode="constant")
    magnitude = np.abs(S)
    frequencies = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    frames = magnitude.shape[1]

    grid = FrameGrid(sample_rate=sr, hop_length=hop_length,
                     window_length=n_fft, frame_count=frames,
                     start_seconds=start_seconds)

    # ---- level envelope ------------------------------------------------
    rms = librosa.feature.rms(S=magnitude, frame_length=n_fft,
                              hop_length=hop_length)[0]
    rms_db = 20.0 * np.log10(np.maximum(rms, 1e-9))

    # ---- channel 1: per-band rectified flux ----------------------------
    slices = _band_slices(frequencies, profile.onset_bands_hz)
    band_flux = []
    for idx in slices:
        if idx.size == 0:
            band_flux.append(np.zeros(frames))
            continue
        sub = magnitude[idx]
        diff = np.diff(sub, axis=1, prepend=sub[:, :1])
        band_flux.append(np.sum(np.maximum(diff, 0.0), axis=0))
    band_flux = np.array(band_flux)
    band_flux_z = np.array([robust_normalise(row) for row in band_flux])
    weights = np.asarray(profile.onset_band_weights, dtype=np.float64)
    flux_z = (band_flux_z * weights[:, None]).sum(axis=0)

    # ---- channel 2: relative local amplitude dip -----------------------
    # Relative to a local running maximum, so it is scale-free and does not
    # depend on an absolute dBFS threshold.
    lookback = max(4, int(round(0.35 * sr / hop_length)))
    pad = np.pad(rms_db, (lookback - 1, 0), mode="edge")
    view = np.lib.stride_tricks.sliding_window_view(pad, lookback)
    running_max = view.max(axis=1)
    dip_db = np.maximum(running_max - rms_db, 0.0)

    # ---- channel 3: spectral novelty -----------------------------------
    norm = magnitude / (np.linalg.norm(magnitude, axis=0, keepdims=True)
                        + 1e-12)
    dot = np.sum(norm[:, :-1] * norm[:, 1:], axis=0)
    novelty = np.concatenate([[0.0], 1.0 - np.clip(dot, -1.0, 1.0)])
    novelty_z = robust_normalise(novelty)

    return FrameFeatures(grid=grid, rms_db=rms_db, flux_z=flux_z,
                         band_flux_z=tuple(band_flux_z), dip_db=dip_db,
                         novelty_z=novelty_z, magnitude=magnitude,
                         frequencies=frequencies)
