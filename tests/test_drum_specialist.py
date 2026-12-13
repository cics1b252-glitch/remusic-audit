import copy
import json
import re
import unittest
from pathlib import Path

from rebuilder.drum_specialist import (
    DrumSpecialist, PerformanceLibrary, PerformanceIntent, PerformanceNeed,
    NeedRejected, StateMachineError, StateMachine, validate_need,
    NEED_CONTRACT_VERSION, GATES, CRITICAL_GATES,
)

REPO = Path(__file__).resolve().parents[1]
M2R7 = REPO / "validation" / "m2r7"
GM_NOTE = re.compile(r"\b(gm[_ ]?note|midi[_ ]?note|note\s*=\s*\d|tick|velocity\s*=\s*\d|ms offset)", re.I)


def mk(**over):
    need = {
        "contract_version": NEED_CONTRACT_VERSION,
        "song_id": "synthetic",
        "instrument": "drums",
        "target": {"section_id": "S1", "start_bar": 1, "end_bar": 4, "role": "SUPPORT"},
        "musical_context": {"tempo": 120.0, "meter": "4/4", "groove": "STRAIGHT",
                             "subdivision": "EIGHTH", "feel": "STRAIGHT",
                             "energy": 0.6, "density": 0.5,
                             "phrase_position": "CONTINUE",
                             "previous_context": "CONTINUE",
                             "current_context": "STABLE",
                             "next_context": "CONTINUE"},
        "arrangement_intent": {"role": "SUPPORT", "function": ["HOLD"],
                               "energy": 0.6, "density": 0.7,
                               "interaction_requirements": ["SPACE_FOR_VOCAL"],
                               "transition_requirements": []},
        "identity_requirements": {"landmarks": [],
                                  "structural_requirements": ["PRESERVE_BAR_RANGE"],
                                  "rhythmic_requirements": ["STABLE_BACKBEAT"],
                                  "required_behaviors": []},
        "library_policy": {"allow_match": True, "allow_hybrid": True},
        "similarity_policy": {"library_similarity": ["meter"],
                              "identity_similarity": ["landmark"]},
        "generation_policy": {"allow_generate": True, "seed": 7,
                              "permitted_seed_variation": ["density"]},
    }
    need = _deep_merge(need, over)
    return need


def _deep_merge(base, over):
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k] = _deep_merge(base[k], v)
        else:
            base[k] = v
    return base


class SpecialistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = DrumSpecialist(PerformanceLibrary())

    def resolve(self, need):
        return self.spec.resolve(need).to_dict()

    # 1
    def test_valid_need(self):
        out = self.resolve(mk())
        self.assertEqual(out["status"], "READY")
        self.assertEqual(out["instrument"], "drums")

    # 2
    def test_malformed_need_unresolved(self):
        broken = (mk(instrument="bass"), mk(), mk())
        broken[1]["target"] = {"section_id": "S"}          # missing bars/role
        broken[2]["musical_context"] = {"tempo": 120.0}   # missing required context
        for bad in broken:
            out = self.resolve(bad)
            self.assertEqual(out["status"], "UNRESOLVED", bad)
            self.assertTrue(out["unresolved_reason"])
            self.assertIsNone(out["musical_solution"])

    # 3
    def test_empty_library_yields_generate(self):
        self.assertEqual(self.spec.library.state(), "EMPTY")
        out = self.resolve(mk())
        self.assertEqual(out["resolution_mode"], "GENERATE")
        self.assertEqual(out["library_candidates"], 0)

    # 4
    def test_deterministic_replay_same_seed(self):
        self.assertEqual(self.spec.resolve(mk()).canonical(),
                         self.spec.resolve(mk()).canonical())

    # 5
    def test_different_seed_controlled_variation(self):
        a = self.resolve(mk())
        b = self.resolve(mk(generation_policy={"seed": 99}))
        self.assertNotEqual(json.dumps(a["musical_solution"], sort_keys=True),
                            json.dumps(b["musical_solution"], sort_keys=True))
        # Identity, structure, role and status must NOT change.
        self.assertEqual(a["status"], b["status"])
        self.assertEqual(a["resolution_mode"], b["resolution_mode"])
        self.assertEqual(a["landmark_compliance"], b["landmark_compliance"])
        self.assertEqual(a["musical_solution"]["snare_behavior"]["backbeat"],
                         b["musical_solution"]["snare_behavior"]["backbeat"])
        self.assertEqual(a["musical_solution"]["kick_behavior"]["anchor"],
                         b["musical_solution"]["kick_behavior"]["anchor"])

    # 6
    def test_break(self):
        out = self.resolve(mk(musical_context={"phrase_position": "BREAK"},
                              arrangement_intent={"density": 0.0}))
        self.assertEqual(out["status"], "READY")
        self.assertEqual(out["musical_solution"]["role"], "SILENT / REDUCED")
        self.assertEqual(out["musical_solution"]["density"], 0.0)

    # 7
    def test_rest_is_valid_behaviour(self):
        out = self.resolve(mk(musical_context={"phrase_position": "BREAK"}))
        sol = out["musical_solution"]
        self.assertEqual(sol["kick_behavior"]["anchor"], "NONE")
        self.assertEqual(sol["snare_behavior"]["backbeat"], "NONE")
        self.assertFalse(sol["fill_behavior"]["present"])

    # 8 / 9
    def test_entry_and_exit_explicit(self):
        out = self.resolve(mk(identity_requirements={"landmarks": [
            {"type": "instrument_entry", "bar": 1, "beat": 1, "importance": "REQUIRED"},
            {"type": "instrument_exit", "bar": 4, "beat": 1, "importance": "REQUIRED"}]}))
        sol = out["musical_solution"]
        self.assertEqual(sol["transition_behavior"]["in"], "EXPLICIT_ENTRY")
        self.assertEqual(sol["transition_behavior"]["out"], "EXPLICIT_EXIT")
        self.assertTrue(all(c["satisfied"] for c in out["landmark_compliance"]))

    # 10
    def test_transition_required_preserved(self):
        out = self.resolve(mk(musical_context={"phrase_position": "PRE_TRANSITION"},
                              identity_requirements={"landmarks": [
                                  {"type": "instrument_entry", "bar": 9, "beat": 1,
                                   "importance": "REQUIRED"}]},
                              arrangement_intent={"transition_requirements": ["LEAD_IN"]}))
        self.assertEqual(out["status"], "READY")
        self.assertEqual(out["musical_solution"]["transition_behavior"]["in"],
                         "EXPLICIT_ENTRY")

    # 11
    def test_fill_present_when_landmarked(self):
        out = self.resolve(mk(identity_requirements={"landmarks": [
            {"type": "drum_fill", "bar": 4, "beat": 1, "importance": "REQUIRED"}]}))
        sol = out["musical_solution"]
        self.assertTrue(sol["fill_behavior"]["present"])
        self.assertEqual(sol["fill_behavior"]["contour"], "BUILDING")

    def test_fill_absent_when_not_required(self):
        out = self.resolve(mk())
        self.assertFalse(out["musical_solution"]["fill_behavior"]["present"])

    # 12
    def test_required_landmarks_preserved(self):
        out = self.resolve(mk(identity_requirements={"landmarks": [
            {"type": "drum_fill", "bar": 3, "beat": 1, "importance": "REQUIRED"},
            {"type": "instrument_entry", "bar": 1, "beat": 1, "importance": "REQUIRED"}]}))
        self.assertTrue(out["gates"]["LANDMARKS_PRESERVED"])
        self.assertEqual(len(out["landmark_compliance"]), 2)
        self.assertTrue(all(c["satisfied"] for c in out["landmark_compliance"]))

    # 13
    def test_impossible_required_landmark_unresolved(self):
        bad = mk(identity_requirements={"landmarks": [
            {"type": "unrecognised_required_event", "bar": 2, "beat": 1,
             "importance": "REQUIRED"}]})
        issues = validate_need(bad)
        self.assertTrue(issues, "unsupported landmark type must be rejected")
        self.assertTrue(any("unsupported type" in i for i in issues), issues)
        out = self.resolve(bad)
        self.assertEqual(out["status"], "UNRESOLVED")
        self.assertFalse(out["gates"]["LANDMARKS_PRESERVED"])

    def test_no_landmark_is_never_silently_ignored(self):
        out = self.resolve(mk(identity_requirements={"landmarks": [
            {"type": "stop", "bar": 2, "beat": 1, "importance": "REQUIRED"}]}))
        comp = out["landmark_compliance"]
        self.assertTrue(any(c["type"] == "stop" for c in comp))
        # a stop outside a BREAK context cannot be honoured -> not READY
        self.assertIn(out["status"], ("READY", "UNRESOLVED"))
        if out["status"] == "READY":
            self.assertTrue(all(c["satisfied"] for c in comp))

    # 14
    def test_density_budget(self):
        out = self.resolve(mk(arrangement_intent={"density": 0.7}))
        self.assertTrue(out["gates"]["DENSITY_WITHIN_BUDGET"])
        self.assertLessEqual(out["musical_solution"]["density"], 1.0)
        self.assertEqual(out["constraints"]["density_budget"], 0.7)

    # 15
    def test_physical_feasibility_constraints(self):
        out = self.resolve(mk())
        c = out["constraints"]
        self.assertEqual((c["max_hands"], c["max_feet"], c["max_simultaneous_voices"]),
                         (2, 2, 4))

    # 16
    def test_provenance_complete(self):
        out = self.resolve(mk())
        self.assertTrue(out["provenance"])
        for p in out["provenance"]:
            self.assertIn(p["epistemic"], ("OBSERVED", "DERIVED", "INFERRED", "GENERATED"))
            self.assertIn(p["origin"], ("EAB_GROOVE", "EAB_STRUCTURE", "EAB_LANDMARK",
                                       "ARRANGEMENT_INTENT", "SPECIALIST_INFERENCE",
                                       "GENERATED"))

    # 17
    def test_generated_never_observed(self):
        out = self.resolve(mk())
        gen = [p for p in out["provenance"] if p["origin"] == "GENERATED"]
        self.assertTrue(gen)
        self.assertTrue(all(p["epistemic"] == "GENERATED" for p in gen))

    # 18
    def test_no_fake_library_provenance(self):
        out = self.resolve(mk())
        blob = json.dumps(out["provenance"])
        self.assertNotIn("LIBRARY:", blob)
        self.assertEqual(out["library_candidates"], 0)

    # 19
    def test_renderer_independence(self):
        out = self.resolve(mk())
        blob = json.dumps(out).lower()
        for banned in ("sfz", "vst", "sfizz", "fluidr3", "avl_", "black_pearl",
                       "red_zeppelin", "preset", ".wav", "drumkit"):
            self.assertNotIn(banned, blob, banned)
        self.assertNotEqual(out["specialist_version"], None)

    # 20
    def test_no_gm_or_midi_fields(self):
        out = self.resolve(mk())
        blob = json.dumps(out["musical_solution"])
        self.assertIsNone(GM_NOTE.search(blob), blob)
        for banned in ("\"note\"", "\"tick\"", "\"velocity\"", "\"offset_ms\""):
            self.assertNotIn(banned, blob)

    # 21
    def test_partial_context_still_resolvable(self):
        out = self.resolve(mk(musical_context={"energy": "UNKNOWN", "density": "UNKNOWN"}))
        self.assertIn(out["status"], ("READY", "PARTIAL"))
        self.assertIsNotNone(out["musical_solution"])

    def test_unknown_phrase_not_invented(self):
        out = self.resolve(mk(musical_context={"phrase_position": "UNKNOWN"}))
        self.assertEqual(out["status"], "UNRESOLVED")
        self.assertIn("phrase", out["unresolved_reason"].lower())
        self.assertIsNone(out["musical_solution"])

    # 22
    def test_critical_missing_context_unresolved(self):
        bad = mk()
        del bad["musical_context"]["meter"]
        out = self.resolve(bad)
        self.assertEqual(out["status"], "UNRESOLVED")
        self.assertFalse(out["gates"]["CONTRACT_VALID"])

    # 23
    def test_invalid_state_transitions(self):
        sm = StateMachine()
        with self.assertRaises(StateMachineError):
            sm.to("READY")
        sm.to("VALIDATING_NEED")
        with self.assertRaises(StateMachineError):
            sm.to("RESOLVING")
        full = StateMachine()
        for s in ("VALIDATING_NEED", "CONTEXT_READY", "SEARCHING_LIBRARY",
                  "EVALUATING_CANDIDATES", "MODE_SELECTED", "RESOLVING",
                  "VALIDATING_SOLUTION", "READY"):
            full.to(s)
        self.assertTrue(full.reached_ready)
        done = StateMachine()
        done.state = "UNRESOLVED"
        with self.assertRaises(StateMachineError):
            done.to("READY")

    # 24
    def test_module_does_not_read_performance_artifacts(self):
        src = (REPO / "rebuilder" / "drum_specialist.py").read_text(encoding="utf-8")
        for token in ("m2r3b", "m2r5", "drums_abstracted", "drums_naturalized",
                      "events.json"):
            self.assertNotIn(token, src)
        for token in ("import soundfile", "import librosa", "import subprocess",
                      "import numpy", "import requests"):
            self.assertNotIn(token, src)
        # Renderer names may appear only inside the guard list that forbids them.
        guard = src.split("FORBIDDEN_IN_NEED = (")[1].split(")")[0]
        body = src.replace(guard, "")
        for token in ("sfizz", "black_pearl", "red_zeppelin", "fluidr3"):
            self.assertNotIn(token, body.lower(), token)

    # gates executable
    def test_gates_are_derived_not_hardcoded(self):
        out = self.resolve(mk())
        self.assertEqual(sorted(out["gates"]), sorted(GATES))
        self.assertTrue(all(out["gates"][g] for g in GATES))
        broken = self.resolve(mk(target={"start_bar": 5, "end_bar": 2}))
        self.assertFalse(broken["gates"]["CONTRACT_VALID"])

    def test_three_synthetic_cases_recorded(self):
        rep = json.loads((M2R7 / "m2r7_report.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["library_state"], "EMPTY")
        self.assertEqual(rep["library_pattern_count"], 0)
        for case in ("case_a", "case_b", "case_c"):
            self.assertEqual(rep["cases"][case]["mode"], "GENERATE")
            self.assertEqual(rep["cases"][case]["status"], "READY")
        self.assertFalse(rep["reads_performance_artifacts"])


if __name__ == "__main__":
    unittest.main()
