"""R5-A: isolated audio proof tests."""
import hashlib
import json
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "validation/m3_1/score.json"
OUT = ROOT / "validation" / "r5a"


class R5AWavTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bass, cls.bass_sr = sf.read(str(OUT / "r5a_bass.wav"))
        cls.drums, cls.drums_sr = sf.read(str(OUT / "r5a_drums.wav"))
        cls.combined, cls.combined_sr = sf.read(str(OUT / "r5a_combined.wav"))

    def test_files_exist(self):
        for name in ("r5a_bass.wav", "r5a_drums.wav", "r5a_combined.wav"):
            self.assertTrue((OUT / name).exists(), name + " missing")

    def test_sample_rate(self):
        self.assertEqual(self.bass_sr, 44100)
        self.assertEqual(self.drums_sr, 44100)
        self.assertEqual(self.combined_sr, 44100)

    def test_stereo(self):
        self.assertEqual(self.bass.ndim, 2)
        self.assertEqual(self.drums.ndim, 2)
        self.assertEqual(self.combined.ndim, 2)
        self.assertEqual(self.bass.shape[1], 2)
        self.assertEqual(self.drums.shape[1], 2)
        self.assertEqual(self.combined.shape[1], 2)

    def test_no_clipping(self):
        for data, name in ((self.bass, "bass"), (self.drums, "drums"),
                           (self.combined, "combined")):
            peak = np.max(np.abs(data))
            self.assertLess(peak, 1.0, name + " clips: " + str(peak))
            self.assertGreater(peak, 0.0, name + " is silent")

    def test_finite(self):
        for data, name in ((self.bass, "bass"), (self.drums, "drums"),
                           (self.combined, "combined")):
            self.assertTrue(np.all(np.isfinite(data)), name + " has non-finite values")

    def test_duration_reasonable(self):
        # 4 bars at ~116 BPM ≈ 8.3s; allow 5-12s
        for data, name in ((self.bass, "bass"), (self.combined, "combined")):
            dur = len(data) / 44100.0
            self.assertGreater(dur, 5.0, name + " too short")
            self.assertLess(dur, 12.0, name + " too long")

    def test_combined_longest(self):
        # Combined should be at least as long as bass
        self.assertGreaterEqual(len(self.combined), len(self.bass))


class R5AProvenanceTest(unittest.TestCase):
    def test_event_count_in_report(self):
        report = json.loads((OUT / "r5a_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["events"]["total"], 37)
        self.assertEqual(report["events"]["bass"], 11)
        self.assertEqual(report["events"]["drums"], 26)
        self.assertEqual(report["events"]["note"], 11)
        self.assertEqual(report["events"]["percussion"], 26)

    def test_max_bar(self):
        report = json.loads((OUT / "r5a_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["max_bar"], 4)

    def test_execution_policy_declared(self):
        report = json.loads((OUT / "r5a_report.json").read_text(encoding="utf-8"))
        policy = report["execution_policy"]
        self.assertIn("velocity_bass", policy)
        self.assertIn("velocity_drum", policy)
        self.assertIn("duration_unknown_div", policy)
        self.assertIn("Execution parameters are policy", policy["note"])

    def test_unknown_duration_preserved_in_source(self):
        # SCORE-PLAYBACK-0.1 must still have duration.known=False for percussion
        from rebuilder.score_playback import load_and_convert
        doc = load_and_convert(SOURCE)
        unknown_count = 0
        for t in doc["tracks"]:
            for e in t["events"]:
                if e["kind"] == "PERCUSSION":
                    self.assertFalse(e["duration"]["known"])
                    unknown_count += 1
        self.assertEqual(unknown_count, 227)

    def test_no_reference_audio_in_pipeline(self):
        # Adapter source must not USE reference audio (only list them as forbidden).
        src = (ROOT / "rebuilder" / "r5a_audio_adapter.py").read_text(
            encoding="utf-8")
        # Check that no reference-crop path is opened or read.
        for forbidden in ("reference_crops/", "bass_145-190_REFERENCE_ONLY.wav"):
            self.assertNotIn(forbidden, src,
                             "adapter must not reference " + forbidden)

    def test_sfz_instruments_declared(self):
        report = json.loads((OUT / "r5a_report.json").read_text(encoding="utf-8"))
        self.assertIn("Fashionbass", report["bass_sfz"])
        self.assertIn("Black_Pearl", report["drum_sfz"])


class R5APreservationTest(unittest.TestCase):
    def test_head_unchanged(self):
        import subprocess
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True, cwd=str(ROOT))
        self.assertEqual(result.stdout.strip(),
                         "60b54c9e35817fd0f757bfa8f6347b2468cdee56")

    def test_staged_empty(self):
        import subprocess
        result = subprocess.run(
            ["git", "diff", "--cached", "--stat"],
            capture_output=True, text=True, cwd=str(ROOT))
        self.assertEqual(result.stdout.strip(), "")

    def test_score_hash(self):
        h = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
        self.assertEqual(h, "d4448f82f5681f0db151a62cf9d078597fbe63b2cb727341d191d717bc80aa27")


if __name__ == "__main__":
    unittest.main()
