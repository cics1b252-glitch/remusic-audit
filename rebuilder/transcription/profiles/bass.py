"""Declarative BASS transcription profile.

DATA ONLY. This module contains no algorithm, no threshold derived from a
passage, no expected pitch sequence and no expected note count. It configures
the generic engine in `transcription.engine`.

Every value below is a property of how a bass is built and played, not of any
particular recording:

  f0 range        - an electric/upright bass sounds roughly E1..E4
  register prior  - where a bass part usually sits; a CONFIDENCE prior only,
                    never a filter. A note outside it is still transcribed.
  band weights    - a plucked attack is broadband but its weight sits in the
                    low-mid where the string energy is; upper bands carry the
                    transient noise and help separate an attack from a held
                    note.
  release model   - a bass note rings and then releases; the sounding end is
                    where its own harmonic energy falls `release_drop_db`
                    below its own peak, measured relative to the note.
  octave prior    - a fundamental near 41-50 Hz is easily confused with its
                    own second harmonic, so octave decisions must carry an
                    explicit ambiguity rather than resolving silently.
  rearticulation  - re-plucking a string necessarily (a) interrupts the
                    amplitude envelope between the release and the new
                    attack, and (b) changes the spectrum of the attack
                    itself. A transient with neither an amplitude dip
                    nor an attack-spectrum change did not re-excite the
                    string, so it may not assert a same-pitch
                    rearticulation. Such events remain in the onset
                    evidence; they simply do not split a held note.
"""
from __future__ import annotations

from . import InstrumentProfile

BASS = InstrumentProfile(
    profile_id="bass-0.1",
    family="PLUCKED",
    label="bass",

    # ------------------------------------------------------------- pitch
    f0_min_midi=28,               # E1 ~ 41.2 Hz
    f0_max_midi=64,               # E4 ~ 329.6 Hz
    pitch_method="pyin",
    # 4096 samples = 92.9 ms = 3.8 periods at E1 (41.2 Hz): pyin
    # needs at least two periods of fmin inside the frame.
    pitch_frame_length=4096,
    pitch_octave_tolerance_semitones=0.5,
    pitch_alternative_tolerance_semitones=0.45,
    pitch_semitone_sigma=0.30,
    octave_ambiguity_db=12.0,
    min_voicing_probability=0.55,

    # --------------------------------------------------- register prior
    register_prior_midi=(28, 48),  # E1..C3, observed bass tessitura
    register_prior_strength=0.10,

    # ------------------------------------------------------------ onset
    onset_bands_hz=((0.0, 200.0), (200.0, 400.0), (400.0, 800.0),
                    (800.0, 1600.0), (1600.0, 3200.0), (3200.0, 8000.0)),
    onset_band_weights=(0.10, 0.15, 0.20, 0.22, 0.18, 0.15),
    channel_weights=(0.50, 0.35, 0.15),   # flux, relative dip, novelty
    onset_z_threshold=3.0,
    dip_threshold_db=4.5,
    novelty_z_threshold=2.5,
    min_onset_separation_seconds=0.045,

    # ----------------------------------------------------------- offset
    harmonic_count=5,
    release_drop_db=12.0,
    release_min_hold_seconds=0.035,
    offset_confidence_floor=0.15,
    offset_search_extension_seconds=0.30,

    # ---------------------------------------------------------- decoding
    min_note_frames=3,
    silence_frames_to_close=4,
    transition_silence_self=0.98,
    transition_pitch_self=0.95,
    transition_pitch_to_silence=0.03,

    # ------------------------------------------------- rearticulation
    rearticulation_min_consecutive=1,
    rearticulation_min_duration_seconds=0.040,
    rearticulation_split_enabled=True,
    rearticulation_requires=("relative_dip", "spectral_novelty"),
)

PROFILES = {"bass": BASS}


def get(profile_id: str) -> InstrumentProfile:
    try:
        return PROFILES[profile_id]
    except KeyError:
        raise KeyError(f"unknown transcription profile {profile_id!r}") from None
