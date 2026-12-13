import json
import unittest
from pathlib import Path
from rebuilder.groove_model import (
    ABSTRACTION_VERSION, EVENT_CLASSES,
    validate_abstraction, continuity_stats,
)

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_assets as ext  # noqa: E402
REPO = Path(__file__).resolve().parents[1]
GUARD_HASHES = {
    "analysis/drum_performance.json":
        "42680C425F762692EEC3E5A7DD0E1EE7F320648699904F382B2BFF16B44E9EBA",
    "analysis/enriched_arrangement_blueprint.json":
        "EB36F4038A2E7202FD35881DF27698B21C0FD19502E31C44C498918A20CD6C5F",
    "validation/m2r3/drums_candidate.mid":
        "F13C9D535DD6AF5C070ECC4CFFD3BC49ED197CE259FDE67D4E7CAD518C9E4959",
    "music_blueprint.json":
        "145266AD85431B29BE658576D90997A3E53EAF59148A31BDFBB8DAC302137503",
    "analysis/timed_chord_events.json":
        "BD9C2E949BC8C133213B85109CDAB75445C1AFCC950A88C28C025EB0A60ECD3A",
}

import hashlib


def load(name):
    return json.loads((REPO / "analysis" / name).read_text(encoding="utf-8"))


class GrooveAbstractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load("drum_groove_abstraction.json")
        cls.perf = load("drum_performance.json")
        cls.eab = load("enriched_arrangement_blueprint.json")

    def test_version(self):
        self.assertEqual(self.doc["version"], ABSTRACTION_VERSION)

    def test_hits_preserved(self):
        self.assertEqual(len(self.perf["detected_events"]), 227)
        self.assertEqual(self.doc["source_evidence"]["detected_hits"], 227)

    def test_patterns_preserved(self):
        self.assertEqual(len(self.perf["patterns"]), 14)
        self.assertEqual(self.doc["source_evidence"]["observed_patterns"], 14)

    def test_skeleton_schema(self):
        self.assertGreaterEqual(len(self.doc["skeletons"]), 1)
        sk = self.doc["skeletons"][0]
        self.assertEqual(sk["meter"], "4/4")
        self.assertIn(4, sk["snare_backbeat"])
        self.assertIn(12, sk["snare_backbeat"])
        self.assertTrue(sk["essential_events"])
        self.assertTrue(sk["optional_event_zones"])

    def test_event_classes(self):
        classes = [e["class"] for e in self.doc["event_classes"]]
        self.assertEqual(len(classes), 227)
        self.assertTrue(all(c in EVENT_CLASSES for c in classes))
        self.assertLess(classes.count("ESSENTIAL"), classes.count("SUPPORTING") + classes.count("ORNAMENTAL"))
        backbeat = [e for e in self.doc["event_classes"]
                    if e["component"] == "snare" and e["pos16"] in (4, 12)]
        self.assertTrue(backbeat)
        self.assertTrue(all(e["class"] in ("ESSENTIAL", "SUPPORTING") for e in backbeat))

    def test_family_schema(self):
        self.assertLess(len(self.doc["groove_families"]), 14)
        for fam in self.doc["groove_families"]:
            self.assertTrue(fam["bars"])
            self.assertTrue(fam["allowed_variations"])

    def test_variations_belong(self):
        fams = {f["id"] for f in self.doc["groove_families"]}
        for var in self.doc["variations"]:
            self.assertIn(var["family_id"], fams)

    def test_fills_resolve(self):
        fams = {f["id"] for f in self.doc["groove_families"]}
        for fill in self.doc["fills"]:
            self.assertIn(fill["entry_from_family"], fams)
            self.assertIn(fill["resolution_to_family"], fams)
            self.assertIn("target_accent", fill)

    def test_transitions(self):
        self.assertGreaterEqual(len(self.doc["transitions"]), 1)
        for tr in self.doc["transitions"]:
            self.assertIn(tr["type"], ("break", "instrument_entry", "instrument_exit",
                                       "stop", "crescendo", "crash_entry",
                                       "reduced_groove", "full_kit_reentry"))

    def test_bar_map_coverage(self):
        mp = self.doc["bar_performance_map"]
        self.assertEqual([e["bar"] for e in mp], list(range(1, 23)))

    def test_rest_preservation(self):
        mp = {e["bar"]: e for e in self.doc["bar_performance_map"]}
        for bar in (4, 17, 22):
            self.assertIsNone(mp[bar]["family"], f"bar {bar}")
            self.assertIsNotNone(mp[bar]["transition"], f"bar {bar}")

    def test_provenance_kinds(self):
        def kinds(node):
            return {p["kind"] for p in node.get("provenance", []) if isinstance(p, dict)}
        for sk in self.doc["skeletons"]:
            self.assertTrue(kinds(sk) <= {"DERIVED_FROM_EVIDENCE", "INFERRED_MUSICAL_STRUCTURE"})
        self.assertIn("DERIVED_FROM_EVIDENCE", kinds(self.doc["groove_families"][0]))

    def test_continuity(self):
        stats = continuity_stats(self.doc)
        self.assertGreater(stats["bars_with_same_family_as_previous"], 0)
        from rebuilder.groove_model import check_continuity
        self.assertEqual(check_continuity(self.doc), [])

    def test_readiness(self):
        self.assertTrue(self.doc["readiness"]["drum_abstraction_ready"])

    def test_eab_preserved(self):
        import hashlib
        for rel, expected in GUARD_HASHES.items():
            if rel.startswith("analysis/enriched") or rel.startswith("music_blueprint"):
                got = hashlib.sha256((REPO / rel).read_bytes()).hexdigest().upper()
                self.assertEqual(got, expected, rel)

    def test_m1_1_m1_2_preserved(self):
        bp = json.loads((REPO / "music_blueprint.json").read_text(encoding="utf-8"))
        self.assertEqual(len(bp["measured"]["chord_observations"]), 45)
        self.assertEqual(len(bp["timed_chord_events"]), 22)
        self.assertEqual(len(self.eab["harmony"]), 22)

    def test_old_midi_preserved(self):
        import hashlib
        got = hashlib.sha256((REPO / "validation/m2r3/drums_candidate.mid").read_bytes()).hexdigest().upper()
        self.assertEqual(got, GUARD_HASHES["validation/m2r3/drums_candidate.mid"])

    def test_wavs_untouched(self):
        ext.require_external("validation/m2r4/drums_render_01.wav")
        rep = json.loads((REPO / "validation/m2r4/render_report.json").read_text(encoding="utf-8"))
        for name, r in rep["renders"].items():
            ext.require_external(f"validation/m2r4/{name}")
            got = hashlib.sha256((REPO / "validation/m2r4" / name).read_bytes()).hexdigest()
            self.assertEqual(got, r["sha256"], name)


if __name__ == "__main__":
    unittest.main()
