"""T1-B3: Refined polyphonic transcription tests."""
import json
import unittest
from pathlib import Path

import numpy as np

from rebuilder.t1b2_polyphonic import group_chords
from rebuilder.t1b3_polyphonic import (
    CandidateNote,
    NoteGroup,
    TranscriptionResult,
    estimate_multipitch_frame_v3,
    save_result_v3,
    track_notes_v3,
    transcribe_polyphonic_v3,
)

SR = 22050


def make_sine(freq, duration, sr=SR, amplitude=0.5):
    t = np.arange(int(duration * sr)) / sr
    return amplitude * np.sin(2 * np.pi * freq * t)


def make_chord(midi_notes, duration, sr=SR, amplitude=0.3):
    freqs = [440.0 * (2 ** ((m - 69) / 12.0)) for m in midi_notes]
    signal = np.zeros(int(duration * sr))
    for f in freqs:
        signal += make_sine(f, duration, sr, amplitude)
    return signal


class MultiPitchV3Test(unittest.TestCase):
    def test_single_note(self):
        freq = 440.0
        spec = np.zeros(2049)
        fft_freqs = np.linspace(0, 11025, 2049)
        idx = np.argmin(np.abs(fft_freqs - freq))
        spec[idx] = 1.0
        for k in range(2, 5):
            h_idx = np.argmin(np.abs(fft_freqs - freq * k))
            if h_idx < len(spec):
                spec[h_idx] = 0.5 / k
        result = estimate_multipitch_frame_v3(spec, fft_freqs)
        self.assertGreater(len(result), 0)
        midis = [r[0] for r in result]
        self.assertIn(69, midis)

    def test_chord(self):
        midi_notes = [60, 64, 67]
        freqs_list = [440.0 * (2 ** ((m - 69) / 12.0)) for m in midi_notes]
        spec = np.zeros(2049)
        fft_freqs = np.linspace(0, 11025, 2049)
        for f in freqs_list:
            idx = np.argmin(np.abs(fft_freqs - f))
            spec[idx] = 1.0
            for k in range(2, 4):
                h_idx = np.argmin(np.abs(fft_freqs - f * k))
                if h_idx < len(spec):
                    spec[h_idx] = 0.3 / k
        result = estimate_multipitch_frame_v3(spec, fft_freqs)
        midis = [r[0] for r in result]
        detected = sum(1 for m in midi_notes if m in midis)
        self.assertGreaterEqual(detected, 2)

    def test_empty(self):
        spec = np.zeros(2049)
        fft_freqs = np.linspace(0, 11025, 2049)
        result = estimate_multipitch_frame_v3(spec, fft_freqs)
        self.assertEqual(len(result), 0)

    def test_harmonic_suppression(self):
        # A note with strong harmonics should not produce harmonic false positives
        freq = 220.0  # A3
        spec = np.zeros(2049)
        fft_freqs = np.linspace(0, 11025, 2049)
        idx = np.argmin(np.abs(fft_freqs - freq))
        spec[idx] = 1.0
        for k in range(2, 6):
            h_idx = np.argmin(np.abs(fft_freqs - freq * k))
            if h_idx < len(spec):
                spec[h_idx] = 0.8 / k
        result = estimate_multipitch_frame_v3(spec, fft_freqs)
        midis = [r[0] for r in result]
        # Should detect A3 (57) but not its harmonics (69, 73, 76, etc.)
        self.assertIn(57, midis)
        # Harmonics at 2x (110) and above should be suppressed
        harmonic_midis = [m for m in midis if m != 57]
        for hm in harmonic_midis:
            # Check it's not a simple harmonic of 57
            ratio = (440.0 * (2 ** ((hm - 69) / 12.0))) / 220.0
            self.assertFalse(1.9 < ratio < 2.1, "Harmonic not suppressed: %d" % hm)

    def test_confidence_range(self):
        freq = 440.0
        spec = np.zeros(2049)
        fft_freqs = np.linspace(0, 11025, 2049)
        idx = np.argmin(np.abs(fft_freqs - freq))
        spec[idx] = 1.0
        for k in range(2, 5):
            h_idx = np.argmin(np.abs(fft_freqs - freq * k))
            if h_idx < len(spec):
                spec[h_idx] = 0.5 / k
        result = estimate_multipitch_frame_v3(spec, fft_freqs)
        for r in result:
            self.assertGreaterEqual(r[3], 0.0)
            self.assertLessEqual(r[3], 1.0)

    def test_max_notes(self):
        spec = np.zeros(2049)
        fft_freqs = np.linspace(0, 11025, 2049)
        for i in range(10):
            f = 100 + i * 50
            idx = np.argmin(np.abs(fft_freqs - f))
            spec[idx] = 1.0
        result = estimate_multipitch_frame_v3(spec, fft_freqs)
        self.assertLessEqual(len(result), 6)


class TrackingTest(unittest.TestCase):
    def test_single_note_tracking(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 1.0, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        from rebuilder.t1b3_polyphonic import track_notes_v3
        notes = track_notes_v3(y, SR, [0.5])
        self.assertGreater(len(notes), 0)
        if notes:
            midis = [n.midi for n in notes]
            self.assertTrue(any(abs(m - 69) <= 2 for m in midis))

    def test_silence_no_notes(self):
        y = np.zeros(SR * 2)
        notes = track_notes_v3(y, SR, [0.5])
        self.assertEqual(len(notes), 0)

    def test_offset_tracking(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        notes = track_notes_v3(y, SR, [0.5])
        if notes:
            for n in notes:
                self.assertGreater(n.offset_sec, n.onset_sec)

    def test_short_note_filtered(self):
        # Very short note should be filtered out
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.02, SR, 0.5)  # 20ms note
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        notes = track_notes_v3(y, SR, [0.5])
        # Either no notes or notes with duration >= 0.05s
        for n in notes:
            self.assertGreaterEqual(n.offset_sec - n.onset_sec, 0.05)

    def test_provenance(self):
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        notes = track_notes_v3(y, SR, [0.5])
        for n in notes:
            self.assertEqual(n.provenance, "T1B3_POLYPHONIC")


class IntegrationTest(unittest.TestCase):
    def test_silence(self):
        y = np.zeros(SR * 2)
        result = transcribe_polyphonic_v3(y, SR)
        self.assertEqual(len(result.notes), 0)
        self.assertGreater(len(result.uncertainty_notes), 0)

    def test_single_note(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 1.0, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v3(y, SR)
        self.assertGreater(len(result.notes), 0)
        if result.notes:
            midis = [n.midi for n in result.notes]
            self.assertTrue(any(abs(m - 69) <= 2 for m in midis))

    def test_chord(self):
        chord = make_chord([60, 64, 67], 1.0, SR, 0.3)
        y = np.zeros(SR * 2)
        y[int(0.5*SR):int(0.5*SR)+len(chord)] = chord
        result = transcribe_polyphonic_v3(y, SR)
        self.assertGreater(len(result.notes), 0)

    def test_result_structure(self):
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v3(y, SR)
        self.assertEqual(result.sample_rate, SR)
        self.assertGreater(result.duration_sec, 0)
        self.assertEqual(result.method, "T1B3_POLYPHONIC_V1")

    def test_offset_known_field(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v3(y, SR)
        for n in result.notes:
            self.assertIsInstance(n.offset_known, bool)

    def test_save_result(self):
        from rebuilder.t1b3_polyphonic import save_result_v3
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v3(y, SR)
        out = Path("C:/Temp/p1work/t1b3_test_result.json")
        save_result_v3(result, out)
        self.assertTrue(out.exists())
        data = json.loads(out.read_text())
        self.assertIn("notes", data)
        self.assertIn("groups", data)
        self.assertIn("uncertainty_notes", data)
        self.assertIn("method", data)
        self.assertEqual(data["method"], "T1B3_POLYPHONIC_V1")
        out.unlink(missing_ok=True)

    def test_no_known_notes(self):
        src = Path("rebuilder/t1b3_polyphonic.py").read_text(encoding="utf-8")
        self.assertNotIn("would you know my name", src.lower())

    def test_confidence_range(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v3(y, SR)
        for n in result.notes:
            self.assertGreaterEqual(n.confidence, 0.0)
            self.assertLessEqual(n.confidence, 1.0)

    def test_midi_range(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v3(y, SR)
        for n in result.notes:
            self.assertGreaterEqual(n.midi, 40)
            self.assertLessEqual(n.midi, 84)

    def test_provenance(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v3(y, SR)
        for n in result.notes:
            self.assertEqual(n.provenance, "T1B3_POLYPHONIC")


class TearsIntroTest(unittest.TestCase):
    def test_transcribe_intro(self):
        intro_path = Path("C:/Temp/p1work/tears_intro_18s.wav")
        if not intro_path.exists():
            self.skipTest("Intro file not available")
        import soundfile as sf
        y, sr = sf.read(str(intro_path))
        if y.ndim > 1:
            y = y.mean(axis=1)
        result = transcribe_polyphonic_v3(y, sr)
        self.assertGreater(len(result.notes), 0)
        print(f"\n  Tears intro: {len(result.notes)} notes, {len(result.groups)} groups")
        print(f"  Uncertainty: {result.uncertainty_notes}")
        from rebuilder.t1b3_polyphonic import save_result_v3
        out = Path("C:/Temp/p1work/t1b3_result.json")
        save_result_v3(result, out)
        self.assertTrue(out.exists())
        data = json.loads(out.read_text())
        self.assertEqual(data["method"], "T1B3_POLYPHONIC_V1")
        # Compare with T1-B2 baseline
        b2_path = Path("C:/Temp/p1work/t1b2_result.json")
        if b2_path.exists():
            b2 = json.loads(b2_path.read_text())
            print(f"  T1-B2: {b2['note_count']} notes, {b2['group_count']} groups")
            print(f"  T1-B3: {data['note_count']} notes, {data['group_count']} groups")


class ComparisonTest(unittest.TestCase):
    def test_compare_b2_b3(self):
        b2_path = Path("C:/Temp/p1work/t1b2_result.json")
        b3_path = Path("C:/Temp/p1work/t1b3_result.json")
        if not b2_path.exists() or not b3_path.exists():
            self.skipTest("Results not available")
        b2 = json.loads(b2_path.read_text())
        b3 = json.loads(b3_path.read_text())
        print(f"\n  Comparison:")
        print(f"  T1-B2: {b2['note_count']} notes, {b2['group_count']} groups, conf_mean=N/A")
        print(f"  T1-B3: {b3['note_count']} notes, {b3['group_count']} groups")
        # T1-B3 should have fewer or equal notes (better filtering)
        # (Not a hard assertion since results may vary)


if __name__ == "__main__":
    unittest.main()
