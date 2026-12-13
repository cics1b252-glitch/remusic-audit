"""T1-B5: Temporal tracking and ambiguity tests."""
import json
import unittest
from pathlib import Path

import numpy as np

from rebuilder.t1b5_polyphonic import (
    CandidateNote,
    NoteGroup,
    TranscriptionResult,
    estimate_multipitch_frame_v5,
    group_chords,
    save_result_v5,
    track_notes_v5,
    transcribe_polyphonic_v5,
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


class MultiPitchV5Test(unittest.TestCase):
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
        result = estimate_multipitch_frame_v5(spec, fft_freqs)
        self.assertGreater(len(result), 0)
        midis = [r[0] for r in result]
        self.assertIn(69, midis)

    def test_harmonic_suppression(self):
        freq = 220.0
        spec = np.zeros(2049)
        fft_freqs = np.linspace(0, 11025, 2049)
        idx = np.argmin(np.abs(fft_freqs - freq))
        spec[idx] = 1.0
        for k in range(2, 6):
            h_idx = np.argmin(np.abs(fft_freqs - freq * k))
            if h_idx < len(spec):
                spec[h_idx] = 0.8 / k
        result = estimate_multipitch_frame_v5(spec, fft_freqs)
        midis = [r[0] for r in result]
        self.assertIn(57, midis)
        harmonic_midis = [m for m in midis if m != 57]
        for hm in harmonic_midis:
            ratio = (440.0 * (2 ** ((hm - 69) / 12.0))) / 220.0
            self.assertFalse(1.9 < ratio < 2.1, "Harmonic not suppressed: %d" % hm)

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
        result = estimate_multipitch_frame_v5(spec, fft_freqs)
        midis = [r[0] for r in result]
        detected = sum(1 for m in midi_notes if m in midis)
        self.assertGreaterEqual(detected, 2)

    def test_empty(self):
        spec = np.zeros(2049)
        fft_freqs = np.linspace(0, 11025, 2049)
        result = estimate_multipitch_frame_v5(spec, fft_freqs)
        self.assertEqual(len(result), 0)

    def test_single_sine_side_lobe(self):
        # Single sine should produce exactly 1 note (no side lobes)
        freq = 440.0
        spec = np.zeros(2049)
        fft_freqs = np.linspace(0, 11025, 2049)
        idx = np.argmin(np.abs(fft_freqs - freq))
        spec[idx] = 1.0
        for k in range(2, 6):
            h_idx = np.argmin(np.abs(fft_freqs - freq * k))
            if h_idx < len(spec):
                spec[h_idx] = 0.5 / k
        result = estimate_multipitch_frame_v5(spec, fft_freqs)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0][0], 69)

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
        result = estimate_multipitch_frame_v5(spec, fft_freqs)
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
        result = estimate_multipitch_frame_v5(spec, fft_freqs)
        self.assertLessEqual(len(result), 6)

    def test_alternatives_field(self):
        spec = np.zeros(2049)
        fft_freqs = np.linspace(0, 11025, 2049)
        idx = np.argmin(np.abs(fft_freqs - 440.0))
        spec[idx] = 1.0
        result = estimate_multipitch_frame_v5(spec, fft_freqs)
        if result:
            self.assertIsInstance(result[0][4], list)


class TrackingTest(unittest.TestCase):
    def test_single_note_tracking(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 1.0, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        from rebuilder.t1b2_polyphonic import detect_onsets_poly
        from rebuilder.t1b5_polyphonic import track_notes_v5
        onsets = detect_onsets_poly(y, SR)
        notes, groups = track_notes_v5(y, SR, onsets)
        self.assertGreater(len(notes), 0)
        if notes:
            midis = [n.midi for n in notes]
            self.assertTrue(any(abs(m - 69) <= 2 for m in midis))

    def test_silence_no_notes(self):
        y = np.zeros(SR * 2)
        from rebuilder.t1b2_polyphonic import detect_onsets_poly
        from rebuilder.t1b5_polyphonic import track_notes_v5
        onsets = detect_onsets_poly(y, SR)
        notes, groups = track_notes_v5(y, SR, onsets)
        self.assertEqual(len(notes), 0)

    def test_offset_tracking(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        from rebuilder.t1b2_polyphonic import detect_onsets_poly
        from rebuilder.t1b5_polyphonic import track_notes_v5
        onsets = detect_onsets_poly(y, SR)
        notes, groups = track_notes_v5(y, SR, onsets)
        if notes:
            for n in notes:
                self.assertGreater(n.offset_sec, n.onset_sec)

    def test_provenance(self):
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        from rebuilder.t1b2_polyphonic import detect_onsets_poly
        from rebuilder.t1b5_polyphonic import track_notes_v5
        onsets = detect_onsets_poly(y, SR)
        notes, groups = track_notes_v5(y, SR, onsets)
        for n in notes:
            self.assertEqual(n.provenance, "T1B5_POLYPHONIC")

    def test_confidence_range(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        from rebuilder.t1b2_polyphonic import detect_onsets_poly
        from rebuilder.t1b5_polyphonic import track_notes_v5
        onsets = detect_onsets_poly(y, SR)
        notes, groups = track_notes_v5(y, SR, onsets)
        for n in notes:
            self.assertGreaterEqual(n.confidence, 0.0)
            self.assertLessEqual(n.confidence, 1.0)

    def test_midi_range(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        from rebuilder.t1b2_polyphonic import detect_onsets_poly
        from rebuilder.t1b5_polyphonic import track_notes_v5
        onsets = detect_onsets_poly(y, SR)
        notes, groups = track_notes_v5(y, SR, onsets)
        for n in notes:
            self.assertGreaterEqual(n.midi, 40)
            self.assertLessEqual(n.midi, 84)

    def test_single_note_exact_count(self):
        # Single sine should produce exactly 1 note
        y = np.zeros(SR * 3)
        t = np.arange(SR * 3) / SR
        y = 0.5 * np.sin(2 * np.pi * 440 * t)
        from rebuilder.t1b2_polyphonic import detect_onsets_poly
        from rebuilder.t1b5_polyphonic import track_notes_v5
        onsets = detect_onsets_poly(y, SR)
        notes, groups = track_notes_v5(y, SR, onsets)
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0].midi, 69)


class IntegrationTest(unittest.TestCase):
    def test_silence(self):
        y = np.zeros(SR * 2)
        result = transcribe_polyphonic_v5(y, SR)
        self.assertEqual(len(result.notes), 0)
        self.assertGreater(len(result.uncertainty_notes), 0)

    def test_single_note(self):
        y = np.zeros(SR * 3)
        t = np.arange(SR * 3) / SR
        y = 0.5 * np.sin(2 * np.pi * 440 * t)
        result = transcribe_polyphonic_v5(y, SR)
        self.assertEqual(len(result.notes), 1)
        self.assertEqual(result.notes[0].midi, 69)

    def test_chord(self):
        chord = make_chord([60, 64, 67], 1.0, SR, 0.3)
        y = np.zeros(SR * 2)
        y[int(0.5*SR):int(0.5*SR)+len(chord)] = chord
        result = transcribe_polyphonic_v5(y, SR)
        self.assertGreater(len(result.notes), 0)

    def test_result_structure(self):
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v5(y, SR)
        self.assertEqual(result.sample_rate, SR)
        self.assertGreater(result.duration_sec, 0)
        self.assertEqual(result.method, "T1B5_POLYPHONIC_V1")

    def test_offset_known_field(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v5(y, SR)
        for n in result.notes:
            self.assertIsInstance(n.offset_known, bool)

    def test_save_result(self):
        from rebuilder.t1b5_polyphonic import save_result_v5
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v5(y, SR)
        out = Path("C:/Temp/p1work/t1b5_test_result.json")
        save_result_v5(result, out)
        self.assertTrue(out.exists())
        data = json.loads(out.read_text())
        self.assertIn("notes", data)
        self.assertIn("groups", data)
        self.assertIn("uncertainty_notes", data)
        self.assertEqual(data["method"], "T1B5_POLYPHONIC_V1")
        out.unlink(missing_ok=True)

    def test_confidence_range(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v5(y, SR)
        for n in result.notes:
            self.assertGreaterEqual(n.confidence, 0.0)
            self.assertLessEqual(n.confidence, 1.0)

    def test_midi_range(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v5(y, SR)
        for n in result.notes:
            self.assertGreaterEqual(n.midi, 40)
            self.assertLessEqual(n.midi, 84)

    def test_provenance(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic_v5(y, SR)
        for n in result.notes:
            self.assertEqual(n.provenance, "T1B5_POLYPHONIC")

    def test_no_known_notes(self):
        src = Path("rebuilder/t1b5_polyphonic.py").read_text(encoding="utf-8")
        self.assertNotIn("would you know my name", src.lower())

    def test_single_note_exact_count_integration(self):
        y = np.zeros(SR * 3)
        t = np.arange(SR * 3) / SR
        y = 0.5 * np.sin(2 * np.pi * 440 * t)
        result = transcribe_polyphonic_v5(y, SR)
        self.assertEqual(len(result.notes), 1)
        self.assertEqual(result.notes[0].midi, 69)
        # Confidence should not be saturated
        self.assertLess(result.notes[0].confidence, 0.99)


class TearsIntroTest(unittest.TestCase):
    def test_transcribe_intro(self):
        intro_path = Path("C:/Temp/p1work/tears_intro_18s.wav")
        if not intro_path.exists():
            self.skipTest("Intro file not available")
        import soundfile as sf
        y, sr = sf.read(str(intro_path))
        if y.ndim > 1:
            y = y.mean(axis=1)
        result = transcribe_polyphonic_v5(y, sr)
        self.assertGreater(len(result.notes), 0)
        print(f"\n  Tears intro: {len(result.notes)} notes, {len(result.groups)} groups")
        print(f"  Uncertainty: {result.uncertainty_notes}")
        from rebuilder.t1b5_polyphonic import save_result_v5
        out = Path("C:/Temp/p1work/t1b5_result.json")
        save_result_v5(result, out)
        self.assertTrue(out.exists())
        data = json.loads(out.read_text())
        self.assertEqual(data["method"], "T1B5_POLYPHONIC_V1")


class ComparisonTest(unittest.TestCase):
    def test_compare_b3_b5(self):
        b3_path = Path("C:/Temp/p1work/t1b3_result.json")
        b5_path = Path("C:/Temp/p1work/t1b5_result.json")
        if not b3_path.exists() or not b5_path.exists():
            self.skipTest("Results not available")
        b3 = json.loads(b3_path.read_text())
        b5 = json.loads(b5_path.read_text())
        print(f"\n  Comparison:")
        print(f"  T1-B3: {b3['note_count']} notes, {b3['group_count']} groups")
        print(f"  T1-B5: {b5['note_count']} notes, {b5['group_count']} groups")
        # B5 should have fewer or equal notes (better filtering)
        self.assertLessEqual(b5["note_count"], b3["note_count"])


if __name__ == "__main__":
    unittest.main()
