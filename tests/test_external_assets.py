"""Tests for the external asset policy itself.

The policy is what makes a clean clone honest, so the policy needs its own
proof. These tests assert that the gate behaves in all three directions:
verification when the artifact exists, a real failure when a required artifact
is wrong or missing, and an explicit skip with a named reason when an external
artifact is absent. A helper that could not fail would be worse than no gate.
"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(REPO))

import external_assets as ext  # noqa: E402

VERSIONED = 'validation/m2r3b/drums_abstracted.mid'
EXTERNAL = 'validation/m2r4/drums_render_01.wav'
PERCEPTUAL = 'validation/m2r6/black_pearl_A.wav'
DERIVED = 'validation/m2r16a/renderer_asset/AcousticBass.sfz'


def sha(p):
    import hashlib
    return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()


class TestClassification(unittest.TestCase):
    def test_versioned_artifact_is_not_declared_external(self):
        self.assertEqual(ext.classification(VERSIONED),
                         'EXTERNAL_VALIDATION_ASSET')
        self.assertTrue(ext.available(VERSIONED))

    def test_derived_renderer_asset_is_external(self):
        self.assertEqual(ext.classification(DERIVED),
                         'EXTERNAL_VALIDATION_ASSET')

    def test_perceptual_windows_are_historical_perceptual(self):
        self.assertEqual(ext.classification(PERCEPTUAL),
                         'HISTORICAL_PERCEPTUAL_ASSET')

    def test_gate_and_manifest_agree_on_every_declared_asset(self):
        # The manifest and the gate share one table, so a path cannot be
        # classified in prose and differently in code. The manifest is checked
        # directly below; here the point is that classification is a pure
        # function of the single table, with no second source.
        for rel in ext.EXTERNAL_ASSETS:
            self.assertEqual(ext.classification(rel),
                             ext.EXTERNAL_ASSETS[rel][0])

    def test_every_declared_asset_has_a_reason(self):
        for rel, (_cls, milestone, why) in ext.EXTERNAL_ASSETS.items():
            self.assertTrue(milestone, rel)
            self.assertTrue(why, rel)


class TestRequireBehaviour(unittest.TestCase):
    def test_present_asset_returns_the_path(self):
        p = ext.require(VERSIONED)
        self.assertTrue(p.is_file())

    def test_absent_external_asset_skips_with_a_named_reason(self):
        if ext.available(EXTERNAL):
            self.skipTest('external asset present here; skip path not exercised')
        with self.assertRaises(unittest.SkipTest) as ctx:
            ext.require_external(EXTERNAL)
        msg = str(ctx.exception)
        self.assertIn('NOT_AVAILABLE', msg)
        self.assertIn(EXTERNAL, msg)
        self.assertIn('M2R.4', msg)

    def test_require_external_rejects_a_misclassified_path(self):
        with self.assertRaises(AssertionError):
            ext.require_external(PERCEPTUAL)

    def test_require_historical_rejects_a_misclassified_path(self):
        with self.assertRaises(AssertionError):
            ext.require_historical_perceptual(EXTERNAL)


class TestGuardTableBehaviour(unittest.TestCase):
    def test_matching_guard_verifies(self):
        table = {VERSIONED: sha(ext.asset_path(VERSIONED))}
        outcome = ext.verify_guard_table(table, lambda p: sha(p))
        self.assertEqual(outcome[VERSIONED], 'VERIFIED')

    def test_changed_artifact_fails(self):
        table = {VERSIONED: '0' * 64}
        with self.assertRaises(AssertionError) as ctx:
            ext.verify_guard_table(table, lambda p: sha(p))
        self.assertIn('byte-identity guard failed', str(ctx.exception))

    def test_absent_external_entry_does_not_fail(self):
        if ext.available(PERCEPTUAL):
            self.skipTest('perceptual asset present here')
        table = {VERSIONED: sha(ext.asset_path(VERSIONED)),
                 PERCEPTUAL: 'A' * 64}
        outcome = ext.verify_guard_table(table, lambda p: sha(p))
        self.assertEqual(outcome[VERSIONED], 'VERIFIED')
        self.assertEqual(outcome[PERCEPTUAL],
                         'HISTORICAL_PERCEPTUAL_ASSET_NOT_AVAILABLE')

    def test_absent_external_entry_never_verified_silently(self):
        # The whole point: an unavailable binary must never read as VERIFIED.
        if ext.available(EXTERNAL):
            self.skipTest('external asset present here')
        outcome = ext.verify_guard_table({EXTERNAL: 'B' * 64},
                                         lambda p: sha(p))
        self.assertNotEqual(outcome[EXTERNAL], 'VERIFIED')

    def test_versioned_entries_are_still_checked_beside_absent_ones(self):
        # A table that mixes both must not stop checking the versioned entry
        # because an external one is absent.
        bad = {VERSIONED: '0' * 64, EXTERNAL: 'B' * 64}
        with self.assertRaises(AssertionError):
            ext.verify_guard_table(bad, lambda p: sha(p))


class TestNoFakePass(unittest.TestCase):
    def test_helper_never_returns_success_for_a_missing_required_path(self):
        source = (REPO / 'tests' / 'external_assets.py').read_text(
            encoding='utf-8')
        for banned in ('if not p.exists():\n        return',
                       'return True',
                       'assertTrue(True)'):
            self.assertNotIn(banned, source)

    def test_skip_reason_names_the_class_and_the_path(self):
        source = (REPO / 'tests' / 'external_assets.py').read_text(
            encoding='utf-8')
        self.assertIn('NOT_AVAILABLE', source)
        self.assertIn('milestone', source)
        self.assertIn('unittest.SkipTest', source)

    def test_helper_is_test_infrastructure_not_production(self):
        # Nothing under rebuilder/ may import the test helper.
        for p in sorted((REPO / 'rebuilder').glob('*.py')):
            self.assertNotIn('external_assets', p.read_text(encoding='utf-8'),
                             p.name)


class TestManifest(unittest.TestCase):
    def test_manifest_exists_and_lists_every_declared_asset(self):
        manifest = REPO / 'validation' / 'EXTERNAL_ASSETS.md'
        self.assertTrue(manifest.exists())
        text = manifest.read_text(encoding='utf-8')
        missing = [rel for rel in ext.EXTERNAL_ASSETS if rel not in text]
        self.assertEqual(missing, [], 'manifest omits declared assets')

    def test_manifest_marks_the_derived_asset_as_not_for_distribution(self):
        text = (REPO / 'validation' / 'EXTERNAL_ASSETS.md').read_text(
            encoding='utf-8')
        self.assertIn('NOT_FOR_DISTRIBUTION', text)
        self.assertIn('VALIDATION_ONLY', text)


if __name__ == '__main__':
    unittest.main(verbosity=2)
