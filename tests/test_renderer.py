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
MID_SHA = "F13C9D535DD6AF5C070ECC4CFFD3BC49ED197CE259FDE67D4E7CAD518C9E4959"
EAB_SHA = "EB36F4038A2E7202FD35881DF27698B21C0FD19502E31C44C498918A20CD6C5F"
BAR = 4 * 60.0 / 116.06597


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()


class RendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rep = json.loads((M2R4 / "render_report.json").read_text(encoding="utf-8"))

    def test_provenance_complete(self):
        for key in ("renderer", "renderer_version", "soundfont",
                    "soundfont_version", "soundfont_license",
                    "soundfont_sha256", "midi_sha256", "command_01"):
            self.assertTrue(self.rep.get(key), f"missing {key}")
        for name, r in self.rep["renders"].items():
            for key in ("sample_rate", "channels", "peak", "duration_s", "sha256"):
                self.assertIn(key, r, f"{name} missing {key}")

    def test_renderer_config(self):
        cmd = self.rep["command_01"]
        self.assertIn("fluidsynth", cmd[0])
        for flag in ("-r", "44100", "-T", "wav", "-O", "float",
                     "synth.reverb.active=0", "synth.chorus.active=0"):
            self.assertIn(flag, " ".join(cmd), flag)
        self.assertNotIn("-g", cmd, "gain must stay at fluidsynth default (no normalization)")
        self.assertFalse(any("reverb" in c and "=1" in c for c in cmd))

    def test_input_midi_preserved(self):
        self.assertEqual(sha(M2R4.parent / "m2r3" / "drums_candidate.mid"), MID_SHA)
        self.assertEqual(self.rep["midi_sha256"].upper(), MID_SHA)

    def test_eab_preserved(self):
        self.assertEqual(sha(REPO / "analysis" / "enriched_arrangement_blueprint.json"), EAB_SHA)

    def _check_wav(self, name):
        r = self.rep["renders"][name]
        ext.require_external(f"validation/m2r4/{name}")
        y, sr = sf.read(M2R4 / name, dtype="float32", always_2d=True)
        self.assertEqual(sr, 44100)
        self.assertEqual(len(y), 45 * 44100)
        self.assertTrue(np.isfinite(y).all())
        peak = float(np.max(np.abs(y)))
        self.assertLess(peak, 1.0)
        self.assertGreater(peak, 0.01, f"{name} inaudible?")
        self.assertAlmostEqual(peak, r["peak"], places=4)
        mono = y.mean(axis=1)
        rms = [float(np.sqrt(np.mean(mono[int(b * BAR * sr):int(min((b + 1) * BAR, 45) * sr)] ** 2)))
               for b in range(22)]
        mx = max(rms)
        for b in (3, 16, 21):  # rest bars 4, 17, 22 (0-based)
            self.assertLess(rms[b] / mx, 0.10, f"{name} rest bar {b + 1} loud")
        top4 = sorted(range(22), key=lambda b: -rms[b])[:4]
        self.assertIn(6, top4, f"{name} fill bar 7 missing")
        self.assertIn(19, top4, f"{name} fill bar 20 missing")
        return y

    def test_render_01_valid(self):
        self._check_wav("drums_render_01.wav")

    def test_render_02_valid(self):
        self._check_wav("drums_render_02.wav")

    def test_kits_differ(self):
        ext.require_external("validation/m2r4/drums_render_01.wav")
        ext.require_external("validation/m2r4/drums_render_02.wav")
        a = (M2R4 / "drums_render_01.wav").read_bytes()
        b = (M2R4 / "drums_render_02.wav").read_bytes()
        self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main()
