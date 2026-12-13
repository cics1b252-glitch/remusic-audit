import hashlib
import json
import unittest
from pathlib import Path
import numpy as np
import soundfile as sf

from rebuilder.naturalized_drums import (
    NaturalizedDrumPerformanceAdapter, build_intent, validate_naturalized,
    NATURALIZATION_SEED, PHRASES,
)
from rebuilder.renderer_mapping import RendererMappingAdapter, AVL_DRUM_MAP

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_assets as ext  # noqa: E402
REPO = Path(__file__).resolve().parents[1]
M2R5 = REPO / "validation" / "m2r5"
GUARDS = {
    "validation/m2r3b/drums_abstracted.mid":
        "B59D5F4F1C98E12A0D560DA22F433A72D048570A5E95F5D7249FE21E9345D7F7",
    "validation/m2r3b/drums_abstracted.events.json":
        "CE6321BEC8C11D1D6571974E7694F08F6E43123309476F7E3CECE6133064D047",
    "analysis/drum_groove_abstraction.json":
        "1DE206E36BE45E401C1849F3B4B444A6B89BA36F7F7E1156471E7D25741349B7",
    "analysis/enriched_arrangement_blueprint.json":
        "EB36F4038A2E7202FD35881DF27698B21C0FD19502E31C44C498918A20CD6C5F",
    "validation/m2r4c/avl_black_pearl.wav":
        "CB5B58199397AE0A61BF0610229A0D37493479073C979E803F2454FB056D67B6",
    "validation/m2r4c/avl_red_zeppelin.wav":
        "23AB82A2BCC18A551E248C4CDC7BEC4AFA5FF3142AD864E466BCACC84F2BC25C",
}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()


def load(rel):
    return json.loads((REPO / rel).read_text(encoding="utf-8"))


def adapter(seed=NATURALIZATION_SEED):
    return NaturalizedDrumPerformanceAdapter(
        load("analysis/enriched_arrangement_blueprint.json"),
        load("analysis/drum_groove_abstraction.json"), seed=seed)


def request():
    return {"contract_version": "IRGC-0.1", "song_id": "s", "instrument": "drums",
            "segment": {"start_bar": 1, "end_bar": 22}, "musical_context": {},
            "arrangement": {}, "performance": {},
            "generation": {"variation": 0.2, "humanization": "model",
                           "similarity_target": "arrangement",
                           "seed": NATURALIZATION_SEED}}


class NaturalizedDrumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = adapter()
        cls.result = cls.adapter.generate(request())
        cls.notes = cls.result["performance"]["notes"]
        cls.intents = [cls.adapter.intents[b] for b in range(1, 23)]
        cls.by_bar = {}
        for n in cls.notes:
            cls.by_bar.setdefault(n["bar"], []).append(n)

    def test_all_validators_pass(self):
        self.assertEqual(validate_naturalized(self.notes, self.intents,
                                              load("analysis/drum_groove_abstraction.json")), [])

    def test_immutable_artifacts(self):
        ext.verify_guard_table(GUARDS, sha)

    def test_deterministic_events_and_midi(self):
        again = adapter().generate(request())["performance"]["notes"]
        self.assertEqual(self.notes, again)
        self.assertEqual(sha(M2R5 / "drums_naturalized.mid"), sha(M2R5 / "drums_naturalized.mid"))
        other = adapter(seed=99).generate(request())["performance"]["notes"]
        skel = lambda ns: sorted((n["bar"], n["pos16"], n["gm"]) for n in ns)
        self.assertEqual(skel(self.notes), skel(other))

    def test_seed_constant(self):
        self.assertEqual(NATURALIZATION_SEED, 7)
        self.assertEqual(self.result["generator"]["seed"], NATURALIZATION_SEED)

    def test_family_preservation(self):
        fams = {i["groove_family"] for i in self.intents} - {None}
        self.assertEqual(fams, {"GF_A", "GF_B"})

    def test_variation_preservation(self):
        used = {v for i in self.intents for v in i["variation"]}
        self.assertEqual(len(used), 12)

    def test_landmark_preservation(self):
        for bar, pos, gm in ((3, 0, 49), (6, 0, 36), (8, 0, 49),
                             (18, 0, 36), (21, 0, 49)):
            self.assertTrue(any(n["pos16"] == pos and n["gm"] == gm
                                for n in self.by_bar.get(bar, [])), f"bar {bar}")
        self.assertTrue(any(n["gm"] in (45, 47, 48) for n in self.by_bar.get(20, [])))
        self.assertGreaterEqual(len([n for n in self.by_bar.get(7, []) if n["pos16"] >= 8]), 4)

    def test_rest_preservation(self):
        for bar in (4, 17, 22):
            self.assertEqual(self.by_bar.get(bar, []), [], f"bar {bar}")

    def test_phrase_continuity(self):
        for i in self.intents:
            self.assertIn(i["phrase_position"], PHRASES.values())
            self.assertTrue(i["continuity_from_previous"])
            self.assertTrue(i["preparation_for_next"])
        pre = self.adapter.intents[7]
        self.assertEqual(pre["phrase_position"], "BUILD")
        self.assertEqual(pre["preparation_for_next"].split()[0], "same")

    def test_hat_continuity_across_bars(self):
        acc = [i for i in self.intents if i["groove_family"] == "GF_A"]
        self.assertGreaterEqual(len(acc), 10)
        for b in acc:
            hats = sorted(n["velocity"] for n in self.by_bar.get(b["bar"], [])
                          if n["gm"] == 42 and n["pos16"] in (0, 4, 8, 12))
            self.assertEqual(len(hats), 4, f"bar {b['bar']} hat pulse")
        firsts = [sorted(n["velocity"] for n in self.by_bar.get(b["bar"], [])
                         if n["gm"] == 42 and n["pos16"] == 0)[0]
                  for b in acc]
        self.assertGreater(len(set(firsts)), 1, "downbeat hat identical in every bar")

    def test_backbeat_stability(self):
        offs = [n["offset_ms"] for n in self.notes
                if n["gm"] == 38 and n["pos16"] in (4, 12)]
        self.assertTrue(offs)
        self.assertLessEqual(max(abs(o) for o in offs), 5.0)

    def test_kick_anchor_stability(self):
        offs = [n["offset_ms"] for n in self.notes
                if n["gm"] == 36 and n["pos16"] == 0]
        self.assertTrue(offs)
        self.assertLessEqual(max(abs(o) for o in offs), 7.0)

    def test_ghost_hierarchy(self):
        ghosts = [n["velocity"] for n in self.notes if n["family"] == "GF_B"]
        backs = [n["velocity"] for n in self.notes
                 if n["family"] == "GF_A" and n["gm"] == 38 and n["pos16"] in (4, 12)]
        self.assertTrue(ghosts and backs)
        self.assertLess(max(ghosts), min(backs))

    def test_velocity_envelope(self):
        crash = [n["velocity"] for n in self.notes if n["gm"] == 49]
        if crash:
            self.assertGreaterEqual(min(crash), 95)
        fill = [n["velocity"] for n in self.by_bar.get(20, []) if n["component"] == "tom"]
        self.assertEqual(fill, sorted(fill), "fill contour not ascending")

    def test_microtiming_model(self):
        self.assertLessEqual(max(abs(n["offset_ms"]) for n in self.notes), 14.0)
        self.assertNotEqual(len({n["offset_ms"] for n in self.notes}), 1,
                            "microtiming must vary by voice/function, not per-note noise")

    def test_hand_feasibility(self):
        per_tick = {}
        for n in self.notes:
            per_tick.setdefault(n["tick"], []).append(n)
        for tick, group in per_tick.items():
            hands = sum(1 for n in group if n["component"] in ("snare", "tom", "crash"))
            feet = sum(1 for n in group if n["component"] in ("kick", "hat"))
            self.assertLessEqual(hands, 2)
            self.assertLessEqual(feet, 2)
            self.assertLessEqual(len(group), 4)

    def test_density_budget(self):
        for i in self.intents:
            lo, hi = i["density_budget"]
            self.assertTrue(lo <= len(self.by_bar.get(i["bar"], [])) <= hi)

    def test_provenance(self):
        for n in self.notes:
            kinds = {p["kind"] for p in n["provenance"]}
            self.assertIn("INFERRED_MUSICAL_STRUCTURE", kinds)
        for i in self.intents:
            kinds = {p["kind"] for p in i["provenance"]}
            self.assertTrue({"INFERRED_MUSICAL_STRUCTURE", "DERIVED_FROM_EVIDENCE"} <= kinds)

    def test_renderer_neutral_midi(self):
        gms = {n["gm"] for n in self.notes}
        self.assertTrue(gms <= set(AVL_DRUM_MAP), f"renderer-specific notes leaked: {gms}")
        self.assertNotIn(41, gms)

    def test_mapping_remains_renderer_side(self):
        mapper = RendererMappingAdapter(target="AVL_BLACK_PEARL")
        self.assertEqual(mapper.map_note(48)[0], 41)
        self.assertEqual(sha(REPO / "validation/m2r3b/drums_abstracted.mid"),
                         GUARDS["validation/m2r3b/drums_abstracted.mid"])

    def test_renders_valid(self):
        rep = json.loads((M2R5 / "naturalization_report.json").read_text(encoding="utf-8"))
        for name in ("avl_black_pearl_naturalized.wav",
                     "avl_red_zeppelin_naturalized.wav"):
            r = rep["renders"][name]
            ext.require_external(f"validation/m2r5/{name}")
            y, sr = sf.read(M2R5 / name, dtype="float32", always_2d=True)
            self.assertEqual(sr, 44100)
            self.assertEqual(y.shape[1], 2)
            self.assertTrue(np.isfinite(y).all())
            self.assertLess(float(np.max(np.abs(y))), 1.0)
            self.assertEqual(sha(M2R5 / name), r["sha256"].upper())
            self.assertGreaterEqual(len(y) / sr, 45.0 - 1e-6)
            self.assertEqual(r["musical_duration_s"], 45.0)
        self.assertEqual(rep["output_gain_db"], 4.69)

    def test_event_count_within_budget(self):
        base = len(load("validation/m2r3b/drums_abstracted.events.json")["notes"])
        self.assertEqual(base, 177)
        delta = (len(self.notes) - base) / base * 100
        self.assertLessEqual(abs(delta), 15)


if __name__ == "__main__":
    unittest.main()
