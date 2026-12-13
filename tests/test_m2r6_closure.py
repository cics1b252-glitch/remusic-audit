import json
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_assets as ext  # noqa: E402
REPO = Path(__file__).resolve().parents[1]
M2R6 = REPO / "validation" / "m2r6"
DOC = REPO / "docs" / "SPECIALIST_PERFORMANCE_CHECKPOINT_V0_1.md"
GUARDS = {
    "validation/m2r3b/drums_abstracted.mid":
        "B59D5F4F1C98E12A0D560DA22F433A72D048570A5E95F5D7249FE21E9345D7F7",
    "analysis/enriched_arrangement_blueprint.json":
        "EB36F4038A2E7202FD35881DF27698B21C0FD19502E31C44C498918A20CD6C5F",
    "analysis/drum_groove_abstraction.json":
        "1DE206E36BE45E401C1849F3B4B444A6B89BA36F7F7E1156471E7D25741349B7",
    "validation/m2r4c/avl_black_pearl.wav":
        "CB5B58199397AE0A61BF0610229A0D37493479073C979E803F2454FB056D67B6",
    "validation/m2r4c/avl_red_zeppelin.wav":
        "23AB82A2BCC18A551E248C4CDC7BEC4AFA5FF3142AD864E466BCACC84F2BC25C",
    "validation/m2r5/drums_naturalized.mid":
        "886FCAF7D725E87ED3E5D8A426F3706B7610C792046852936F214FE507235995",
    "validation/m2r6/black_pearl_A.wav":
        "B4D04BED37A5B688011B52AF43CC1D7D0A01A8A61B66D3DCFAA52BF7E4225BEB",
    "validation/m2r6/black_pearl_B.wav":
        "3DAEADE77CCEA79552DDBECA0AF63E8449622E9B01239C8CEA0BED174C21D18E",
    "validation/m2r6/red_zeppelin_A.wav":
        "8720983B93EC0457727C195192A5668E007E0874A6D29FCE9FD4D770A082B1A6",
    "validation/m2r6/red_zeppelin_B.wav":
        "141B246EA03C074D6B7A0E430CF6499B8FC7204C24D4AA4C329BB91790D6507A",
    "validation/m2r6/blind_key.json":
        "9328F36E83AA09145C54AAF01B723E2EEB79FF1075C95497644167C34E6A920E",
}


def sha(p):
    import hashlib
    return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()


class M2R6ClosureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rep = json.loads((M2R6 / "m2r6_report.json").read_text(encoding="utf-8"))
        cls.key = json.loads((M2R6 / "blind_key.json").read_text(encoding="utf-8"))
        cls.doc = DOC.read_text(encoding="utf-8")

    def test_closure_state(self):
        self.assertEqual(self.rep["status"], "COMPLETE")
        self.assertEqual(self.rep["technical_gate"], "PASS")
        self.assertEqual(self.rep["perceptual_gate"], "PASS")
        self.assertEqual(self.rep["perceptual_evidence"], "CONTEXT_DEPENDENT_PREFERENCE")
        self.assertEqual(self.rep["m2r5_perceptual_result"],
                         "CONTEXT_DEPENDENT_NO_CONCLUSIVE_ADVANTAGE")
        self.assertEqual(self.rep["m2r5_degradation_detected"], "NOT_DEMONSTRATED")
        self.assertEqual(self.rep["m2r5_clear_perceptual_advantage"], "NO")

    def test_two_perceptual_sessions_preserved(self):
        sessions = self.rep["perceptual_sessions"]
        self.assertEqual(len(sessions), 2)
        s1, s2 = sessions
        self.assertEqual(s1["playback"], "HEADPHONES")
        self.assertEqual(s1["listeners"], 1)
        self.assertEqual(s1["BLACK_PEARL"], "EQUIVALENT")
        self.assertEqual(s1["RED_ZEPPELIN"], "EQUIVALENT")
        self.assertEqual(s2["playback"], "SPEAKER / SOUND SYSTEM")
        self.assertEqual(s2["listeners"], 2)
        self.assertEqual(s2["OVERALL_PREFERENCE"], "RED_ZEPPELIN_A")
        self.assertEqual(s2["preferred_candidate_resolved_to"],
                         "M2R.3B + Red Zeppelin")

    def test_non_conclusions_recorded(self):
        text = " ".join(self.rep["non_conclusions"])
        self.assertIn("Do NOT generalize", text)
        self.assertIn("Do NOT conclude Red Zeppelin is superior", text)
        self.assertIn("universal superiority", text)

    def test_blind_key_revealed_and_unchanged(self):
        self.assertTrue(self.rep["blind_key_revealed"])
        bk = self.rep["blind_key"]
        self.assertEqual(bk["BLACK_PEARL_A_SOURCE"], self.key["kits"]["BLACK_PEARL"]["A"])
        self.assertEqual(bk["BLACK_PEARL_B_SOURCE"], self.key["kits"]["BLACK_PEARL"]["B"])
        self.assertEqual(bk["RED_ZEPPELIN_A_SOURCE"], self.key["kits"]["RED_ZEPPELIN"]["A"])
        self.assertEqual(bk["RED_ZEPPELIN_B_SOURCE"], self.key["kits"]["RED_ZEPPELIN"]["B"])

    def test_human_evaluation_recorded_as_observation(self):
        h = self.rep["human_evaluation"]
        self.assertEqual(h["type"], "HUMAN_OBSERVATION")
        self.assertEqual(h["BLACK_PEARL"], "EQUIVALENT")
        self.assertEqual(h["RED_ZEPPELIN"], "EQUIVALENT")
        self.assertTrue(h["no_preference_for_either_slot"])
        self.assertIn("must not be restated", h["scope_note"])

    def test_equivalent_not_treated_as_failure(self):
        self.assertIn("EQUIVALENT is not a failure",
                      " ".join(self.rep["experimental_conclusion"]))

    def test_both_references_retained(self):
        refs = self.rep["references_kept"]
        self.assertEqual(sorted(refs.keys()), ["M2R.3B", "M2R.5", "note"])

    def test_guards_unchanged_after_closure(self):
        ext.verify_guard_table(GUARDS, sha)

    def test_checkpoint_document_exists(self):
        self.assertTrue(DOC.exists())
        self.assertGreater(len(self.doc), 2000)

    def test_pl_requirements_recorded(self):
        for i in range(1, 13):
            self.assertIn(f"PL-{i:02d}", self.doc)
        for section in ("Groove Patterns", "Instrument Behaviors", "Comping Patterns",
                        "Fills", "Transitions", "Runs", "Riff Archetypes",
                        "Solo Phrases", "Accompaniment Patterns",
                        "Instrument-specific Vocabulary"):
            self.assertIn(section, self.doc)

    def test_spc_modes_recorded(self):
        for mode in ("MATCH", "HYBRID", "GENERATE"):
            self.assertIn(mode, self.doc)
        self.assertIn("GENERATE does not mean random", self.doc)

    def test_similarity_separation_recorded(self):
        self.assertIn("Library similarity", self.doc)
        self.assertIn("Reference / identity similarity", self.doc)
        self.assertIn("no single score", self.doc.lower())

    def test_landmark_precedence_recorded(self):
        self.assertIn("HIGH/REQUIRED EAB LANDMARK", self.doc)
        self.assertIn("GENERIC LIBRARY BEHAVIOR", self.doc)

    def test_future_generalization_flow_recorded(self):
        for token in ("DRUM SPECIALIST v0.1", "PERFORMANCE LIBRARY v0.1",
                      "validated performance", "generalizability assessment",
                      "provenance review", "curation", "library eligibility"):
            self.assertIn(token, self.doc)
        self.assertIn("Never: generated performance", self.doc)

    def test_pipeline_responsibilities_recorded(self):
        for token in ("EAB", "COVER ARRANGER", "PERFORMANCE LIBRARY",
                      "SPECIALIST PERFORMER", "INSTRUMENT PERFORMER", "RENDERER"):
            self.assertIn(token, self.doc)


if __name__ == "__main__":
    unittest.main()
