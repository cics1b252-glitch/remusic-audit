"""Declarative instrument profiles.

A profile is DATA. It configures the generic engine and contains no
algorithm: no thresholds derived from a passage, no expected pitches, no
expected counts, no fixture-specific values.

The generic engine reads these fields. It does not know what instrument it
is transcribing.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class InstrumentProfile:
    """Configuration for the generic monophonic transcription engine."""

    profile_id: str
    family: str
    label: str

    # ---- pitch evidence -------------------------------------------------
    f0_min_midi: int = 28
    f0_max_midi: int = 64
    pitch_method: str = "pyin"
    pitch_frame_length: int = 2048
    pitch_octave_tolerance_semitones: float = 0.5
    pitch_alternative_tolerance_semitones: float = 0.45
    pitch_semitone_sigma: float = 0.30
    octave_ambiguity_db: float = 12.0
    min_voicing_probability: float = 0.55

    # ---- register prior (a CONFIDENCE prior only) --------------------
    register_prior_midi: tuple = ()
    register_prior_strength: float = 0.10

    # ---- onset evidence channels (weights only) ------------------------
    onset_bands_hz: tuple = ((0.0, 200.0), (200.0, 400.0), (400.0, 800.0),
                             (800.0, 1600.0), (1600.0, 3200.0),
                             (3200.0, 8000.0))
    onset_band_weights: tuple = (0.15, 0.15, 0.20, 0.20, 0.15, 0.15)
    channel_weights: tuple = (0.50, 0.35, 0.15)   # flux, dip, novelty
    onset_z_threshold: float = 3.0
    dip_threshold_db: float = 4.5
    novelty_z_threshold: float = 2.5
    min_onset_separation_seconds: float = 0.045

    # ---- offset / release model ----------------------------------------
    harmonic_count: int = 5
    release_drop_db: float = 12.0
    release_min_hold_seconds: float = 0.035
    offset_confidence_floor: float = 0.15
    offset_search_extension_seconds: float = 0.30

    # ---- note state decoding ------------------------------------------
    min_note_frames: int = 3
    silence_frames_to_close: int = 4
    transition_silence_self: float = 0.98
    transition_pitch_self: float = 0.95
    transition_pitch_to_silence: float = 0.03

    # ---- rearticulation ------------------------------------------------
    rearticulation_min_consecutive: int = 1
    rearticulation_min_duration_seconds: float = 0.040
    rearticulation_split_enabled: bool = True
    # Channels that may corroborate a SAME-PITCH rearticulation.
    # Empty (the generic default) lets any qualifying onset split a
    # pitch run. An instrument profile declares which channels
    # physically must accompany a re-excitation of its source.
    rearticulation_requires: tuple = ()

    def __post_init__(self):
        if not (0 <= self.f0_min_midi < self.f0_max_midi):
            raise ValueError("invalid F0 range")
        if len(self.onset_band_weights) != len(self.onset_bands_hz):
            raise ValueError("onset band weights must match onset bands")
        if len(self.channel_weights) != 3:
            raise ValueError("channel_weights must be (flux, dip, novelty)")
        if not (0.0 < self.transition_pitch_self
                + self.transition_pitch_to_silence < 1.0):
            raise ValueError("invalid pitch-state transition probabilities")
        if not (0.0 < self.transition_silence_self < 1.0):
            raise ValueError("invalid silence-state transition probability")
        known = {"attack_flux", "relative_dip", "spectral_novelty"}
        for channel in self.rearticulation_requires:
            if channel not in known:
                raise ValueError(f"unknown onset channel {channel!r}")

    def describe(self) -> dict:
        return {
            "profile_id": self.profile_id,
            "family": self.family,
            "label": self.label,
            "f0_search_midi": [self.f0_min_midi, self.f0_max_midi],
            "pitch_method": self.pitch_method,
            "register_prior_midi": list(self.register_prior_midi),
            "onset_bands_hz": [list(b) for b in self.onset_bands_hz],
            "onset_band_weights": list(self.onset_band_weights),
            "channel_weights": list(self.channel_weights),
            "thresholds": {
                "onset_z": self.onset_z_threshold,
                "dip_db": self.dip_threshold_db,
                "novelty_z": self.novelty_z_threshold,
                "release_drop_db": self.release_drop_db,
            },
            "transitions": {
                "silence_self": self.transition_silence_self,
                "pitch_self": self.transition_pitch_self,
                "pitch_to_silence": self.transition_pitch_to_silence,
            },
            "contains_algorithm": False,
        }
