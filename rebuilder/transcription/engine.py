"""Generic monophonic transcription engine.

Assembles the independent evidence channels into NoteObservations:

    FRAME FEATURES
      -> ONSET EVIDENCE   (features only; never reads pitch)
      -> PITCH EVIDENCE   (audio only; never reads onsets)
      -> NOTE STATE DECODING (pitch only)
      -> BOUNDARY UNION   (pitch-span boundaries  U  onset candidates)
      -> OFFSET ESTIMATION (per note, own model)
      -> NOTE OBSERVATIONS

The boundary union is where same-pitch rearticulation becomes possible. The
decoder can only change state when the pitch changes or voicing stops, so an
attack inside a constant-pitch run is invisible to it. The onset channel sees
exactly that attack and has never looked at pitch. Their union splits the run
into two notes of the same pitch.

The musical grid may adjust CONFIDENCE only. It can never create, remove or
move an onset; `grid_confidence_adjustments` records how many were touched.
"""
from __future__ import annotations

import numpy as np

from .decoders.note_hmm import decode_note_spans, decoder_description
from .features import compute_features
from .offsets import DESCRIPTION as OFFSET_DESCRIPTION
from .offsets import estimate_offset
from .onsets import detect_onsets, silent_intervals
from .pitch import hz_to_midi_float, METHODS, estimate_pitch
from .types import (
    ConfidenceBundle,
    NoteObservation,
    OnsetObservation,
    PitchObservation,
    TranscriptionResult,
)

OVERALL_FORMULA = (
    "overall = clip(0.40*pitch + 0.35*onset + 0.25*offset, 0, 1), with any "
    "missing component omitted and the weights renormalised. The rearticulation "
    "confidence is NOT folded in: it answers a different question (was this a "
    "new attack?) than note existence."
)

GRID_RULE = (
    "A musical grid may only ADJUST onset confidence: an attack within "
    "grid_match_radius of a grid slot has its onset_confidence multiplied by "
    "(1 + grid_confidence_boost). No grid may create, remove or move an "
    "attack. Proven by GRID_SCRAMBLED_CONTROL."
)


def _rearticulation_confidence(onset: OnsetObservation) -> float:
    """How well the onset evidence supports a NEW attack rather than a
    continuation of a held note."""
    channels = set(onset.channels)
    support = 0.0
    support += 0.45 if "attack_flux" in channels else 0.0
    support += 0.35 if "relative_dip" in channels else 0.0
    support += 0.20 if "spectral_novelty" in channels else 0.0
    return float(np.clip(0.5 * support + 0.5 * onset.onset_confidence,
                         0.0, 1.0))


def _apply_grid_confidence(onsets, grid_positions, profile, *,
                           radius_seconds: float, boost: float):
    """Confidence-only grid prior. Returns (onsets, n_adjusted)."""
    if not grid_positions:
        return list(onsets), 0
    grid = np.asarray(sorted(grid_positions), dtype=np.float64)
    out = []
    adjusted = 0
    for onset in onsets:
        distance = float(np.min(np.abs(grid - onset.onset_seconds)))
        if distance <= radius_seconds:
            factor = 1.0 + boost * (1.0 - distance / radius_seconds)
            onset = OnsetObservation(
                onset_seconds=onset.onset_seconds,
                frame_index=onset.frame_index,
                onset_confidence=float(np.clip(onset.onset_confidence
                                                 * factor, 0.0, 1.0)),
                evidence=onset.evidence, channels=onset.channels,
                rearticulation_detected=onset.rearticulation_detected,
                rearticulation_confidence=onset.rearticulation_confidence,
                provenance=onset.provenance
                + "+GRID_CONFIDENCE_PRIOR_ONLY")
            adjusted += 1
        out.append(onset)
    return out, adjusted


def transcribe_monophonic(y: np.ndarray, sr: int, profile, *,
                          start_seconds: float = 0.0,
                          hop_length: int = 256, window_length: int = 2048,
                          grid_positions=(), grid_match_radius: float = 0.05,
                          grid_confidence_boost: float = 0.10) -> TranscriptionResult:
    """Transcribe one monophonic passage into NoteObservations.

    Everything is measured in audio seconds. No musical time, no notation and
    no score object is produced here.
    """
    features = compute_features(y, sr, profile, hop_length=hop_length,
                                window_length=window_length,
                                start_seconds=start_seconds)

    # ---- independent channel 1: pitch --------------------------------
    pitch_frames = estimate_pitch(y, sr, profile, grid=features.grid,
                                  magnitude=features.magnitude)
    spans, path, pitches = decode_note_spans(pitch_frames, profile)

    # ---- independent channel 2: onsets (never saw the pitch) ---------
    raw_onsets = detect_onsets(features, profile)
    onsets, grid_adjustments = _apply_grid_confidence(
        raw_onsets, grid_positions, profile,
        radius_seconds=grid_match_radius, boost=grid_confidence_boost)

    # ---- BOUNDARY UNION ----------------------------------------------
    times = features.grid.times()
    min_sep = profile.rearticulation_min_duration_seconds
    pieces = []
    for span in spans:
        if span.midi is None:
            continue
        if span.length_frames < profile.min_note_frames:
            continue
        pieces.append({"start_frame": span.start_frame,
                       "end_frame": span.end_frame, "midi": span.midi,
                       "reason": "PITCH_STATE_RUN"})

    # An onset strictly INSIDE a pitch run is a same-pitch rearticulation.
    # Onsets that coincide with a run start are already boundaries.
    # A rearticulation additionally requires corroboration from the
    # channels the profile says must accompany a re-excitation of
    # the source: an event with no amplitude dip and no
    # attack-spectrum change did not re-excite the source again, it is
    # a transient of some other origin. It stays in the onset
    # evidence either way.
    reattack_candidates = []
    last_frame = len(times) - 1
    for onset in onsets:
        frame = onset.frame_index
        owner = next((p for p in pieces
                      if p["start_frame"] <= frame < p["end_frame"]), None)
        if owner is None or frame == owner["start_frame"]:
            continue
        if times[frame] - times[owner["start_frame"]] < min_sep:
            continue
        # end_frame is exclusive, so the last sounding frame is end_frame-1.
        owner_end_time = times[min(owner["end_frame"], last_frame)]
        if owner_end_time - times[frame] < min_sep:
            continue
        if profile.rearticulation_requires and not (
                set(profile.rearticulation_requires)
                <= set(onset.channels)):
            reattack_candidates.append(onset)
            continue
        old_end = owner["end_frame"]
        owner["end_frame"] = frame
        pieces.append({"start_frame": frame, "end_frame": old_end,
                       "midi": owner["midi"], "reason": "SAME_PITCH_REATTACK",
                       "split_from_frame": owner["start_frame"]})
    pieces.sort(key=lambda p: p["start_frame"])

    silences = silent_intervals(features, profile)

    # ---- OFFSET ESTIMATION per note ----------------------------------
    ext_frames = int(round(profile.offset_search_extension_seconds
                           / features.grid.hop_seconds))
    notes = []
    for index, piece in enumerate(pieces):
        start_frame = piece["start_frame"]
        end_frame = piece["end_frame"]
        window = pitch_frames[start_frame:end_frame]
        voiced = [f for f in window if f.voiced]
        f0_values = [f.f0_hz for f in voiced if f.f0_hz is not None]
        f0_median = float(np.median(f0_values)) if f0_values else None
        confs = [f.pitch_confidence for f in voiced
                 if f.pitch_confidence is not None]
        pitch_confidence = (float(np.mean(confs)) if confs else None)
        frame = min(max(start_frame, 0), features.grid.frame_count - 1)

        lead = next((o for o in onsets
                     if abs(o.frame_index - start_frame) <= 1), None)
        if lead is None:
            # The note exists on pitch evidence; no attack was measured
            # at its start, so the onset component is unmeasured, not zero.
            onset_seconds = float(times[frame])
            onset_confidence = None
            evidence = {}
            channels = ()
            was_rearticulation = False
            reart_conf = None
        else:
            onset_seconds = lead.onset_seconds
            onset_confidence = lead.onset_confidence
            evidence = lead.evidence
            channels = lead.channels
            was_rearticulation = piece["reason"] == "SAME_PITCH_REATTACK"
            reart_conf = (_rearticulation_confidence(lead)
                          if was_rearticulation else None)

        onset_obs = OnsetObservation(
            onset_seconds=onset_seconds, frame_index=int(start_frame),
            onset_confidence=onset_confidence, evidence=evidence,
            channels=channels,
            rearticulation_detected=was_rearticulation,
            rearticulation_confidence=reart_conf)

        next_start = (pieces[index + 1]["start_frame"]
                      if index + 1 < len(pieces) else end_frame)
        search_end = min(next_start + ext_frames, features.grid.frame_count)
        silence_start = next((s[0] for s in silences
                              if onset_seconds < s[0]
                              <= onset_seconds + 2.0), None)
        offset_obs = estimate_offset(
            features, profile, start_frame=start_frame,
            search_end=max(search_end, start_frame + 1), f0_hz=f0_median,
            silence_start=silence_start)

        midi_float = float(hz_to_midi_float(f0_median)) if f0_median else None
        pitch_obs = PitchObservation(
            frame_index=int(start_frame),
            time_seconds=float(times[frame]),
            f0_hz=f0_median, midi_float=midi_float, midi=piece["midi"],
            pitch_confidence=pitch_confidence, alternatives=(),
            octave_ambiguity=None, voiced=bool(voiced),
            voicing_probability=(float(np.mean(
                [f.voicing_probability for f in voiced
                 if f.voicing_probability is not None]))
                if any(f.voicing_probability is not None for f in voiced)
                else None))

        components = [("pitch", pitch_confidence, 0.40),
                      ("onset", onset_confidence, 0.35),
                      ("offset", offset_obs.offset_confidence, 0.25)]
        present = [(v, w) for _, v, w in components if v is not None]
        if present:
            total_w = sum(w for _, w in present)
            overall = sum(v * w for v, w in present) / total_w
        else:
            overall = None
        bundle = ConfidenceBundle(
            pitch=pitch_confidence, onset=onset_confidence,
            offset=offset_obs.offset_confidence,
            rearticulation=reart_conf,
            overall=(float(overall) if overall is not None else None),
            formula=OVERALL_FORMULA)

        notes.append(NoteObservation(
            note_id=f"N{index:03d}", onset=onset_obs, pitch=pitch_obs,
            offset=offset_obs,
            sounding_seconds=max(0.0, offset_obs.offset_seconds
                                 - onset_seconds),
            confidence=bundle,
            split_from=("SAME_PITCH_REATTACK" if was_rearticulation
                        else None)))

    return TranscriptionResult(
        profile_id=profile.profile_id, grid=features.grid, notes=tuple(notes),
        onsets=tuple(onsets), pitch_frames=tuple(pitch_frames),
        pitch_method=profile.pitch_method,
        pitch_selection_evidence={k: {"role": v["role"],
                                      "available": v["available"],
                                      "reasons": v["reasons"]}
                                  for k, v in METHODS.items()},
        onset_method=("three independent audio channels: per-band rectified "
                      "spectral flux, relative local amplitude dip, spectral "
                      "novelty. Never reads pitch."),
        offset_method=OFFSET_DESCRIPTION,
        decoder=decoder_description(),
        grid_confidence_adjustments=grid_adjustments,
        notes_before_grid=tuple(notes),
        reattack_candidates=tuple(reattack_candidates),
    )
