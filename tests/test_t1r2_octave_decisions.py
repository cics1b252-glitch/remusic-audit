"""T1-R2: Direct tests of octave-independence decision logic (A/B/C/D/ambiguous).

These tests call `_make_decision` directly with crafted feature inputs so that
each branch is exercised deterministically, independent of audio synthesis.
"""
import unittest

from rebuilder.t1b7_octave import _make_decision


class MakeDecisionTests(unittest.TestCase):
    def test_case_c_octave_only(self):
        # Case C: octave present, fundamental absent
        dec, conf, reason = _make_decision(
            60, 72, 0.1,
            fund_attack=False, oct_attack=True,
            energy_ratio=0.5, corr=0.0,
            growth_rate=0.0, persistence_ratio=0.0,
        )
        self.assertEqual(dec, "C")
        self.assertGreater(conf, 0.0)
        self.assertIn("without fundamental", reason)

    def test_case_a_harmonic_only_both_attacks(self):
        # Case A: both attack, high corr, slow growth, er < 1.0
        dec, conf, reason = _make_decision(
            60, 72, 0.1,
            fund_attack=True, oct_attack=True,
            energy_ratio=0.4, corr=0.9,
            growth_rate=0.5, persistence_ratio=0.5,
        )
        self.assertEqual(dec, "A")

    def test_case_a_harmonic_only_fund_only_attack(self):
        # Case A: fund attacks, octave follows (no independent attack)
        dec, conf, reason = _make_decision(
            60, 72, 0.1,
            fund_attack=True, oct_attack=False,
            energy_ratio=0.4, corr=0.8,
            growth_rate=0.5, persistence_ratio=0.5,
        )
        self.assertEqual(dec, "A")

    def test_case_b_independent_both_attacks(self):
        # Case B: both attack, low corr, sufficient energy and growth
        dec, conf, reason = _make_decision(
            60, 72, 0.1,
            fund_attack=True, oct_attack=True,
            energy_ratio=0.5, corr=0.3,
            growth_rate=0.9, persistence_ratio=0.5,
        )
        self.assertEqual(dec, "B")

    def test_case_b_independent_persistence_variant(self):
        # Case B variant: both attack, octave persists independently
        dec, conf, reason = _make_decision(
            60, 72, 0.1,
            fund_attack=True, oct_attack=True,
            energy_ratio=0.3, corr=0.5,
            growth_rate=0.6, persistence_ratio=0.9,
        )
        self.assertEqual(dec, "B")

    def test_case_d_rearticulation(self):
        # Case D: fund re-triggered, octave follows (no independent attack)
        dec, conf, reason = _make_decision(
            60, 72, 0.1,
            fund_attack=True, oct_attack=False,
            energy_ratio=0.5, corr=0.6,
            growth_rate=1.0, persistence_ratio=0.5,
        )
        self.assertEqual(dec, "D")

    def test_ambiguous_insufficient_evidence(self):
        # Ambiguous: no branch matches
        dec, conf, reason = _make_decision(
            60, 72, 0.1,
            fund_attack=True, oct_attack=True,
            energy_ratio=0.1, corr=0.5,
            growth_rate=0.1, persistence_ratio=0.1,
        )
        self.assertEqual(dec, "ambiguous")
        self.assertLessEqual(conf, 0.3)

    def test_ambiguous_returns_low_confidence(self):
        dec, conf, reason = _make_decision(
            60, 72, 0.1,
            fund_attack=False, oct_attack=False,
            energy_ratio=0.5, corr=0.5,
            growth_rate=0.5, persistence_ratio=0.5,
        )
        # Neither C (needs oct_attack) nor others (need fund_attack) → ambiguous
        self.assertEqual(dec, "ambiguous")

    def test_case_priority_c_over_others(self):
        # When fund absent but octave present, C wins even if other conditions
        # could suggest otherwise
        dec, _, _ = _make_decision(
            60, 72, 0.1,
            fund_attack=False, oct_attack=True,
            energy_ratio=0.9, corr=0.95,
            growth_rate=0.1, persistence_ratio=0.9,
        )
        self.assertEqual(dec, "C")

    def test_case_a_priority_over_b(self):
        # High corr + slow growth + low er → A, not B
        dec, _, _ = _make_decision(
            60, 72, 0.1,
            fund_attack=True, oct_attack=True,
            energy_ratio=0.4, corr=0.9,  # high corr
            growth_rate=0.5, persistence_ratio=0.9,
        )
        self.assertEqual(dec, "A")

    def test_confidence_in_range(self):
        for fa in (True, False):
            for oa in (True, False):
                dec, conf, reason = _make_decision(
                    60, 72, 0.1, fa, oa, 0.5, 0.5, 0.5, 0.5,
                )
                self.assertGreaterEqual(conf, 0.0)
                self.assertLessEqual(conf, 1.0)
                self.assertIn(dec, ["A", "B", "C", "D", "ambiguous"])


if __name__ == "__main__":
    unittest.main()
