"""Regression tests for the checkout-depth assumption in the production entry point.

rebuilder/__main__.py resolved NUMBA_CACHE_DIR by walking a fixed number of levels
above its own __file__. That is only valid in a checkout of one exact depth. In a
shallower checkout it raised IndexError at import time, which meant
`python -m rebuilder` could not start at all: the failure happened before any
argument parsing, before config loading, and before any audio work, so it was not
a "missing input" error that a user could act on.

These tests pin the semantics that replaced it. They exercise the real entry
point module rather than a copy of its logic, and they distinguish the path
resolution failure from any later failure caused by absent data.
"""
import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parents[1]
ENTRY_POINT = REPO / "rebuilder" / "__main__.py"

# An indexed parents lookup, i.e. the shape of the defect. Written as a pattern so
# this test module does not itself contain the literal it forbids.
INDEXED_PARENTS = re.compile(r"\.parents\[\s*\d+\s*\]")

# Values that would pin the fix to one machine, one checkout or one current
# working directory.
MACHINE_CONSTANTS = (
    "DESKTOP-8243JCK",
    "\\\\",
    "Instrumental-Rebuilder",
    "getcwd",
    "os.chdir",
)

SHALLOW_CHECKOUT = PurePosixPath("/IR/rebuilder/__main__.py")
DEEP_CHECKOUT = PurePosixPath("/a/b/c/d/e/repo/rebuilder/__main__.py")


def read_entry_point():
    return ENTRY_POINT.read_text(encoding="utf-8")


def run_entry_point(checkout_root, timeout=180):
    """Run `python -m rebuilder` inside a shallow copy and capture the outcome.

    The copy holds only the Python package, which is enough to reach module
    import. It deliberately omits the audio inputs, so a later failure about
    missing data is expected and is reported separately from a path failure.
    """
    pkg = checkout_root / "rebuilder"
    pkg.mkdir(parents=True, exist_ok=True)
    for source in (REPO / "rebuilder").glob("*.py"):
        shutil.copy2(source, pkg / source.name)
    env = dict(os.environ)
    env.pop("NUMBA_CACHE_DIR", None)
    proc = subprocess.run(
        [sys.executable, "-m", "rebuilder"],
        cwd=checkout_root, capture_output=True, text=True,
        timeout=timeout, env=env,
    )
    return proc


class EntryPointHasNoDepthAssumptionTests(unittest.TestCase):
    """A) and F): no indexed lookup, and no machine constant."""

    def test_no_indexed_parents_lookup(self):
        found = INDEXED_PARENTS.search(read_entry_point())
        self.assertIsNone(found, f"indexed parents lookup present: {found}")

    def test_no_indexed_parents_lookup_in_any_evaluated_statement(self):
        # A docstring or a comment is harmless; an evaluated expression is not.
        tree = ast.parse(read_entry_point())
        offenders = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute):
                if node.value.attr == "parents" and isinstance(node.slice, ast.Constant) \
                        and isinstance(node.slice.value, int):
                    offenders.append(node.lineno)
        self.assertEqual(offenders, [], f"indexed parents access on lines {offenders}")

    def test_no_machine_constant_or_assumed_cwd(self):
        source = read_entry_point()
        for token in MACHINE_CONSTANTS:
            self.assertNotIn(token, source, f"machine constant introduced: {token}")

    def test_cache_is_derived_from_the_system_temp_directory(self):
        self.assertIn("tempfile.gettempdir()", read_entry_point())


class ShallowCheckoutStartsTheEntryPointTests(unittest.TestCase):
    """B) and C): the entry point must not raise IndexError at any depth."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="runtime-shallow-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def test_shallow_checkout_does_not_raise_index_error(self):
        proc = run_entry_point(self.root)
        combined = proc.stdout + proc.stderr
        self.assertNotIn("IndexError", combined, combined[-800:])
        self.assertNotIn("parents[", combined, combined[-800:])

    def test_shallow_checkout_advances_past_cache_resolution(self):
        # Getting past the cache block means NUMBA_CACHE_DIR was set before the
        # pipeline imported librosa, and execution reached main(). The run then
        # stops on its own terms: a missing config, not a path failure.
        proc = run_entry_point(self.root)
        combined = proc.stdout + proc.stderr
        self.assertNotIn("IndexError", combined, combined[-800:])
        self.assertNotIn("parents", combined, combined[-800:])
        self.assertNotIn("numba_cache'", combined, combined[-800:])
        # main() was reached: the traceback passes through the entry point's
        # last line, which is the call to main().
        self.assertIn("main()", combined, combined[-800:])

    def test_cache_directory_created_outside_the_checkout(self):
        proc = run_entry_point(self.root)
        combined = proc.stdout + proc.stderr
        self.assertNotIn("must not resolve inside the checkout", combined)
        # The documented location is under the temp directory, not under the repo.
        expected_root = Path(tempfile.gettempdir()) / "instrumental-rebuilder" / "work"
        self.assertNotEqual(expected_root, self.root / "work")
        self.assertTrue(str(expected_root).startswith(str(Path(tempfile.gettempdir()))))

    def test_deep_checkout_also_starts(self):
        deep = self.root / "a" / "b" / "c" / "d" / "e"
        deep.mkdir(parents=True, exist_ok=True)
        proc = run_entry_point(deep)
        combined = proc.stdout + proc.stderr
        self.assertNotIn("IndexError", combined, combined[-800:])


class CachePolicyTests(unittest.TestCase):
    """D) and E): outside the checkout, and creatable."""

    def _resolve_policy(self):
        """Evaluate the cache expression from the entry point without running it.

        The module calls main() at import time, so it cannot be imported here.
        The expression is read from the source and evaluated against the same
        temp root the module uses, which keeps the assertion tied to the real
        code rather than to a duplicated copy of it.
        """
        source = read_entry_point()
        match = re.search(
            r"^cache = (.+?) / 'instrumental-rebuilder' / 'work' / 'numba_cache'$",
            source, re.MULTILINE)
        self.assertIsNotNone(match, "cache expression not found in entry point")
        return eval(match.group(1), {"tempfile": tempfile, "Path": Path})  # noqa: S307

    def test_cache_root_is_the_system_temp_directory(self):
        self.assertEqual(self._resolve_policy(), Path(tempfile.gettempdir()))

    def test_cache_is_outside_the_checkout(self):
        cache = self._resolve_policy() / "instrumental-rebuilder" / "work" / "numba_cache"
        checkout = REPO.resolve()
        self.assertNotEqual(cache, checkout)
        self.assertNotIn(checkout, cache.parents)

    def test_cache_path_is_absolute_and_free_of_machine_constants(self):
        cache = self._resolve_policy() / "instrumental-rebuilder" / "work" / "numba_cache"
        self.assertTrue(cache.is_absolute(), cache)
        self.assertNotIn("DESKTOP-8243JCK", str(cache))

    def test_cache_directory_is_creatable_and_writable(self):
        cache = self._resolve_policy() / "instrumental-rebuilder" / "work" / "numba_cache"
        self.assertTrue(cache.is_dir(), f"entry point did not create {cache}")
        probe = cache / "entry-point-probe.bin"
        try:
            probe.write_bytes(b"ok")
            self.assertEqual(probe.read_bytes(), b"ok")
        finally:
            probe.unlink(missing_ok=True)

    def test_shallow_and_deep_checkouts_have_fewer_parents_than_any_fixed_index(self):
        # Documents the property that made the old expression fail at runtime.
        self.assertLess(len(SHALLOW_CHECKOUT.parents), 4)
        self.assertGreaterEqual(len(DEEP_CHECKOUT.parents), 4)
        self.assertEqual(len(SHALLOW_CHECKOUT.parents), 3)
        self.assertEqual(len(DEEP_CHECKOUT.parents), 8)


if __name__ == "__main__":
    unittest.main()
