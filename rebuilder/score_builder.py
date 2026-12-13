"""Build a canonical SCORE-0.1 from existing validated evidence artifacts.

M3.1. This module performs NO new inference. Every score object is a
representation of something already measured and recorded in
`analysis/*.json`. Where evidence is absent the score records the absence
instead of inventing a value.

Information-preservation rule:
    SCORE EVIDENCE PRECEDES PERFORMANCE ABSTRACTION.
Pattern ids and behaviour families appear only as annotations pointing back
at their source artifact. They never stand in for an observed event.

No audio I/O. No renderer vocabulary.
"""
from __future__ import annotations

import hashlib
import json
import statistics
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from .score_model import (
    DynamicEvent,
    Evidence,
    InstrumentPart,
    LandmarkEvent,
    MapSpan,
    MusicalScore,
    NoteEvent,
    PercussionEvent,
    Pitch,
    ReferenceTime,
    RestEvent,
    EventDuration,
    Voice,
)
from .score_time import (
    DIVISIONS_PER_QUARTER,
    DIVISIONS_PER_SIXTEENTH,
    MeterSegment,
    MusicalPosition,
    ScoreClock,
    TempoSegment,
    notate_duration,
    legal_fill,
    split_into_legal_notes,
)

CHORD_ARTIFACT = "timed_chord_events.json"
DRUM_ARTIFACT = "drum_performance.json"
BASS_ARTIFACT = "bass_performance_observations.json"
EAB_ARTIFACT = "enriched_arrangement_blueprint.json"
REPORT_ARTIFACT = "analysis_report.json"
MANIFEST_ARTIFACT = "source_manifest.json"

FIFTHS = {"C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6,
          "C#": 7, "F": -1, "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5,
          "Gb": -6, "Cb": -7}

# Unpitched notation positions. MusicXML restricts unpitched display steps to
# A3..G5, so a three-line kit needs this conventional assignment.
PERCUSSION_DISPLAY = {
    "kick": {"display_step": "F", "display_octave": 4, "midi_unpitched": 36},
    "snare": {"display_step": "C", "display_octave": 5, "midi_unpitched": 38},
    "hat": {"display_step": "G", "display_octave": 5, "midi_unpitched": 42},
}

STEP_PITCH_CLASS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
NOTE_DRUM_REASON = (
    "drum_performance.json:method records band-limited ONSET detection only; "
    "no offset was measured for any hit, so the sounding duration of this hit "
    "is unknown. The notated value present in the MusicXML export is a fill to "
    "the next hit in the same voice and is NOT an observation.")


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _note_position(bar: int, subdivision_16: int) -> MusicalPosition:
    return MusicalPosition(bar, int(subdivision_16) * DIVISIONS_PER_SIXTEENTH)


def _absolute_divisions(clock: ScoreClock, position: MusicalPosition) -> int:
    return clock.measure_start_divisions(position.bar) + position.divisions


# ----------------------------------------------------------------- metadata

def _metadata(clock, artifacts, song_id, title, excerpt_start, excerpt_end,
              final_measure_divisions, final_measure_observed_divisions):
    return {
        "schema_version": "SCORE-0.1",
        "song_id": song_id,
        "title": title,
        "builder": "rebuilder.score_builder.build_score_from_artifacts",
        "canonical_time_unit": "divisions",
        "divisions_per_quarter": DIVISIONS_PER_QUARTER,
        "excerpt": {
            "start_seconds": excerpt_start,
            "end_seconds": excerpt_end,
            "bars": clock.measures,
            "final_measure_partial": True,
            "declared_final_measure_divisions": final_measure_divisions,
            "observed_final_measure_divisions":
                round(float(final_measure_observed_divisions), 3),
            "observed_final_measure_divisions_exact":
                str(Fraction(final_measure_observed_divisions)),
            "final_measure_deviation_divisions": round(
                final_measure_divisions - float(final_measure_observed_divisions), 3),
        },
        "input_mode": {
            "policy": "MIX_ALONE_MUST_BE_SUPPORTED=YES",
            "this_milestone": (
                "validated with supplied stems, used as OPTIONAL EVIDENCE AND "
                "GROUND TRUTH; no stem is required by the score schema"),
        },
        "information_preservation_rule": (
            "SCORE EVIDENCE PRECEDES PERFORMANCE ABSTRACTION - observed events "
            "are preserved; patterns, groove families and behaviour families may "
            "annotate the score but never replace an observed event sequence"),
        "phrase_map_status": (
            "NO_EVIDENCE - the repository contains no phrase segmentation; the "
            "phrase map is present and empty rather than invented"),
        "articulation_and_technique_policy": (
            "no articulation and no technique is asserted anywhere in this "
            "score: the source evidence explicitly declines to claim them "
            "(bass_performance_observations.json:articulation."
            "explicitly_not_claimed)"),
        "duration_authority": (
            "musical time is authoritative; reference absolute seconds are "
            "carried on every event as a non-authoritative anchor"),
        "evidence_artifacts": artifacts,
        "known_gaps": [
            "no guitar, piano, strings, brass, woodwind or vocal part: no "
            "analysis module and no transcription evidence exists for them",
            "no phrase segmentation evidence",
            "no percussion hit durations measured (onset detection only)",
            "no notated dynamics: observed levels exist but a dBFS-to-mark "
            "calibration does not",
            "section types are UNKNOWN in the source evidence",
            "no grace note, tuplet or repeat evidence in this excerpt; ties "
            "appear only where an observed note region crosses a barline",
        ],
    }


# ------------------------------------------------------------------ maps

def _harmonic_map(harmony, chord_events, clock, origin_seconds):
    """Bar-anchored harmonic spans.

    `harmony` is the bar-anchored form of the M1.2 chord events. The two are
    checked to be the same reading list before anything is written, so the
    score can never quietly diverge from the canonical harmonic evidence.
    """
    if len(harmony) != len(chord_events):
        raise ValueError(f"harmonic evidence mismatch: {len(harmony)} "
                         f"bar-anchored entries vs {len(chord_events)} timed "
                         f"chord events")
    spans = []
    bar_anchored = all(int(h["bar"]) == i + 1 and int(h["beat"]) == 1
                       for i, h in enumerate(harmony))
    for index, (ev, source) in enumerate(zip(harmony, chord_events)):
        if ev["chord"] != source["chord"] or \
                abs(float(ev["start_sec"]) - float(source["start_sec"])) > 1e-6:
            raise ValueError(f"harmonic evidence diverged at index {index}")
        bar = int(ev["bar"])
        start = MusicalPosition(bar, 0)
        if bar_anchored:
            duration = clock.measure_divisions(bar)
        else:
            beats = Fraction(str(ev.get("duration_beats", 4.0)))
            duration = int(round(float(beats * DIVISIONS_PER_QUARTER)))
        spans.append(MapSpan(
            span_id=f"H{index + 1:03d}",
            start=start,
            duration_divisions=str(duration),
            payload={
                "chord": ev["chord"],
                "function": ev.get("function"),
                "bass_note": ev.get("bass_note"),
                "declared_duration_beats": ev.get("duration_beats"),
                "declared_start_seconds": ev.get("start_sec"),
                "declared_end_seconds": ev.get("end_sec"),
                "source_chord_event_index": source["index"],
            },
            reference_time=ReferenceTime(start_seconds=float(ev["start_sec"]),
                                         end_seconds=float(ev["end_sec"])),
            evidence=Evidence(
                evidence_type=ev["evidence"],
                confidence=ev.get("confidence"),
                provenance=ev["provenance"],
                source_artifact=EAB_ARTIFACT,
                source_record_id=(f"harmony[{index}] = {CHORD_ARTIFACT} "
                                  f"event {source['index']}"),
                alternatives=tuple(ev.get("alternatives") or ()),
                measurements={"chord": ev["chord"],
                              "bass_note": ev.get("bass_note"),
                              "function": ev.get("function"),
                              "declared_duration_beats": ev.get("duration_beats"),
                              "source_event_index": source["index"]},
            )))
    return tuple(spans), bar_anchored


def _structure_map(sections, clock):
    spans = []
    for section in sections:
        start = MusicalPosition(int(section["start_bar"]), 0)
        end_bar = int(section["end_bar"])
        duration = clock.measure_start_divisions(end_bar + 1) - \
            clock.measure_start_divisions(int(section["start_bar"]))
        spans.append(MapSpan(
            span_id=section["id"],
            start=start,
            duration_divisions=str(duration),
            payload={"section_type": section.get("type"),
                     "energy": section.get("energy"),
                     "density": section.get("density"),
                     "transition_in": section.get("transition_in"),
                     "transition_out": section.get("transition_out")},
            evidence=Evidence(
                evidence_type="INFERRED",
                confidence=section.get("confidence"),
                provenance=section["provenance"],
                source_artifact=EAB_ARTIFACT,
                source_record_id=f"structure[{section['id']}]",
                alternatives=(f"section_type {section.get('type')!r} is "
                              f"deliberately unknown in the source evidence",),
                measurements={"declared_start_bar": section["start_bar"],
                              "declared_end_bar": section["end_bar"],
                              "energy": section.get("energy")},
            )))
    return tuple(spans)


def _landmarks(landmarks, clock, origin_seconds):
    out = []
    for index, mark in enumerate(landmarks):
        bar = int(mark["bar"])
        beat = int(mark.get("beat", 1))
        offset = max(0, (beat - 1) * DIVISIONS_PER_QUARTER)
        position = MusicalPosition(bar, offset)
        declared = str(mark.get("importance", "")).lower()
        importance = {"high": "REQUIRED", "medium": "OPTIONAL"}.get(
            declared, "ADVISORY")
        out.append(LandmarkEvent(
            event_id=f"L{index + 1:03d}",
            landmark_type=mark["type"],
            position=position,
            importance=importance,
            identity_required=bool(mark.get("must_resemble_reference", False)),
            instrument=mark.get("instrument"),
            function=mark.get("function", ""),
            reference_time=ReferenceTime(
                start_seconds=clock.position_to_seconds(position)),
            evidence=Evidence(
                evidence_type="INFERRED",
                confidence=mark.get("confidence"),
                provenance=mark["provenance"],
                source_artifact=EAB_ARTIFACT,
                source_record_id=f"landmarks[{index}]",
                alternatives=(f"landmark type {mark['type']!r} inferred from "
                              f"arrangement evidence, not isolated in audio",),
                measurements={"declared_bar": bar, "declared_beat": beat,
                              "declared_importance": declared,
                              "must_resemble_reference":
                                  bool(mark.get("must_resemble_reference"))},
            )))
    return tuple(out)


# ------------------------------------------------------------ drum part

def _drum_part(drum_doc, clock, origin_seconds):
    detected = drum_doc["detected_events"]
    by_voice: dict[str, list] = {}
    for index, ev in enumerate(detected):
        by_voice.setdefault(ev["component"], []).append((index, ev))

    voices = []
    for component in sorted(by_voice):
        rows = sorted(by_voice[component],
                      key=lambda r: (_absolute_divisions(
                          clock, _note_position(int(r[1]["bar"]),
                                                int(r[1]["pos16"]))),
                          int(r[1]["pos16"])))
        placed = []
        for index, ev in rows:
            bar = int(ev["bar"])
            position = _note_position(bar, int(ev["pos16"]))
            grid_seconds = clock.position_to_seconds(position)
            display = PERCUSSION_DISPLAY.get(component, {})
            placed.append(PercussionEvent(
                event_id=f"DRUM-{index + 1:04d}",
                voice_id=f"V_{component.upper()}",
                position=position,
                percussion_role=component.upper(),
                display_step=display.get("display_step"),
                display_octave=display.get("display_octave"),
                duration=EventDuration(
                    basis="OBSERVED_UNKNOWN",
                    unknown_reason=NOTE_DRUM_REASON),
                observed_intensity=ev.get("velocity"),
                intensity_note=("drum_performance.json:limitations - "
                                "velocities are per-component relative, not "
                                "cross-comparable"),
                reference_time=ReferenceTime(
                    start_seconds=round(grid_seconds, 6),
                    deviation_ms=ev.get("deviation_ms")),
                evidence=Evidence(
                    evidence_type="OBSERVED",
                    confidence=ev.get("confidence"),
                    provenance=("band-limited onset detection on the reference "
                                "drum stem; residual median +5.6 ms, std 13.8 ms"),
                    source_artifact=DRUM_ARTIFACT,
                    source_record_id=f"detected_events[{index}]",
                    measurements={"bar": bar, "beat": ev.get("beat"),
                                  "pos16": ev.get("pos16"),
                                  "component": ev.get("component"),
                                  "velocity": ev.get("velocity"),
                                  "deviation_ms": ev.get("deviation_ms")},
                )))

        filled, rests = _fill_and_rest(clock, placed, origin_seconds,
                                       f"V_{component.upper()}", component,
                                       DRUM_ARTIFACT,
                                       "absence of a detected onset in this "
                                       "percussion voice")
        voices.append(Voice(voice_id=f"V_{component.upper()}",
                            role=f"UNPITCHED_{component.upper()}",
                            description=(f"{component} voice reconstructed from "
                                         f"detected onsets"),
                            events=tuple(sorted(
                                filled + rests,
                                key=lambda e: _absolute_divisions(
                                    clock, e.position)))))

    pattern_map = drum_doc.get("bar_pattern_map") or {}
    part = InstrumentPart(
        part_id="P_DRUMS",
        instrument="DRUM_KIT",
        family="PERCUSSION",
        instrument_specificity="AMBIGUOUS",
        source_stem="drums",
        source_artifact=DRUM_ARTIFACT,
        instrument_evidence=Evidence(
            evidence_type="OBSERVED",
            confidence=0.7,
            provenance=("reference drum stem supplied; kit components limited "
                        "to kick/snare/hat by the detection bands"),
            source_artifact=MANIFEST_ARTIFACT,
            source_record_id="sources.drums",
            alternatives=("kit family not isolated: cymbals and toms other "
                          "than those named are outside the measured bands",),
            measurements={"stems_supplied": True,
                          "components_detected": sorted(by_voice)},
        ),
        voices=tuple(voices),
        annotations={
            "detected_event_count": len(detected),
            "source_pattern_reference": {
                "note": ("bar -> drum pattern id as recorded by the source "
                         "artifact; an ANNOTATION only, never a replacement for "
                         "the preserved event sequence above"),
                "map": {str(k): v for k, v in pattern_map.items()},
                "source_artifact": DRUM_ARTIFACT,
            },
            "microtiming_note": drum_doc["grid"].get(
                "microtiming_tolerance_note", ""),
            "detector_limitations": drum_doc.get("limitations", []),
        },
    )
    return part


# ------------------------------------------------------------ bass part

def _bass_part(bass_doc, clock, origin_seconds):
    observation = bass_doc["observation"]
    notes = observation["note_events"]
    proxies = {r["note_id"]: r for r in bass_doc["articulation"]["records"]}

    events: list = []
    cursor = 0
    for note in notes:
        onset = clock.snap_time(origin_seconds + float(note["start_s"]))
        start_abs = _absolute_divisions(clock, onset)
        end_bar, end_offset = clock.seconds_to_offset(
            origin_seconds + float(note["end_s"]))
        end_abs = clock.measure_start_divisions(end_bar) + end_offset
        observed = Fraction(end_abs - start_abs)
        snapped = clock.snap_divisions(observed)
        deviation = snapped - observed
        if start_abs < cursor:
            # Never let two written notes overlap. The trim is recorded rather
            # than silently absorbed.
            shift = cursor - start_abs
            onset = MusicalPosition(onset.bar,
                                    onset.divisions + int(shift))
            snapped = max(DIVISIONS_PER_SIXTEENTH, snapped - int(shift))
            start_abs = cursor
        pieces = notate_duration(clock, onset, snapped)
        step = note["note_name"][0]
        pitch = Pitch(step=step, octave=int(note["note_name"][-1]), alter=0,
                      midi=int(note["midi"]),
                      spelling_source="observed note_name in "
                                      f"{BASS_ARTIFACT}")
        proxy = proxies.get(note["note_id"])
        duration_proxy = None
        if proxy:
            duration_proxy = {
                "proxy": proxy["proxy"],
                "basis": proxy["basis"],
                "confidence": proxy["confidence"],
                "status": ("DURATION_DERIVED_PROXY_ONLY - not an articulation "
                           "and not a technique"),
                "reason": bass_doc["articulation"]["reason"],
            }
        last = len(pieces) - 1
        for piece_index, (position, value) in enumerate(pieces):
            is_continuation = piece_index > 0
            events.append(NoteEvent(
                event_id=f"{note['note_id']}"
                         + (f"-T{piece_index + 1}" if len(pieces) > 1 else ""),
                voice_id="V_BASS",
                position=position,
                pitch=pitch,
                duration=EventDuration(
                    basis="NOTATED_FROM_OBSERVED",
                    notated_divisions=value,
                    observed_divisions=str(observed),
                    observed_seconds=float(note["duration_s"]),
                    quantization_deviation_divisions=float(deviation)),
                tie_start=piece_index < last,
                tie_stop=piece_index > 0,
                duration_proxy=duration_proxy,
                reference_time=ReferenceTime(
                    start_seconds=origin_seconds + float(note["start_s"]),
                    end_seconds=origin_seconds + float(note["end_s"]),
                    deviation_ms=note.get("grid_deviation_ms"),
                    on_grid=note.get("on_grid")),
                evidence=Evidence(
                    evidence_type="OBSERVED",
                    confidence=note.get("confidence"),
                    confidence_band=note.get("confidence_band"),
                    provenance=("harmonic-sum F0 detector over the reference bass "
                                "stem; the event is a SONIC REGION, not a "
                                "detected attack"),
                    source_artifact=BASS_ARTIFACT,
                    source_record_id=f"observation.note_events[{note['note_id']}]",
                    measurements={
                        **{k: note[k] for k in
                           ("bar", "beat_in_bar", "subdivision_16", "midi",
                            "note_name", "pitch_class", "pitch_status",
                            "duration_s", "peak_db", "median_db",
                            "octave_ambiguity")
                           if k in note},
                        "tie_continuation": is_continuation,
                        "tie_segment_index": piece_index,
                        "tie_segment_count": len(pieces),
                        "onset_quantization_deviation_divisions": round(
                            float(deviation) / max(1, len(pieces)), 3),
                    },
                )))
        cursor = start_abs + snapped

    rests = _bass_rests(clock, events, observation, origin_seconds)

    relationships = {r["note_id"]: r for r in bass_doc["harmonic"]["relationships"]}
    if relationships:
        enriched = []
        for event in events:
            rel = relationships.get(event.event_id.split("-T")[0])
            if rel is None:
                enriched.append(event)
                continue
            base = event.evidence
            enriched.append(replace(event, evidence=Evidence(
                evidence_type=base.evidence_type,
                confidence=base.confidence,
                confidence_band=base.confidence_band,
                provenance=base.provenance,
                source_artifact=base.source_artifact,
                source_record_id=base.source_record_id,
                confidence_unquantified_reason=base.confidence_unquantified_reason,
                alternatives=base.alternatives,
                measurements={**base.measurements,
                              "harmonic_relationship": rel.get("relationship"),
                              "harmonic_relationship_justification":
                                  rel.get("justification"),
                              "chord_in_force": rel.get("chord_in_force"),
                              "next_chord": rel.get("next_chord")})))
        events = enriched

    part = InstrumentPart(
        part_id="P_BASS",
        instrument="BASS",
        family="PLUCKED",
        instrument_specificity="UNRESOLVED",
        source_stem="bass",
        source_artifact=BASS_ARTIFACT,
        instrument_evidence=Evidence(
            evidence_type="OBSERVED",
            confidence=0.6,
            provenance=("reference bass stem supplied; the stem role does not "
                        "distinguish electric from upright bass"),
            source_artifact=MANIFEST_ARTIFACT,
            source_record_id="sources.bass",
            alternatives=("electric bass, upright bass and synth bass are all "
                          "consistent with the supplied stem",),
            measurements={"stems_supplied": True,
                          "median_midi": bass_doc["register"]["median_midi"],
                          "observed_range_midi":
                              bass_doc["register"]["observed_range_midi"]},
        ),
        voices=(Voice(voice_id="V_BASS", role="PITCHED_MONOPHONIC",
                      description="single bass voice; polyphony was not "
                                  "evidenced and is not excluded by the schema",
                      events=tuple(sorted(
                          events + rests,
                          key=lambda e: _absolute_divisions(clock, e.position)))),),
        annotations={
            "observed_event_count": observation["observed_event_count"],
            "detector_limitations": observation["limitations"],
            "articulation_explicitly_not_claimed":
                bass_doc["articulation"]["explicitly_not_claimed"],
            "rhythm_note": bass_doc["rhythm"].get("note"),
            "voice_note": bass_doc["voice"].get("note"),
            "abstraction_boundary": (
                "bass_performance_abstraction.json is NOT represented here: it "
                "is performance abstraction and must not stand in for the "
                "preserved event sequence"),
        },
    )
    return part


def _bass_rests(clock, events, observation, origin_seconds):
    """Materialise the complement of the observed note regions as rests.

    A recorded silence region that matches the gap makes the rest OBSERVED;
    any other gap is INFERRED from the complement of observed note regions.
    """
    regions = observation["silence"]["regions"]
    score_end = _absolute_divisions(
        clock, MusicalPosition(clock.measures, clock.lengths[-1]))
    filled = []
    for event in events:
        filled.append((_absolute_divisions(clock, event.position),
                       event.duration.notated_divisions))
    rests = []
    cursor = 0
    index = 0
    for start_abs, length in filled:
        if start_abs > cursor:
            made = _rest_events(clock, cursor, start_abs, regions,
                                origin_seconds, index, "P_BASS", "V_BASS")
            rests += made
            index += len(made)
        cursor = max(cursor, start_abs + length)
    if cursor < score_end:
        rests += _rest_events(clock, cursor, score_end, regions,
                              origin_seconds, index, "P_BASS", "V_BASS")
    return rests


# ------------------------------------------------------- gap materialising

def _matching_silence(regions, origin_seconds, start_seconds, end_seconds):
    """Return the recorded silence region that fully contains this rest.

    Silence regions are recorded relative to the excerpt while the clock speaks
    absolute seconds, so both sides are put on the same origin first. A written
    rest never equals a region exactly, because the rest is the complement of
    the SNAPPED note regions; containment is the sound test.
    """
    tolerance = 5e-3
    for i, region in enumerate(regions):
        region_start = origin_seconds + float(region["start_s"])
        region_end = origin_seconds + float(region["end_s"])
        if region_start - tolerance <= start_seconds and \
                end_seconds <= region_end + tolerance:
            return i, region
    return None, None


def _rest_events(clock, start_abs, end_abs, regions, origin_seconds, index,
                 part_id, voice_id, fallback_reason=None):
    """Emit RestEvents covering [start_abs, end_abs), split at barlines."""
    out = []
    cursor = start_abs
    number = index
    while cursor < end_abs:
        bar = 1
        for candidate in range(1, clock.measures + 1):
            if cursor < clock.measure_start_divisions(candidate + 1):
                bar = candidate
                break
        measure_start = clock.measure_start_divisions(bar)
        position = MusicalPosition(bar, cursor - measure_start)
        available = min(end_abs, clock.measure_start_divisions(bar + 1)
                        if bar < clock.measures else end_abs) - cursor
        pieces = split_into_legal_notes(
            clock, position, int(min(available, end_abs - cursor)))
        for piece_position, length in pieces:
            number += 1
            start_seconds = clock.position_to_seconds(piece_position)
            end_seconds = clock.position_to_seconds(
                clock.advance(piece_position, length))
            hit_index, region = _matching_silence(regions, origin_seconds,
                                                  start_seconds, end_seconds)
            if region is not None:
                evidence = Evidence(
                    evidence_type="OBSERVED",
                    confidence=None,
                    confidence_unquantified_reason=(
                        "the recorded silence region carries no detector "
                        "confidence value; the region itself is a measurement"),
                    provenance=f"measured silence region in {BASS_ARTIFACT}",
                    source_artifact=BASS_ARTIFACT,
                    source_record_id=f"observation.silence.regions[{hit_index}]",
                    measurements={"start_s": region["start_s"],
                                  "end_s": region["end_s"],
                                  "duration_s": region.get("duration_s")})
                reason = "measured silence between observed note regions"
            else:
                evidence = Evidence(
                    evidence_type="INFERRED",
                    confidence=None,
                    confidence_unquantified_reason=(
                        "complement of observed events; no explicit silence "
                        "measurement for this span"),
                    provenance=("derived as the complement of the observed note "
                                "regions in " + BASS_ARTIFACT),
                    source_artifact=BASS_ARTIFACT,
                    source_record_id="observation.silence.regions(complement)",
                    alternatives=("an unmeasured region may contain an onset "
                                   "the detector did not resolve",),
                    measurements={})
                reason = fallback_reason or \
                    "no observed event occupies this span"
            out.append(RestEvent(
                event_id=f"REST-{number:04d}",
                voice_id=voice_id,
                position=piece_position,
                duration=EventDuration(
                    basis="STRUCTURAL" if hit_index is not None
                    else "NOTATED_FROM_OBSERVED",
                    notated_divisions=length,
                    observed_seconds=round(end_seconds - start_seconds, 6)),
                rest_reason=reason,
                reference_time=ReferenceTime(start_seconds=start_seconds,
                                             end_seconds=end_seconds),
                evidence=evidence))
            cursor += length
    return out


def _fill_and_rest(clock, events, origin_seconds, voice_id, component,
                   artifact, absence_reason):
    """Give each percussion hit a fill-to-next export duration and emit rests.

    The fill is an EXPORT_FILL: no sounding duration was measured. It exists
    so the exported notation tiles the measure exactly and is never presented
    as an observation.
    """
    filled = []
    rest_requirements = []
    by_measure: dict[int, list] = {}
    for event in events:
        by_measure.setdefault(event.position.bar, []).append(event)
    for bar in sorted(by_measure):
        rows = sorted(by_measure[bar],
                      key=lambda e: e.position.divisions)
        for i, event in enumerate(rows):
            available = clock.lengths[bar - 1] - event.position.divisions
            if i + 1 < len(rows):
                desired = (rows[i + 1].position.divisions
                           - event.position.divisions)
            else:
                desired = DIVISIONS_PER_SIXTEENTH
            gap = legal_fill(available, desired)
            filled.append(replace(event, export_fill_divisions=gap,
                                  duration=EventDuration(
                                      basis="OBSERVED_UNKNOWN",
                                      unknown_reason=NOTE_DRUM_REASON)))
            rest_requirements.append(
                (_absolute_divisions(clock, event.position),
                 _absolute_divisions(clock, event.position) + gap))
    filled.sort(key=lambda e: e.position.bar * 100000 + e.position.divisions)

    rests = []
    cursor = 0
    index = 0
    score_end = clock.measure_start_divisions(clock.measures) + \
        clock.lengths[-1]
    for start_abs, end_abs in rest_requirements:
        if start_abs > cursor:
            made = _rest_events(clock, cursor, start_abs, (), origin_seconds,
                                index, voice_id, voice_id, absence_reason)
            rests += made
            index += len(made)
        cursor = max(cursor, end_abs)
    if cursor < score_end:
        rests += _rest_events(clock, cursor, score_end, (), origin_seconds,
                              index, voice_id, voice_id, absence_reason)
    for i, rest in enumerate(rests):
        rests[i] = replace(
            rest,
            event_id=f"{voice_id}-REST-{i + 1:04d}",
            evidence=Evidence(
                evidence_type="INFERRED",
                confidence=None,
                confidence_unquantified_reason=(
                    f"absence of a detected onset in {component}; "
                    f"{DRUM_ARTIFACT}:limitations states snare presence is "
                    f"strong evidence while absence is weaker"),
                provenance=("complement of the detected onsets in "
                            f"{DRUM_ARTIFACT} for the {component} voice"),
                source_artifact=DRUM_ARTIFACT,
                source_record_id=f"detected_events(complement:{component})",
                alternatives=("a hit outside the detection band, or a ghost "
                               "note on the snare band, would be missed here",)))
    rests.sort(key=lambda e: e.position.bar * 100000 + e.position.divisions)
    return filled, rests


# ----------------------------------------------------------- dynamic map

def _dynamic_map(clock, drum_part, bass_part, report_doc):
    out: list = []
    for index, region in enumerate(report_doc.get("reduction_regions", [])):
        mixed = region["levels"].get("mixed", {})
        start_seconds = float(region["absolute_seconds"][0])
        position = clock.snap_time(start_seconds)
        out.append(DynamicEvent(
            event_id=f"DYN-M{index + 1:02d}",
            scope="MASTER",
            position=position,
            measured_level=mixed.get("difference_from_excerpt_median_db"),
            unit="dBFS_difference_from_excerpt_median",
            dynamic_mark=None,
            mark_status="NOT_NOTATED",
            derivation=("measured level difference of the mixed reference in "
                        "this span against the excerpt median"),
            reference_time=ReferenceTime(
                start_seconds=float(region["absolute_seconds"][0]),
                end_seconds=float(region["absolute_seconds"][1])),
            evidence=Evidence(
                evidence_type="OBSERVED",
                confidence=None,
                confidence_unquantified_reason=(
                    "the source region carries measured levels but no detector "
                    "confidence for the region itself"),
                provenance=("M1.1 energy reduction measured on the reference "
                            "stems; musical cause vs separation artefact is "
                            "unresolved"),
                source_artifact=REPORT_ARTIFACT,
                source_record_id=f"reduction_regions[{index}]",
                alternatives=("the reduction may be a musical drop-out or a "
                               "separation artefact; the source says "
                               "unresolved",),
                measurements=region["levels"])))

    for bar in sorted({e.position.bar for e in drum_part.events
                       if e.kind == "PERCUSSION"}):
        hits = [e for e in drum_part.events
                if e.kind == "PERCUSSION" and e.position.bar == bar]
        per_component = {}
        for hit in hits:
            per_component.setdefault(hit.percussion_role.lower(), []).append(
                hit.observed_intensity)
        level = statistics.fmean([h.observed_intensity for h in hits])
        out.append(DynamicEvent(
            event_id=f"DYN-DRUM-{bar:03d}",
            scope=drum_part.part_id,
            position=MusicalPosition(bar, 0),
            measured_level=round(level, 4),
            unit="relative_onset_intensity_per_component",
            dynamic_mark=None,
            mark_status="NOT_NOTATED",
            derivation=("mean observed onset intensity of the detected hits in "
                        "this bar, reported per component because the source "
                        "states intensities are not cross-comparable"),
            reference_time=ReferenceTime(
                start_seconds=clock.measure_start_seconds(bar)),
            evidence=Evidence(
                evidence_type="OBSERVED",
                confidence=None,
                confidence_unquantified_reason=(
                    "band-limited onset strength has no calibrated level "
                    "reference in the evidence"),
                provenance="detected onset intensities in " + DRUM_ARTIFACT,
                source_artifact=DRUM_ARTIFACT,
                source_record_id=f"detected_events(bar {bar})",
                measurements={k: round(statistics.fmean(v), 4)
                              for k, v in per_component.items()})))

    for bar in sorted({e.position.bar for e in bass_part.events
                       if e.kind == "NOTE"}):
        notes = [e for e in bass_part.events
                 if e.kind == "NOTE" and e.position.bar == bar]
        levels = [n.evidence.measurements.get("median_db") for n in notes
                  if n.evidence.measurements.get("median_db") is not None]
        if not levels:
            continue
        out.append(DynamicEvent(
            event_id=f"DYN-BASS-{bar:03d}",
            scope=bass_part.part_id,
            position=MusicalPosition(bar, 0),
            measured_level=round(statistics.fmean(levels), 3),
            unit="dBFS_stem_relative",
            dynamic_mark=None,
            mark_status="NOT_NOTATED",
            derivation="mean observed median level of the bass note regions in "
                       "this bar",
            reference_time=ReferenceTime(
                start_seconds=clock.measure_start_seconds(bar)),
            evidence=Evidence(
                evidence_type="OBSERVED",
                confidence=statistics.fmean(
                    [n.evidence.confidence or 0.0 for n in notes]),
                provenance="observed per-note levels in " + BASS_ARTIFACT,
                source_artifact=BASS_ARTIFACT,
                source_record_id=f"observation.note_events(bar {bar})",
                measurements={"median_db": levels})))
    return tuple(out)


# --------------------------------------------------------------- builder

def build_score_from_artifacts(analysis_dir, *,
                               song_id: str = "instrumental-rebuilder-"
                                              "excerpt-145-190",
                               title: str = "Eu so posso agradecer "
                                            "(excerpt 145-190 s)") -> MusicalScore:
    analysis_dir = Path(analysis_dir)
    chords = _load(analysis_dir / CHORD_ARTIFACT)
    drums = _load(analysis_dir / DRUM_ARTIFACT)
    bass = _load(analysis_dir / BASS_ARTIFACT)
    eab = _load(analysis_dir / EAB_ARTIFACT)
    report = _load(analysis_dir / REPORT_ARTIFACT)
    _load(analysis_dir / MANIFEST_ARTIFACT)

    grid = chords["musical_grid"]
    bpm = float(grid["bpm"])
    numerator, denominator = int(grid["meter"][0]), int(grid["meter"][1])
    bars = int(grid["bars"])
    origin = float(chords["excerpt"]["start_seconds"])
    end_seconds = float(chords["excerpt"]["end_seconds"])

    _, final_observed, final_exact = _final_measure(analysis_dir, grid, origin,
                                                    end_seconds)

    clock = ScoreClock(
        tempo_segments=[TempoSegment(position=MusicalPosition(1, 0), bpm=bpm,
                                     source=f"{CHORD_ARTIFACT}:musical_grid.bpm")],
        meter_segments=[MeterSegment(position=MusicalPosition(1, 0),
                                     numerator=numerator, denominator=denominator,
                                     source=f"{CHORD_ARTIFACT}:musical_grid.meter")],
        measures=bars,
        pickup_divisions=0,
        final_measure_divisions=int(final_observed),
        origin_seconds=origin,
    )

    artifacts = []
    for name, role in ((CHORD_ARTIFACT, "harmonic_map"),
                       (DRUM_ARTIFACT, "percussion part evidence"),
                       (BASS_ARTIFACT, "pitched part evidence"),
                       (EAB_ARTIFACT, "structure, landmarks, instrument roles"),
                       (REPORT_ARTIFACT, "global energy evidence"),
                       (MANIFEST_ARTIFACT, "source stems")):
        path = analysis_dir / name
        artifacts.append({"path": f"analysis/{name}", "role": role,
                          "bytes": path.stat().st_size, "sha256": _sha256(path)})

    harmonic, bar_anchored = _harmonic_map(eab["harmony"], chords["events"],
                                           clock, origin)
    structure = _structure_map(eab["structure"], clock)
    landmarks = _landmarks(eab["landmarks"], clock, origin)

    drum_part = _drum_part(drums, clock, origin)
    bass_part = _bass_part(bass, clock, origin)
    dynamic = _dynamic_map(clock, drum_part, bass_part, report)

    key = chords["key"]
    root = key.split()[0]
    tonality = {
        "key": key, "mode": key.split()[1] if " " in key else "UNSPECIFIED",
        "fifths": FIFTHS.get(root, 0),
        "evidence": {
            "evidence_type": "OBSERVED",
            "confidence": 0.68,
            "provenance": f"{CHORD_ARTIFACT}:key with M1.1 Krumhansl profile "
                          f"agreement and an alternative key retained",
            "source_artifact": CHORD_ARTIFACT,
            "source_record_id": "key",
            "alternatives": (f"alternative key {chords['key']} retained in the "
                              f"M1.1 report",),
        },
    }

    metadata = _metadata(clock, artifacts, song_id, title, origin, end_seconds,
                         clock.final_measure_divisions, final_exact)
    metadata["harmony_bar_anchored"] = bar_anchored

    return MusicalScore(
        score_metadata=metadata,
        clock=clock,
        tempo_segments=(TempoSegment(position=MusicalPosition(1, 0), bpm=bpm,
                                     source=f"{CHORD_ARTIFACT}:musical_grid.bpm"),),
        meter_segments=(MeterSegment(position=MusicalPosition(1, 0),
                                     numerator=numerator, denominator=denominator,
                                     source=f"{CHORD_ARTIFACT}:musical_grid.meter"),),
        tonality=tonality,
        pickup={
            "pickup_divisions": 0,
            "status": "NOT_ASSERTED",
            "reason": (f"{EAB_ARTIFACT}:global.pickup is UNKNOWN; the M1.2 grid "
                       f"anchors bar 1 at the excerpt start so no anacrusis is "
                       f"asserted. The clock supports a non-zero pickup; none "
                       f"is claimed because none is evidenced."),
        },
        harmonic_map=harmonic,
        structure_map=structure,
        phrase_map=(),
        dynamic_map=dynamic,
        landmarks=landmarks,
        parts=(drum_part, bass_part),
    )


def _final_measure(analysis_dir, grid, origin, end_seconds):
    """Observed length of the last (partial) measure, in exact divisions."""
    bar_seconds = float(grid["bar_seconds"])
    bpm = float(grid["bpm"])
    last_bar_start = origin + (int(grid["bars"]) - 1) * bar_seconds
    observed_seconds = end_seconds - last_bar_start
    divisions = Fraction(observed_seconds) * Fraction(str(bpm)) / Fraction(60) \
        * DIVISIONS_PER_QUARTER
    step = DIVISIONS_PER_SIXTEENTH
    declared = Fraction(max(step, int(round(float(divisions) / step)) * step))
    return bar_seconds, declared, divisions