"""Regression tests for the checkout-depth assumption that broke shallow clones.

tests/test_features.py used to resolve NUMBA_CACHE_DIR with an indexed parents
lookup on its own __file__. That only resolves when the repository sits at one
exact depth below its parent. In a shallower checkout it raised IndexError at
import time, so a perfectly valid clone such as C:\\IR reported one loader error
and never ran this module.

These tests pin the semantics that replaced it: the cache location is derived
from the system temp directory and is the same answer for a shallow checkout and
for a deep one.
"""
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_features  # noqa: E402
from test_features import numba_cache_dir  # noqa: E402

# Depth 3: /IR/tests/test_features.py. A fixed index of 3 does not exist here.
SHALLOW_CHECKOUT = PurePosixPath("/IR/tests/test_features.py")
# Depth 7: the same file shape, far from its root.
DEEP_CHECKOUT = PurePosixPath("/a/b/c/d/e/repo/tests/test_features.py")

# An indexed parents lookup, i.e. the shape of the defect this file guards
# against. Written as a pattern so this test file does not itself match it.
INDEXED_PARENTS = re.compile(r"\.parents\[\s*\d+\s*\]")


class CheckoutDepthIndependenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="numba-cache-probe-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_shallow_checkout_resolves_without_index_error(self):
        cache = numba_cache_dir(SHALLOW_CHECKOUT, temp_root=self.tmp)
        self.assertTrue(cache.is_dir(), cache)
        self.assertTrue(cache.is_absolute())

    def test_deep_checkout_resolves_without_index_error(self):
        cache = numba_cache_dir(DEEP_CHECKOUT, temp_root=self.tmp)
        self.assertTrue(cache.is_dir(), cache)

    def test_location_does_not_depend_on_checkout_depth(self):
        shallow = numba_cache_dir(SHALLOW_CHECKOUT, temp_root=self.tmp)
        deep = numba_cache_dir(DEEP_CHECKOUT, temp_root=self.tmp)
        self.assertEqual(shallow, deep)

    def test_cache_is_outside_both_checkouts(self):
        for checkout in (SHALLOW_CHECKOUT, DEEP_CHECKOUT):
            cache = numba_cache_dir(checkout, temp_root=self.tmp)
            resolved_checkout = Path(checkout)
            self.assertNotEqual(cache, resolved_checkout)
            self.assertNotIn(resolved_checkout, cache.parents)

    def test_cache_is_reported_as_a_directory_that_is_writable(self):
        cache = numba_cache_dir(SHALLOW_CHECKOUT, temp_root=self.tmp)
        probe = cache / "write-probe.bin"
        probe.write_bytes(b"ok")
        self.assertEqual(probe.read_bytes(), b"ok")
        probe.unlink()

    def test_default_root_is_the_system_temp_directory(self):
        # No temp_root override: the module-level call in test_features.py uses
        # this path, and it must not require an argument to be well defined.
        cache = numba_cache_dir(SHALLOW_CHECKOUT)
        self.assertIn(Path(tempfile.gettempdir()), cache.parents)


class FixedDepthLookupIsNotDepthSafeTests(unittest.TestCase):
    def test_an_indexed_parents_lookup_is_unavailable_in_a_shallow_checkout(self):
        # Documents the constraint that the fix removed. A shallow checkout has
        # fewer than four parents, so index 3 raises; a deep one has plenty.
        self.assertEqual(len(SHALLOW_CHECKOUT.parents), 3)
        self.assertEqual(len(DEEP_CHECKOUT.parents), 8)
        self.assertLess(len(SHALLOW_CHECKOUT.parents), 4)
        self.assertGreaterEqual(len(DEEP_CHECKOUT.parents), 4)

    def test_test_features_contains_no_indexed_parents_lookup(self):
        # Fails if the fixed-depth expression is ever reintroduced: the shallow
        # clone regression is silent at runtime, so the source is the guard.
        source = Path(test_features.__file__).read_text(encoding="utf-8")
        found = INDEXED_PARENTS.search(source)
        self.assertIsNone(found, f"indexed parents lookup reintroduced: {found}")

    def test_test_features_uses_the_shared_resolver(self):
        source = Path(test_features.__file__).read_text(encoding="utf-8")
        self.assertIn("numba_cache_dir(__file__)", source)
        self.assertIn("NUMBA_CACHE_DIR", source)


if __name__ == "__main__":
    unittest.main()
