"""M3.2 Phase 1 — monophonic transcription proof tests.

unittest, per project convention. All signals here are SYNTHETIC: no test
encodes any fixture answer (no bar, no expected count from the reference
audio, no G1). What is pinned is structural behaviour:

  1. a re-excited string splits into same-pitch notes; a held one does not
  2. pitch change creates a boundary; silence creates a rest
  3. offsets come from the release model, never from the next onset
  4. octave ambiguity is reported, never silently resolved
  5. confidences stay per-component with a documented overall formula
  6. the grid never changes a measurement (true/scrambled/absent grids agree)
  7. repeats are bit-identical
  8. the generic core holds no instrument logic; the profile holds no algorithm
"""
import sys
import unittest
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from rebuilder.transcription import transcribe_monophonic  # noqa: E402
from rebuilder.transcription.features import compute_features  # noqa: E402
from rebuilder.transcription.gates import (  # noqa: E402
    check_bass_profile_declarative_only,
    check_generic_core_no_bass_logic,
    check_onset_pitch_independent,
)
from rebuilder.transcription.pitch import estimate_pitch  # noqa: E402
from rebuilder.transcription.profiles.bass import BASS  # noqa: E402

SR = 44100


def _pluck(f0_hz, dur_seconds, *, decay=5.0, seed=0, burst_level=0.6):
    """One decaying plucked-string-like tone with an attack burst."""
    n = int(round(dur_seconds * SR))
    t = np.arange(n) / SR
    y = np.zeros(n)
    for harmonic, level in ((1, 1.0), (2, 0.5), (3, 0.25), (4, 0.12)):
        y += level * np.sin(2.0 * np.pi * f0_hz * harmonic * t) \
            * np.exp(-t * decay * harmonic ** 0.5)
    rng = np.random.default_rng(seed)
    nb = min(n, int(round(0.008 * SR)))
    envelope = np.exp(-np.arange(nb) / (nb / 3.0))
    y[:nb] += burst_level * rng.standard_normal(nb) * envelope
    peak = np.max(np.abs(y))
    return (y / peak * 0.8).astype(np.float32) if peak > 0 else y


def _place(events, total_seconds):
    """Mix (start_seconds, signal) events into one mono buffer."""
    out = np.zeros(int(round(total_seconds * SR)), dtype=np.float32)
    for start, signal in events:
        a = int(round(start * SR))
        b = min(len(out), a + len(signal))
        out[a:b] += signal[:b - a]
    peak = np.max(np.abs(out))
    return out / peak * 0.8 if peak > 0 else out


def _midis(result):
    return [n.pitch.midi for n in result.notes]


class RearticulationTest(unittest.TestCase):
    def test_same_pitch_reattack_splits(self):
        y = _place([(0.10, _pluck(55.0, 0.35, seed=1)),
                    (0.50, _pluck(55.0, 0.35, seed=2)),
                    (0.90, _pluck(55.0, 0.35, seed=3)),
                    (1.30, _pluck(55.0, 0.50, seed=4))], 2.0)
        result = transcribe_monophonic(y, SR, BASS)
        self.assertGreaterEqual(len(result.notes), 2,
                                "re-excitation must produce more than one note")
        midis = _midis(result)
        self.assertTrue(all(m == midis[0] for m in midis),
                        f"same-pitch passage must stay one pitch, got {midis}")
        self.assertTrue(any(n.onset.rearticulation_detected
                            for n in result.notes[1:]),
                        "a later same-pitch note must carry the reattack flag")

    def test_held_note_does_not_split(self):
        y = _place([(0.10, _pluck(55.0, 1.20, seed=5))], 1.6)
        result = transcribe_monophonic(y, SR, BASS)
        self.assertEqual(len(result.notes), 1,
                         f"a held note must not split, got {len(result.notes)}")
        self.assertFalse(result.notes[0].onset.rearticulation_detected)

    def test_pitch_change_creates_boundary(self):
        y = _place([(0.10, _pluck(55.0, 0.40, seed=6)),
                    (0.60, _pluck(73.42, 0.50, seed=7))], 1.4)
        result = transcribe_monophonic(y, SR, BASS)
        midis = _midis(result)
        self.assertGreaterEqual(len(result.notes), 2)
        self.assertNotEqual(midis[0], midis[-1],
                            f"a pitch change must appear, got {midis}")

    def test_silence_rest_between_notes(self):
        y = _place([(0.10, _pluck(55.0, 0.30, seed=8)),
                    (0.90, _pluck(65.41, 0.40, seed=9))], 1.6)
        result = transcribe_monophonic(y, SR, BASS)
        self.assertGreaterEqual(len(result.notes), 2)
        gap = result.notes[1].onset.onset_seconds \
            - result.notes[0].offset.offset_seconds
        self.assertGreater(gap, 0.05,
                           "a real silence must separate the two notes")


class OffsetTest(unittest.TestCase):
    def test_offset_comes_from_release_model(self):
        y = _place([(0.10, _pluck(55.0, 0.50, seed=10)),
                    (0.45, _pluck(65.41, 0.50, seed=11))], 1.3)
        result = transcribe_monophonic(y, SR, BASS)
        self.assertGreaterEqual(len(result.notes), 2)
        first = result.notes[0]
        self.assertEqual(first.offset.provenance, "RELEASE_MODEL_FROM_AUDIO")
        self.assertIsNotNone(first.offset.offset_confidence)
        # The offset is a release measurement, not a copy of the next onset.
        self.assertNotAlmostEqual(first.offset.offset_seconds,
                                  result.notes[1].onset.onset_seconds,
                                  places=4)
        self.assertGreaterEqual(first.offset.offset_seconds,
                                first.onset.onset_seconds)


class OctaveAmbiguityTest(unittest.TestCase):
    def test_strong_subharmonic_is_reported(self):
        n = int(round(1.0 * SR))
        t = np.arange(n) / SR
        # 110 Hz carrier with its subharmonic only 6 dB down.
        y = (np.sin(2.0 * np.pi * 110.0 * t)
             + 0.5 * np.sin(2.0 * np.pi * 55.0 * t)).astype(np.float32)
        y = y / np.max(np.abs(y)) * 0.8
        features = compute_features(y, SR, BASS)
        frames = estimate_pitch(y, SR, BASS, grid=features.grid,
                                magnitude=features.magnitude)
        flagged = [f for f in frames
                   if f.octave_ambiguity in ("SUBHARMONIC", "OCTAVE")
                   or any(m in (f.midi - 12, f.midi + 12)
                          for m, _ in f.alternatives if f.midi is not None)]
        self.assertTrue(flagged,
                        "a strong subharmonic must be reported, not resolved")


class ConfidenceTest(unittest.TestCase):
    def test_components_stay_separate(self):
        y = _place([(0.10, _pluck(55.0, 0.50, seed=12))], 1.0)
        result = transcribe_monophonic(y, SR, BASS)
        self.assertEqual(len(result.notes), 1)
        bundle = result.notes[0].confidence
        self.assertIsNotNone(bundle.pitch)
        self.assertIsNotNone(bundle.offset)
        self.assertIsNotNone(bundle.formula)
        self.assertIn("NOT_CALIBRATED", bundle.calibration)
        # Overall must follow the documented formula over present components.
        present = [(v, w) for v, w in ((bundle.pitch, 0.40),
                                       (bundle.onset, 0.35),
                                       (bundle.offset, 0.25))
                   if v is not None]
        expected = sum(v * w for v, w in present) / sum(w for _, w in present)
        self.assertAlmostEqual(bundle.overall, expected, places=9)

    def test_no_articulation_or_technique(self):
        y = _place([(0.10, _pluck(55.0, 0.40, seed=13)),
                    (0.55, _pluck(55.0, 0.40, seed=14))], 1.2)
        result = transcribe_monophonic(y, SR, BASS)
        for note in result.notes:
            self.assertIsNone(note.articulation)
            self.assertIsNone(note.technique)


class GridIndependenceTest(unittest.TestCase):
    def test_grid_never_changes_measurements(self):
        y = _place([(0.10, _pluck(55.0, 0.40, seed=15)),
                    (0.60, _pluck(73.42, 0.40, seed=16))], 1.3)
        plain = transcribe_monophonic(y, SR, BASS, grid_positions=())
        true_grid = [0.10, 0.35, 0.60, 0.85, 1.10]
        scrambled = [p + 0.0437 for p in true_grid]
        with_grid = transcribe_monophonic(y, SR, BASS,
                                          grid_positions=true_grid)
        with_scrambled = transcribe_monophonic(y, SR, BASS,
                                               grid_positions=scrambled)

        def signature(result):
            return [(round(n.onset.onset_seconds, 6), n.pitch.midi,
                     round(n.offset.offset_seconds, 6))
                    for n in result.notes]

        self.assertEqual(signature(plain), signature(with_grid))
        self.assertEqual(signature(plain), signature(with_scrambled))

    def test_grid_only_adjusts_confidence(self):
        y = _place([(0.10, _pluck(55.0, 0.50, seed=17))], 1.0)
        plain = transcribe_monophonic(y, SR, BASS, grid_positions=())
        self.assertEqual(plain.grid_confidence_adjustments, 0)


class DeterminismTest(unittest.TestCase):
    def test_repeat_run_identical(self):
        y = _place([(0.10, _pluck(55.0, 0.40, seed=18)),
                    (0.60, _pluck(65.41, 0.40, seed=19))], 1.3)
        first = transcribe_monophonic(y, SR, BASS)
        second = transcribe_monophonic(y, SR, BASS)

        def signature(result):
            return [(n.onset.onset_seconds, n.pitch.midi,
                     n.offset.offset_seconds) for n in result.notes]

        self.assertEqual(signature(first), signature(second))
        self.assertEqual(len(first.onsets), len(second.onsets))


class SeparationTest(unittest.TestCase):
    def test_generic_core_has_no_instrument_logic(self):
        evidence = check_generic_core_no_bass_logic()
        self.assertEqual(evidence["finding_count"], 0, evidence["findings"])

    def test_profile_is_declarative(self):
        evidence = check_bass_profile_declarative_only()
        self.assertFalse(evidence["contains_algorithm"], evidence)

    def test_channels_are_independent(self):
        evidence = check_onset_pitch_independent()
        self.assertEqual(evidence["violation_count"], 0,
                         evidence["violations"])


if __name__ == "__main__":
    unittest.main()
