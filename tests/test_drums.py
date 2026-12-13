import json
import unittest
from pathlib import Path
from rebuilder.arrangement import validate_eab, compute_readiness

REPO = Path(__file__).resolve().parents[1]
COMPONENTS = ("kick", "snare", "hat")


def load(name):
    return json.loads((REPO / "analysis" / name).read_text(encoding="utf-8"))


class DrumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.perf = load("drum_performance.json")
        cls.eab = load("enriched_arrangement_blueprint.json")
        cls.m1_2 = load("timed_chord_events.json")

    def test_bars_analyzed(self):
        self.assertEqual(self.perf["summary"]["bars_analyzed"], 22)
        self.assertEqual(len(self.perf["groove_evidence"]["bar_rms"]), 22)

    def test_events_valid(self):
        self.assertGreater(len(self.perf["detected_events"]), 100)
        for e in self.perf["detected_events"]:
            self.assertIn(e["component"], COMPONENTS)
            self.assertGreaterEqual(e["bar"], 1)
            self.assertLessEqual(e["bar"], 22)
            self.assertGreaterEqual(e["beat"], 1)
            self.assertLessEqual(e["beat"], 4)
            self.assertGreaterEqual(e["pos16"], 0)
            self.assertLessEqual(e["pos16"], 15)
            self.assertGreaterEqual(e["velocity"], 0.0)
            self.assertLessEqual(e["velocity"], 1.0)
            self.assertGreaterEqual(e["confidence"], 0.0)
            self.assertLessEqual(e["confidence"], 1.0)
            self.assertTrue(e["provenance"])

    def test_patterns_valid(self):
        self.assertGreaterEqual(len(self.perf["patterns"]), 3)
        for p in self.perf["patterns"]:
            self.assertTrue(p["id"] and p["bars"])
            for pos in p["kick"] + p["snare"]:
                self.assertGreaterEqual(pos, 0)
                self.assertLessEqual(pos, 15)
            self.assertTrue(p["confidence"] > 0)

    def test_bar_map_covers_all_bars(self):
        self.assertEqual(sorted(map(int, self.perf["bar_pattern_map"])),
                         list(range(1, 23)))

    def test_repetition_found(self):
        counts = {}
        for bar, pid in self.perf["bar_pattern_map"].items():
            counts.setdefault(pid, []).append(int(bar))
        repeated = {k: v for k, v in counts.items() if len(v) > 1}
        self.assertTrue(repeated, "no repeated pattern discovered")

    def test_fills_cite_bars(self):
        self.assertGreaterEqual(len(self.perf["fills"]), 1)
        for f in self.perf["fills"]:
            self.assertGreaterEqual(f["bar"], 1)
            self.assertLessEqual(f["bar"], 22)

    def test_groove_contract(self):
        groove = self.eab["groove"]
        for key in ("feel", "subdivision", "swing", "push_pull",
                    "accent_pattern", "syncopation", "humanization"):
            self.assertTrue(groove[key] not in ("UNKNOWN", "UNSPECIFIED", None),
                            f"groove.{key} still unknown")
        self.assertGreaterEqual(groove["confidence"], 0.5)
        self.assertTrue(groove["provenance"])

    def test_drum_contract_filled(self):
        drums = self.eab["instruments"]["drums"]
        for key in ("role", "kit_family", "pattern", "kick_pattern",
                    "snare_pattern", "hat", "ghost_notes",
                    "fill_probability", "section_end_fill", "intensity"):
            self.assertTrue(drums[key] not in ("UNKNOWN", "UNSPECIFIED", None),
                            f"drums.{key} still unknown")
        self.assertGreaterEqual(drums["confidence"], 0.5)

    def test_other_instruments_untouched(self):
        for inst in ("bass", "guitar", "piano"):
            perf = self.eab["instruments"][inst]
            musical = [v for k, v in perf.items()
                       if k not in ("confidence", "provenance")]
            self.assertTrue(all(v in ("UNKNOWN", "UNSPECIFIED") for v in musical),
                            f"{inst} was modified by the drum stage")
            self.assertEqual(perf["confidence"], 0.0)

    def test_readiness(self):
        ready = self.eab["readiness"]
        self.assertTrue(ready["groove_ready"])
        self.assertTrue(ready["drums_ready"])
        self.assertFalse(ready["structure_ready"])
        self.assertFalse(ready["generation_ready"])
        self.assertEqual(ready, compute_readiness(self.eab))

    def test_eab_still_valid(self):
        self.assertEqual(validate_eab(self.eab), [])

    def test_harmony_preserved(self):
        self.assertEqual(len(self.eab["harmony"]), 22)
        for new, old in zip(self.eab["harmony"], self.m1_2["events"]):
            self.assertEqual(new["chord"], old["chord"])
            self.assertEqual(new["evidence"], old["evidence_type"])

    def test_m1_1_m1_2_intact(self):
        bp = json.loads((REPO / "music_blueprint.json").read_text(encoding="utf-8"))
        self.assertEqual(len(bp["measured"]["chord_observations"]), 45)
        self.assertEqual(len(bp["timed_chord_events"]), 22)
        self.assertEqual(bp["m1_2"]["G3"], "PASS")


if __name__ == "__main__":
    unittest.main()
