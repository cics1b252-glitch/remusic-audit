import json
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_assets as ext  # noqa: E402
REPO = Path(__file__).resolve().parents[1]
M2R6 = REPO / "validation" / "m2r6"
GUARDS = {
    "validation/m2r3b/drums_abstracted.mid":
        "B59D5F4F1C98E12A0D560DA22F433A72D048570A5E95F5D7249FE21E9345D7F7",
    "validation/m2r3b/drums_abstracted.events.json":
        "CE6321BEC8C11D1D6571974E7694F08F6E43123309476F7E3CECE6133064D047",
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
    "validation/m2r5/events.json":
        "1B535700D1AF83CD355F0BA6162ECBCCEB8A184E23235501333D59813A659D7B",
    "validation/m2r5/naturalization_report.json":
        "0B9D50809954A1321D666B8F7D1004DC925DBA6C66A9B8EA39EBDE58490071B4",
    "validation/m2r5/avl_black_pearl_naturalized.wav":
        "89167EFD4A973A66A1894EC06DDF29556F413BC44EA8D010A9AEBAFA4FD07FD1",
    "validation/m2r5/avl_red_zeppelin_naturalized.wav":
        "F1BA01A08FF41DD7B5A5BC63BB8E02035CC8FB5FF5444B7FAAFF014F9D1933EC",
}


def sha(p):
    import hashlib
    return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()


class M2R6BlindGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tech = json.loads((M2R6 / "technical_comparison.json").read_text(encoding="utf-8"))
        cls.key = json.loads((M2R6 / "blind_key.json").read_text(encoding="utf-8"))
        cls.score = json.loads((M2R6 / "perceptual_scorecard.json").read_text(encoding="utf-8"))
        cls.report = json.loads((M2R6 / "m2r6_report.json").read_text(encoding="utf-8"))

    def test_upstream_artifacts_untouched(self):
        ext.verify_guard_table(GUARDS, sha)

    def test_four_audit_files_exist(self):
        # The four blind windows are perceptual evidence: the expected hashes
        # stay authoritative in the guard tables, and the binaries are validated
        # only where they exist.
        for _name in ("black_pearl_A.wav", "black_pearl_B.wav",
                      "red_zeppelin_A.wav", "red_zeppelin_B.wav"):
            ext.require_historical_perceptual(f"validation/m2r6/{_name}")
        for name in ("blind_key.json", "technical_comparison.json",
                     "perceptual_scorecard.json", "m2r6_report.json"):
            self.assertTrue((M2R6 / name).exists(), name)

    def test_blind_names_do_not_leak_stage(self):
        banned = ("m2r3b", "m2r5", "abstract", "natural", "old", "new",
                  "3b", "candidato", "antes", "depois")
        for p in M2R6.glob("*.wav"):
            flat = p.name.lower().replace("_", "")
            for word in banned:
                self.assertNotIn(word, flat, f"{p.name} leaks '{word}'")
        score_text = (M2R6 / "perceptual_scorecard.json").read_text(encoding="utf-8").lower()
        for word in ("m2r.3b", "m2r.5", "naturalized", "abstracted"):
            self.assertNotIn(word, score_text, f"scorecard leaks {word}")

    def test_window_exactly_45s(self):
        for kit in ("BLACK_PEARL", "RED_ZEPPELIN"):
            for slot in ("A", "B"):
                c = self.tech["candidates"][f"{kit}_{slot}"]
                ext.require(f"validation/m2r6/{Path(c['file']).name}")
                y, sr = sf.read(M2R6 / Path(c["file"]).name, dtype="float32", always_2d=True)
                self.assertEqual(sr, 44100)
                self.assertEqual(y.shape[1], 2)
                self.assertEqual(len(y), 45 * 44100)
                self.assertEqual(c["musical_duration_s"], 45.0)

    def test_controls_equivalent(self):
        self.assertEqual(self.tech["output_gain_db"], 4.69)
        self.assertEqual(self.tech["sample_rate"], 44100)
        self.assertEqual(self.tech["channels"], 2)
        self.assertTrue(self.tech["no_compressor_no_limiter_no_normalization_no_fx"])
        for c in self.tech["candidates"].values():
            self.assertIn("sfizz_render 1.2.3", c["renderer"])
            self.assertLess(c["peak_dbfs"], 0.0)

    def test_key_balanced_and_withheld(self):
        for kit, slots in self.key["kits"].items():
            self.assertEqual(set(slots.values()), {"M2R.3B", "M2R.5"}, kit)
            self.assertEqual(sorted(slots.keys()), ["A", "B"])
        self.assertIn("WITHHELD", self.key["disclosure"])
        self.assertTrue(self.report["blind_key_revealed_after_evaluation"])

    def test_gates_closed_after_human_evaluation(self):
        # Preparation asserted PENDING; closure (after human evaluation) is PASS.
        self.assertEqual(self.report["perceptual_gate"], "PASS")
        self.assertEqual(self.report["technical_gate"], "PASS")
        self.assertEqual(self.report["status"], "COMPLETE")
        self.assertEqual(self.report["m2r5_perceptual_result"],
                         "CONTEXT_DEPENDENT_NO_CONCLUSIVE_ADVANTAGE")
        self.assertEqual(self.report["m2r5_degradation_detected"], "NOT_DEMONSTRATED")

    def test_scorecard_structure(self):
        self.assertEqual(len(self.score["dimensions"]), 8)
        self.assertEqual(self.score["choices"], ["A", "B", "EQUIVALENT", "UNCERTAIN"])
        for kit in ("BLACK_PEARL", "RED_ZEPPELIN"):
            self.assertEqual(sorted(self.score["pairs"][kit].keys()), ["A", "B"])
            for slot in ("A", "B"):
                self.assertEqual(self.score["pairs"][kit][slot]["dimensions"], {})

    def test_kit_preference_out_of_scope(self):
        self.assertEqual(sorted(self.score["pairs"].keys()),
                         ["BLACK_PEARL", "RED_ZEPPELIN"])
        text = (M2R6 / "listening_instructions.txt").read_text(encoding="utf-8")
        self.assertIn("Do NOT compare Black Pearl against Red Zeppelin", text)

    def test_event_counts_recorded(self):
        counts = {c["source_stage"]: c["event_count"]
                  for c in self.tech["candidates"].values()}
        self.assertEqual(counts["M2R.3B"], 177)
        self.assertEqual(counts["M2R.5"], 178)


if __name__ == "__main__":
    unittest.main()
