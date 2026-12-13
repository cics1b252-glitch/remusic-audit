"""M3.1 — canonical score foundation: schema, musical time, firewall, export.

unittest, because that is the project's convention (pytest is not installed
and installing it is not authorised).

Three things are pinned here that a future refactor could silently break:

  1. MUSICAL TIME IS AUTHORITATIVE. Positions are integer divisions and are
     unaffected by tempo; seconds are a derived anchor. A tempo map must be a
     list of segments, and adding a tempo change must move no musical position.

  2. NOTHING IS INVENTED. Articulation and technique stay null; a non-OBSERVED
     event must carry an alternative; a null confidence must carry a reason;
     percussion hit durations stay OBSERVED_UNKNOWN.

  3. SCORE EVIDENCE PRECEDES PERFORMANCE ABSTRACTION. The observed event
     sequence must survive in full, and a pattern map may only annotate.

M3.1 makes no claim about transcription accuracy and none of these tests
assert one.
"""
import json
import sys
import unittest
from fractions import Fraction
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from rebuilder import score_model as sm  # noqa: E402
from rebuilder.score_builder import build_score_from_artifacts  # noqa: E402
from rebuilder.score_musicxml import (  # noqa: E402
    export_musicxml,
    musicxml_loss_report,
    validate_musicxml_structure,
)
from rebuilder.score_time import (  # noqa: E402
    DIVISIONS_PER_QUARTER,
    DIVISIONS_PER_SIXTEENTH,
    MeterSegment,
    MusicalPosition,
    ScoreClock,
    TempoSegment,
    decompose_duration,
    notate_duration,
    split_into_legal_notes,
)
from rebuilder.score_validate import (  # noqa: E402
    check_measure_duration,
    check_musical_time,
    check_renderer_firewall,
    check_schema,
    run_all_gates,
)

ANALYSIS = REPO / "analysis"
BPM = 116.06597
ORIGIN = 145.0


def simple_clock(measures=8, bpm=BPM, pickup=0, final=None,
                 tempo_segments=None, meter_segments=None):
    return ScoreClock(
        tempo_segments=tempo_segments or [
            TempoSegment(MusicalPosition(1, 0), bpm)],
        meter_segments=meter_segments or [
            MeterSegment(MusicalPosition(1, 0), 4, 4)],
        measures=measures, pickup_divisions=pickup,
        final_measure_divisions=final, origin_seconds=ORIGIN)


# ======================================================= musical time model

class TestMusicalTimeModel(unittest.TestCase):
    def test_divisions_are_integers_not_seconds(self):
        self.assertEqual(DIVISIONS_PER_QUARTER, 480)
        self.assertEqual(DIVISIONS_PER_SIXTEENTH, 120)

    def test_position_carries_beats_and_subdivision(self):
        pos = MusicalPosition(3, 480)
        self.assertEqual(pos.offset_beats, Fraction(1))
        self.assertEqual(pos.subdivision_16, 4)

    def test_quarter_is_exactly_480_divisions(self):
        clock = simple_clock()
        start = MusicalPosition(1, 0)
        self.assertAlmostEqual(
            clock.position_to_seconds(clock.advance(start, 480))
            - clock.position_to_seconds(start),
            60.0 / BPM, places=9)

    def test_tuplet_is_exact_in_divisions(self):
        # A triplet eighth is 160 divisions exactly, never a float.
        pos = MusicalPosition(1, 160)
        self.assertEqual(pos.offset_beats, Fraction(1, 3))
        self.assertEqual(Fraction(160) * 3, DIVISIONS_PER_QUARTER)

    def test_seconds_round_trip_through_musical_time(self):
        clock = simple_clock()
        for bar in (1, 2, 4):
            for divisions in (0, 240, 480, 960, 1800):
                pos = MusicalPosition(bar, divisions)
                seconds = clock.position_to_seconds(pos)
                self.assertEqual(clock.seconds_to_offset(seconds),
                                 (bar, Fraction(divisions)))

    def test_the_measure_boundary_normalises_to_the_next_bar(self):
        """The end of a measure IS the start of the next one, not an
        out-of-range offset inside the current one."""
        clock = simple_clock()
        boundary = clock.position_to_seconds(MusicalPosition(2, 1920))
        self.assertEqual(clock.seconds_to_offset(boundary), (3, Fraction(0)))
        self.assertEqual(clock.snap_time(boundary), MusicalPosition(3, 0))

    def test_tempo_change_does_not_move_any_musical_position(self):
        constant = simple_clock()
        changing = simple_clock(tempo_segments=[
            TempoSegment(MusicalPosition(1, 0), BPM),
            TempoSegment(MusicalPosition(5, 0), BPM * 1.5)])
        self.assertNotEqual(
            constant.position_to_seconds(MusicalPosition(8, 0)),
            changing.position_to_seconds(MusicalPosition(8, 0)))
        for bar in range(1, 9):
            for divisions in (0, 240, 960, 1800):
                pos = MusicalPosition(bar, divisions)
                self.assertEqual(constant.absolute_divisions(pos),
                                 changing.absolute_divisions(pos))

    def test_tempo_change_moves_seconds_only_after_its_bar(self):
        changing = simple_clock(tempo_segments=[
            TempoSegment(MusicalPosition(1, 0), BPM),
            TempoSegment(MusicalPosition(5, 0), BPM * 2)])
        self.assertAlmostEqual(
            changing.position_to_seconds(MusicalPosition(4, 1920)),
            changing.position_to_seconds(MusicalPosition(5, 0)), places=9)
        # After the change, a beat is half as long.
        delta = (changing.position_to_seconds(MusicalPosition(5, 480))
                 - changing.position_to_seconds(MusicalPosition(5, 0)))
        self.assertAlmostEqual(delta, 30.0 / BPM, places=9)

    def test_meter_change_resizes_subsequent_measures(self):
        clock = simple_clock(meter_segments=[
            MeterSegment(MusicalPosition(1, 0), 4, 4),
            MeterSegment(MusicalPosition(5, 0), 3, 4)])
        self.assertEqual(clock.measure_divisions(1), 1920)
        self.assertEqual(clock.measure_divisions(4), 1920)
        self.assertEqual(clock.measure_divisions(5), 1440)

    def test_pickup_shortens_the_first_measure(self):
        clock = simple_clock(pickup=480)
        self.assertEqual(clock.measure_divisions(1), 480)
        self.assertEqual(clock.measure_divisions(2), 1920)
        self.assertAlmostEqual(
            clock.position_to_seconds(MusicalPosition(1, 480)),
            clock.position_to_seconds(MusicalPosition(2, 0)), places=9)

    def test_final_measure_may_be_partial(self):
        clock = simple_clock(final=1200)
        self.assertEqual(clock.measure_divisions(8), 1200)
        self.assertEqual(clock.total_divisions,
                         7 * 1920 + 1200)

    def test_notated_duration_never_crosses_a_barline(self):
        clock = simple_clock()
        pieces = notate_duration(clock, MusicalPosition(1, 1440), 960)
        self.assertEqual([p[0].bar for p in pieces], [1, 2])
        self.assertEqual(sum(p[1] for p in pieces), 960)
        for pos, value in pieces:
            self.assertLessEqual(pos.divisions + value,
                                 clock.measure_divisions(pos.bar))

    def test_tie_chain_covers_the_exact_requested_length(self):
        clock = simple_clock()
        for length in (120, 360, 960, 1800, 1920, 3000, 4170):
            pieces = notate_duration(clock, MusicalPosition(1, 0), length)
            self.assertEqual(sum(p[1] for p in pieces), length,
                             "length %d" % length)

    def test_every_written_piece_is_a_legal_note_value(self):
        from rebuilder.score_time import NOTE_VALUES
        clock = simple_clock()
        for start, length in ((0, 1811), (120, 3300), (900, 2500)):
            for pos, value in notate_duration(clock,
                                              MusicalPosition(1, start), length):
                self.assertIn(value, NOTE_VALUES)

    def test_split_into_legal_notes_tiles_exactly(self):
        clock = simple_clock()
        pieces = split_into_legal_notes(clock, MusicalPosition(1, 240), 3300)
        self.assertEqual(sum(p[1] for p in pieces), 3300)

    def test_decompose_prefers_the_longest_writable_value(self):
        self.assertEqual(decompose_duration(1920, 1920), 1920)
        self.assertEqual(decompose_duration(1920, 1800), 1440)
        self.assertEqual(decompose_duration(360, 360), 360)

    def test_seconds_never_become_the_authoritative_duration(self):
        clock = simple_clock()
        # Changing the origin moves every instant in time by the same amount
        # and leaves every musical position untouched.
        shifted = ScoreClock(
            [TempoSegment(MusicalPosition(1, 0), BPM)],
            [MeterSegment(MusicalPosition(1, 0), 4, 4)],
            measures=8, origin_seconds=0.0)
        self.assertAlmostEqual(
            clock.position_to_seconds(MusicalPosition(3, 240))
            - shifted.position_to_seconds(MusicalPosition(3, 240)),
            ORIGIN, places=9)
        self.assertEqual(clock.absolute_divisions(MusicalPosition(3, 240)),
                         shifted.absolute_divisions(MusicalPosition(3, 240)))


# ======================================================= evidence discipline

class TestEvidenceRules(unittest.TestCase):
    def test_observed_requires_a_source_measurement(self):
        evidence = sm.Evidence(evidence_type="OBSERVED", provenance="p",
                               source_artifact="a.json")
        issues = sm._validate_evidence(evidence, "x")
        self.assertTrue(any("OBSERVED without source_record_id" in i
                            for i in issues))

    def test_observed_with_a_measurement_passes(self):
        evidence = sm.Evidence(evidence_type="OBSERVED", provenance="p",
                               source_artifact="a.json",
                               measurements={"v": 1}, confidence=0.8)
        self.assertEqual(sm._validate_evidence(evidence, "x"), [])

    def test_inferred_requires_an_alternative(self):
        evidence = sm.Evidence(evidence_type="INFERRED", provenance="p",
                               source_artifact="a.json", confidence=0.5)
        issues = sm._validate_evidence(evidence, "x")
        self.assertTrue(any("lacks alternatives" in i for i in issues))

    def test_uncertain_requires_an_alternative(self):
        evidence = sm.Evidence(evidence_type="UNCERTAIN", provenance="p",
                               source_artifact="a.json", confidence=0.5)
        self.assertTrue(any("lacks alternatives" in i
                            for i in sm._validate_evidence(evidence, "x")))

    def test_null_confidence_requires_a_reason(self):
        evidence = sm.Evidence(evidence_type="OBSERVED", provenance="p",
                               source_artifact="a.json",
                               measurements={"v": 1})
        issues = sm._validate_evidence(evidence, "x")
        self.assertTrue(any(sm.CONFIDENCE_UNQUANTIFIED in i for i in issues))

    def test_confidence_must_be_in_range(self):
        evidence = sm.Evidence(evidence_type="OBSERVED", provenance="p",
                               source_artifact="a.json",
                               measurements={"v": 1}, confidence=1.4)
        self.assertTrue(any("out of [0,1]" in i
                            for i in sm._validate_evidence(evidence, "x")))


class TestRendererFirewall(unittest.TestCase):
    def test_clean_score_has_no_findings(self):
        score = build_score_from_artifacts(ANALYSIS)
        self.assertEqual(sm.renderer_firewall_findings(score.to_dict()), [])

    def test_renderer_field_name_is_detected(self):
        findings = sm.renderer_firewall_findings({"a": {"vst_path": "x"}})
        self.assertTrue(findings)

    def test_renderer_value_is_detected(self):
        findings = sm.renderer_firewall_findings(
            {"note": "loaded from C:/x/instrument.vst3"})
        self.assertTrue(findings)

    def test_soundfont_and_sampler_names_are_detected(self):
        for token in ("soundfont", "sfizz", "fluidsynth", "pedalboard",
                      "modo bass", "kick.wav"):
            self.assertTrue(
                sm.renderer_firewall_findings({"x": token}), token)

    def test_gate_actually_runs_the_firewall(self):
        score = build_score_from_artifacts(ANALYSIS)
        self.assertEqual(check_renderer_firewall(score)["status"], "PASS")


# ================================================== the reconstructed score

class TestReconstructedScore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.score = build_score_from_artifacts(ANALYSIS)
        cls.xml = export_musicxml(cls.score)

    # -------------------------------------------------------- schema/time

    def test_schema_is_valid(self):
        gate = check_schema(self.score)
        self.assertEqual(gate["status"], "PASS", gate["evidence"])

    def test_schema_rejects_a_tampered_event(self):
        broken = sm.NoteEvent(
            event_id="X", voice_id="V", position=MusicalPosition(1, 0),
            pitch=sm.Pitch(step="C", octave=4),
            duration=sm.EventDuration(basis="NOTATED_FROM_OBSERVED",
                                      notated_divisions=480),
            evidence=sm.Evidence(evidence_type="OBSERVED", provenance="",
                                 source_artifact="a"))
        issues = sm._validate_event(broken, self.score.clock, "X")
        self.assertTrue(issues)

    def test_event_outside_the_score_is_rejected(self):
        broken = sm.NoteEvent(
            event_id="X", voice_id="V", position=MusicalPosition(999, 0),
            pitch=sm.Pitch(step="C", octave=4),
            duration=sm.EventDuration(basis="OBSERVED_NOTATED",
                                      notated_divisions=480),
            evidence=sm.Evidence(evidence_type="OBSERVED", provenance="p",
                                 source_artifact="a", measurements={"v": 1}))
        issues = sm._validate_event(broken, self.score.clock, "X")
        self.assertTrue(any("outside score" in i for i in issues))

    def test_events_are_ordered_within_each_voice(self):
        for part in self.score.parts:
            for voice in part.voices:
                positions = [self.score.clock.absolute_divisions(e.position)
                             for e in voice.events]
                self.assertEqual(positions, sorted(positions),
                                 "%s/%s" % (part.part_id, voice.voice_id))

    def test_musical_time_gate_passes_and_is_not_vacuous(self):
        gate = check_musical_time(self.score)
        self.assertEqual(gate["status"], "PASS", gate["evidence"])
        self.assertGreater(gate["evidence"]["events_checked"], 300)
        self.assertGreater(gate["evidence"]["quantisation_bound_seconds"], 0.0)
        self.assertLess(gate["evidence"]["quantisation_bound_seconds"], 0.1)

    def test_every_event_carries_both_time_representations(self):
        for _, event in self.score.all_events():
            self.assertIsInstance(event.position, MusicalPosition)
            self.assertIsNotNone(event.reference_time)
            self.assertIsNotNone(event.reference_time.start_seconds)

    # ------------------------------------------------------ measure tiling

    def test_every_voice_tiles_the_score_exactly(self):
        gate = check_measure_duration(self.score)
        self.assertEqual(gate["status"], "PASS", gate["evidence"])
        for name, info in gate["evidence"]["per_voice"].items():
            self.assertTrue(info["fills_score"], name)

    def test_tiling_detects_an_injected_gap(self):
        """The tiling gate must be able to fail, or it proves nothing."""
        from dataclasses import replace as dc_replace
        part = self.score.parts[1]
        voice = part.voices[0]
        events = tuple(e for e in voice.events if e.kind != "REST")
        damaged = dc_replace(part, voices=(dc_replace(voice, events=events),))
        broken = sm.MusicalScore(
            score_metadata=self.score.score_metadata,
            clock=self.score.clock,
            tempo_segments=self.score.tempo_segments,
            meter_segments=self.score.meter_segments,
            tonality=self.score.tonality,
            pickup=self.score.pickup,
            harmonic_map=self.score.harmonic_map,
            structure_map=self.score.structure_map,
            dynamic_map=self.score.dynamic_map,
            landmarks=self.score.landmarks,
            parts=(damaged,))
        self.assertEqual(check_measure_duration(broken)["status"], "FAIL")

    # -------------------------------------------------------- no invention

    def test_no_articulation_or_technique_is_asserted(self):
        claimed = [e.event_id for _, e in self.score.all_events()
                   if getattr(e, "articulation", None)
                   or getattr(e, "technique", None)]
        self.assertEqual(claimed, [],
                         "the source declines to claim articulation/technique")

    def test_percussion_hit_durations_stay_declared_unknown(self):
        hits = [e for _, e in self.score.all_events()
                if e.kind == "PERCUSSION"]
        self.assertEqual(len(hits), 227)
        for hit in hits:
            self.assertEqual(hit.duration.basis, "OBSERVED_UNKNOWN")
            self.assertIsNone(hit.duration.notated_divisions)
            self.assertTrue(hit.duration.unknown_reason)

    def test_dynamics_carry_a_measured_level_not_an_invented_mark(self):
        self.assertTrue(self.score.dynamic_map)
        for dyn in self.score.dynamic_map:
            self.assertIsNone(dyn.dynamic_mark)
            self.assertEqual(dyn.mark_status, "NOT_NOTATED")
            self.assertIsNotNone(dyn.measured_level)

    def test_phrase_map_is_present_but_empty(self):
        self.assertEqual(self.score.phrase_map, ())
        self.assertEqual(self.score.score_metadata["phrase_map_status"],
                         "NO_EVIDENCE - the repository contains no phrase "
                         "segmentation; the phrase map is present and empty "
                         "rather than invented")

    def test_bass_note_regions_are_not_claimed_as_attacks(self):
        notes = [e for _, e in self.score.all_events() if e.kind == "NOTE"]
        self.assertTrue(notes)
        for note in notes:
            self.assertIn("SONIC REGION", note.evidence.provenance)

    def test_duration_proxies_are_labelled_as_proxies_only(self):
        notes = [e for _, e in self.score.all_events() if e.kind == "NOTE"]
        carried = [n for n in notes if n.duration_proxy]
        self.assertTrue(carried)
        for note in carried:
            self.assertEqual(note.duration_proxy["status"],
                             "DURATION_DERIVED_PROXY_ONLY - not an "
                             "articulation and not a technique")

    # ------------------------------------------------------ preservation

    def test_every_detected_drum_onset_survives(self):
        source = json.loads((ANALYSIS / "drum_performance.json")
                            .read_text(encoding="utf-8"))["detected_events"]
        hits = {e.evidence.source_record_id
                for _, e in self.score.all_events() if e.kind == "PERCUSSION"}
        for index in range(len(source)):
            self.assertIn("detected_events[%d]" % index, hits)

    def test_drum_onset_values_are_unaltered(self):
        source = json.loads((ANALYSIS / "drum_performance.json")
                            .read_text(encoding="utf-8"))["detected_events"]
        by_id = {e.evidence.source_record_id: e
                 for _, e in self.score.all_events() if e.kind == "PERCUSSION"}
        for index, ev in enumerate(source):
            hit = by_id["detected_events[%d]" % index]
            self.assertEqual(hit.position.bar, ev["bar"])
            self.assertEqual(hit.position.subdivision_16, ev["pos16"])
            self.assertEqual(hit.percussion_role.lower(), ev["component"])
            self.assertEqual(hit.observed_intensity, ev["velocity"])
            self.assertEqual(hit.evidence.confidence, ev["confidence"])

    def test_every_bass_note_region_survives(self):
        source = json.loads((ANALYSIS / "bass_performance_observations.json")
                            .read_text(encoding="utf-8")
                            )["observation"]["note_events"]
        records = {e.evidence.source_record_id
                   for _, e in self.score.all_events() if e.kind == "NOTE"}
        for note in source:
            self.assertIn("observation.note_events[%s]" % note["note_id"],
                          records)

    def test_pattern_map_annotates_and_never_replaces_events(self):
        part = next(p for p in self.score.parts if p.family == "PERCUSSION")
        self.assertIn("source_pattern_reference", part.annotations)
        self.assertEqual(len([e for e in part.events
                              if e.kind == "PERCUSSION"]), 227)

    def test_harmonic_map_preserves_the_canonical_evidence(self):
        source = json.loads((ANALYSIS / "timed_chord_events.json")
                            .read_text(encoding="utf-8"))["events"]
        self.assertEqual(len(self.score.harmonic_map), len(source))
        for ev, span in zip(source, self.score.harmonic_map):
            self.assertEqual(span.payload["chord"], ev["chord"])
            self.assertEqual(span.payload["bass_note"], ev["bass_note"])
            self.assertEqual(span.evidence.evidence_type, ev["evidence_type"])
            self.assertAlmostEqual(span.evidence.confidence, ev["confidence"])
            self.assertIn(ev["provenance"], span.evidence.provenance)

    # ------------------------------------------------------- musicxml

    def test_musicxml_is_structurally_valid(self):
        issues = validate_musicxml_structure(self.xml, self.score)
        self.assertEqual(issues, [])

    def test_musicxml_declares_every_part_and_measure(self):
        self.assertEqual(self.xml.count("<part "), 2)
        self.assertEqual(self.xml.count("<measure "), 2 * 22)

    def test_musicxml_round_trips_the_drum_events(self):
        """Re-importing the export must recover every detected onset."""
        import xml.etree.ElementTree as ET
        root = ET.fromstring(self.xml)
        drums = next(p for p in root.findall("part")
                     if p.get("id") == "P_DRUMS")
        unpitched = drums.findall(".//unpitched")
        self.assertEqual(len(unpitched), 227)

    def test_musicxml_carries_harmony_in_every_measure(self):
        import xml.etree.ElementTree as ET
        root = ET.fromstring(self.xml)
        bass = next(p for p in root.findall("part") if p.get("id") == "P_BASS")
        self.assertEqual(len(bass.findall(".//harmony")), 22)

    def test_musicxml_reports_its_own_losses(self):
        report = musicxml_loss_report(self.score)
        fields = report["unrepresentable_fields"]
        for required in ("confidence", "evidence_type", "provenance",
                         "alternatives", "identity_importance",
                         "declared_unknown_duration"):
            self.assertIn(required, fields)
        self.assertGreater(fields["confidence"], 0)
        self.assertEqual(fields["declared_unknown_duration"], 227)

    def test_musicxml_carries_no_canonical_only_element_or_attribute(self):
        """The export must not smuggle canonical-only fields into MusicXML.

        Prose in <encoding-description> may legitimately name them; what must
        never appear is an element or attribute of that name.
        """
        import xml.etree.ElementTree as ET
        root = ET.fromstring(self.xml)
        banned = {"confidence", "confidence_band", "evidence_type",
                  "provenance", "source_artifact", "source_record_id",
                  "identity_required", "identity_importance",
                  "declared_unknown_duration", "alternatives",
                  "quantization_deviation_divisions", "observed_divisions",
                  "duration_proxy", "instrument_specificity"}
        for element in root.iter():
            self.assertNotIn(element.tag, banned, element.tag)
            for attribute in element.attrib:
                self.assertNotIn(attribute, banned, attribute)

    # ----------------------------------------------------------- gates

    def test_all_assertable_gates_pass(self):
        result = run_all_gates(self.score, ANALYSIS, self.xml)
        self.assertEqual(result["failed"], [])
        self.assertEqual(result["evidence_required"],
                         ["MUSICXML_READABLE"])

    def test_readability_is_never_self_certified(self):
        gate = [g for g in run_all_gates(self.score, ANALYSIS, self.xml)["gates"]
                if g["gate"] == "MUSICXML_READABLE"][0]
        self.assertEqual(gate["status"], "EVIDENCE_REQUIRED")
        self.assertEqual(gate["evidence"]["can_a_musician_read_this"],
                         "UNVERIFIED - requires human judgement")

    # ----------------------------------------------------- serialisation

    def test_score_is_deterministic(self):
        again = build_score_from_artifacts(ANALYSIS)
        self.assertEqual(json.dumps(again.to_dict(), sort_keys=True),
                         json.dumps(self.score.to_dict(), sort_keys=True))

    def test_score_is_json_serialisable(self):
        text = json.dumps(self.score.to_dict(), ensure_ascii=False)
        self.assertEqual(json.loads(text)["schema_version"], "SCORE-0.1")

    def test_every_part_declares_instrument_and_family(self):
        self.assertEqual(len(self.score.parts), 2)
        for part in self.score.parts:
            self.assertIn(part.family, sm.FAMILIES)
            self.assertTrue(part.instrument)
            self.assertIn(part.instrument_specificity,
                          sm.INSTRUMENT_SPECIFICITY)
            self.assertTrue(part.source_artifact)
            self.assertTrue(part.voices)

    def test_polyphony_is_representable_and_not_capped(self):
        """The score must not inherit the performer's monophony limit."""
        kick = next(v for p in self.score.parts for v in p.voices
                    if v.role == "UNPITCHED_KICK")
        snare = next(v for p in self.score.parts for v in p.voices
                     if v.role == "UNPITCHED_SNARE")
        overlapping = set()
        for k in kick.events:
            for s in snare.events:
                if k.position.bar != s.position.bar:
                    continue
                if k.position.divisions == s.position.divisions:
                    overlapping.add(k.position.bar)
        self.assertTrue(overlapping,
                        "unpitched voices should sound simultaneously")


if __name__ == "__main__":
    unittest.main()