import unittest
import numpy as np
from rebuilder.synth import (
    chord_pitch_classes, midi_to_freq, nearest_voicing,
    render_pad, mix, validate_track, max_abs_correlation,
)

SR = 44100


def ev(s, e, chord="D"):
    return {"start_sec": 145.0 + s, "end_sec": 145.0 + e,
            "start_relative_seconds": s, "end_relative_seconds": e,
            "chord": chord, "evidence_type": "OBSERVED", "confidence": 0.9,
            "provenance": "unit"}


class SynthTests(unittest.TestCase):
    def test_chord_spelling(self):
        self.assertEqual(sorted(chord_pitch_classes("D")), [2, 6, 9])
        self.assertEqual(sorted(chord_pitch_classes("Bm")), [2, 6, 11])
        self.assertEqual(sorted(chord_pitch_classes("G/C")), [2, 7, 11])

    def test_a440(self):
        self.assertAlmostEqual(midi_to_freq(69), 440.0)

    def test_voicing_stays_close(self):
        first = nearest_voicing([2, 6, 9], None)
        self.assertEqual(len(first), 3)
        second = nearest_voicing([4, 7, 11], first)
        for a, b in zip(sorted(first), sorted(second)):
            self.assertLessEqual(abs(a - b), 7)

    def test_pad_shape_finite_bounded(self):
        y = render_pad([ev(0, 1, "D"), ev(1, 2, "G")], SR, 2 * SR)
        self.assertEqual(y.shape, (2 * SR, 2))
        self.assertTrue(np.isfinite(y).all())
        self.assertLess(float(np.max(np.abs(y))), 1.0)
        self.assertGreater(float(np.sqrt(np.mean(y[:SR] ** 2))), 1e-3)
        self.assertGreater(float(np.sqrt(np.mean(y[SR:] ** 2))), 1e-3)

    def test_mix_normalizes_hot_and_preserves_quiet(self):
        hot = [np.full((SR, 2), 0.8, dtype=np.float32)] * 2
        y, gain = mix(hot)
        self.assertAlmostEqual(float(np.max(np.abs(y))), 0.89, places=5)
        self.assertLess(gain, 1.0)
        quiet = [np.full((SR, 2), 0.01, dtype=np.float32)]
        y2, gain2 = mix(quiet)
        self.assertEqual(gain2, 1.0)

    def test_validate_track_flags(self):
        good = np.zeros((SR, 2), dtype=np.float32)
        good[:, 0] = 0.1
        rep = validate_track(good, SR, SR)
        self.assertTrue(rep["duration_ok"] and rep["finite"] and not rep["clipping"])
        bad_len = validate_track(good, SR, SR + 1)
        self.assertFalse(bad_len["duration_ok"])
        clipped = validate_track(np.full((SR, 2), 1.5), SR, SR)
        self.assertTrue(clipped["clipping"])

    def test_correlation_sanity(self):
        rng = np.random.default_rng(3)
        a = rng.normal(0, 1, (SR, 2)).astype(np.float32)
        self.assertAlmostEqual(max_abs_correlation(a, a.copy()), 1.0, places=5)
        b = rng.normal(0, 1, (SR, 2)).astype(np.float32)
        self.assertLess(max_abs_correlation(a, b), 0.1)


if __name__ == "__main__":
    unittest.main()
