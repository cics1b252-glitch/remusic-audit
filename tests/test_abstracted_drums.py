import hashlib
import json
import unittest
from pathlib import Path
from rebuilder.abstracted_drums import AbstractedDrumPerformanceAdapter
from rebuilder.arrangement import IRGC_VERSION

REPO = Path(__file__).resolve().parents[1]
M2R3B = REPO / "validation" / "m2r3b"
GUARD_HASHES = {
    "analysis/drum_performance.json":
        "42680C425F762692EEC3E5A7DD0E1EE7F320648699904F382B2BFF16B44E9EBA",
    "analysis/drum_groove_abstraction.json":
        "1DE206E36BE45E401C1849F3B4B444A6B89BA36F7F7E1156471E7D25741349B7",
    "analysis/enriched_arrangement_blueprint.json":
        "EB36F4038A2E7202FD35881DF27698B21C0FD19502E31C44C498918A20CD6C5F",
    "validation/m2r3/drums_candidate.mid":
        "F13C9D535DD6AF5C070ECC4CFFD3BC49ED197CE259FDE67D4E7CAD518C9E4959",
    "music_blueprint.json":
        "145266AD85431B29BE658576D90997A3E53EAF59148A31BDFBB8DAC302137503",
    "analysis/timed_chord_events.json":
        "BD9C2E949BC8C133213B85109CDAB75445C1AFCC950A88C28C025EB0A60ECD3A",
}


def load(rel):
    return json.loads((REPO / rel).read_text(encoding="utf-8"))


def make_adapter():
    return AbstractedDrumPerformanceAdapter(
        load("analysis/enriched_arrangement_blueprint.json"),
        load("analysis/drum_groove_abstraction.json"))


def make_request(seed=7):
    return {"contract_version": IRGC_VERSION,
            "song_id": "instrumental-rebuilder-excerpt-145-190",
            "instrument": "drums", "segment": {"start_bar": 1, "end_bar": 22},
            "musical_context": {}, "arrangement": {}, "performance": {},
            "generation": {"variation": 0.2, "humanization": "new",
                           "similarity_target": "arrangement", "seed": seed}}


class AbstractedDrumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = make_adapter()
        cls.result = cls.adapter.generate(make_request())
        cls.notes = cls.result["performance"]["notes"]
        cls.by_bar = {}
        for n in cls.notes:
            cls.by_bar.setdefault(n["bar"], []).append(n)

    def test_skeleton_execution(self):
        for bar in (2, 6, 10, 13):
            have = {(n["pos16"], n["gm"]) for n in self.by_bar.get(bar, [])}
            self.assertIn((0, 36), have, f"bar {bar} kick anchor")
            self.assertIn((4, 38), have, f"bar {bar} backbeat")
            self.assertIn((12, 38), have, f"bar {bar} backbeat")

    def test_gf_a_continuity(self):
        self.assertTrue(self.result["compliance"]["gf_a_continuity"])

    def test_gf_b_continuity(self):
        self.assertTrue(self.result["compliance"]["gf_b_continuity"])
        for bar in (9, 11, 16):
            self.assertFalse(any(n["gm"] == 36 for n in self.by_bar.get(bar, [])),
                             f"bar {bar} GF_B must stay kickless")

    def test_variation_modifier_behavior(self):
        self.assertTrue(any(n["pos16"] == 0 and n["gm"] == 38
                            for n in self.by_bar.get(10, [])),
                        "V04 beat-1 unison missing in bar 10")
        self.assertFalse(any(n["pos16"] == 14
                             for n in self.by_bar.get(12, [])),
                         "bar 12 has no pickup variation but plays one")

    def test_optional_zones_not_mandatory(self):
        self.assertFalse(any(n["pos16"] in (14, 15)
                             for n in self.by_bar.get(2, [])),
                         "optional pickup rendered without variation")

    def test_uncertain_not_replayed(self):
        detected = load("analysis/drum_performance.json")["detected_events"]
        uncertain = {(e["bar"], e["pos16"]) for e in detected if e["confidence"] < 0.45}
        lone = [s for s in uncertain
                if not any((e["bar"], e["pos16"]) == s and e["confidence"] >= 0.45
                           for e in detected)]
        replayed = [s for s in lone
                    if any((n["bar"], n["pos16"]) == s for n in self.notes)]
        self.assertLess(len(replayed), len(lone),
                        "weak detections replayed wholesale instead of modeled")

    def test_backbeat_stability(self):
        for bar in (2, 6, 7, 8, 10, 12, 13, 14, 15, 18, 19, 20):
            have = {n["pos16"] for n in self.by_bar.get(bar, [])
                    if n["gm"] == 38}
            self.assertTrue(4 in have or 12 in have, f"bar {bar} backbeat")

    def test_kick_anchors(self):
        for bar in (2, 6, 7, 8, 10, 12, 13, 14, 15, 18, 19, 20, 21):
            self.assertTrue(any(n["pos16"] == 0 and n["gm"] == 36
                                for n in self.by_bar.get(bar, [])),
                            f"bar {bar} kick anchor")

    def test_hat_continuity(self):
        for bar in (2, 6, 9, 10, 11, 12, 13, 14, 15, 16, 18, 19):
            have = {n["pos16"] for n in self.by_bar.get(bar, [])
                    if n["gm"] == 42}
            self.assertTrue({0, 4, 8, 12} <= have, f"bar {bar} hat pulse")

    def test_ghost_velocity_hierarchy(self):
        ghosts = [n["velocity"] for n in self.notes
                  if n["family"] == "GF_B"]
        backs = [n["velocity"] for n in self.notes
                 if n["family"] == "GF_A" and n["gm"] == 38
                 and n["pos16"] in (4, 12)]
        self.assertTrue(ghosts and backs)
        self.assertLess(max(ghosts), min(backs))

    def test_fill_01(self):
        late = {n["pos16"] for n in self.by_bar.get(7, []) if n["pos16"] >= 8}
        self.assertGreaterEqual(len(late), 3)
        self.assertTrue(any(n["gm"] == 49 and n["pos16"] == 0
                            for n in self.by_bar.get(8, [])))

    def test_fill_02(self):
        toms = [n for n in self.by_bar.get(20, []) if n["gm"] in (45, 47, 48, 50)]
        self.assertGreater(len(toms), 0)
        self.assertTrue(any(n["gm"] == 49 and n["pos16"] == 0
                            for n in self.by_bar.get(21, [])))

    def test_transitions(self):
        self.assertTrue(any(n["gm"] == 49 for n in self.by_bar.get(3, [])))
        self.assertEqual(self.by_bar.get(4, []), [])
        self.assertTrue(all(n["pos16"] in (14, 15) for n in self.by_bar.get(5, [])))
        self.assertEqual(self.by_bar.get(17, []), [])
        self.assertEqual(self.by_bar.get(22, []), [])

    def test_rests(self):
        for bar in (4, 17, 22):
            self.assertEqual([n for n in self.notes if n["bar"] == bar], [],
                             f"bar {bar} rest violated")

    def test_22_bar_coverage(self):
        sounding = {n["bar"] for n in self.notes} | {4, 17, 22}
        self.assertEqual(sounding, set(range(1, 23)))

    def test_tempo(self):
        self.assertAlmostEqual(self.adapter.bpm, 116.06597, places=5)

    def test_meter(self):
        from rebuilder.midi_drums import grid_tick, PPQ
        self.assertEqual(grid_tick(2, 0) - grid_tick(1, 0), 16 * (PPQ // 4))

    def test_deterministic_seed(self):
        again = make_adapter().generate(make_request())["performance"]["notes"]
        self.assertEqual(self.notes, again)
        other = make_adapter().generate(make_request(seed=99))["performance"]["notes"]
        skel = lambda ns: sorted((n["bar"], n["pos16"], n["gm"]) for n in ns)
        self.assertEqual(skel(self.notes), skel(other))
        self.assertNotEqual([n["offset_ms"] for n in self.notes],
                            [n["offset_ms"] for n in other])

    def test_microtiming_bounds(self):
        self.assertTrue(all(abs(n["offset_ms"]) <= 14.0 for n in self.notes))

    def test_provenance(self):
        for n in self.notes:
            self.assertTrue(n["family"] in ("GF_A", "GF_B") or n["transition"])
            self.assertEqual(n["skeleton"], "SK_BACKBEAT")
            self.assertEqual(n["source"], "abstraction")
            self.assertTrue(n["evidence"])

    def test_old_midi_unchanged(self):
        got = hashlib.sha256((REPO / "validation/m2r3/drums_candidate.mid").read_bytes())
        self.assertEqual(got.hexdigest().upper(),
                         GUARD_HASHES["validation/m2r3/drums_candidate.mid"])

    def test_evidence_unchanged(self):
        perf = load("analysis/drum_performance.json")
        self.assertEqual(len(perf["detected_events"]), 227)
        self.assertEqual(len(perf["patterns"]), 14)
        got = hashlib.sha256((REPO / "analysis/drum_performance.json").read_bytes())
        self.assertEqual(got.hexdigest().upper(),
                         GUARD_HASHES["analysis/drum_performance.json"])

    def test_abstraction_unchanged(self):
        got = hashlib.sha256((REPO / "analysis/drum_groove_abstraction.json").read_bytes())
        self.assertEqual(got.hexdigest().upper(),
                         GUARD_HASHES["analysis/drum_groove_abstraction.json"])

    def test_eab_unchanged(self):
        got = hashlib.sha256((REPO / "analysis/enriched_arrangement_blueprint.json").read_bytes())
        self.assertEqual(got.hexdigest().upper(),
                         GUARD_HASHES["analysis/enriched_arrangement_blueprint.json"])
        self.assertEqual(len(load("analysis/enriched_arrangement_blueprint.json")["harmony"]), 22)


if __name__ == "__main__":
    unittest.main()
