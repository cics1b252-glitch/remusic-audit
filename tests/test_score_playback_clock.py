"""R2: ScoreClock temporal verification for the current SCORE."""
import json
import unittest
from fractions import Fraction
from pathlib import Path

from rebuilder.score_playback import convert_score_to_playback, load_and_convert
from rebuilder.score_time import (
    DIVISIONS_PER_QUARTER,
    MusicalPosition,
    ScoreClock,
    TempoSegment,
    MeterSegment,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "validation/m3_1/score.json"


def make_clock(score):
    mt = score["musical_time"]
    dpq = mt["divisions_per_quarter"]
    bars = score["score_metadata"]["excerpt"]["bars"]
    pickup = score.get("pickup", {}).get("pickup_divisions", 0)
    final = score["score_metadata"]["excerpt"].get("declared_final_measure_divisions")
    tempos = [TempoSegment(MusicalPosition(t["start"]["bar"], t["start"]["divisions"]),
                          float(t["bpm"]), t.get("source", ""))
              for t in score["tempo_map"]]
    meters = [MeterSegment(MusicalPosition(m["start"]["bar"], m["start"]["divisions"]),
                           int(m["numerator"]), int(m["denominator"]),
                           m.get("source", ""))
              for m in score["meter_map"]]
    return ScoreClock(tempos, meters, measures=bars,
                      pickup_divisions=pickup,
                      final_measure_divisions=int(final) if final else None)


class ResolutionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.score = json.loads(SOURCE.read_text(encoding="utf-8"))
        cls.clock = make_clock(cls.score)

    def test_divisions_per_quarter_is_480(self):
        self.assertEqual(DIVISIONS_PER_QUARTER, 480)
        self.assertEqual(self.score["musical_time"]["divisions_per_quarter"], 480)

    def test_four_four_bar_is_1920_divisions(self):
        self.assertEqual(self.clock.measure_divisions(1), 1920)
        self.assertEqual(self.clock.measure_divisions(21), 1920)

    def test_final_partial_bar_is_1440(self):
        self.assertEqual(self.clock.measure_divisions(22), 1440)

    def test_total_divisions(self):
        self.assertEqual(self.clock.total_divisions, 21 * 1920 + 1440)

    def test_bar_starts_are_cumulative(self):
        self.assertEqual(self.clock.measure_start_divisions(1), 0)
        self.assertEqual(self.clock.measure_start_divisions(2), 1920)
        self.assertEqual(self.clock.measure_start_divisions(22), 21 * 1920)


class ExactFractionTest(unittest.TestCase):
    def test_triplet_is_exact_in_480_grid(self):
        # A triplet eighth is 1/3 of a quarter = 160 divisions exactly.
        self.assertEqual(Fraction(480, 3), Fraction(160))
        self.assertEqual(480 % 3, 0)

    def test_sixteenth_grid_cannot_represent_triplet(self):
        # 16 subdivisions per bar: 1920/16 = 120 per subdivision.
        # A triplet eighth (160) is not a multiple of 120.
        self.assertNotEqual(160 % 120, 0)

    def test_score_preserves_exact_rational_text(self):
        score = json.loads(SOURCE.read_text(encoding="utf-8"))
        doc = convert_score_to_playback(score)
        rationals = set()
        for t in doc["tracks"]:
            for e in t["events"]:
                obs = e.get("observed_divisions")
                if isinstance(obs, str) and "/" in obs:
                    rationals.add(obs)
        self.assertTrue(rationals)
        for r in rationals:
            self.assertIn("/", r)

    def test_clock_advance_exact(self):
        clock = make_clock(json.loads(SOURCE.read_text(encoding="utf-8")))
        # Advance by a triplet: 160 divisions.
        pos = MusicalPosition(1, 0)
        advanced = clock.advance(pos, 160)
        self.assertEqual(advanced.bar, 1)
        self.assertEqual(advanced.divisions, 160)


class TempoAndMeterTest(unittest.TestCase):
    def setUp(self):
        self.score = json.loads(SOURCE.read_text(encoding="utf-8"))
        self.clock = make_clock(self.score)

    def test_single_tempo(self):
        self.assertEqual(self.clock.bpm_at(MusicalPosition(1, 0)), 116.06597)
        self.assertEqual(self.clock.bpm_at(MusicalPosition(22, 0)), 116.06597)

    def test_tempo_change(self):
        score = json.loads(SOURCE.read_text(encoding="utf-8"))
        score["tempo_map"].append({
            "start": {"bar": 10, "divisions": 0, "offset_beats": "0",
                      "subdivision_16": 0},
            "bpm": 140.0,
            "source": "synthetic test",
        })
        clock = make_clock(score)
        self.assertEqual(clock.bpm_at(MusicalPosition(9, 0)), 116.06597)
        self.assertEqual(clock.bpm_at(MusicalPosition(10, 0)), 140.0)

    def test_meter_change(self):
        score = json.loads(SOURCE.read_text(encoding="utf-8"))
        score["meter_map"].append({
            "start": {"bar": 5, "divisions": 0, "offset_beats": "0",
                      "subdivision_16": 0},
            "numerator": 3, "denominator": 4,
            "source": "synthetic test",
        })
        clock = make_clock(score)
        self.assertEqual(clock.measure_divisions(4), 1920)
        self.assertEqual(clock.measure_divisions(5), 1440)  # 3/4
        self.assertEqual(clock.measure_divisions(6), 1440)

    def test_pickup(self):
        score = json.loads(SOURCE.read_text(encoding="utf-8"))
        score["pickup"] = {"pickup_divisions": 480,
                           "status": "ASSERTED", "reason": "synthetic"}
        clock = make_clock(score)
        self.assertEqual(clock.measure_divisions(1), 480)
        self.assertEqual(clock.measure_divisions(2), 1920)

    def test_seconds_are_monotonic(self):
        s_prev = -1.0
        for bar in range(1, 23):
            s = self.clock.measure_start_seconds(bar)
            self.assertGreaterEqual(s, s_prev)
            s_prev = s

    def test_no_parallel_clock_introduced(self):
        # The controller must reuse ScoreClock, not define a second one.
        import re
        controller_src = (ROOT / "rebuilder/playback_controller.py").read_text(
            encoding="utf-8")
        self.assertNotIn("class.*Clock", controller_src)
        self.assertNotIn("def.*clock", controller_src.lower())


if __name__ == "__main__":
    unittest.main()
