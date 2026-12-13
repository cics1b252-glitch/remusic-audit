"""Observation types for generic monophonic transcription.

These are MEASUREMENTS. Nothing here is quantised into musical time, and
nothing here is notation. A musical grid never appears in this module: the
grid may later influence confidence, but a measurement must exist before any
musical interpretation is considered at all.

Confidence is kept per component (pitch / onset / offset / rearticulation).
No single fused number stands in for them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# Evidence classes, matching the project's established vocabulary.
EVIDENCE_TYPES = ("OBSERVED", "INFERRED", "UNCERTAIN")


@dataclass(frozen=True)
class ConfidenceBundle:
    """Component confidences. Each is produced by a different mechanism.

    `overall` is a documented derived value, never a substitute for the
    components. These are NOT calibrated probabilities; they are detector
    self-assessments on a 0..1 scale, and that is stated everywhere they
    are reported.
    """

    pitch: float | None = None
    onset: float | None = None
    offset: float | None = None
    rearticulation: float | None = None
    overall: float | None = None
    formula: str = ""
    calibration: str = ("NOT_CALIBRATED - a detector self-assessment on a 0..1 "
                        "scale, not a probability that the note is correct")

    def to_dict(self) -> dict:
        return {"pitch": self.pitch, "onset": self.onset,
                "offset": self.offset, "rearticulation": self.rearticulation,
                "overall": self.overall, "formula": self.formula,
                "calibration": self.calibration}


@dataclass(frozen=True)
class FrameGrid:
    """Frame timing for one analysis window. Purely physical, not musical."""

    sample_rate: int
    hop_length: int
    window_length: int
    frame_count: int
    start_seconds: float

    @property
    def hop_seconds(self) -> float:
        return self.hop_length / self.sample_rate

    def times(self):
        import numpy as np
        return (self.start_seconds
                + np.arange(self.frame_count) * self.hop_seconds)


@dataclass(frozen=True)
class OnsetObservation:
    """One proposed attack. Independent of pitch and of the musical grid."""

    onset_seconds: float
    frame_index: int
    onset_confidence: float
    evidence: dict                      # per-channel strength
    channels: tuple                     # which independent channels fired
    rearticulation_detected: bool = False
    rearticulation_confidence: float | None = None
    provenance: str = "ONSET_EVIDENCE_FROM_AUDIO"

    def to_dict(self) -> dict:
        return {"onset_seconds": round(self.onset_seconds, 6),
                "frame_index": self.frame_index,
                "onset_confidence": round(self.onset_confidence, 4),
                "evidence": {k: round(float(v), 4)
                             for k, v in sorted(self.evidence.items())},
                "channels": list(self.channels),
                "rearticulation_detected": self.rearticulation_detected,
                "rearticulation_confidence": (
                    None if self.rearticulation_confidence is None
                    else round(self.rearticulation_confidence, 4)),
                "provenance": self.provenance}


@dataclass(frozen=True)
class PitchObservation:
    """One frame's pitch evidence. Independent of onsets."""

    frame_index: int
    time_seconds: float
    f0_hz: float | None
    midi_float: float | None
    midi: int | None
    pitch_confidence: float | None
    alternatives: tuple = ()             # ((midi, confidence), ...)
    octave_ambiguity: str | None = None
    voiced: bool = False
    voicing_probability: float | None = None   # raw method output

    def to_dict(self) -> dict:
        return {"frame_index": self.frame_index,
                "time_seconds": round(self.time_seconds, 6),
                "f0_hz": None if self.f0_hz is None else round(self.f0_hz, 4),
                "midi_float": (None if self.midi_float is None
                               else round(self.midi_float, 4)),
                "midi": self.midi,
                "pitch_confidence": (None if self.pitch_confidence is None
                                     else round(self.pitch_confidence, 4)),
                "alternatives": [{"midi": m, "confidence": round(c, 4)}
                                 for m, c in self.alternatives],
                "octave_ambiguity": self.octave_ambiguity,
                "voiced": self.voiced,
                "voicing_probability": self.voicing_probability}


@dataclass(frozen=True)
class OffsetObservation:
    """Estimated sounding/release end, with its own confidence.

    This is NOT the next onset and NOT an absolute silence threshold. It is
    the point at which the note's own harmonic energy has released.
    """

    offset_seconds: float
    frame_index: int
    offset_confidence: float
    release_drop_db: float
    bounded_by_silence: bool
    provenance: str = "RELEASE_MODEL_FROM_AUDIO"

    def to_dict(self) -> dict:
        return {"offset_seconds": round(self.offset_seconds, 6),
                "frame_index": self.frame_index,
                "offset_confidence": round(self.offset_confidence, 4),
                "release_drop_db": round(self.release_drop_db, 3),
                "bounded_by_silence": self.bounded_by_silence,
                "provenance": self.provenance}


@dataclass(frozen=True)
class NoteObservation:
    """One transcribed note, entirely in measured (audio) time.

    No grid position, no notated duration, no notation of any kind.
    """

    note_id: str
    onset: OnsetObservation
    pitch: PitchObservation
    offset: OffsetObservation
    sounding_seconds: float
    confidence: ConfidenceBundle
    split_from: str | None = None       # set when a rearticulation split a run
    articulation: None = None           # NEVER asserted by transcription
    technique: None = None              # NEVER asserted by transcription
    provenance: str = "AUDIO_DERIVED_NOTE_OBSERVATION"

    @property
    def midi(self):
        return self.pitch.midi

    def to_dict(self) -> dict:
        return {
            "note_id": self.note_id,
            "onset_seconds": round(self.onset.onset_seconds, 6),
            "onset_confidence": round(self.onset.onset_confidence, 4),
            "onset_evidence": self.onset.to_dict(),
            "f0_hz": (None if self.pitch.f0_hz is None
                       else round(self.pitch.f0_hz, 4)),
            "midi": self.pitch.midi,
            "midi_float": (None if self.pitch.midi_float is None
                           else round(self.pitch.midi_float, 4)),
            "pitch_confidence": self.pitch.pitch_confidence,
            "pitch_alternatives": [{"midi": m, "confidence": round(c, 4)}
                                   for m, c in self.pitch.alternatives],
            "octave_ambiguity": self.pitch.octave_ambiguity,
            "offset_seconds": round(self.offset.offset_seconds, 6),
            "offset_confidence": round(self.offset.offset_confidence, 4),
            "sounding_seconds": round(self.sounding_seconds, 6),
            "rearticulation_detected": self.onset.rearticulation_detected,
            "rearticulation_confidence": self.onset.rearticulation_confidence,
            "confidence": self.confidence.to_dict(),
            "split_from": self.split_from,
            "articulation": self.articulation,
            "technique": self.technique,
            "provenance": self.provenance,
        }


@dataclass(frozen=True)
class TranscriptionResult:
    """Everything one pass produced, plus the evidence behind it."""

    profile_id: str
    grid: FrameGrid
    notes: tuple
    onsets: tuple
    pitch_frames: tuple
    pitch_method: str
    onset_method: str
    offset_method: str
    decoder: str
    pitch_selection_evidence: dict = field(default_factory=dict)
    grid_confidence_adjustments: int = 0
    notes_before_grid: tuple = ()
    reattack_candidates: tuple = ()

    def to_dict(self) -> dict:
        return {
            "profile_id": self.profile_id,
            "frame_grid": {"sample_rate": self.grid.sample_rate,
                           "hop_length": self.grid.hop_length,
                           "window_length": self.grid.window_length,
                           "hop_seconds": round(self.grid.hop_seconds, 6),
                           "start_seconds": self.grid.start_seconds},
            "pitch_method": self.pitch_method,
            "pitch_selection_evidence": self.pitch_selection_evidence,
            "onset_method": self.onset_method,
            "offset_method": self.offset_method,
            "decoder": self.decoder,
            "grid_confidence_adjustments": self.grid_confidence_adjustments,
            "onsets": [o.to_dict() for o in self.onsets],
            "notes": [n.to_dict() for n in self.notes],
        }
