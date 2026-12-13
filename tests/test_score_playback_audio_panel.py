"""R5-B: audio-integrated panel tests."""
import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "validation/m3_1/score.json"
WAV_DIR = ROOT / "validation" / "r5a"


class AudioPanelGenerationTest(unittest.TestCase):
    def setUp(self):
        from rebuilder.score_playback_audio_panel import render_audio_panel
        self.score = json.loads(SOURCE.read_text(encoding="utf-8"))
        self.html = render_audio_panel(self.score, WAV_DIR)

    def test_html_valid(self):
        self.assertIsInstance(self.html, str)
        self.assertGreater(len(self.html), 10000)

    def test_audio_elements_present(self):
        for aid in ("audio-bass", "audio-drums", "audio-combined"):
            self.assertIn(aid, self.html)

    def test_base64_audio_embedded(self):
        self.assertIn("data:audio/wav;base64,", self.html)

    def test_transport_controls(self):
        for btn in ("btn-play", "btn-pause", "btn-stop"):
            self.assertIn(btn, self.html)
        self.assertIn("source-select", self.html)
        self.assertIn("speed", self.html)

    def test_375_events(self):
        m = re.search(r'<script id="workspace-data" type="application/json">(.*?)</script>',
                      self.html, re.DOTALL)
        data = json.loads(m.group(1))
        self.assertEqual(data["workspace"]["event_count"], 375)
        self.assertEqual(data["playback"]["event_count"], 375)

    def test_audio_duration_present(self):
        m = re.search(r'<script id="workspace-data" type="application/json">(.*?)</script>',
                      self.html, re.DOTALL)
        data = json.loads(m.group(1))
        self.assertIn("audio", data)
        self.assertGreater(data["audio"]["duration"], 0)

    def test_csp_media_src(self):
        self.assertIn("media-src 'self' data:", self.html)

    def test_csp_single_script(self):
        m = re.search(r"script-src 'sha256-([^']+)'", self.html)
        self.assertIsNotNone(m)
        js_match = re.search(r'<script>(.*?)</script>', self.html, re.DOTALL)
        script = js_match.group(1)
        computed = hashlib.sha256(script.encode("utf-8")).hexdigest()
        self.assertEqual(m.group(1), computed)

    def test_base64_audio_count(self):
        count = self.html.count("data:audio/wav;base64,")
        self.assertEqual(count, 3, "expected 3 embedded WAVs")

    def test_no_reference_audio(self):
        js_match = re.search(r'<script>(.*?)</script>', self.html, re.DOTALL)
        js = js_match.group(1)
        # No external fetches
        self.assertNotIn("fetch(", js)
        self.assertNotIn("XMLHttpRequest", js)
        # No Web Audio API synthesis
        self.assertNotIn("AudioContext", js)
        self.assertNotIn("oscillator", js.lower())
        # No external URLs
        self.assertNotIn("http://", js)
        self.assertNotIn("https://", js)

    def test_no_overwrite(self):
        from rebuilder.score_playback_audio_panel import generate_audio_panel
        out = ROOT / "validation" / "r5b_tmp.html"
        if out.exists():
            out.unlink()
        generate_audio_panel(SOURCE, WAV_DIR, out)
        with self.assertRaises(FileExistsError):
            generate_audio_panel(SOURCE, WAV_DIR, out)
        if out.exists():
            out.unlink()

    def test_score_preserved(self):
        m = re.search(r'<script id="workspace-data" type="application/json">(.*?)</script>',
                      self.html, re.DOTALL)
        data = json.loads(m.group(1))
        self.assertEqual(data["workspace"]["event_count"], 375)


class R5BPreservationTest(unittest.TestCase):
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
