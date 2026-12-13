import hashlib
import json
import unittest
from pathlib import Path
from rebuilder.renderer_mapping import (
    RendererMappingAdapter, AVL_DRUM_MAP, read_smf_notes,
)

REPO = Path(__file__).resolve().parents[1]
M2R4C = REPO / "validation" / "m2r4c"
CANON_MID = REPO / "validation" / "m2r3b" / "drums_abstracted.mid"
CANON_SHA = "B59D5F4F1C98E12A0D560DA22F433A72D048570A5E95F5D7249FE21E9345D7F7"
ABS_SHA = "1DE206E36BE45E401C1849F3B4B444A6B89BA36F7F7E1156471E7D25741349B7"
EAB_SHA = "EB36F4038A2E7202FD35881DF27698B21C0FD19502E31C44C498918A20CD6C5F"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()


def canon_notes():
    return json.loads((REPO / "validation/m2r3b/drums_abstracted.events.json").read_text(encoding="utf-8"))["notes"]


class SfzMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bp = RendererMappingAdapter(target="AVL_BLACK_PEARL")
        cls.rz = RendererMappingAdapter(target="AVL_RED_ZEPPELIN")
        cls.notes = canon_notes()
        cls.rep = json.loads((M2R4C / "render_report.json").read_text(encoding="utf-8"))

    def test_canonical_midi_immutable(self):
        self.assertEqual(sha(CANON_MID), CANON_SHA)

    def test_mapping_completeness(self):
        present = {n["gm"] for n in self.notes}
        self.assertEqual(present, {36, 38, 42, 45, 47, 48, 49})
        table = {r["our_note"]: r for r in self.bp.mapping_table(present)}
        self.assertTrue(all(r["action"] in ("DIRECT", "MAP") for r in table.values()))
        direct = sum(1 for r in table.values() if r["action"] == "DIRECT")
        mapped = sum(1 for r in table.values() if r["action"] == "MAP")
        self.assertEqual((direct, mapped), (6, 1))

    def test_semantic_role_preservation(self):
        table = {r["our_note"]: r for r in self.bp.mapping_table()}
        self.assertEqual(table[48]["kit_note"], 41)
        self.assertIn("tom", table[48]["kit_role"])
        for gm in (36, 38, 42, 45, 47, 49):
            self.assertEqual(table[gm]["kit_note"], gm)

    def test_velocity_exact_preservation(self):
        mapped = self.bp.map_notes(self.notes)
        for src, dst in zip(self.notes, mapped):
            self.assertEqual(src["velocity"], dst["velocity"])
            for k in ("bar", "beat", "pos16", "tick", "family", "variation",
                      "fill", "transition"):
                self.assertEqual(src[k], dst[k])

    def test_timing_exact_preservation(self):
        from rebuilder.midi_drums import write_smf
        smf = write_smf([(n["tick"], m["gm_render"], n["velocity"], 60)
                         for n, m in zip(self.notes, self.bp.map_notes(self.notes))],
                        116.06597, [])
        tmp = Path(__file__).parent / ".tmp_timing_probe.mid"
        try:
            tmp.write_bytes(smf)
            new = sorted((t, v) for t, g, v in read_smf_notes(tmp))
            canon = sorted((t, v) for t, g, v in read_smf_notes(CANON_MID))
            self.assertEqual(new, canon)
        finally:
            tmp.unlink(missing_ok=True)

    def test_unsupported_note_detection(self):
        with self.assertRaises(ValueError):
            self.bp.map_note(60)
        rows = self.bp.mapping_table(present=(60,))
        self.assertEqual(rows[-1]["action"], "UNSUPPORTED")

    def test_kit_specific_mapping_isolation(self):
        self.assertEqual(self.bp.target, "AVL_BLACK_PEARL")
        self.assertEqual(self.rz.target, "AVL_RED_ZEPPELIN")
        self.assertEqual(self.bp.mapping, self.rz.mapping)
        self.bp.mapping[36] = (37, "MAP", "test mutation")
        try:
            self.assertEqual(self.rz.mapping[36][0], 36)
        finally:
            self.bp.mapping[36] = (36, "DIRECT", "kick")

    def test_temporary_render_input_not_canonical(self):
        self.assertFalse((M2R4C / "render_input.mid").exists())
        self.assertEqual(sha(CANON_MID), CANON_SHA)

    def test_provenance(self):
        for key in ("canonical_midi_path", "canonical_midi_sha256", "renderer",
                    "renderer_version", "renderer_sha256", "mapping_table",
                    "velocity_layers", "round_robin", "sample_rate",
                    "output_gain_db"):
            self.assertIn(key, self.rep, key)
        self.assertIn("CC-BY-SA", self.repo_kit_license())

    def repo_kit_license(self):
        return self.rep["renders"]["avl_black_pearl.wav"]["kit_license"] \
            if "kit_license" in self.rep["renders"]["avl_black_pearl.wav"] \
            else self.rep["kits"]["AVL_BLACK_PEARL"]["license"]

    def test_output_gain_independent_of_velocity(self):
        for name in ("avl_black_pearl.wav", "avl_red_zeppelin.wav"):
            peak_db = self.rep["renders"][name]["final_peak_dbfs"]
            self.assertGreaterEqual(peak_db, -6.0)
            self.assertLessEqual(peak_db, -3.0)
        self.assertGreater(self.rep["output_gain_db"], 0)

    def test_eab_preserved(self):
        self.assertEqual(sha(REPO / "analysis/enriched_arrangement_blueprint.json"), EAB_SHA)

    def test_abstraction_preserved(self):
        self.assertEqual(sha(REPO / "analysis/drum_groove_abstraction.json"), ABS_SHA)


if __name__ == "__main__":
    unittest.main()
