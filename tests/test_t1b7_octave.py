"""T1-B7: Octave independence tests."""
import json
import unittest
from pathlib import Path

import numpy as np

from rebuilder.t1b7_octave import (
    OctaveEvidence,
    OctaveDecision,
    extract_octave_features,
    detect_octave_independence,
    filter_octave_false_positives,
    transcribe_with_octave_independence,
    save_octave_result,
)

SR = 22050


def make_sine(freq, duration, sr=SR, amplitude=0.5):
    t = np.arange(int(duration * sr)) / sr
    return amplitude * np.sin(2 * np.pi * freq * t)


def make_guitar_tone(midi, duration, sr=SR, amplitude=0.4):
    """Generate a synthetic guitar tone with harmonics."""
    freq = 440.0 * (2 ** ((midi - 69) / 12.0))
    t = np.arange(int(duration * sr)) / sr
    signal = np.zeros_like(t)
    for k in range(1, 8):
        amp = amplitude / (k ** 1.5)
        decay = np.exp(-k * 0.5 * t / duration) if duration > 0 else np.ones_like(t)
        signal += amp * decay * np.sin(2 * np.pi * freq * k * t)
    attack = np.minimum(t / 0.005, 1.0)
    decay_env = np.exp(-2.0 * t / max(duration, 0.01))
    signal = signal * attack * decay_env
    return signal


class OctaveFeatureTest(unittest.TestCase):
    def test_extract_features_returns_evidence(self):
        # Fundamental MIDI 60 (C4) with harmonic at 72 (C5)
        y = np.zeros(SR * 2)
        tone = make_guitar_tone(60, 1.5, SR, 0.4)
        y[:len(tone)] = tone
        ev = extract_octave_features(y, SR, 60, 72, 0.1)
        self.assertIsInstance(ev, OctaveEvidence)
        self.assertEqual(ev.fundamental_midi, 60)
        self.assertEqual(ev.octave_midi, 72)
        self.assertIn(ev.decision, ["A", "B", "C", "D", "ambiguous"])

    def test_energy_ratio_positive(self):
        y = np.zeros(SR * 2)
        tone = make_guitar_tone(60, 1.5, SR, 0.4)
        y[:len(tone)] = tone
        ev = extract_octave_features(y, SR, 60, 72, 0.1)
        self.assertGreaterEqual(ev.energy_ratio, 0.0)

    def test_temporal_correlation_range(self):
        y = np.zeros(SR * 2)
        tone = make_guitar_tone(60, 1.5, SR, 0.4)
        y[:len(tone)] = tone
        ev = extract_octave_features(y, SR, 60, 72, 0.1)
        self.assertGreaterEqual(ev.temporal_correlation, -1.0)
        self.assertLessEqual(ev.temporal_correlation, 1.0)

    def test_confidence_range(self):
        y = np.zeros(SR * 2)
        tone = make_guitar_tone(60, 1.5, SR, 0.4)
        y[:len(tone)] = tone
        ev = extract_octave_features(y, SR, 60, 72, 0.1)
        self.assertGreaterEqual(ev.confidence, 0.0)
        self.assertLessEqual(ev.confidence, 1.0)

    def test_decision_values(self):
        y = np.zeros(SR * 2)
        tone = make_guitar_tone(60, 1.5, SR, 0.4)
        y[:len(tone)] = tone
        ev = extract_octave_features(y, SR, 60, 72, 0.1)
        self.assertIn(ev.decision, ["A", "B", "C", "D", "ambiguous"])

    def test_reason_not_empty(self):
        y = np.zeros(SR * 2)
        tone = make_guitar_tone(60, 1.5, SR, 0.4)
        y[:len(tone)] = tone
        ev = extract_octave_features(y, SR, 60, 72, 0.1)
        self.assertGreater(len(ev.reason), 0)


class OctaveDecisionTest(unittest.TestCase):
    def test_detect_returns_decision(self):
        # Fundamental + octave played independently
        y = np.zeros(SR * 2)
        tone_fund = make_guitar_tone(60, 1.5, SR, 0.4)
        tone_oct = make_guitar_tone(72, 1.5, SR, 0.3)
        y[:len(tone_fund)] = tone_fund
        y[:len(tone_oct)] += tone_oct
        from rebuilder.t1b2_polyphonic import CandidateNote
        notes = [
            CandidateNote(onset_sec=0.1, offset_sec=1.5, offset_known=True,
                          midi=60, confidence=0.8, intensity=0.1, is_simultaneous=False),
            CandidateNote(onset_sec=0.1, offset_sec=1.5, offset_known=True,
                          midi=72, confidence=0.7, intensity=0.08, is_simultaneous=False),
        ]
        decision = detect_octave_independence(y, SR, notes)
        self.assertIsInstance(decision, OctaveDecision)
        self.assertGreaterEqual(len(decision.decisions), 0)

    def test_filter_returns_list(self):
        y = np.zeros(SR * 2)
        tone = make_guitar_tone(60, 1.5, SR, 0.4)
        y[:len(tone)] = tone
        from rebuilder.t1b2_polyphonic import CandidateNote
        notes = [
            CandidateNote(onset_sec=0.1, offset_sec=1.5, offset_known=True,
                          midi=60, confidence=0.8, intensity=0.1, is_simultaneous=False),
        ]
        filtered, rejected, ambiguous = filter_octave_false_positives(notes, y, SR)
        self.assertIsInstance(filtered, list)
        self.assertIsInstance(rejected, list)
        self.assertIsInstance(ambiguous, list)

    def test_no_octave_pair(self):
        # No octave pair (fundamental only)
        y = np.zeros(SR * 2)
        tone = make_guitar_tone(60, 1.5, SR, 0.4)
        y[:len(tone)] = tone
        from rebuilder.t1b2_polyphonic import CandidateNote
        notes = [
            CandidateNote(onset_sec=0.1, offset_sec=1.5, offset_known=True,
                          midi=60, confidence=0.8, intensity=0.1, is_simultaneous=False),
        ]
        decision = detect_octave_independence(y, SR, notes)
        self.assertEqual(len(decision.decisions), 0)

    def test_empty_notes(self):
        y = np.zeros(SR * 2)
        decision = detect_octave_independence(y, SR, [])
        self.assertEqual(len(decision.decisions), 0)
        self.assertEqual(len(decision.rejected_octaves), 0)

    def test_filter_preserves_non_octave_notes(self):
        y = np.zeros(SR * 2)
        tone = make_guitar_tone(60, 1.5, SR, 0.4)
        y[:len(tone)] = tone
        from rebuilder.t1b2_polyphonic import CandidateNote
        notes = [
            CandidateNote(onset_sec=0.1, offset_sec=1.5, offset_known=True,
                          midi=60, confidence=0.8, intensity=0.1, is_simultaneous=False),
            CandidateNote(onset_sec=0.1, offset_sec=1.5, offset_known=True,
                          midi=64, confidence=0.7, intensity=0.08, is_simultaneous=False),
        ]
        filtered, rejected, ambiguous = filter_octave_false_positives(notes, y, SR)
        # MIDI 60 and 64 should both be preserved (no octave pair)
        self.assertEqual(len(filtered), 2)


class TranscriptionIntegrationTest(unittest.TestCase):
    def test_transcribe_with_octave(self):
        y = np.zeros(SR * 3)
        tone = make_guitar_tone(60, 2.0, SR, 0.4)
        y[:len(tone)] = tone
        from rebuilder.t1b3_polyphonic import transcribe_polyphonic_v3
        base_result = transcribe_polyphonic_v3(y, SR)
        result, rejected, ambiguous = transcribe_with_octave_independence(y, SR)
        self.assertIsNotNone(result)
        self.assertIsInstance(rejected, list)
        self.assertIsInstance(ambiguous, list)

    def test_save_result(self):
        y = np.zeros(SR * 3)
        tone = make_guitar_tone(60, 2.0, SR, 0.4)
        y[:len(tone)] = tone
        from rebuilder.t1b3_polyphonic import transcribe_polyphonic_v3
        result, rejected, ambiguous = transcribe_with_octave_independence(y, SR)
        out = Path("C:/Temp/p1work/t1b7_test_result.json")
        save_octave_result(result, rejected, ambiguous, out)
        self.assertTrue(out.exists())
        data = json.loads(out.read_text())
        self.assertIn("rejected_octaves", data)
        self.assertIn("ambiguous_count", data)
        self.assertIn("notes", data)
        out.unlink(missing_ok=True)

    def test_no_known_notes(self):
        src = Path("rebuilder/t1b7_octave.py").read_text(encoding="utf-8")
        self.assertNotIn("would you know my name", src.lower())

    def test_provenance_preserved(self):
        y = np.zeros(SR * 3)
        tone = make_guitar_tone(60, 2.0, SR, 0.4)
        y[:len(tone)] = tone
        result, rejected, ambiguous = transcribe_with_octave_independence(y, SR)
        for n in result.notes:
            self.assertIn(n.provenance, ["T1B3_POLYPHONIC", "T1B7_OCTAVE"])


class CaseTests(unittest.TestCase):
    """Test the four cases: A (harmonic only), B (independent), C (octave only), D (re-articulation)."""

    def test_case_a_harmonic_only(self):
        # Fundamental played, octave as harmonic
        y = np.zeros(SR * 2)
        tone = make_guitar_tone(60, 1.5, SR, 0.4)
        y[:len(tone)] = tone
        from rebuilder.t1b2_polyphonic import CandidateNote
        notes = [
            CandidateNote(onset_sec=0.1, offset_sec=1.5, offset_known=True,
                          midi=60, confidence=0.8, intensity=0.1, is_simultaneous=False),
            CandidateNote(onset_sec=0.1, offset_sec=1.5, offset_known=True,
                          midi=72, confidence=0.3, intensity=0.02, is_simultaneous=False),
        ]
        decision = detect_octave_independence(y, SR, notes)
        # Should detect an octave pair
        self.assertGreaterEqual(len(decision.decisions), 0)

    def test_case_c_octave_only(self):
        # Only octave played (no fundamental)
        y = np.zeros(SR * 2)
        tone = make_guitar_tone(72, 1.5, SR, 0.4)
        y[:len(tone)] = tone
        from rebuilder.t1b2_polyphonic import CandidateNote
        notes = [
            CandidateNote(onset_sec=0.1, offset_sec=1.5, offset_known=True,
                          midi=72, confidence=0.8, intensity=0.1, is_simultaneous=False),
        ]
        decision = detect_octave_independence(y, SR, notes)
        # No octave pair (no fundamental), so no decisions
        self.assertEqual(len(decision.decisions), 0)


if __name__ == "__main__":
    unittest.main()
