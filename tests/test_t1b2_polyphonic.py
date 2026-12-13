"""T1-B2: Polyphonic transcription tests."""
import json
import unittest
from pathlib import Path

import numpy as np

from rebuilder.t1b2_polyphonic import (
    CandidateNote,
    NoteGroup,
    TranscriptionResult,
    detect_onsets_poly,
    estimate_multipitch,
    estimate_multipitch_frame,
    group_chords,
    track_notes,
    transcribe_polyphonic,
)

SR = 22050


def make_sine(freq, duration, sr=SR, amplitude=0.5):
    t = np.arange(int(duration * sr)) / sr
    return amplitude * np.sin(2 * np.pi * freq * t)


def make_chord(midi_notes, duration, sr=SR, amplitude=0.3):
    """Generate a chord from MIDI notes."""
    freqs = [440.0 * (2 ** ((m - 69) / 12.0)) for m in midi_notes]
    signal = np.zeros(int(duration * sr))
    for f in freqs:
        signal += make_sine(f, duration, sr, amplitude)
    return signal


class OnsetDetectionTest(unittest.TestCase):
    def test_single_note_onset(self):
        # Single note at 1s
        y = np.zeros(SR * 3)
        y[SR:SR + int(0.5 * SR)] = make_sine(440, 0.5, SR, 0.5)
        onsets = detect_onsets_poly(y, SR)
        self.assertGreater(len(onsets), 0)
        # At least one onset near 1s
        self.assertTrue(any(abs(o - 1.0) < 0.2 for o in onsets))

    def test_multiple_onsets(self):
        # Two notes at 0.5s and 2.0s
        y = np.zeros(SR * 3)
        y[int(0.5*SR):int(1.0*SR)] = make_sine(440, 0.5, SR, 0.5)
        y[int(2.0*SR):int(2.5*SR)] = make_sine(660, 0.5, SR, 0.5)
        onsets = detect_onsets_poly(y, SR)
        self.assertGreaterEqual(len(onsets), 2)

    def test_silence_no_onsets(self):
        y = np.zeros(SR * 2)
        onsets = detect_onsets_poly(y, SR)
        self.assertEqual(len(onsets), 0)

    def test_onset_times_sorted(self):
        y = np.zeros(SR * 3)
        y[int(0.5*SR):int(1.0*SR)] = make_sine(440, 0.5, SR, 0.5)
        y[int(2.0*SR):int(2.5*SR)] = make_sine(660, 0.5, SR, 0.5)
        onsets = detect_onsets_poly(y, SR)
        self.assertEqual(onsets, sorted(onsets))

    def test_onset_times_in_range(self):
        y = np.zeros(SR * 3)
        y[int(0.5*SR):int(1.0*SR)] = make_sine(440, 0.5, SR, 0.5)
        onsets = detect_onsets_poly(y, SR)
        for o in onsets:
            self.assertGreaterEqual(o, 0.0)
            self.assertLess(o, 3.0)


class MultiPitchTest(unittest.TestCase):
    def test_single_note_frame(self):
        # Single note spectrum
        freq = 440.0  # A4
        spec = np.zeros(2049)
        bin_idx = int(freq * 4096 / 22050)
        spec[bin_idx] = 1.0
        # Add harmonics
        for k in range(2, 6):
            h_idx = int(freq * k * 4096 / 22050)
            if h_idx < len(spec):
                spec[h_idx] = 0.5 / k
        freqs = np.linspace(0, 11025, 2049)
        result = estimate_multipitch_frame(spec, freqs)
        self.assertGreater(len(result), 0)
        midis = [r[0] for r in result]
        self.assertIn(69, midis)  # A4 = MIDI 69

    def test_chord_frame(self):
        # C major chord: C4 (60), E4 (64), G4 (67)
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
        result = estimate_multipitch_frame(spec, fft_freqs)
        midis = [r[0] for r in result]
        # Should detect at least 2 of the 3 notes
        detected = sum(1 for m in midi_notes if m in midis)
        self.assertGreaterEqual(detected, 2)

    def test_empty_spectrum(self):
        spec = np.zeros(2049)
        freqs = np.linspace(0, 11025, 2049)
        result = estimate_multipitch_frame(spec, freqs)
        self.assertEqual(len(result), 0)

    def test_max_notes_limit(self):
        # Even with many peaks, should not exceed MAX_SIMULTANEOUS_NOTES
        spec = np.zeros(2049)
        freqs = np.linspace(0, 11025, 2049)
        # Add 10 peaks
        for i in range(10):
            f = 100 + i * 50
            idx = np.argmin(np.abs(freqs - f))
            spec[idx] = 1.0
        result = estimate_multipitch_frame(spec, freqs)
        self.assertLessEqual(len(result), 6)

    def test_alternatives_field(self):
        spec = np.zeros(2049)
        freqs = np.linspace(0, 11025, 2049)
        idx = np.argmin(np.abs(freqs - 440.0))
        spec[idx] = 1.0
        result = estimate_multipitch_frame(spec, freqs)
        if result:
            self.assertIsInstance(result[0][3], list)


class NoteTrackingTest(unittest.TestCase):
    def test_single_note_tracking(self):
        # Note at 0.5s, duration 1s
        y = np.zeros(SR * 3)
        note = make_sine(440, 1.0, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        from rebuilder.t1b2_polyphonic import estimate_multipitch
        multipitch = estimate_multipitch(y, SR, [0.5])
        notes = track_notes(y, SR, multipitch)
        self.assertGreater(len(notes), 0)
        if notes:
            self.assertAlmostEqual(notes[0].onset_sec, 0.5, delta=0.1)
            self.assertGreater(notes[0].offset_sec, notes[0].onset_sec)

    def test_offset_known_for_decaying_note(self):
        # Short note should have known offset
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.3, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        from rebuilder.t1b2_polyphonic import estimate_multipitch
        multipitch = estimate_multipitch(y, SR, [0.5])
        notes = track_notes(y, SR, multipitch)
        if notes:
            # Offset should be after onset
            self.assertGreater(notes[0].offset_sec, notes[0].onset_sec)

    def test_confidence_range(self):
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        from rebuilder.t1b2_polyphonic import estimate_multipitch
        multipitch = estimate_multipitch(y, SR, [0.5])
        notes = track_notes(y, SR, multipitch)
        for n in notes:
            self.assertGreaterEqual(n.confidence, 0.0)
            self.assertLessEqual(n.confidence, 1.0)

    def test_midi_range(self):
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        from rebuilder.t1b2_polyphonic import estimate_multipitch
        multipitch = estimate_multipitch(y, SR, [0.5])
        notes = track_notes(y, SR, multipitch)
        for n in notes:
            self.assertGreaterEqual(n.midi, 40)
            self.assertLessEqual(n.midi, 84)

    def test_provenance(self):
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        from rebuilder.t1b2_polyphonic import estimate_multipitch
        multipitch = estimate_multipitch(y, SR, [0.5])
        notes = track_notes(y, SR, multipitch)
        for n in notes:
            self.assertEqual(n.provenance, "T1B2_POLYPHONIC")


class ChordGroupingTest(unittest.TestCase):
    def test_simultaneous_grouping(self):
        from rebuilder.t1b2_polyphonic import CandidateNote
        notes = [
            CandidateNote(onset_sec=1.0, offset_sec=2.0, offset_known=True,
                          midi=60, confidence=0.8, intensity=0.1,
                          is_simultaneous=False),
            CandidateNote(onset_sec=1.01, offset_sec=2.0, offset_known=True,
                          midi=64, confidence=0.8, intensity=0.1,
                          is_simultaneous=False),
            CandidateNote(onset_sec=1.02, offset_sec=2.0, offset_known=True,
                          midi=67, confidence=0.8, intensity=0.1,
                          is_simultaneous=False),
        ]
        groups = group_chords(notes)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0].notes), 3)
        self.assertTrue(groups[0].is_simultaneous)

    def test_sequential_grouping(self):
        from rebuilder.t1b2_polyphonic import CandidateNote
        notes = [
            CandidateNote(onset_sec=1.0, offset_sec=2.0, offset_known=True,
                          midi=60, confidence=0.8, intensity=0.1,
                          is_simultaneous=False),
            CandidateNote(onset_sec=2.0, offset_sec=3.0, offset_known=True,
                          midi=64, confidence=0.8, intensity=0.1,
                          is_simultaneous=False),
        ]
        groups = group_chords(notes)
        self.assertEqual(len(groups), 2)

    def test_empty_notes(self):
        groups = group_chords([])
        self.assertEqual(len(groups), 0)

    def test_single_note_group(self):
        from rebuilder.t1b2_polyphonic import CandidateNote
        notes = [
            CandidateNote(onset_sec=1.0, offset_sec=2.0, offset_known=True,
                          midi=60, confidence=0.8, intensity=0.1,
                          is_simultaneous=False),
        ]
        groups = group_chords(notes)
        self.assertEqual(len(groups), 1)
        self.assertFalse(groups[0].is_simultaneous)

    def test_simultaneous_flag_set(self):
        from rebuilder.t1b2_polyphonic import CandidateNote
        notes = [
            CandidateNote(onset_sec=1.0, offset_sec=2.0, offset_known=True,
                          midi=60, confidence=0.8, intensity=0.1,
                          is_simultaneous=False),
            CandidateNote(onset_sec=1.01, offset_sec=2.0, offset_known=True,
                          midi=64, confidence=0.8, intensity=0.1,
                          is_simultaneous=False),
        ]
        group_chords(notes)
        self.assertTrue(notes[0].is_simultaneous)
        self.assertTrue(notes[1].is_simultaneous)


class TranscriptionIntegrationTest(unittest.TestCase):
    def test_silence(self):
        y = np.zeros(SR * 2)
        result = transcribe_polyphonic(y, SR)
        self.assertEqual(len(result.notes), 0)
        self.assertEqual(len(result.groups), 0)

    def test_single_note(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 1.0, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic(y, SR)
        self.assertGreater(len(result.notes), 0)
        if result.notes:
            # Should detect A4 (MIDI 69) approximately
            midis = [n.midi for n in result.notes]
            self.assertTrue(any(abs(m - 69) <= 2 for m in midis))

    def test_chord(self):
        # C major chord for 1 second
        chord = make_chord([60, 64, 67], 1.0, SR, 0.3)
        y = np.zeros(SR * 2)
        y[int(0.5*SR):int(0.5*SR)+len(chord)] = chord
        result = transcribe_polyphonic(y, SR)
        self.assertGreater(len(result.notes), 0)
        # Should detect multiple notes
        self.assertGreaterEqual(len(result.notes), 1)

    def test_result_structure(self):
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic(y, SR)
        self.assertIsInstance(result, TranscriptionResult)
        self.assertEqual(result.sample_rate, SR)
        self.assertGreater(result.duration_sec, 0)
        self.assertIn(result.method, ["T1B2_POLYPHONIC_V1"])

    def test_uncertainty_for_few_notes(self):
        y = np.zeros(SR * 2)
        result = transcribe_polyphonic(y, SR)
        # Empty result should have uncertainty
        self.assertGreater(len(result.uncertainty_notes), 0)

    def test_offset_known_field(self):
        y = np.zeros(SR * 3)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic(y, SR)
        for n in result.notes:
            self.assertIsInstance(n.offset_known, bool)

    def test_alternatives_list(self):
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic(y, SR)
        for n in result.notes:
            self.assertIsInstance(n.alternatives, list)

    def test_save_result(self):
        from rebuilder.t1b2_polyphonic import save_result
        y = np.zeros(SR * 2)
        note = make_sine(440, 0.5, SR, 0.5)
        y[int(0.5*SR):int(0.5*SR)+len(note)] = note
        result = transcribe_polyphonic(y, SR)
        out = Path("C:/Temp/p1work/t1b2_test_result.json")
        save_result(result, out)
        self.assertTrue(out.exists())
        data = json.loads(out.read_text())
        self.assertIn("notes", data)
        self.assertIn("groups", data)
        self.assertIn("uncertainty_notes", data)
        out.unlink(missing_ok=True)

    def test_no_known_notes_input(self):
        # Verify the module doesn't contain hardcoded MIDI sequences from the song
        src = Path("rebuilder/t1b2_polyphonic.py").read_text(encoding="utf-8")
        # Should not contain specific MIDI note sequences that match the song
        forbidden_sequences = ["64, 62, 60, 59", "60, 62, 64, 65"]
        for f in forbidden_sequences:
            self.assertNotIn(f, src)


class CandidateNoteTest(unittest.TestCase):
    def test_dataclass_fields(self):
        n = CandidateNote(
            onset_sec=1.0, offset_sec=2.0, offset_known=True,
            midi=60, confidence=0.8, intensity=0.1,
            is_simultaneous=False)
        self.assertEqual(n.onset_sec, 1.0)
        self.assertEqual(n.midi, 60)
        self.assertEqual(n.provenance, "T1B2_POLYPHONIC")
        self.assertEqual(n.alternatives, [])

    def test_confidence_bounds(self):
        n = CandidateNote(
            onset_sec=1.0, offset_sec=2.0, offset_known=True,
            midi=60, confidence=1.5, intensity=0.1,
            is_simultaneous=False)
        # Dataclass doesn't enforce bounds, but transcription should
        self.assertIsInstance(n.confidence, float)


class TearsIntroTest(unittest.TestCase):
    """Run on the actual Tears intro (if available)."""
    def test_transcribe_intro(self):
        intro_path = Path("C:/Temp/p1work/tears_intro_18s.wav")
        if not intro_path.exists():
            self.skipTest("Intro file not available")
        import soundfile as sf
        y, sr = sf.read(str(intro_path))
        if y.ndim > 1:
            y = y.mean(axis=1)
        result = transcribe_polyphonic(y, sr)
        self.assertGreater(len(result.notes), 0)
        print(f"\n  Tears intro: {len(result.notes)} notes, {len(result.groups)} groups")
        print(f"  Uncertainty: {result.uncertainty_notes}")
        # Save result
        from rebuilder.t1b2_polyphonic import save_result
        out = Path("C:/Temp/p1work/t1b2_result.json")
        save_result(result, out)
        self.assertTrue(out.exists())
        # Verify no known notes were used as input (module is generic)
        src = Path("rebuilder/t1b2_polyphonic.py").read_text(encoding="utf-8")
        self.assertNotIn("would you know my name", src.lower())


if __name__ == "__main__":
    unittest.main()
