"""MusicXML 4.0 partwise EXPORT from the canonical SCORE-0.1.

MusicXML is an interoperability format. It is NOT the canonical model, and
this exporter never writes back into the score: fields with no MusicXML
carrier survive only in the canonical score.

Documented, expected MusicXML losses (see `musicxml_loss_report`):
    confidence, confidence_band, evidence_type, provenance, source artifact
    and record id, alternatives, confidence_unquantified_reason, identity
    importance, the exact observed duration behind every notated duration,
    the observed-intensity measurement behind every percussion hit, the
    octave-ambiguity note, and the declared-unknown flag on percussion hit
    durations.

No audio I/O. Nothing here reaches a renderer.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

from .score_model import MusicalScore, NoteEvent, PercussionEvent, RestEvent
from .score_time import DIVISIONS_PER_QUARTER, NOTE_VALUES

MUSICXML_VERSION = "4.0"
DOCTYPE = ('<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 '
           'Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">')

# Fields the canonical score carries that MusicXML 4.0 partwise cannot express.
MUSICXML_UNREPRESENTABLE = (
    "confidence",
    "confidence_band",
    "evidence_type",
    "provenance",
    "source_artifact",
    "source_record_id",
    "confidence_unquantified_reason",
    "alternatives",
    "identity_importance",
    "identity_required",
    "observed_divisions",
    "quantization_deviation_divisions",
    "observed_intensity",
    "declared_unknown_duration",
    "octave_ambiguity",
    "declared_duration_beats",
    "instrument_specificity",
    "rest_reason",
    "duration_proxy",
)


def musicxml_loss_report(score: MusicalScore) -> dict:
    """Enumerate exactly what the export cannot carry, with live counts."""
    counts = {field: 0 for field in MUSICXML_UNREPRESENTABLE}
    for _, event in score.all_events():
        evidence = event.evidence
        for field in ("confidence", "confidence_band", "evidence_type",
                      "provenance", "source_artifact", "source_record_id",
                      "confidence_unquantified_reason", "alternatives"):
            value = getattr(evidence, field, None)
            if value is not None:
                counts[field] += 1
        duration = getattr(event, "duration", None)
        if duration is not None:
            for field in ("observed_divisions",
                          "quantization_deviation_divisions"):
                if getattr(duration, field, None) is not None:
                    counts[field] += 1
            if duration.basis == "OBSERVED_UNKNOWN":
                counts["declared_unknown_duration"] += 1
        if getattr(event, "kind", "") == "PERCUSSION":
            if event.observed_intensity is not None:
                counts["observed_intensity"] += 1
        if evidence.measurements.get("octave_ambiguity"):
            counts["octave_ambiguity"] += 1
        proxy = getattr(event, "duration_proxy", None)
        if proxy:
            counts["duration_proxy"] += 1
        if isinstance(event, RestEvent) and event.rest_reason:
            counts["rest_reason"] += 1
    for mark in score.landmarks:
        counts["identity_importance"] += 1
        counts["identity_required"] += 1
    for part in score.parts:
        counts["instrument_specificity"] += 1
    for span in score.harmonic_map:
        if span.payload.get("declared_duration_beats") is not None:
            counts["declared_duration_beats"] += 1
    return {
        "policy": ("MusicXML is an export format. A field it cannot carry is "
                   "never discarded from the canonical score."),
        "unrepresentable_fields": dict(sorted(counts.items())),
        "total_fields_in_score_not_in_musicxml": len(counts),
    }


def _note_type(divisions: int):
    return NOTE_VALUES[int(divisions)]


def _indent(elem: ET.Element, level: int = 0) -> None:
    pad = "\n" + "  " * level
    if len(elem):
        if not (elem.text or "").strip():
            elem.text = pad + "  "
        for child in elem:
            _indent(child, level + 1)
        if not (elem.tail or "").strip():
            elem.tail = pad
        if not (elem[-1].tail or "").strip():
            elem[-1].tail = pad
    else:
        if level and not (elem.tail or "").strip():
            elem.tail = pad


def _measure_map(score: MusicalScore) -> dict:
    out: dict = {}
    for part in score.parts:
        per_measure: dict = {}
        for voice in part.voices:
            for event in voice.events:
                per_measure.setdefault(event.position.bar, {}) \
                    .setdefault(voice.voice_id, []).append(event)
        out[part.part_id] = per_measure
    return out


def _events_for_measure(clock, events, bar):
    """Events of one voice in one measure with a written length.

    Percussion hits carry no measured duration, so the export uses the fill
    length already computed and declared in the score model.
    """
    limit = clock.measure_divisions(bar)
    out = []
    for event in sorted(events, key=lambda e: e.position.divisions):
        offset = event.position.divisions
        if isinstance(event, PercussionEvent):
            length = event.export_fill_divisions
        elif isinstance(event, (NoteEvent, RestEvent)):
            length = event.duration.notated_divisions if event.duration else None
        else:
            length = None
        if length is None:
            continue
        length = min(int(length), limit - offset)
        if length <= 0:
            continue
        out.append((event, offset, int(length)))
    return out


def export_musicxml(score: MusicalScore) -> str:
    clock = score.clock
    root = ET.Element("score-partwise", {"version": MUSICXML_VERSION})
    work = ET.SubElement(root, "work")
    ET.SubElement(work, "work-title").text = score.score_metadata["title"]

    identification = ET.SubElement(root, "identification")
    creator = ET.SubElement(identification, "creator", {"type": "arranger"})
    creator.text = "Instrumental Rebuilder score reconstruction (M3.1)"
    encoding = ET.SubElement(identification, "encoding")
    ET.SubElement(encoding, "software").text = \
        "rebuilder.score_musicxml (canonical SCORE-0.1 export)"
    ET.SubElement(encoding, "encoding-description").text = (
        "Export of the canonical score. Confidence, provenance, evidence_type, "
        "alternatives and identity importance have no MusicXML carrier and are "
        "preserved only in the canonical score.")
    ET.SubElement(identification, "source").text = score.score_metadata["song_id"]

    part_list = ET.SubElement(root, "part-list")
    for part in score.parts:
        score_part = ET.SubElement(part_list, "score-part",
                                   {"id": part.part_id})
        ET.SubElement(score_part, "part-name").text = part.instrument
        ET.SubElement(score_part, "part-abbreviation").text = part.instrument
        instrument = ET.SubElement(score_part, "score-instrument",
                                   {"id": part.part_id + "-I1"})
        ET.SubElement(instrument, "instrument-name").text = part.instrument
        midi_instrument = ET.SubElement(score_part, "midi-instrument",
                                        {"id": part.part_id + "-I1"})
        if part.family == "PERCUSSION":
            ET.SubElement(midi_instrument, "midi-channel").text = "10"
            ET.SubElement(midi_instrument, "midi-program").text = "1"
            ET.SubElement(midi_instrument, "midi-unpitched").text = "38"
        else:
            ET.SubElement(midi_instrument, "midi-channel").text = "1"
            ET.SubElement(midi_instrument, "midi-program").text = "33"

    per_part = _measure_map(score)
    for part in score.parts:
        xml_part = ET.SubElement(root, "part", {"id": part.part_id})
        by_measure = per_part[part.part_id]
        for bar in range(1, clock.measures + 1):
            _write_measure(score, clock, xml_part, part,
                           by_measure.get(bar, {}), bar)

    _indent(root)
    body = ET.tostring(root, encoding="unicode")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' + DOCTYPE + "\n"
            + body + "\n")


def _write_measure(score, clock, xml_part, part, voices, bar):
    measure = ET.SubElement(xml_part, "measure", {"number": str(bar)})
    measure_divisions = clock.measure_divisions(bar)

    if bar == 1:
        attributes = ET.SubElement(measure, "attributes")
        ET.SubElement(attributes, "divisions").text = str(DIVISIONS_PER_QUARTER)
        key = ET.SubElement(attributes, "key")
        ET.SubElement(key, "fifths").text = str(score.tonality.get("fifths", 0))
        ET.SubElement(key, "mode").text = score.tonality.get("mode", "major")
        time = ET.SubElement(attributes, "time")
        ET.SubElement(time, "beats").text = str(clock._meter_at(bar).numerator)
        ET.SubElement(time, "beat-type").text = str(
            clock._meter_at(bar).denominator)
        clef = ET.SubElement(attributes, "clef")
        if part.family == "PERCUSSION":
            ET.SubElement(clef, "sign").text = "percussion"
            ET.SubElement(clef, "line").text = "2"
        else:
            ET.SubElement(clef, "sign").text = "F"
            ET.SubElement(clef, "line").text = "4"

    span = score.harmonic_map[bar - 1] if bar - 1 < len(score.harmonic_map) \
        else None
    if span is not None and span.payload.get("chord"):
        chord = str(span.payload["chord"])
        harmony = ET.SubElement(measure, "harmony", {"print-frame": "no"})
        root = ET.SubElement(harmony, "root")
        ET.SubElement(root, "root-step").text = chord[0]
        kind = ET.SubElement(harmony, "kind",
                             {"text": chord, "use-symbols": "no"})
        kind.text = "minor" if chord.endswith("m") else "major"

    if bar == clock.measures:
        barline = ET.SubElement(measure, "barline", {"location": "right"})
        ET.SubElement(barline, "bar-style").text = "light-light"

    if not voices:
        note = ET.SubElement(measure, "note")
        ET.SubElement(note, "rest")
        ET.SubElement(note, "duration").text = str(measure_divisions)
        ET.SubElement(note, "voice").text = "1"
        type_name, dots = _note_type(measure_divisions)
        ET.SubElement(note, "type").text = type_name
        for _ in range(dots):
            ET.SubElement(note, "dot")
        return

    voice_ids = sorted(voices)
    for voice_index, voice_id in enumerate(voice_ids):
        if voice_index > 0:
            backup = ET.SubElement(measure, "backup")
            ET.SubElement(backup, "duration").text = str(measure_divisions)
        rows = _events_for_measure(clock, voices[voice_id], bar)
        cursor = 0
        for event, offset, length in rows:
            if offset > cursor:
                forward = ET.SubElement(measure, "forward")
                ET.SubElement(forward, "duration").text = str(offset - cursor)
            _write_note(measure, event, voice_index + 1, length)
            cursor = offset + length


def _write_note(measure, event, voice_number, length):
    note = ET.SubElement(measure, "note")
    if isinstance(event, RestEvent):
        ET.SubElement(note, "rest")
    elif isinstance(event, PercussionEvent):
        unpitched = ET.SubElement(note, "unpitched")
        ET.SubElement(unpitched, "display-step").text = event.display_step
        ET.SubElement(unpitched, "display-octave").text = str(
            event.display_octave)
    else:
        pitch = ET.SubElement(note, "pitch")
        ET.SubElement(pitch, "step").text = event.pitch.step
        if event.pitch.alter:
            ET.SubElement(pitch, "alter").text = str(event.pitch.alter)
        ET.SubElement(pitch, "octave").text = str(event.pitch.octave)
    ET.SubElement(note, "duration").text = str(length)
    ET.SubElement(note, "voice").text = str(voice_number)
    type_name, dots = _note_type(length)
    ET.SubElement(note, "type").text = type_name
    for _ in range(dots):
        ET.SubElement(note, "dot")

    if isinstance(event, NoteEvent):
        if event.tie_stop:
            ET.SubElement(note, "tie", {"type": "stop"})
        if event.tie_start:
            ET.SubElement(note, "tie", {"type": "start"})
        if event.tie_start or event.tie_stop:
            notations = ET.SubElement(note, "notations")
            tied = ET.SubElement(notations, "tied", {"type": "start"})
            if event.tie_stop:
                tied = ET.SubElement(notations, "tied", {"type": "stop"})
            del tied


def _measure_filled(measure: ET.Element) -> int:
    """Highest position reached in a measure, following MusicXML cursor rules."""
    cursor = 0
    high = 0
    for child in measure:
        if child.tag == "note":
            duration = child.find("duration")
            if duration is None:
                continue
            cursor += int(duration.text)
            high = max(high, cursor)
        elif child.tag == "backup":
            duration = child.find("duration")
            if duration is not None:
                cursor -= int(duration.text)
        elif child.tag == "forward":
            duration = child.find("duration")
            if duration is not None:
                cursor += int(duration.text)
                high = max(high, cursor)
    return high


def validate_musicxml_structure(xml_text: str, score: MusicalScore) -> list:
    """Structural validation of the exported subset.

    No XSD validator is installed and installing one is not authorised for
    M3.1, so this checks well-formedness plus the partwise content model for
    every element the exporter emits, and reconciles each measure's durations
    against <divisions> and the time signature.
    """
    issues: list = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return ["not well-formed XML: " + str(exc)]

    if root.tag != "score-partwise":
        issues.append("root element is %r, expected score-partwise" % root.tag)
    if root.get("version") != MUSICXML_VERSION:
        issues.append("version is %r, expected %s" % (root.get("version"),
                                                       MUSICXML_VERSION))

    part_list = root.find("part-list")
    if part_list is None:
        issues.append("missing <part-list>")
        return issues
    declared = [sp.get("id") for sp in part_list.findall("score-part")]
    if not declared:
        issues.append("<part-list> declares no <score-part>")
    for score_part in part_list.findall("score-part"):
        if score_part.find("part-name") is None:
            issues.append("score-part %s lacks <part-name>" % score_part.get("id"))
        if score_part.find("score-instrument") is None:
            issues.append("score-part %s lacks <score-instrument>"
                          % score_part.get("id"))

    parts = root.findall("part")
    if [p.get("id") for p in parts] != declared:
        issues.append("<part> ids do not match the <score-part> list")

    for part in parts:
        measures = part.findall("measure")
        if not measures:
            issues.append("part %s has no measures" % part.get("id"))
            continue
        expected = 1
        divisions = numerator = denominator = None
        for measure in measures:
            number = int(measure.get("number"))
            if number != expected:
                issues.append("part %s: measure numbers not contiguous "
                              "(expected %d, got %d)" % (part.get("id"),
                                                          expected, number))
            expected = number + 1
            attrs = measure.find("attributes")
            if attrs is not None:
                if attrs.find("divisions") is not None:
                    divisions = int(attrs.find("divisions").text)
                if attrs.find("time") is not None:
                    numerator = int(attrs.find("time/beats").text)
                    denominator = int(attrs.find("time/beat-type").text)
                if attrs.find("clef") is None:
                    issues.append("part %s measure 1: no clef" % part.get("id"))
            if not divisions or divisions <= 0:
                issues.append("part %s measure %d: no positive <divisions>"
                              % (part.get("id"), number))
                continue
            capacity = int(numerator * 4 * divisions / denominator) \
                if numerator else 0
            if number == score.clock.measures:
                # The excerpt ends mid-bar. The canonical score declares that
                # length, and the export must match the DECLARED length rather
                # than the nominal one implied by the time signature.
                capacity = score.clock.measure_divisions(number)
            filled = _measure_filled(measure)
            if filled != capacity:
                issues.append("part %s measure %d: durations fill %d but the "
                              "measure holds %d" % (part.get("id"), number,
                                                    filled, capacity))
            for note in measure.findall("note"):
                if note.find("duration") is None:
                    issues.append("part %s measure %d: note without <duration>"
                                  % (part.get("id"), number))
                    continue
                if int(note.find("duration").text) <= 0:
                    issues.append("part %s measure %d: non-positive duration"
                                  % (part.get("id"), number))
                if note.find("type") is None:
                    issues.append("part %s measure %d: note without <type>"
                                  % (part.get("id"), number))
                if note.find("voice") is None:
                    issues.append("part %s measure %d: note without <voice>"
                                  % (part.get("id"), number))
            for note in measure.findall("note"):
                is_rest = note.find("rest") is not None
                has_pitch = note.find("pitch") is not None
                has_unpitched = note.find("unpitched") is not None
                if not (is_rest or has_pitch or has_unpitched):
                    issues.append("part %s measure %d: note with no rest, "
                                  "pitch or unpitched element"
                                  % (part.get("id"), number))
                if has_pitch:
                    octave = note.find("pitch/octave")
                    if octave is None or not (0 <= int(octave.text) <= 9):
                        issues.append("part %s measure %d: pitch octave out of "
                                      "range" % (part.get("id"), number))
                if has_unpitched:
                    step = note.find("unpitched/display-step")
                    octave = note.find("unpitched/display-octave")
                    if step is None or octave is None:
                        issues.append("part %s measure %d: incomplete unpitched"
                                      % (part.get("id"), number))
    return issues