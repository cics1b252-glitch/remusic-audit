import json
import unittest
from pathlib import Path
from rebuilder.harmony import (
    validate_timed_chord_events, coverage_seconds, VALID_EVIDENCE_TYPES,
)

REPO = Path(__file__).resolve().parents[1]
START, END = 145.0, 190.0


def load_artifact():
    return json.loads((REPO / "analysis" / "timed_chord_events.json").read_text(encoding="utf-8"))


class HarmonyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load_artifact()
        cls.events = cls.doc["events"]
        cls.blueprint = json.loads((REPO / "music_blueprint.json").read_text(encoding="utf-8"))

    def test_artifact_meta(self):
        self.assertEqual(self.doc["stage"], "M1.2")
        self.assertEqual(self.doc["key"], "D major")
        self.assertEqual(self.doc["gate"]["G3"], "PASS")
        self.assertEqual(self.doc["gate"]["reconstruction_authorized"], "YES")

    def test_structural_validation_clean(self):
        self.assertEqual(validate_timed_chord_events(self.events, START, END), [])

    def test_full_coverage(self):
        self.assertAlmostEqual(coverage_seconds(self.events), 45.0, places=3)
        self.assertEqual(self.events[0]["start_sec"], START)
        self.assertEqual(self.events[-1]["end_sec"], END)

    def test_evidence_types_valid_and_uncertainty_flagged(self):
        types = [ev["evidence_type"] for ev in self.events]
        self.assertTrue(all(t in VALID_EVIDENCE_TYPES for t in types))
        self.assertGreater(sum(1 for t in types if t == "OBSERVED"), 0)
        flagged = [ev for ev in self.events if ev["evidence_type"] in ("INFERRED", "UNCERTAIN")]
        self.assertTrue(flagged, "M1.2 must explicitly mark uncertain regions")
        for ev in flagged:
            self.assertTrue(ev["alternative"], f"event {ev['index']} lacks alternative")

    def test_observed_events_meet_confidence_floor(self):
        for ev in self.events:
            if ev["evidence_type"] == "OBSERVED":
                self.assertGreaterEqual(ev["confidence"], 0.6, f"event {ev['index']}")

    def test_blueprint_consistency(self):
        self.assertIn("timed_chord_events", self.blueprint)
        self.assertEqual(self.blueprint["timed_chord_events"], self.events)
        self.assertEqual(self.blueprint["m1_2"]["G3"], "PASS")
        self.assertEqual(self.blueprint["m1_2"]["reconstruction_authorized"], "YES")

    def test_m1_1_measured_keys_intact(self):
        measured = self.blueprint["measured"]
        self.assertEqual(len(measured["chord_observations"]), 45)
        self.assertEqual(self.blueprint["supplied_hypothesis"]["proposed_bpm"], 116.06597)


if __name__ == "__main__":
    unittest.main()
