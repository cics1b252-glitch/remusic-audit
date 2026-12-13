"""M2R.11 Drum Specialist HYBRID v0.1.

Covers partial-compatibility classification, the HybridResolutionPlan,
property-level ownership, the material-contribution gate, landmark and
identity precedence, the generated-fill negative evidence, determinism, and
PL-0.1 immutability.
"""
import copy
import json
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

from rebuilder.drum_performer import realize
from rebuilder.drum_specialist import (
    DrumSpecialist, PerformanceLibrary, PerformanceNeed, NEED_CONTRACT_VERSION,
    _classify_need,
)
from rebuilder.performance_library import (
    LibraryReader, classify_compatibility, build_hybrid_plan,
    material_contribution_gate, MAX_HYBRID_ENTRIES, LIBRARY_CONTRIBUTABLE,
)

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_assets as ext  # noqa: E402
REPO = Path(__file__).resolve().parents[1]
LIB = REPO / "library"
M11 = REPO / "validation" / "m2r11"

# PL-0.1 is frozen in M2R.11. Any change here is a regression.
PL01_HASHES = {
    "library/registry.json":
        "CD6457D0B5DDACA066BF9DA249A3F42BDF0E218AF897FC2200508EB9CE1861DE",
    "library/drums/families/DR_BACKBEAT_DRIVE_FAMILY.json":
        "63E0C1BEDB4BE43C7009AB9449DD163FD33ADB68C7D24BD3E8BC30226FEC2AB1",
    "library/drums/families/DR_SPARSE_CONTINUATION_FAMILY.json":
        "93A87A712BF8B49806B0E1E4001BE0437CF7424F7B6F05053E2C1EC79696FDF1",
    "library/drums/variations/DR_VAR_DENSITY_BUILD.json":
        "1DF68A05CE63B884448B88987545885678134FDCCEB92BD01EAA194EB53571F5",
    "library/drums/variations/DR_VAR_BACKBEAT_RELEASE.json":
        "178B3B3CA22FCE8927BF3723F88E5DB08C8A0B715CAA8930303AC8A77A7125DB",
    "library/drums/transitions/DR_TR_SECTION_TRANSITION.json":
        "82F51E2741D364C6F6B86036049C415A3AB9B675C497987348BCAB61FEEC487E",
}
FILL_LANDMARK = [{"type": "drum_fill", "bar": 2, "beat": 1,
                  "importance": "REQUIRED"}]
BREAK_LANDMARK = [{"type": "break", "bar": 1, "beat": 1,
                   "importance": "REQUIRED"}]


def reader():
    return LibraryReader.from_disk(LIB)


def lib():
    return PerformanceLibrary.from_reader(reader())


def need(*, phrase="CONTINUE", meter="4/4", subdivision="EIGHTH",
         feel="STRAIGHT", role="SUPPORT", energy=0.7, density=0.6,
         landmarks=None, required_behaviors=None,
         section="CONTINUOUS_BAR_RANGE", song="synthetic", allow_hybrid=True):
    return {
        "contract_version": NEED_CONTRACT_VERSION, "song_id": song,
        "instrument": "drums",
        "target": {"section_id": f"SEC_{song}", "start_bar": 1, "end_bar": 4,
                   "role": role},
        "musical_context": {"tempo": 120.0, "meter": meter, "groove": "STRAIGHT",
                            "subdivision": subdivision, "feel": feel,
                            "energy": energy, "density": density,
                            "phrase_position": phrase,
                            "previous_context": "OPEN",
                            "current_context": phrase,
                            "next_context": "CONTINUE"},
        "arrangement_intent": {"role": role, "function": [phrase],
                               "energy": energy, "density": density,
                               "interaction_requirements": ["SPACE_FOR_VOCAL"],
                               "transition_requirements":
                                   ["SECTION_TRANSITION"] if "TRANSITION" in phrase else []},
        "identity_requirements": {"landmarks": landmarks or [],
                                  "structural_requirements": [section],
                                  "rhythmic_requirements": ["STABLE_BACKBEAT"],
                                  "required_behaviors": required_behaviors or []},
        "library_policy": {"allow_match": True, "allow_hybrid": allow_hybrid},
        "similarity_policy": {"library_similarity": ["meter", "role", "feel"],
                              "identity_similarity": ["landmark", "function"]},
        "generation_policy": {"allow_generate": True, "seed": 7,
                              "permitted_seed_variation": ["accent", "ghost"]},
    }


def resolve(n, library=None):
    return DrumSpecialist(library or lib()).resolve(n).to_dict()


def hybrid_need(**over):
    """A need whose groove family is compatible but insufficient alone."""
    base = dict(phrase="PRE_TRANSITION", energy=0.75, density=0.7,
                section="CHORUS_LIFT", song="hybrid")
    base.update(over)
    return need(**base)


class ClassificationTests(unittest.TestCase):
    def _classify(self, n, entry_id="DR_BACKBEAT_DRIVE_FAMILY"):
        pn = PerformanceNeed(n)
        e = reader().by_id(entry_id)
        return classify_compatibility(e, _classify_need(pn), pn)

    # 1
    def test_full_match_classification(self):
        c = self._classify(need())
        self.assertEqual(c["classification"], "FULL_MATCH")
        self.assertEqual(c["failed_structural"], [])
        self.assertEqual(c["failed_contextual"], [])
        self.assertNotIn("score", c)

    # 2
    def test_partial_match_classification(self):
        c = self._classify(hybrid_need())
        self.assertEqual(c["classification"], "PARTIAL_MATCH")
        self.assertEqual(c["failed_structural"], [])
        self.assertIn("SECTION_COMPATIBILITY", c["failed_contextual"])

    # 3
    def test_incompatible_classification(self):
        c = self._classify(need(feel="SHUFFLE"))
        self.assertEqual(c["classification"], "INCOMPATIBLE")
        self.assertIn("FEEL_COMPATIBILITY", c["failed_structural"])

    def test_structural_mismatch_is_never_adaptable(self):
        for kw in ({"meter": "3/4"}, {"subdivision": "QUARTER"},
                   {"feel": "SHUFFLE"}):
            with self.subTest(**kw):
                self.assertEqual(self._classify(need(**kw))["classification"],
                                 "INCOMPATIBLE")


class ModeTests(unittest.TestCase):
    # 4
    def test_match_regression(self):
        out = resolve(need())
        self.assertEqual(out["resolution_mode"], "MATCH")
        self.assertIsNone(out["hybrid"])

    # 5
    def test_hybrid_real(self):
        out = resolve(hybrid_need())
        self.assertEqual(out["resolution_mode"], "HYBRID")
        self.assertEqual(out["status"], "READY")
        self.assertIsNotNone(out["hybrid"])
        self.assertTrue(out["hybrid"]["material_contribution_pass"])

    # 6
    def test_generate_regression(self):
        out = resolve(need(feel="SHUFFLE", subdivision="QUARTER"))
        self.assertEqual(out["resolution_mode"], "GENERATE")
        self.assertIsNone(out["hybrid"])

    def test_hybrid_requires_opt_in(self):
        out = resolve(hybrid_need(allow_hybrid=False))
        self.assertEqual(out["resolution_mode"], "GENERATE")
        self.assertIsNone(out["hybrid"])

    # 7
    def test_hybrid_resolution_plan_structure(self):
        plan = resolve(hybrid_need())["hybrid"]["plan"]
        for key in ("candidate_entry", "library_contributions",
                    "unresolved_requirements", "specialist_contributions",
                    "landmark_requirements", "identity_requirements",
                    "adaptations", "rejected_contributions",
                    "material_contribution", "entries_used"):
            self.assertIn(key, plan)
        self.assertIn("secondary_entry", plan)
        self.assertEqual(plan["plan_version"], "HYBRID-PLAN-0.1")

    # 8
    def test_library_contribution_ownership(self):
        plan = resolve(hybrid_need())["hybrid"]["plan"]
        self.assertTrue(plan["library_contributions"])
        for p in plan["library_contributions"]:
            self.assertEqual(p["owner"], "LIBRARY")
            self.assertTrue(p["source"].startswith("LIBRARY:"))
            self.assertIn("@", p["source"])
            self.assertIn("reason", p)
            self.assertIn("adaptation", p)

    # 9
    def test_specialist_contribution_ownership(self):
        plan = resolve(hybrid_need())["hybrid"]["plan"]
        self.assertTrue(plan["specialist_contributions"])
        for p in plan["specialist_contributions"]:
            self.assertEqual(p["owner"], "SPECIALIST_INFERENCE")
            self.assertEqual(p["source"], "SPECIALIST_INFERENCE")

    # 10
    def test_multi_entry_max_two(self):
        for n in (hybrid_need(), resolve and hybrid_need(
                landmarks=FILL_LANDMARK)):
            plan = resolve(n)["hybrid"]["plan"]
            self.assertLessEqual(plan["entries_used"], MAX_HYBRID_ENTRIES)
            self.assertLessEqual(plan["entries_used"], 2)

    # 11
    def test_essential_property_immutable(self):
        out = resolve(hybrid_need(feel="SHUFFLE"))
        self.assertEqual(out["resolution_mode"], "GENERATE")
        out2 = resolve(hybrid_need())
        entry = reader().by_id("DR_BACKBEAT_DRIVE_FAMILY")
        for prop in ("backbeat function on beats 2 and 4",
                     "eighth-note pulse continuity"):
            self.assertIn(prop, entry["essential_properties"])
        # The MATCH entry was not rewritten to fit an incompatible need.
        self.assertEqual(out["musical_solution"]["snare_behavior"]["backbeat"],
                         "BEATS_2_4")

    # 12
    def test_adaptable_property_bounded(self):
        out = resolve(hybrid_need())
        entry = reader().by_id("DR_BACKBEAT_DRIVE_FAMILY")
        lo, hi = entry["compatibility"]["density_range"]
        self.assertGreaterEqual(out["musical_solution"]["density"], lo)
        self.assertLessEqual(out["musical_solution"]["density"], hi)
        for a in out["hybrid"]["plan"]["adaptations"]:
            self.assertIn("reason", a)

    # 13
    def test_transition_contribution(self):
        plan = resolve(hybrid_need())["hybrid"]["plan"]
        self.assertEqual(plan["entries_used"], 2)
        self.assertIsNotNone(plan["secondary_entry"])
        self.assertEqual(plan["secondary_entry"]["behavior_type"], "TRANSITION")
        lib_props = {p["property"]: p for p in plan["library_contributions"]}
        self.assertIn("transition_behavior.required", lib_props)
        self.assertTrue(plan["secondary_entry"]["reference"].startswith("LIBRARY:"))

    # 14
    def test_generated_fill_has_no_library_provenance(self):
        out = resolve(hybrid_need(landmarks=FILL_LANDMARK))
        self.assertEqual(out["resolution_mode"], "HYBRID")
        plan = out["hybrid"]["plan"]
        fill_props = [p for p in plan["library_contributions"] + plan["specialist_contributions"]
                      if p["property"] == "fill_behavior"]
        self.assertTrue(fill_props)
        for p in fill_props:
            self.assertEqual(p["owner"], "SPECIALIST_INFERENCE",
                             "PL-0.1 has no FILL entry; fill must not be credited "
                             "to the Library")
        origins = {p["origin"] for p in out["provenance"]
                   if p["stage"] == "LIBRARY_MATCH"}
        self.assertTrue(all(not o.startswith("LIBRARY:") or "fill" not in o.lower()
                            for o in origins))

    def test_fill_entry_count_stays_zero(self):
        n = sum(1 for e in reader().entries if e["behavior_type"] == "FILL")
        self.assertEqual(n, 0)

    # 15
    def test_landmark_precedence(self):
        """A required rest outranks the Library: no behaviour entry may stand in."""
        out = resolve(need(phrase="BREAK", energy=0.0, density=0.0,
                           landmarks=BREAK_LANDMARK))
        self.assertEqual(out["resolution_mode"], "GENERATE")
        self.assertEqual(out["musical_solution"]["role"], "SILENT / REDUCED")
        comp = out["landmark_compliance"]
        self.assertTrue(comp)
        self.assertTrue(all(c["satisfied"] for c in comp))

    def test_incoherent_rest_need_is_unresolved_not_invented(self):
        """A break landmark on a driving phrase cannot be silently honoured."""
        out = resolve(need(phrase="CONTINUE", energy=0.7, density=0.6,
                           landmarks=BREAK_LANDMARK))
        self.assertEqual(out["status"], "UNRESOLVED")
        self.assertIsNone(out["musical_solution"])

    def test_landmark_survives_hybrid(self):
        out = resolve(hybrid_need(landmarks=FILL_LANDMARK))
        self.assertEqual(out["resolution_mode"], "HYBRID")
        self.assertTrue(out["landmark_compliance"])
        self.assertTrue(all(c["satisfied"] for c in out["landmark_compliance"]))

    # 16
    def test_identity_precedence(self):
        out = resolve(hybrid_need(required_behaviors=["break"]))
        self.assertNotEqual(out["resolution_mode"], "HYBRID")
        for e in reader().entries:
            self.assertIs(e["identity_policy"]["may_override_required_landmark"],
                          False)

    # 17
    def test_material_contribution_gate(self):
        plan = resolve(hybrid_need())["hybrid"]["plan"]
        self.assertTrue(material_contribution_gate(plan))
        lib_only = copy.deepcopy(plan)
        lib_only["specialist_contributions"] = []
        self.assertFalse(material_contribution_gate(lib_only))
        spec_only = copy.deepcopy(plan)
        spec_only["library_contributions"] = []
        self.assertFalse(material_contribution_gate(spec_only))

    # 18
    def test_no_fake_hybrid(self):
        """A need the Library cannot touch at all must stay GENERATE."""
        for n in (need(phrase="BREAK", energy=0.0, density=0.0,
                       landmarks=BREAK_LANDMARK),
                  need(feel="SHUFFLE", subdivision="QUARTER"),
                  need(meter="3/4")):
            with self.subTest(song=n["song_id"]):
                out = resolve(n)
                self.assertEqual(out["resolution_mode"], "GENERATE")
                self.assertIsNone(out["hybrid"])

    def test_break_never_becomes_hybrid(self):
        out = resolve(need(phrase="BREAK", energy=0.0, density=0.0,
                           landmarks=BREAK_LANDMARK))
        self.assertEqual(out["musical_solution"]["role"], "SILENT / REDUCED")

    # 19
    def test_empty_library_yields_generate(self):
        out = resolve(hybrid_need(), PerformanceLibrary())
        self.assertEqual(out["resolution_mode"], "GENERATE")
        self.assertIsNone(out["hybrid"])
        self.assertEqual(out["library_state"], "EMPTY")

    # 20 / 21 / 22 / 23
    def test_deterministic_plan(self):
        a = resolve(hybrid_need())["hybrid"]["plan"]
        b = resolve(hybrid_need())["hybrid"]["plan"]
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_deterministic_intent(self):
        a = json.dumps(resolve(hybrid_need()), sort_keys=True)
        b = json.dumps(resolve(hybrid_need()), sort_keys=True)
        self.assertEqual(a, b)

    def test_deterministic_selection(self):
        pn = PerformanceNeed(hybrid_need())
        from rebuilder.performance_library import rank_candidates
        fwd, _ = rank_candidates(reader().eligible(), _classify_need(pn), pn)
        rev, _ = rank_candidates(list(reversed(reader().eligible())),
                                 _classify_need(pn), pn)
        self.assertEqual([r["entry"]["id"] for r in fwd],
                         [r["entry"]["id"] for r in rev])

    def test_registry_order_independent(self):
        r = reader()
        entries = r.entries
        n = hybrid_need()
        a = DrumSpecialist(PerformanceLibrary(list(entries), r.version()))
        b = DrumSpecialist(PerformanceLibrary(list(reversed(entries)), r.version()))
        pa = a.resolve(n).to_dict()["hybrid"]["plan"]
        pb = b.resolve(n).to_dict()["hybrid"]["plan"]
        self.assertEqual(json.dumps(pa, sort_keys=True), json.dumps(pb, sort_keys=True))

    # 24
    def test_pl01_hashes_unchanged(self):
        import hashlib
        for rel, expected in PL01_HASHES.items():
            got = hashlib.sha256((REPO / rel).read_bytes()).hexdigest().upper()
            self.assertEqual(got, expected, rel)

    def test_pl01_entry_count_unchanged(self):
        self.assertEqual(len(reader().entries), 5)
        self.assertEqual(reader().registry["entry_count"], 5)


class DownstreamTests(unittest.TestCase):
    # 25
    def test_performer_consumes_hybrid_generically(self):
        out = resolve(hybrid_need())
        sol = dict(out["musical_solution"])
        sol["_bar_range"] = [1, 4]
        res = realize({**out, "musical_solution": sol}, seed=7)
        self.assertEqual(res["contract_version"], "PERF-EVENTS-0.1")
        self.assertIn(res["status"], ("READY", "PARTIAL"))
        self.assertGreater(res["event_count"], 0)

    # 26
    def test_no_hybrid_branch_in_performer(self):
        """The Performer may validate the mode enum but must not branch on it.

        `resolution_mode` appears only in validate_intent's allowed-value
        tuple. What must not exist is any musical decision keyed on the mode.
        """
        src = (REPO / "rebuilder" / "drum_performer.py").read_text(encoding="utf-8")
        self.assertNotIn('== "HYBRID"', src)
        self.assertNotIn('"HYBRID" ==', src)
        # "hybrid" appears only inside the allowed-value tuple; never as logic.
        self.assertNotIn("hybrid_", src)
        # The realization path never reads the mode.
        realize_body = src.split("def realize(")[1].split("\ndef ")[0]
        self.assertNotIn("resolution_mode", realize_body)
        self.assertNotIn("HYBRID", realize_body)

    # 27
    def test_no_hybrid_branch_in_adapter(self):
        for name in ("irgc_binding.py", "midi_drums.py", "renderer_mapping.py"):
            src = (REPO / "rebuilder" / name).read_text(encoding="utf-8")
            self.assertNotIn("HYBRID", src, name)
            self.assertNotIn("resolution_mode", src, name)
            self.assertNotIn("hybrid", src.lower(), name)

    # 28 / 29
    def test_end_to_end_transition_render(self):
        ext.require_external("validation/m2r11/case_b_hybrid_transition.wav")
        p = M11 / "case_b_hybrid_transition.wav"
        self.assertTrue(p.exists())
        y, sr = sf.read(p, dtype="float32", always_2d=True)
        self.assertEqual(sr, 44100)
        self.assertEqual(y.shape[1], 2)
        self.assertTrue(np.isfinite(y).all())
        self.assertGreater(float(np.max(np.abs(y))), 0.0)

    def test_end_to_end_fill_render(self):
        ext.require_external("validation/m2r11/case_c_hybrid_fill.wav")
        p = M11 / "case_c_hybrid_fill.wav"
        self.assertTrue(p.exists())
        y, sr = sf.read(p, dtype="float32", always_2d=True)
        self.assertEqual(sr, 44100)
        self.assertGreater(float(np.max(np.abs(y))), 0.0)

    # 30
    def test_provenance_survives_downstream(self):
        out = resolve(hybrid_need(landmarks=FILL_LANDMARK))
        sol = dict(out["musical_solution"])
        sol["_bar_range"] = [1, 4]
        res = realize({**out, "musical_solution": sol}, seed=7)
        stages = {p.get("stage") for p in out["provenance"]}
        self.assertIn("LIBRARY_MATCH", stages)
        self.assertIn("SPECIALIST_COMPLETION", stages)
        self.assertTrue(res["events"])
        self.assertTrue(all(
            any(p["origin"] == "PERFORMER_REALIZATION" for p in e["provenance"])
            for e in res["events"]))

    # 31 / 32 / 33
    def test_exit_regression(self):
        out = resolve(need(phrase="EXIT", energy=0.2, density=0.0))
        self.assertEqual(out["status"], "READY")

    def test_break_regression(self):
        out = resolve(need(phrase="BREAK", energy=0.0, density=0.0,
                           landmarks=BREAK_LANDMARK))
        self.assertEqual(out["status"], "READY")
        self.assertEqual(out["musical_solution"]["role"], "SILENT / REDUCED")

    def test_unknown_regression(self):
        out = resolve(need(phrase="UNKNOWN"))
        self.assertEqual(out["status"], "UNRESOLVED")

    # 34
    def test_source_leakage_regression(self):
        from rebuilder.performance_library import audit_source_leakage
        self.assertTrue(audit_source_leakage(reader().entries)["pass"])

    def test_hybrid_plan_carries_no_literal_content(self):
        plan = resolve(hybrid_need())["hybrid"]["plan"]
        blob = json.dumps(plan, sort_keys=True).lower()
        for banned in ("midi", "tick", "velocity", ".wav", "sfz", "sample_path"):
            self.assertNotIn(banned, blob, banned)


class ArtifactTests(unittest.TestCase):
    def test_artifacts_exist(self):
        ext.require_external("validation/m2r11/case_b_hybrid_transition.wav")
        for name in ("case_a_match_regression.json", "case_b_hybrid_need.json",
                     "case_b_hybrid_plan.json", "case_b_hybrid_intent.json",
                     "case_b_hybrid_events.json", "case_b_hybrid_transition.wav",
                     "case_c_fill_need.json", "case_c_fill_plan.json",
                     "case_c_fill_intent.json", "case_c_fill_events.json",
                     "case_c_hybrid_fill.wav", "case_d_essential_conflict.json",
                     "case_e_adaptable_match.json", "case_f_landmark_conflict.json",
                     "case_g_empty_library.json", "case_h_fake_hybrid.json",
                     "m2r11_report.json"):
            self.assertTrue((M11 / name).exists(), name)

    def test_report_modes(self):
        rep = json.loads((M11 / "m2r11_report.json").read_text(encoding="utf-8"))
        cases = rep["cases"]
        self.assertEqual(cases["A"]["mode"], "MATCH")
        self.assertEqual(cases["B"]["mode"], "HYBRID")
        self.assertEqual(cases["C"]["mode"], "HYBRID")
        self.assertEqual(cases["D"]["mode"], "GENERATE")
        self.assertEqual(cases["E"]["mode"], "MATCH")
        self.assertEqual(cases["F"]["mode"], "GENERATE")
        self.assertEqual(cases["G"]["mode"], "GENERATE")
        self.assertEqual(cases["H"]["mode"], "GENERATE")
        for key in cases:
            self.assertTrue(cases[key]["mode_ok"], key)

    def test_report_determinism_and_renderer(self):
        rep = json.loads((M11 / "m2r11_report.json").read_text(encoding="utf-8"))
        self.assertTrue(rep["determinism"]["identical_need_same_plan_and_intent"])
        self.assertTrue(rep["determinism"]["registry_order_independent"])
        self.assertTrue(rep["validation_renderer_only"])
        self.assertFalse(rep["kit_promoted"])
        self.assertEqual(rep["fill_entry_count"], 0)


if __name__ == "__main__":
    unittest.main()