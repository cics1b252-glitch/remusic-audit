import hashlib
import json
import unittest
from pathlib import Path
import numpy as np
import soundfile as sf

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_assets as ext  # noqa: E402
REPO = Path(__file__).resolve().parents[1]
M2R4 = REPO / "validation" / "m2r4"
M2R4B = REPO / "validation" / "m2r4b"
NEW_MIDI_SHA = "B59D5F4F1C98E12A0D560DA22F433A72D048570A5E95F5D7249FE21E9345D7F7"
ABS_SHA = "1DE206E36BE45E401C1849F3B4B444A6B89BA36F7F7E1156471E7D25741349B7"
EAB_SHA = "EB36F4038A2E7202FD35881DF27698B21C0FD19502E31C44C498918A20CD6C5F"
OLD_MIDI_SHA = "F13C9D535DD6AF5C070ECC4CFFD3BC49ED197CE259FDE67D4E7CAD518C9E4959"
BAR = 4 * 60.0 / 116.06597


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()


class ABRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.new = json.loads((M2R4B / "render_report.json").read_text(encoding="utf-8"))
        cls.old = json.loads((M2R4 / "render_report.json").read_text(encoding="utf-8"))

    def _norm_cmd(self, cmd):
        return [c for c in cmd if not c.endswith((".mid", ".wav", ".sf2", ".MID", ".WAV", ".SF2"))]

    def test_render_config_matches_m2r4(self):
        self.assertEqual(self._norm_cmd(self.new["renders"]["drums_abstracted_standard.wav"]["command"]),
                         self._norm_cmd(self.old["command_01"]))
        joined = " ".join(self.new["renders"]["drums_abstracted_standard.wav"]["command"])
        self.assertIn("fluidsynth", joined.lower())
        for flag in ("-r 44100", "-T wav", "-O float",
                     "synth.reverb.active=0", "synth.chorus.active=0",
                     "FluidR3_GM.sf2"):
            self.assertIn(flag, joined, flag)

    def test_soundfont_equivalence(self):
        self.assertEqual(self.new["soundfont_sha256"].upper(),
                         self.old["soundfont_sha256"].upper())
        self.assertEqual(self.new["soundfont"], self.old["soundfont"])

    def test_kit_equivalence(self):
        self.assertIn("Standard", self.new["renders"]["drums_abstracted_standard.wav"]["kit"])
        room = self.new["renders"]["drums_abstracted_room.wav"]
        self.assertIn("Room", room["kit"])
        self.assertEqual(room["program_bank"], {"program": 8, "bank": "GM drums (ch10)"})

    def test_sample_rate_equivalence(self):
        for r in self.new["renders"].values():
            self.assertEqual(r["sample_rate"], 44100)

    def _check(self, name):
        r = self.new["renders"][name]
        ext.require_external(f"validation/m2r4b/{name}")
        y, sr = sf.read(M2R4B / name, dtype="float32", always_2d=True)
        self.assertEqual(sr, 44100)
        self.assertEqual(len(y), 45 * 44100)
        self.assertTrue(np.isfinite(y).all())
        peak = float(np.max(np.abs(y)))
        self.assertLess(peak, 1.0)
        self.assertGreater(peak, 0.01)
        self.assertAlmostEqual(peak, r["peak"], places=4)
        mono = y.mean(axis=1)
        rms = [float(np.sqrt(np.mean(mono[int(b * BAR * sr):int(min((b + 1) * BAR, 45) * sr)] ** 2)))
               for b in range(22)]
        mx = max(rms)
        for b in (3, 16, 21):
            self.assertLess(rms[b] / mx, 0.10, f"{name} rest bar {b + 1}")
        top4 = sorted(range(22), key=lambda b: -rms[b])[:4]
        self.assertIn(6, top4, f"{name} fill 7")
        self.assertIn(19, top4, f"{name} fill 20")

    def test_output_standard_valid(self):
        self._check("drums_abstracted_standard.wav")

    def test_output_room_valid(self):
        self._check("drums_abstracted_room.wav")

    def test_provenance(self):
        for key in ("renderer", "renderer_version", "soundfont",
                    "soundfont_sha256", "midi_input", "midi_sha256"):
            self.assertTrue(self.new.get(key), key)
        self.assertEqual(self.new["midi_sha256"].upper(), NEW_MIDI_SHA)
        for r in self.new["renders"].values():
            for key in ("duration_s", "peak", "kit", "command", "sha256"):
                self.assertIn(key, r, key)

    def test_source_midi_preserved(self):
        self.assertEqual(sha(REPO / "validation/m2r3b/drums_abstracted.mid"), NEW_MIDI_SHA)

    def test_old_a_renders_preserved(self):
        ext.require_external("validation/m2r4/drums_render_01.wav")
        for name, r in self.old["renders"].items():
            self.assertEqual(sha(M2R4 / name), r["sha256"].upper(), name)

    def test_old_a_midi_preserved(self):
        self.assertEqual(sha(REPO / "validation/m2r3/drums_candidate.mid"), OLD_MIDI_SHA)

    def test_abstraction_preserved(self):
        self.assertEqual(sha(REPO / "analysis/drum_groove_abstraction.json"), ABS_SHA)

    def test_eab_preserved(self):
        self.assertEqual(sha(REPO / "analysis/enriched_arrangement_blueprint.json"), EAB_SHA)


if __name__ == "__main__":
    unittest.main()
