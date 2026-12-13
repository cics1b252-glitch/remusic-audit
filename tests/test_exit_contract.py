"""M2R.9.1 EXIT contract repair regressions.

Root cause: VALIDATION_DEFECT. The frozen M2R.7 INSTRUMENT_FEASIBLE gate read
"ghost_behavior != NONE OR backbeat == NONE OR kick density == NONE", i.e. it
treated the absence of optional ghost notes as evidence of infeasibility.
EXIT legitimately declares no ghosts while remaining executable, so the gate
rejected every valid EXIT intent. Generation was correct; the gate was not.
"""
import copy
import json
import unittest
from pathlib import Path

from rebuilder.drum_specialist import (
    DrumSpecialist, PerformanceLibrary, PerformanceNeed, NEED_CONTRACT_VERSION,
    validate_need,
)

REPO = Path(__file__).resolve().parents[1]

EXIT_LANDMARK = [{"type": "instrument_exit", "bar": 8, "beat": 1,
                  "importance": "REQUIRED"}]


def exit_need(**over):
    need = {
        "contract_version": NEED_CONTRACT_VERSION,
        "song_id": "m2r9.1-exit",
        "instrument": "drums",
        "target": {"section_id": "EXIT_BAR", "start_bar": 8, "end_bar": 8,
                   "role": "SUPPORT"},
        "musical_context": {"tempo": 120.0, "meter": "4/4", "groove": "STRAIGHT",
                            "subdivision": "EIGHTH", "feel": "STRAIGHT",
                            "energy": 0.7, "density": 0.55,
                            "phrase_position": "EXIT",
                            "previous_context": "RESOLVE",
                            "current_context": "EXIT", "next_context": "END"},
        "arrangement_intent": {"role": "SUPPORT", "function": ["EXIT"],
                               "energy": 0.7, "density": 0.7,
                               "interaction_requirements": ["SPACE_FOR_VOCAL"],
                               "transition_requirements": ["SECTION_TRANSITION"]},
        "identity_requirements": {"landmarks": [],
                                  "structural_requirements": ["CONTINUOUS_BAR_RANGE"],
                                  "rhythmic_requirements": ["STABLE_BACKBEAT"],
                                  "required_behaviors": ["EXIT"]},
        "library_policy": {"allow_match": True, "allow_hybrid": True},
        "similarity_policy": {"library_similarity": ["meter", "role"],
                              "identity_similarity": ["landmark", "function"]},
        "generation_policy": {"allow_generate": True, "seed": 7,
                              "permitted_seed_variation": ["accent", "ghost"]},
    }
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(need.get(k), dict):
            need[k].update(v)
        else:
            need[k] = v
    return need


def resolve(need):
    return DrumSpecialist(PerformanceLibrary()).resolve(need).to_dict()


def old_gate(sol, start_bar, end_bar):
    """The frozen M2R.7 predicate, verbatim, to prove the defect existed."""
    return (sol["ghost_behavior"] != "NONE"
            or sol["snare_behavior"]["backbeat"] == "NONE"
            or sol["kick_behavior"]["density"] == "NONE"
            ) and (end_bar >= start_bar)


class ExitDefectEvidence(unittest.TestCase):
    # 1
    def test_defect_reproduced_by_frozen_predicate(self):
        """The recorded defect must stay provable against the old rule."""
        need = exit_need()
        raw = PerformanceNeed(need)
        import rebuilder.drum_specialist as ds
        view = ds._classify_need(raw)
        seeded = ds._seeded_variation(raw, view)
        sol, _ = ds._decide_behaviour(raw, view, seeded)
        self.assertEqual(sol["ghost_behavior"], "NONE")
        self.assertFalse(old_gate(sol, 8, 8),
                         "frozen M2R.7 predicate must reject a ghostless EXIT")


class ExitSeeds(unittest.TestCase):
    # 2 / 3 / 4 / 5
    def test_exit_ready_on_all_reported_seeds(self):
        for seed in (1, 7, 13, 99):
            with self.subTest(seed=seed):
                out = resolve(exit_need(generation_policy={"seed": seed}))
                self.assertEqual(out["status"], "READY")
                self.assertEqual(out["gates"]["INSTRUMENT_FEASIBLE"], True)
                self.assertTrue(all(out["gates"].values()),
                                f'seed {seed}: {out["gates"]}')

    # 6
    def test_exit_without_landmark_ready(self):
        out = resolve(exit_need())
        self.assertEqual(out["status"], "READY")

    # 7
    def test_exit_with_compatible_landmark_ready(self):
        out = resolve(exit_need(identity_requirements={"landmarks": EXIT_LANDMARK}))
        self.assertEqual(out["status"], "READY")
        comp = out["landmark_compliance"]
        self.assertTrue(comp)
        self.assertTrue(all(c["satisfied"] for c in comp))
        self.assertEqual(out["musical_solution"]["transition_behavior"]["out"],
                         "EXPLICIT_EXIT")

    # 8
    def test_exit_ghost_none_is_valid(self):
        out = resolve(exit_need())
        self.assertEqual(out["status"], "READY")
        self.assertEqual(out["musical_solution"]["ghost_behavior"], "NONE")

    # 9
    def test_exit_ready_when_valid_and_provenance_present(self):
        out = resolve(exit_need())
        self.assertEqual(out["status"], "READY")
        self.assertTrue(out["provenance"])
        for p in out["provenance"]:
            self.assertIn(p["epistemic"],
                          ("OBSERVED", "DERIVED", "INFERRED", "GENERATED"))
        self.assertEqual(out["musical_solution"]["phrase_behavior"], "EXIT")

    # 10
    def test_exit_does_not_require_ghosts(self):
        """Ghost absence is legitimate and must not be a feasibility input."""
        out = resolve(exit_need())
        sol = out["musical_solution"]
        self.assertEqual(sol["ghost_behavior"], "NONE")
        self.assertEqual(sol["snare_behavior"]["ghost_behavior"], "NONE")
        # Real voices are present, which is what makes it executable.
        self.assertNotEqual(sol["snare_behavior"]["backbeat"], "NONE")
        self.assertNotEqual(sol["kick_behavior"]["density"], "NONE")
        self.assertEqual(out["gates"]["INSTRUMENT_FEASIBLE"], True)

    # 11
    def test_exit_is_not_break(self):
        ex = resolve(exit_need())
        br = resolve(exit_need(musical_context={"phrase_position": "BREAK"}))
        exs, brs = ex["musical_solution"], br["musical_solution"]
        self.assertEqual(exs["role"], "SUPPORT")
        self.assertEqual(brs["role"], "SILENT / REDUCED")
        self.assertEqual(exs["phrase_behavior"], "EXIT")
        self.assertEqual(brs["phrase_behavior"], "BREAK")
        self.assertNotEqual(exs["snare_behavior"]["backbeat"], "NONE")
        self.assertEqual(brs["snare_behavior"]["backbeat"], "NONE")
        self.assertEqual(exs["transition_behavior"]["out"], "CONTINUATION")
        self.assertEqual(brs["articulation_intent"], "SILENT_REST")
        self.assertNotEqual(exs["articulation_intent"], "SILENT_REST")

    def test_exit_gate_does_not_depend_on_ghost_flag(self):
        """The gate must accept a ghostless solution for physical reasons."""
        need = exit_need()
        out = resolve(need)
        sol = out["musical_solution"]
        voices = (
            sol["kick_behavior"]["anchor"] != "NONE"
            or sol["kick_behavior"]["density"] != "NONE"
            or sol["snare_behavior"]["backbeat"] != "NONE"
            or sol["hat_behavior"]["subdivision"] != "NONE"
            or sol["ghost_behavior"] != "NONE"
        )
        self.assertTrue(voices)
        self.assertEqual(out["gates"]["INSTRUMENT_FEASIBLE"], voices)

    def test_deliberate_rest_still_feasible(self):
        out = resolve(exit_need(musical_context={"phrase_position": "BREAK"}))
        self.assertEqual(out["gates"]["INSTRUMENT_FEASIBLE"], True)


class Regressions(unittest.TestCase):
    # 12
    def test_unknown_remains_unresolved(self):
        out = resolve(exit_need(musical_context={"phrase_position": "UNKNOWN"}))
        self.assertEqual(out["status"], "UNRESOLVED")
        self.assertEqual(out["gates"]["CONTRACT_VALID"], False)

    # 13
    def test_impossible_landmark_remains_unresolved(self):
        out = resolve(exit_need(
            musical_context={"phrase_position": "BREAK"},
            identity_requirements={"landmarks": [
                {"type": "instrument_entry", "bar": 8, "beat": 1,
                 "importance": "REQUIRED"}]}))
        self.assertEqual(out["status"], "UNRESOLVED")
        self.assertFalse(out["gates"]["LANDMARKS_PRESERVED"])

    # 14
    def test_all_phrase_positions(self):
        expected = {"OPEN": "READY", "CONTINUE": "READY", "BUILD": "READY",
                    "PRE_TRANSITION": "READY", "TRANSITION": "READY",
                    "RESOLVE": "READY", "BREAK": "READY", "EXIT": "READY",
                    "UNKNOWN": "UNRESOLVED"}
        for phrase, want in expected.items():
            with self.subTest(phrase=phrase):
                out = resolve(exit_need(
                    musical_context={"phrase_position": phrase}))
                self.assertEqual(out["status"], want, phrase)

    def test_break_preserves_silence_and_reduction(self):
        out = resolve(exit_need(musical_context={"phrase_position": "BREAK"}))
        sol = out["musical_solution"]
        self.assertEqual(sol["role"], "SILENT / REDUCED")
        self.assertEqual(sol["kick_behavior"]["anchor"], "NONE")
        self.assertEqual(sol["kick_behavior"]["density"], "NONE")
        self.assertEqual(sol["snare_behavior"]["backbeat"], "NONE")
        self.assertEqual(sol["hat_behavior"]["subdivision"], "NONE")
        self.assertFalse(sol["fill_behavior"]["present"])
        self.assertEqual(sol["density"], 0.0)
        self.assertEqual(sol["energy"], 0.0)

    def test_exit_bar_range_still_checked(self):
        """The physical part of the gate must not be lost."""
        out = resolve(exit_need(target={"section_id": "BAD", "start_bar": 9,
                                        "end_bar": 4, "role": "SUPPORT"}))
        self.assertEqual(out["gates"]["INSTRUMENT_FEASIBLE"], False)
        self.assertEqual(out["status"], "UNRESOLVED")

    def test_exit_contract_still_valid(self):
        self.assertEqual(validate_need(exit_need()), [])

    def test_specialist_source_has_no_exit_special_case(self):
        """EXIT must be handled by the general rule, not a patch."""
        src = (REPO / "rebuilder" / "drum_specialist.py").read_text(encoding="utf-8")
        gate = src.split('res["INSTRUMENT_FEASIBLE"]', 1)[1].split("\n", 1)[0]
        body = src.split('res["INSTRUMENT_FEASIBLE"] =', 1)[1][:900]
        self.assertNotIn("EXIT", body.split("beat_ok", 1)[0])
        self.assertTrue(gate.strip())


if __name__ == "__main__":
    unittest.main()