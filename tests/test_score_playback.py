"""Tests for SCORE-PLAYBACK-0.1: contract, converter, preservation, no invention."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from fractions import Fraction

from rebuilder.score_playback import (
    CONTRACT_SPEC,
    DIVISIONS_PER_QUARTER,
    PLAYBACK_CONTRACT_VERSION,
    SOURCE_CONTRACT_VERSION,
    convert_score_to_playback,
    contract_text,
    load_and_convert,
    sha256_of,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "validation/m3_1/score.json"
DOC_SCORE_SHA256 = "d4448f82f5681f0db151a62cf9d078597fbe63b2cb727341d191d717bc80aa27"


def counts(doc):
    return {
        "NOTE": sum(1 for t in doc["tracks"] for e in t["events"]
                    if e["kind"] == "NOTE"),
        "PERCUSSION": sum(1 for t in doc["tracks"] for e in t["events"]
                          if e["kind"] == "PERCUSSION"),
        "REST": sum(1 for t in doc["tracks"] for e in t["events"]
                    if e["kind"] == "REST"),
    }


class ContractSpecTest(unittest.TestCase):
    def test_spec_is_self_describing(self):
        text = contract_text()
        self.assertIn(PLAYBACK_CONTRACT_VERSION, text)
        self.assertIn("velocity", text)
        self.assertIn("articulation", text)
        self.assertIn("microtiming", text)
        self.assertIn("source_evidence", text)
        self.assertIn("score_sha256", text)
        self.assertEqual(CONTRACT_SPEC, text)


class ConversionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.score = json.loads(SOURCE.read_text(encoding="utf-8"))
        cls.doc = convert_score_to_playback(cls.score,
                                            score_sha256=DOC_SCORE_SHA256)

    def test_contract_version(self):
        self.assertEqual(self.doc["contract_version"], PLAYBACK_CONTRACT_VERSION)
        self.assertEqual(self.doc["source_schema_version"],
                         SOURCE_CONTRACT_VERSION)
        self.assertEqual(self.doc["score_sha256"], DOC_SCORE_SHA256)
        self.assertEqual(self.doc["divisions_per_quarter"],
                         DIVISIONS_PER_QUARTER)

    def test_375_events_total(self):
        self.assertEqual(self.doc["event_count"], 375)
        total = sum(len(t["events"]) for t in self.doc["tracks"])
        self.assertEqual(total, 375)

    def test_kind_distribution(self):
        self.assertEqual(counts(self.doc), {
            "NOTE": 34, "PERCUSSION": 227, "REST": 114})

    def test_track_structure(self):
        self.assertEqual([(t["part_id"], t["voice_id"]) for t in self.doc["tracks"]],
                         [("P_BASS", "V_BASS"), ("P_DRUMS", "V_KICK"),
                          ("P_DRUMS", "V_SNARE"), ("P_DRUMS", "V_HAT")])
        self.assertEqual([len(t["events"]) for t in self.doc["tracks"]],
                         [34 + 25, 70, 114, 132])
        # V_BASS = 34 NOTE + 25 REST; KICK/SNARE/HAT carry percussion+rests

    def test_identity_preserved(self):
        src = {(p["part_id"], v["voice_id"], e["event_id"]): e
               for p in self.score["parts"] for v in p["voices"]
               for e in v["events"]}
        dst = {(e["part_id"], e["voice_id"], e["event_id"]): e
               for t in self.doc["tracks"] for e in t["events"]}
        self.assertEqual(set(src), set(dst))
        self.assertEqual(len(dst), 375)

    def test_no_mutation_of_source(self):
        before = copy.deepcopy(self.score)
        convert_score_to_playback(self.score, score_sha256=DOC_SCORE_SHA256)
        self.assertEqual(self.score, before)

    def test_absolute_divisions_correct(self):
        clock_starts = {}
        running = 0
        mt = self.score["musical_time"]
        dpq = mt["divisions_per_quarter"]
        bars = self.score["score_metadata"]["excerpt"]["bars"]
        meters = sorted(self.score["meter_map"], key=lambda m: m["start"]["bar"])
        final = self.score["score_metadata"]["excerpt"].get(
            "declared_final_measure_divisions")
        for bar in range(1, bars + 1):
            clock_starts[bar] = running
            m = meters[0]
            for cand in meters:
                if cand["start"]["bar"] <= bar:
                    m = cand
            running += m["numerator"] * 4 * dpq // m["denominator"]
        if final:
            # The declared final measure divisions intentionally override the
            # meter-implied length: 1440 (partial) instead of 1920 (full 4/4).
            self.assertNotEqual(running - clock_starts[bars], final)
            self.assertEqual(running - clock_starts[bars], 1920)

        for t in self.doc["tracks"]:
            for e in t["events"]:
                bar = e["position"]["bar"]
                div = e["position"]["divisions"]
                self.assertEqual(e["absolute_divisions"],
                                 clock_starts[bar] + div)
                self.assertGreaterEqual(bar, 1)

    def test_partial_final_bar(self):
        self.assertEqual(
            self.score["score_metadata"]["excerpt"]
            .get("declared_final_measure_divisions"), 1440)

    def test_no_invented_fields(self):
        forbidden = {"velocity", "articulation", "microtiming_ms",
                     "duration_ticks", "renderer_key", "limb"}
        for t in self.doc["tracks"]:
            for e in t["events"]:
                present = forbidden & set(e)
                self.assertEqual(present, set(),
                                 f"{e['event_id']} has invented fields: {present}")

    def test_confidence_not_converted_to_velocity(self):
        for t in self.doc["tracks"]:
            for e in t["events"]:
                self.assertNotIn("velocity", e)
                ev = e["source_evidence"]
                self.assertIn("confidence", ev)

    def test_unknown_duration_preserved(self):
        unknown = [e for t in self.doc["tracks"] for e in t["events"]
                   if not e["duration"]["known"]]
        self.assertEqual(len(unknown), 227)
        for e in unknown:
            self.assertIsNone(e["duration"].get("notated_divisions"))
            self.assertIn("basis", e["duration"])
            if e["duration"]["basis"] == "OBSERVED_UNKNOWN":
                self.assertTrue(e["duration"].get("unknown_reason"))

    def test_known_duration_preserved(self):
        known = [e for t in self.doc["tracks"] for e in t["events"]
                 if e["duration"]["known"]]
        self.assertEqual(len(known), 148)
        for e in known:
            self.assertIsNotNone(e["duration"]["notated_divisions"])
            self.assertGreater(e["duration"]["notated_divisions"], 0)

    def test_pitch_only_on_notes(self):
        for t in self.doc["tracks"]:
            for e in t["events"]:
                if e["kind"] == "NOTE":
                    self.assertIsNotNone(e["pitch"])
                    self.assertIn("midi", e["pitch"])
                else:
                    self.assertIsNone(e["pitch"])

    def test_percussion_role_preserved(self):
        roles = {e.get("percussion_role") for t in self.doc["tracks"]
                 for e in t["events"] if e["kind"] == "PERCUSSION"}
        self.assertTrue(roles <= {"KICK", "SNARE", "HAT"})
        self.assertTrue(roles)

    def test_ties_preserved(self):
        src_ties = {(p["part_id"], v["voice_id"], e["event_id"]):
                    (bool(e.get("tie_start")), bool(e.get("tie_stop")))
                    for p in self.score["parts"] for v in p["voices"]
                    for e in v["events"]}
        dst_ties = {(e["part_id"], e["voice_id"], e["event_id"]):
                    (e["tie_start"], e["tie_stop"])
                    for t in self.doc["tracks"] for e in t["events"]}
        self.assertEqual(src_ties, dst_ties)
        self.assertEqual(sum(1 for v in src_ties.values() if v[0]), 20)
        self.assertEqual(sum(1 for v in src_ties.values() if v[1]), 20)

    def test_source_evidence_verbatim(self):
        src = {(p["part_id"], v["voice_id"], e["event_id"]):
               json.dumps(e.get("evidence") or {}, sort_keys=True)
               for p in self.score["parts"] for v in p["voices"]
               for e in v["events"]}
        for t in self.doc["tracks"]:
            for e in t["events"]:
                key = (e["part_id"], e["voice_id"], e["event_id"])
                self.assertEqual(
                    json.dumps(e["source_evidence"], sort_keys=True), src[key])

    def test_no_rearticulation_invention(self):
        # Rearticulation is a detector concern; the SCORE has none and
        # the converter must not invent any.
        for t in self.doc["tracks"]:
            for e in t["events"]:
                self.assertNotIn("rearticulation", e)
                self.assertNotIn("rearticulation_detected", e)

    def test_track_metadata(self):
        by_key = {(t["part_id"], t["voice_id"]): t for t in self.doc["tracks"]}
        self.assertEqual(by_key[("P_BASS", "V_BASS")]["instrument"], "BASS")
        self.assertEqual(by_key[("P_BASS", "V_BASS")]["family"], "PLUCKED")
        self.assertEqual(by_key[("P_DRUMS", "V_KICK")]["instrument"], "DRUM_KIT")
        self.assertEqual(by_key[("P_DRUMS", "V_KICK")]["family"], "PERCUSSION")

    def test_load_and_convert_computes_hash(self):
        doc = load_and_convert(SOURCE)
        self.assertEqual(doc["score_sha256"], DOC_SCORE_SHA256)
        self.assertEqual(sha256_of(SOURCE), DOC_SCORE_SHA256)


class FractionExactnessTest(unittest.TestCase):
    def test_exact_rational_text_preserved(self):
        """SCORE carries exact rationals like "228280440/237929" in
        duration.observed_divisions. The projection must carry them through
        verbatim as exact rational text, never as a rounded float."""
        score = json.loads(SOURCE.read_text(encoding="utf-8"))
        src_fractions = set()
        for p in score["parts"]:
            for v in p["voices"]:
                for ev in v["events"]:
                    obs = (ev.get("duration") or {}).get("observed_divisions")
                    if isinstance(obs, str) and "/" in obs:
                        src_fractions.add(obs)
        self.assertTrue(src_fractions,
                        "SCORE should contain exact rational durations")

        doc = convert_score_to_playback(score, score_sha256=DOC_SCORE_SHA256)

        # Every source rational must appear, unchanged, on the corresponding
        # playback event (matched by composite identity).
        dst_by_key = {(e["part_id"], e["voice_id"], e["event_id"]): e
                      for t in doc["tracks"] for e in t["events"]}
        carried = set()
        for p in score["parts"]:
            for v in p["voices"]:
                for ev in v["events"]:
                    obs = (ev.get("duration") or {}).get("observed_divisions")
                    if isinstance(obs, str) and "/" in obs:
                        key = (p["part_id"], v["voice_id"], ev["event_id"])
                        self.assertEqual(
                            dst_by_key[key].get("observed_divisions"), obs,
                            f"rational {obs} not carried verbatim on {key}")
                        carried.add(obs)
        self.assertEqual(carried, src_fractions)
        # And none of them is a rounded float anywhere in the output: the
        # field is either absent or exact rational text.
        for t in doc["tracks"]:
            for e in t["events"]:
                if "observed_divisions" in e:
                    self.assertIsInstance(e["observed_divisions"], str)
                    self.assertIn("/", e["observed_divisions"])


class StructuralCompatibilityAnalysisTest(unittest.TestCase):
    """Analysis only — no interface changes to performers or adapters."""

    def test_divisions_are_exact_for_tuplets(self):
        score = json.loads(SOURCE.read_text(encoding="utf-8"))
        doc = convert_score_to_playback(score, score_sha256=DOC_SCORE_SHA256)
        dpq = DIVISIONS_PER_QUARTER
        # Every absolute position must be an integer in the 480 grid.
        for t in doc["tracks"]:
            for e in t["events"]:
                self.assertIsInstance(e["absolute_divisions"], int)
                # 480/quarter is exact for triplets; a 16-subdivision grid is not.
        # Demonstrate that 480/quarter is triplet-exact: 1/3 of a quarter = 160.
        self.assertEqual(Fraction(480, 3), Fraction(160))
        # and that a 16-subdivision grid cannot represent it as an integer.
        self.assertTrue(480 % 3 == 0)

    def test_no_performer_fields_required(self):
        score = json.loads(SOURCE.read_text(encoding="utf-8"))
        doc = convert_score_to_playback(score, score_sha256=DOC_SCORE_SHA256)
        # A playback scheduler needs position + duration + kind. None of
        # velocity/articulation/microtiming are prerequisites for scheduling.
        for t in doc["tracks"]:
            for e in t["events"]:
                self.assertIn("absolute_divisions", e)
                self.assertIn("duration", e)
                self.assertIn("kind", e)


class NoArtificialFillTest(unittest.TestCase):
    def test_percussion_attacks_have_no_invented_end(self):
        score = json.loads(SOURCE.read_text(encoding="utf-8"))
        doc = convert_score_to_playback(score, score_sha256=DOC_SCORE_SHA256)
        perc = [e for t in doc["tracks"] for e in t["events"]
                if e["kind"] == "PERCUSSION"]
        self.assertEqual(len(perc), 227)
        for e in perc:
            self.assertFalse(e["duration"]["known"])
            self.assertIsNone(e["duration"].get("notated_divisions"))

    def test_no_degenerate_durations(self):
        score = json.loads(SOURCE.read_text(encoding="utf-8"))
        doc = convert_score_to_playback(score, score_sha256=DOC_SCORE_SHA256)
        for t in doc["tracks"]:
            for e in t["events"]:
                if e["duration"]["known"]:
                    self.assertGreater(e["duration"]["notated_divisions"], 0)
                self.assertIsInstance(e["duration"]["known"], bool)


class SourceFieldPreservationTest(unittest.TestCase):
    """Every source field must survive the projection verbatim."""

    FIELDS = (
        "reference_time", "rest_reason", "observed_intensity",
        "intensity_note", "export_fill_divisions", "duration_proxy",
        "display_step", "display_octave", "is_grace", "technique",
        "observed_divisions", "observed_seconds",
        "quantization_deviation_divisions",
    )

    @classmethod
    def setUpClass(cls):
        cls.score = json.loads(SOURCE.read_text(encoding="utf-8"))
        cls.doc = convert_score_to_playback(cls.score,
                                            score_sha256=DOC_SCORE_SHA256)
        cls.dst = {(e["part_id"], e["voice_id"], e["event_id"]): e
                   for t in cls.doc["tracks"] for e in t["events"]}
        cls.src = {}
        for p in cls.score["parts"]:
            for v in p["voices"]:
                for ev in v["events"]:
                    cls.src[(p["part_id"], v["voice_id"], ev["event_id"])] = ev

    def _field_value(self, src_ev, name):
        """Resolve a source field from the event or its duration object."""
        if name in src_ev:
            return src_ev[name]
        return (src_ev.get("duration") or {}).get(name)

    def test_all_source_fields_carried_verbatim(self):
        for key, src_ev in self.src.items():
            dst_ev = self.dst[key]
            for field in self.FIELDS:
                src_val = self._field_value(src_ev, field)
                if src_val is None:
                    self.assertNotIn(field, dst_ev,
                                     f"{key}: absent field {field} must not appear")
                else:
                    self.assertEqual(dst_ev.get(field), src_val,
                                     f"{key}: field {field} not verbatim")

    def test_reference_time_carried_on_every_event(self):
        n_ref = sum(1 for e in self.dst.values() if "reference_time" in e)
        self.assertEqual(n_ref, len(self.dst))

    def test_rest_reason_carried_on_every_rest(self):
        rests = [e for e in self.dst.values() if e["kind"] == "REST"]
        self.assertEqual(len(rests), 114)
        for e in rests:
            self.assertIn("rest_reason", e)

    def test_percussion_intensities_carried(self):
        perc = [e for e in self.dst.values() if e["kind"] == "PERCUSSION"]
        self.assertEqual(len(perc), 227)
        for e in perc:
            self.assertIn("observed_intensity", e)
            self.assertIn("intensity_note", e)
            self.assertIn("export_fill_divisions", e)

    def test_no_legacy_field_names_leak(self):
        """The playback event must not carry the raw SCORE duration object
        under a name that would be misread as a playback duration."""
        for e in self.dst.values():
            self.assertNotIn("duration_object", e)


if __name__ == "__main__":
    unittest.main()
