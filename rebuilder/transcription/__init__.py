"""Generic monophonic transcription infrastructure.

NO INSTRUMENT-SPECIFIC MUSICAL RULE MAY LIVE IN THIS PACKAGE.
Instrument knowledge lives only in `transcription.profiles`, which is
declarative data consumed by the generic engine.

Pipeline (attack detection and pitch detection are INDEPENDENT
channels and must never be fused into one threshold):

    AUDIO
      -> FRAME FEATURES          features.py
      -> ONSET EVIDENCE          onsets.py      (never reads pitch)
      -> PITCH EVIDENCE          pitch.py       (never reads onsets)
      -> NOTE STATE DECODING     decoders/note_hmm.py
      -> BOUNDARY UNION          engine.py
      -> OFFSET ESTIMATION       offsets.py     (never reads the next note)
      -> NOTE OBSERVATIONS       types.py

The musical grid may influence CONFIDENCE only. It may never create,
remove or move an onset. `m3_2_phase1` proves this with a
scrambled-grid control.
"""
from .engine import transcribe_monophonic  # noqa: F401
from .types import (  # noqa: F401
    ConfidenceBundle,
    NoteObservation,
    OffsetObservation,
    OnsetObservation,
    PitchObservation,
    TranscriptionResult,
)
