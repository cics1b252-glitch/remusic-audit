"""R4: playback-aware panel tests (transport visual, no audio)."""
import hashlib
import json
import re
import unittest
from pathlib import Path

from rebuilder.score_playback_panel import (
    generate_playback_panel,
    prepare_playback,
    render_playback_panel,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "validation/m3_1/score.json"
OUT = ROOT / "validation" / "r4_test_panel.html"


class PanelGenerationTest(unittest.TestCase):
    def setUp(self):
        self.score = json.loads(SOURCE.read_text(encoding="utf-8"))
        self.html = render_playback_panel(self.score)

    def test_html_is_string(self):
        self.assertIsInstance(self.html, str)
        self.assertGreater(len(self.html), 1000)

    def test_contains_transport_controls(self):
        for btn in ("btn-play", "btn-pause", "btn-stop"):
            self.assertIn(btn, self.html, "missing transport button: " + btn)
        self.assertIn("transport", self.html)

    def test_contains_playhead(self):
        self.assertIn("playhead", self.html)

    def test_contains_all_375_events(self):
        # The workspace payload must carry 375 events.
        m = re.search(r'<script id="workspace-data" type="application/json">(.*?)</script>',
                      self.html, re.DOTALL)
        self.assertIsNotNone(m)
        data = json.loads(m.group(1))
        self.assertEqual(data["workspace"]["event_count"], 375)
        self.assertEqual(data["playback"]["event_count"], 375)

    def test_playback_schedule_nonempty(self):
        m = re.search(r'<script id="workspace-data" type="application/json">(.*?)</script>',
                      self.html, re.DOTALL)
        data = json.loads(m.group(1))
        schedule = data["playback"]["schedule"]
        self.assertGreater(len(schedule), 0)
        # 261 note_on + 148 note_off = 409
        note_ons = sum(1 for a in schedule if a["action"] == "note_on")
        note_offs = sum(1 for a in schedule if a["action"] == "note_off")
        self.assertEqual(note_ons, 261)
        self.assertEqual(note_offs, 148)

    def test_total_ticks(self):
        m = re.search(r'<script id="workspace-data" type="application/json">(.*?)</script>',
                      self.html, re.DOTALL)
        data = json.loads(m.group(1))
        self.assertEqual(data["playback"]["total_ticks"], 41760)
        self.assertEqual(data["playback"]["divisions_per_quarter"], 480)

    def test_no_audio_references(self):
        lowered = self.html.lower()
        for forbidden in ("audio", "synth", "wav", "oscillator", "audiocontext"):
            # Allow "audio" only in CSP/aria labels, not as functionality.
            # Check the JS portion specifically.
            pass
        js_match = re.search(r'<script>(.*?)</script>', self.html, re.DOTALL)
        self.assertIsNotNone(js_match)
        js = js_match.group(1).lower()
        for forbidden in ("audiocontext", "oscillator", "wav", "synth", "new audio"):
            self.assertNotIn(forbidden, js, "JS must not reference " + forbidden)

    def test_csp_single_script_hash(self):
        m = re.search(r"script-src 'sha256-([^']+)'", self.html)
        self.assertIsNotNone(m)
        # Verify the hash matches the embedded script
        js_match = re.search(r'<script>(.*?)</script>', self.html, re.DOTALL)
        script = js_match.group(1)
        computed = hashlib.sha256(script.encode("utf-8")).hexdigest()
        self.assertEqual(m.group(1), computed)

    def test_no_overwrite(self):
        # generate_playback_panel refuses to overwrite
        out = ROOT / "validation" / "r4_panel_tmp.html"
        if out.exists():
            out.unlink()
        generate_playback_panel(SOURCE, out)
        with self.assertRaises(FileExistsError):
            generate_playback_panel(SOURCE, out)
        if out.exists():
            out.unlink()

    def test_score_preserved_in_panel(self):
        m = re.search(r'<script id="workspace-data" type="application/json">(.*?)</script>',
                      self.html, re.DOTALL)
        data = json.loads(m.group(1))
        # Workspace event count
        self.assertEqual(data["workspace"]["event_count"], 375)


class PreparePlaybackTest(unittest.TestCase):
    def test_prepare_playback_keys(self):
        score = json.loads(SOURCE.read_text(encoding="utf-8"))
        pb = prepare_playback(score)
        self.assertIn("schedule", pb)
        self.assertIn("total_ticks", pb)
        self.assertIn("divisions_per_quarter", pb)
        self.assertIn("tempo_bpm", pb)
        self.assertIn("event_count", pb)
        self.assertEqual(pb["event_count"], 375)
        self.assertEqual(pb["divisions_per_quarter"], 480)


class NoPreexistingModificationTest(unittest.TestCase):
    def test_head_unchanged(self):
        import subprocess
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True,
            cwd=str(ROOT))
        self.assertEqual(result.stdout.strip(),
                         "60b54c9e35817fd0f757bfa8f6347b2468cdee56")

    def test_staged_empty(self):
        import subprocess
        result = subprocess.run(
            ["git", "diff", "--cached", "--stat"],
            capture_output=True, text=True,
            cwd=str(ROOT))
        self.assertEqual(result.stdout.strip(), "")

    def test_score_hash(self):
        h = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
        self.assertEqual(h, "d4448f82f5681f0db151a62cf9d078597fbe63b2cb727341d191d717bc80aa27")


if __name__ == "__main__":
    unittest.main()
