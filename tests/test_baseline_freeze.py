import hashlib
import json
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_assets as ext  # noqa: E402
REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / "docs"
SPEC = DOCS / "DRUM_SPECIALIST_V0_1_SPEC.md"
LIB = DOCS / "PERFORMANCE_LIBRARY_V0_1_SPEC.md"
PLAN = DOCS / "DRUM_SPECIALIST_V0_1_TEST_PLAN.md"
FREEZE = REPO / "validation" / "post_m2r6_baseline_freeze.json"
GUARDS = {
    "validation/m2r3b/drums_abstracted.mid":
        "B59D5F4F1C98E12A0D560DA22F433A72D048570A5E95F5D7249FE21E9345D7F7",
    "analysis/drum_groove_abstraction.json":
        "1DE206E36BE45E401C1849F3B4B444A6B89BA36F7F7E1156471E7D25741349B7",
    "analysis/enriched_arrangement_blueprint.json":
        "EB36F4038A2E7202FD35881DF27698B21C0FD19502E31C44C498918A20CD6C5F",
    "validation/m2r5/drums_naturalized.mid":
        "886FCAF7D725E87ED3E5D8A426F3706B7610C792046852936F214FE507235995",
    "validation/m2r6/blind_key.json":
        "9328F36E83AA09145C54AAF01B723E2EEB79FF1075C95497644167C34E6A920E",
    "validation/m2r6/black_pearl_A.wav":
        "B4D04BED37A5B688011B52AF43CC1D7D0A01A8A61B66D3DCFAA52BF7E4225BEB",
    "validation/m2r6/black_pearl_B.wav":
        "3DAEADE77CCEA79552DDBECA0AF63E8449622E9B01239C8CEA0BED174C21D18E",
    "validation/m2r6/red_zeppelin_A.wav":
        "8720983B93EC0457727C195192A5668E007E0874A6D29FCE9FD4D770A082B1A6",
    "validation/m2r6/red_zeppelin_B.wav":
        "141B246EA03C074D6B7A0E430CF6499B8FC7204C24D4AA4C329BB91790D6507A",
}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()


class BaselineFreezeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = SPEC.read_text(encoding="utf-8")
        cls.lib = LIB.read_text(encoding="utf-8")
        cls.plan = PLAN.read_text(encoding="utf-8")
        cls.freeze = json.loads(FREEZE.read_text(encoding="utf-8"))

    def test_specs_exist(self):
        for p in (SPEC, LIB, PLAN, FREEZE):
            self.assertTrue(p.exists(), p.name)
            self.assertGreater(len(p.read_text(encoding="utf-8")), 1500)

    def test_m2r6_evidence_preserved(self):
        r = self.freeze["perceptual_result"]
        self.assertEqual(r["M2R6_PERCEPTUAL_EVIDENCE"], "CONTEXT_DEPENDENT_PREFERENCE")
        self.assertEqual(r["M2R5_PERCEPTUAL_RESULT"], "CONTEXT_DEPENDENT_NO_CONCLUSIVE_ADVANTAGE")
        self.assertEqual(r["M2R5_DEGRADATION_DETECTED"], "NOT_DEMONSTRATED")
        self.assertEqual(r["SESSION_1"]["listeners"], 1)
        self.assertEqual(r["SESSION_2"]["listeners"], 2)
        self.assertIn("Does NOT isolate", r["SESSION_2"]["scope_limit"])

    def test_guards_unchanged(self):
        ext.verify_guard_table(GUARDS, sha)

    def test_contracts_defined(self):
        for token in ("PerformanceNeed", "PerformanceIntent",
                      "contract_version", "musical_context", "arrangement_intent",
                      "identity_requirements", "library_policy",
                      "musical_solution", "landmark_compliance", "provenance",
                      "confidence", "status"):
            self.assertIn(token, self.spec)
        for field in ("READY", "PARTIAL", "UNRESOLVED"):
            self.assertIn(field, self.spec)

    def test_performance_need_is_renderer_free(self):
        block = self.spec.split("## 1.")[1].split("## 2.")[0]
        for banned in ("sfz", "vst", "sample", "midi note", "renderer"):
            self.assertIn(banned.lower(), block.lower())
        self.assertIn("Prohibition", block)

    def test_intent_is_not_performance(self):
        block = self.spec.split("## 2.")[1].split("## 3.")[0]
        self.assertIn("NOT MIDI", block)
        self.assertIn("NOT WAV", block)
        self.assertIn("renderer-unaware", block)

    def test_state_machine_and_invalid_transitions(self):
        for state in ("RECEIVED", "VALIDATING_NEED", "CONTEXT_READY",
                      "SEARCHING_LIBRARY", "EVALUATING_CANDIDATES",
                      "MODE_SELECTED", "RESOLVING", "VALIDATING_SOLUTION", "READY"):
            self.assertIn(state, self.spec)
        self.assertIn("Invalid transitions", self.spec)
        self.assertIn("UNRESOLVED → READY", self.spec)
        self.assertIn("new resolution pass", self.spec)

    def test_invariants_defined(self):
        block = self.spec.split("## 5.")[1].split("## 6.")[0]
        for i in range(1, 10):
            self.assertIn(f"I-{i:02d}", block)

    def test_modes_defined(self):
        for mode in ("## 6. MATCH", "## 7. HYBRID", "## 8. GENERATE"):
            self.assertIn(mode, self.spec)
        self.assertIn("GENERATE never means random generation", self.spec)

    def test_landmark_precedence(self):
        block = self.spec.split("## 10.")[1].split("## 11.")[0]
        self.assertIn("HIGH/REQUIRED EAB LANDMARK", block)
        self.assertIn("GENERIC LIBRARY BEHAVIOR", block)
        self.assertIn("Never a fictitious success", block)

    def test_provenance_and_determinism(self):
        for token in ("EAB_GROOVE", "EAB_LANDMARK", "LIBRARY:<pattern_id>",
                      "SPECIALIST_INFERENCE", "GENERATED", "OBSERVED", "DERIVED", "INFERRED"):
            self.assertIn(token, self.spec)
        self.assertIn("GENERATED must never be classified as OBSERVED", self.spec)
        self.assertIn("byte-identical PerformanceIntent", self.spec)

    def test_feasibility_and_acceptance(self):
        self.assertIn("2 hands", self.spec)
        self.assertIn("4 simultaneous", self.spec)
        for gate in ("CONTRACT_VALID", "INSTRUMENT_FEASIBLE", "GROOVE_COMPATIBLE",
                     "STRUCTURE_COMPATIBLE", "LANDMARKS_PRESERVED",
                     "IDENTITY_CONSTRAINTS_SATISFIED", "DENSITY_WITHIN_BUDGET",
                     "ENSEMBLE_ROLE_COMPATIBLE", "PROVENANCE_VALID",
                     "DETERMINISM_POLICY_SATISFIED"):
            self.assertIn(gate, self.spec)

    def test_specialist_performer_boundary(self):
        self.assertIn("DRUM SPECIALIST", self.spec)
        self.assertIn("DRUM INSTRUMENT PERFORMER", self.spec)
        self.assertIn("must not depend on GM note numbers", self.spec)

    def test_no_single_similarity_score(self):
        self.assertIn("COMPATIBILITY", self.spec)
        self.assertIn("IDENTITY", self.spec)
        self.assertIn("ADAPTABILITY", self.spec)
        self.assertIn("not** invented here", self.spec)

    def test_library_contract_and_eligibility(self):
        for i in range(1, 13):
            self.assertIn(f"PL-{i:02d}", self.lib)
        for token in ("VALIDATED PERFORMANCE", "ABSTRACTION",
                      "GENERALIZABILITY ASSESSMENT", "PROVENANCE REVIEW",
                      "CURATION", "LIBRARY ELIGIBILITY",
                      "GENERATED PERFORMANCE → AUTOMATIC LIBRARY INGESTION"):
            self.assertIn(token, self.lib)
        for schema in ("performance_pattern.schema.json", "groove_family.schema.json",
                       "variation.schema.json", "transition.schema.json",
                       "fill.schema.json", "registry.json"):
            self.assertIn(schema, self.lib)
        # M2R.7 asserted the Library did not exist yet. M2R.10 creates it, so
        # the guard is inverted and the creation is pinned explicitly.
        self.assertTrue((REPO / "library").exists())
        self.assertTrue((REPO / "library" / "registry.json").exists())
        self.assertTrue((REPO / "validation" / "m2r10").is_dir())

    def test_abstraction_marked_candidate_only(self):
        self.assertIn("CANDIDATE_FOR_GENERALIZATION = YES", self.spec)
        self.assertIn("CANDIDATE_FOR_GENERALIZATION", self.lib)
        self.assertEqual(self.freeze["library_candidate_status"][
            "CANDIDATE_FOR_GENERALIZATION"], "YES")

    def test_test_plan_covers_required_scenarios(self):
        for token in ("MATCH", "HYBRID", "GENERATE", "rest bar", "break",
                      "transition", "fill", "section entry", "section exit",
                      "density limit", "limb feasibility", "deterministic replay",
                      "determinism", "seed variation", "provenance",
                      "renderer independence", "library independence",
                      "partial", "UNRESOLVED"):
            self.assertIn(token.lower(), self.plan.lower())

    def test_no_implementation_started(self):
        self.assertFalse(self.freeze["implementation_started"])
        self.assertFalse(self.freeze["specialist_implemented"])
        self.assertFalse(self.freeze["library_populated"])
        self.assertFalse(self.freeze["guitar_bass_keys_started"])
        self.assertFalse(self.freeze["gui_created"])


if __name__ == "__main__":
    unittest.main()
