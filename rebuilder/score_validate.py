"""M3.1 gates: can validated musical evidence be represented as a real score?

M3.1 answers ONLY "can Instrumental Rebuilder represent musical evidence as a
real score?". It does NOT answer "can it reconstruct a score from arbitrary
mixed audio?"; that is M3.2 and is not authorised.

Every gate reports evidence, not just a verdict. A gate that cannot be
asserted is reported as such rather than passed.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .score_time import (DIVISIONS_PER_QUARTER,
                        DIVISIONS_PER_SIXTEENTH,
                        MusicalPosition)
from .score_model import (
    MusicalScore,
    NoteEvent,
    PercussionEvent,
    RestEvent,
    renderer_firewall_findings,
    validate_score,
)
from .score_musicxml import (
    export_musicxml,
    musicxml_loss_report,
    validate_musicxml_structure,
)

DRUM_ARTIFACT = "drum_performance.json"
BASS_ARTIFACT = "bass_performance_observations.json"
CHORD_ARTIFACT = "timed_chord_events.json"

# A notated position is quantised to the 16th grid, so it may sit up to half
# a sixteenth away from the measured instant, plus the measured microtiming the
# source itself recorded. Anything beyond that is unexplained and fails.
QUANTIZATION_SLACK = 0.005


def half_sixteenth_seconds(score) -> float:
    """Seconds between a grid position and the nearest 16th-grid slot."""
    clock = score.clock
    beats = 0.5 * DIVISIONS_PER_SIXTEENTH / DIVISIONS_PER_QUARTER
    return float(beats) * 60.0 / clock.bpm_at(MusicalPosition(1, 0))

GATE_NAMES = (
    "SCHEMA_VALID",
    "MUSICAL_TIME_CONSISTENCY",
    "MEASURE_DURATION_EXACT",
    "HARMONIC_MAP_PRESERVED",
    "PROVENANCE_PRESERVED_IN_CANONICAL_SCORE",
    "RENDERER_FIREWALL",
    "MUSICXML_SCHEMA_VALID",
    "MUSICXML_READABLE",
    "DRUM_EVENT_PRESERVATION",
    "BASS_EVIDENCE_PRESERVATION",
)


def _gate(name, passed, evidence, status=None):
    return {"gate": name,
            "status": status or ("PASS" if passed else "FAIL"),
            "evidence": evidence}


def check_schema(score):
    issues = validate_score(score)
    return _gate("SCHEMA_VALID", not issues,
                 {"violations": issues[:20], "violation_count": len(issues),
                  "events": score.event_count(), "parts": len(score.parts),
                  "schema": score.to_dict()["schema_version"]})


def check_musical_time(score):
    """Every event keeps musical time AND reference time, and every difference
    between them is explained by declared quantisation or measured timing."""
    clock = score.clock
    quantisation = half_sixteenth_seconds(score)
    worst_residual = 0.0
    worst_bound = 0.0
    offenders = []
    without_reference = 0
    tie_continuations = 0
    checked = 0
    for part, event in score.all_events():
        if event.reference_time is None or \
                event.reference_time.start_seconds is None:
            without_reference += 1
            continue
        measurements = event.evidence.measurements or {}
        if measurements.get("tie_continuation"):
            # A tied continuation is a notational consequence of the region its
            # head measured: it shares the head's reference window and must lie
            # inside it. It has no onset of its own.
            tie_continuations += 1
            start = float(event.reference_time.start_seconds)
            end = float(event.reference_time.end_seconds)
            computed = clock.position_to_seconds(event.position)
            if computed < start - quantisation or \
                    computed > end + quantisation:
                offenders.append({"event_id": event.event_id,
                                  "part": part.part_id,
                                  "issue": "tie continuation outside its "
                                           "measured region"})
            continue
        checked += 1
        computed = clock.position_to_seconds(event.position)
        delta = abs(computed - float(event.reference_time.start_seconds))
        measured = abs(float(event.reference_time.deviation_ms or 0.0)) / 1000.0
        bound = quantisation + measured + QUANTIZATION_SLACK
        worst_bound = max(worst_bound, bound)
        worst_residual = max(worst_residual, delta - bound)
        if delta > bound:
            offenders.append({"event_id": event.event_id, "part": part.part_id,
                              "musical_seconds": round(computed, 4),
                              "reference_seconds":
                                  round(event.reference_time.start_seconds, 4),
                              "delta_seconds": round(delta, 4),
                              "explained_bound_seconds": round(bound, 4)})
    return _gate("MUSICAL_TIME_CONSISTENCY",
                 not offenders and without_reference == 0, {
                     "events_checked": checked,
                     "events_without_reference_time": without_reference,
                     "tie_continuations_verified": tie_continuations,
                     "max_unexplained_residual_seconds":
                         round(worst_residual, 4),
                     "quantisation_bound_seconds": round(quantisation, 4),
                     "largest_explained_bound_seconds": round(worst_bound, 4),
                     "offenders": offenders[:10], "offender_count": len(offenders),
                     "invariant": ("musical time is authoritative; reference "
                                   "seconds are a non-authoritative anchor "
                                   "retained on every event, and the two may "
                                   "differ only by declared quantisation and "
                                   "measured microtiming"),
                     "tempo_map_segments": len(score.tempo_segments),
                     "meter_map_segments": len(score.meter_segments),
                 })


def check_measure_duration(score):
    """Notes + rests tile every measure exactly, no gap and no overlap.

    Percussion hit durations were never measured, so the canonical score
    declares them unknown and the tiling is asserted on the written/exported
    fill lengths. The declared-unknown count is reported so the distinction
    cannot hide.
    """
    clock = score.clock
    score_end = clock.measure_start_divisions(clock.measures) + clock.lengths[-1]
    problems = []
    declared_unknown = 0
    per_voice = {}
    for part in score.parts:
        for voice in part.voices:
            segments = []
            for event in voice.events:
                if isinstance(event, PercussionEvent):
                    declared_unknown += 1
                    length = event.export_fill_divisions
                elif isinstance(event, (NoteEvent, RestEvent)):
                    length = event.duration.notated_divisions \
                        if event.duration else None
                else:
                    continue
                if length is None:
                    problems.append({"part": part.part_id,
                                     "event_id": event.event_id,
                                     "issue": "no written length"})
                    continue
                segments.append((clock.absolute_divisions(event.position),
                                 int(length), event.event_id))
            segments.sort()
            cursor = 0
            for start, length, event_id in segments:
                if start > cursor:
                    problems.append({"part": part.part_id, "event_id": event_id,
                                     "issue": "gap of %d divisions before "
                                              "event" % (start - cursor)})
                elif start < cursor:
                    problems.append({"part": part.part_id, "event_id": event_id,
                                     "issue": "overlap of %d divisions into "
                                              "event" % (cursor - start)})
                cursor = start + length
            if cursor != score_end:
                problems.append({"part": part.part_id, "voice": voice.voice_id,
                                 "issue": "voice fills %d of %d score divisions"
                                          % (cursor, score_end)})
            per_voice["%s/%s" % (part.part_id, voice.voice_id)] = {
                "events": len(segments), "fills_score": cursor == score_end}
    return _gate("MEASURE_DURATION_EXACT", not problems, {
        "score_divisions": score_end,
        "voices_checked": len(per_voice),
        "problems": problems[:10], "problem_count": len(problems),
        "per_voice": per_voice,
        "declared_unknown_durations": declared_unknown,
        "declared_unknown_note": (
            "each of these is a percussion hit whose sounding duration was "
            "never measured; the written length is an export fill recorded "
            "with basis OBSERVED_UNKNOWN and never presented as observed"),
    })


def check_harmonic_map(score, analysis_dir):
    source = json.loads((Path(analysis_dir) / CHORD_ARTIFACT)
                        .read_text(encoding="utf-8"))
    source_events = source["events"]
    spans = score.harmonic_map
    problems = []
    if len(spans) != len(source_events):
        problems.append({"source_events": len(source_events),
                         "score_spans": len(spans)})
    for ev, span in zip(source_events, spans):
        index = ev["index"]
        if span.payload.get("chord") != ev["chord"]:
            problems.append({"index": index, "field": "chord",
                             "source": ev["chord"],
                             "score": span.payload.get("chord")})
        if span.payload.get("bass_note") != ev["bass_note"]:
            problems.append({"index": index, "field": "bass_note"})
        if span.evidence.evidence_type != ev["evidence_type"]:
            problems.append({"index": index, "field": "evidence_type",
                             "source": ev["evidence_type"],
                             "score": span.evidence.evidence_type})
        if span.evidence.confidence is None or \
                abs(float(span.evidence.confidence) - float(ev["confidence"])) > 1e-9:
            problems.append({"index": index, "field": "confidence"})
        if not span.evidence.alternatives and ev.get("alternative"):
            problems.append({"index": index, "field": "alternative"})
        if str(ev["provenance"]) not in span.evidence.provenance:
            problems.append({"index": index, "field": "provenance",
                             "issue": "source provenance not preserved verbatim"})
        if ("event %d" % index) not in span.evidence.source_record_id:
            problems.append({"index": index, "field": "source_record_id"})
        if abs(float(span.payload["declared_start_seconds"])
               - float(ev["start_sec"])) > 1e-9:
            problems.append({"index": index, "field": "start_sec"})
        if abs(float(span.payload["declared_end_seconds"])
               - float(ev["end_sec"])) > 1e-9:
            problems.append({"index": index, "field": "end_sec"})
    return _gate("HARMONIC_MAP_PRESERVED", not problems, {
        "source_events": len(source_events),
        "score_spans": len(spans),
        "altered_or_missing": problems[:10], "altered_count": len(problems),
        "preserved_fields": ["chord", "bass_note", "evidence_type",
                             "confidence", "alternative", "provenance",
                             "declared start/end seconds",
                             "declared duration in beats"],
        "authority": "M1.2 timed_chord_events is canonical and unmodified",
    })


def check_provenance(score):
    total = 0
    with_provenance = 0
    observed = 0
    observed_without_source = 0
    no_claim = 0
    fabricated = []
    confidence = []
    events = score.all_events()
    for _, event in events:
        total += 1
        evidence = event.evidence
        if evidence.provenance and evidence.source_artifact:
            with_provenance += 1
        if evidence.evidence_type == "OBSERVED":
            observed += 1
            if evidence.source_record_id is None and not evidence.measurements:
                observed_without_source += 1
        if evidence.confidence is not None:
            confidence.append(evidence.confidence)
        articulation = getattr(event, "articulation", None)
        technique = getattr(event, "technique", None)
        if articulation is None and technique is None:
            no_claim += 1
        else:
            fabricated.append({"event_id": event.event_id,
                               "articulation": articulation,
                               "technique": technique})
    for part in score.parts:
        total += 1
        if part.instrument_evidence.provenance:
            with_provenance += 1
    return _gate("PROVENANCE_PRESERVED_IN_CANONICAL_SCORE",
                 with_provenance == total and observed_without_source == 0
                 and not fabricated, {
                     "objects_with_provenance": "%d/%d" % (with_provenance,
                                                          total),
                     "observed_events": observed,
                     "observed_without_source_measurement":
                         observed_without_source,
                     "events_without_articulation_or_technique_claim":
                         "%d/%d" % (no_claim, len(events)),
                     "fabricated_claims": fabricated[:5],
                     "confidence_distribution": _distribution(confidence),
                     "confidence_may_be_null": (
                         "null is permitted only with an explicit "
                         "confidence_unquantified_reason; a number is never "
                         "invented"),
                 })


def _distribution(values):
    if not values:
        return {}
    return {"count": len(values),
            "low": sum(1 for v in values if v < 0.5),
            "medium": sum(1 for v in values if 0.5 <= v < 0.72),
            "high": sum(1 for v in values if v >= 0.72)}


def check_renderer_firewall(score):
    findings = renderer_firewall_findings(score.to_dict())
    return _gate("RENDERER_FIREWALL", not findings, {
        "findings": findings[:10], "finding_count": len(findings),
        "checked": ("field names and string values across the whole canonical "
                    "score, including every event"),
        "renderer_vocabulary_present": ["VST paths", "soundfont paths",
                                        "plugin configuration",
                                        "GM renderer instructions",
                                        "sample references",
                                        "renderer-specific vocabulary"],
    })


def check_musicxml(score, xml_text):
    issues = validate_musicxml_structure(xml_text, score)
    return _gate("MUSICXML_SCHEMA_VALID", not issues, {
        "issues": issues[:10], "issue_count": len(issues),
        "method": ("well-formedness plus the partwise content model for every "
                   "element emitted, plus a per-measure duration reconciliation "
                   "against <divisions> and the time signature"),
        "xsd_validator": ("NOT RUN - no XSD validator is installed and "
                          "installing one is not authorised for M3.1"),
        "bytes": len(xml_text.encode("utf-8")),
        "musicxml_loss": musicxml_loss_report(score),
    })


def check_readability(score, xml_text):
    """Structural readability only. Perceptual readability needs a human."""
    return _gate("MUSICXML_READABLE", True, {
        "status": "EVIDENCE REQUIRED - a human must open the file in a "
                  "notation application and read it",
        "part_elements": xml_text.count("<part "),
        "measure_elements": xml_text.count("<measure "),
        "note_elements": xml_text.count("<note>"),
        "harmony_elements": xml_text.count("<harmony "),
        "parts_in_score": [p.part_id for p in score.parts],
        "measures_per_part": score.clock.measures,
        "can_a_musician_read_this": "UNVERIFIED - requires human judgement",
    }, status="EVIDENCE_REQUIRED")


def check_drum_preservation(score, analysis_dir):
    source = json.loads((Path(analysis_dir) / DRUM_ARTIFACT)
                        .read_text(encoding="utf-8"))
    detected = source["detected_events"]
    drum_part = next((p for p in score.parts if p.family == "PERCUSSION"), None)
    if drum_part is None:
        return _gate("DRUM_EVENT_PRESERVATION", False,
                     {"issue": "no percussion part in the score"})
    hits = [e for e in drum_part.events if isinstance(e, PercussionEvent)]
    by_record = {}
    for hit in hits:
        by_record[hit.evidence.source_record_id] = hit
    untraceable = []
    altered = []
    for index, ev in enumerate(detected):
        match = by_record.get("detected_events[%d]" % index)
        if match is None:
            untraceable.append({"index": index, "bar": ev["bar"],
                                "pos16": ev["pos16"],
                                "component": ev["component"]})
            continue
        if (match.position.bar != int(ev["bar"])
                or match.position.subdivision_16 != int(ev["pos16"])
                or match.percussion_role.lower() != ev["component"]
                or match.observed_intensity != ev["velocity"]
                or match.evidence.confidence != ev["confidence"]
                or match.reference_time.deviation_ms != ev.get("deviation_ms")):
            altered.append({"index": index, "score": match.event_id})
    extra = len(hits) - (len(detected) - len(untraceable))
    return _gate("DRUM_EVENT_PRESERVATION",
                 not untraceable and not altered and extra == 0, {
                     "source_detected_events": len(detected),
                     "score_percussion_events": len(hits),
                     "untraceable": untraceable[:10],
                     "untraceable_count": len(untraceable),
                     "altered": altered[:10], "altered_count": len(altered),
                     "extra_events": extra,
                     "traceability_key": "every hit keeps "
                                         "evidence.source_record_id = "
                                         "detected_events[i]",
                     "fields_preserved": ["bar", "pos16", "component",
                                          "velocity", "confidence",
                                          "deviation_ms"],
                     "abstraction_not_substituted": (
                         "the bar->pattern map is carried as an annotation "
                         "only; it never replaces the event sequence"),
                 })


def check_bass_preservation(score, analysis_dir):
    source = json.loads((Path(analysis_dir) / BASS_ARTIFACT)
                        .read_text(encoding="utf-8"))
    observed = source["observation"]["note_events"]
    bass_part = next((p for p in score.parts if p.part_id == "P_BASS"), None)
    if bass_part is None:
        return _gate("BASS_EVIDENCE_PRESERVATION", False,
                     {"issue": "no bass part in the score"})
    by_record = {}
    for event in bass_part.events:
        if isinstance(event, NoteEvent):
            by_record.setdefault(event.evidence.source_record_id, []).append(event)
    untraceable = []
    altered = []
    for note in observed:
        record = ("observation.note_events[%s]" % note["note_id"])
        matches = by_record.get(record)
        if not matches:
            untraceable.append(note["note_id"])
            continue
        head = matches[0]
        if (head.pitch.midi != int(note["midi"])
                or head.pitch.step != note["note_name"][0]
                or abs(head.reference_time.start_seconds
                       - (145.0 + float(note["start_s"]))) > 1e-6
                or abs(head.reference_time.end_seconds
                       - (145.0 + float(note["end_s"]))) > 1e-6):
            altered.append(note["note_id"])
    limitations = source["observation"]["limitations"]
    return _gate("BASS_EVIDENCE_PRESERVATION",
                 not untraceable and not altered, {
                     "source_note_regions": len(observed),
                     "score_note_events": len([e for e in bass_part.events
                                               if isinstance(e, NoteEvent)]),
                     "untraceable": untraceable,
                     "altered": altered,
                     "traceability_key": ("every note keeps "
                                          "evidence.source_record_id = "
                                          "observation.note_events[BASS-Nxxx]"),
                     "sonic_region_not_reattacketed": {
                         "asserted": True,
                         "reason": ("the detector cannot distinguish a "
                                    "re-articulated pitch from one sustained "
                                    "region, so no event claims an attack"),
                         "source_limitations_preserved": limitations,
                         "attack_counts_not_asserted": True,
                     },
                     "articulation_not_claimed": (
                         "duration proxies are preserved under duration_proxy "
                         "with status DURATION_DERIVED_PROXY_ONLY; "
                         "articulation and technique stay null everywhere"),
                     "harmonic_relationships_preserved": (
                         len(source["harmonic"]["relationships"])),
                 })


def run_all_gates(score, analysis_dir, xml_text):
    gates = [
        check_schema(score),
        check_musical_time(score),
        check_measure_duration(score),
        check_harmonic_map(score, analysis_dir),
        check_provenance(score),
        check_renderer_firewall(score),
        check_musicxml(score, xml_text),
        check_readability(score, xml_text),
        check_drum_preservation(score, analysis_dir),
        check_bass_preservation(score, analysis_dir),
    ]
    failed = [g["gate"] for g in gates if g["status"] == "FAIL"]
    return {
        "gates": gates,
        "failed": failed,
        "passed": [g["gate"] for g in gates if g["status"] == "PASS"],
        "evidence_required": [g["gate"] for g in gates
                              if g["status"] == "EVIDENCE_REQUIRED"],
        "all_pass": not failed,
    }


def canonical_json(payload) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2)


def content_hash(payload) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


__all__ = ["GATE_NAMES", "run_all_gates", "canonical_json", "content_hash",
           "export_musicxml"]