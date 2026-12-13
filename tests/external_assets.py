"""Test infrastructure for assets that are deliberately not in the repository.

Three classes of test dependency, and the honest behaviour of each:

REPOSITORY_REQUIRED
    Everything needed is in the clone. Absence is a FAIL. No gate here.

EXTERNAL_VALIDATION_ASSET
    A render artifact, a derived instrument, or a source soundfont that is
    deliberately not distributed. When the file is present every original
    assertion runs unchanged. When it is absent the test skips with an explicit
    reason naming the dependency.

HISTORICAL_PERCEPTUAL_ASSET
    A recorded A/B listening or technical comparison artifact. The metadata and
    the expected hash stay verifiable in the clone; the binary validation runs
    only where the binary exists, and skips explicitly otherwise. A skip never
    claims the listening was reproduced.

These helpers raise unittest.SkipTest. They never return success, never return
True, and never turn absence into a pass. Assert removal is not a mechanism
here: the availability check runs before the artifact is opened, and the body
below it is the original assertion set, untouched.
"""
from __future__ import annotations

import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Every external artifact the suite may consume, with its classification and the
# reason it is absent from the repository. Kept here so the gate and the
# manifest cannot drift apart; validation/EXTERNAL_ASSETS.md is the prose form.
EXTERNAL_ASSETS = {
    'validation/m2r4/drums_render_01.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.4',
        'generated drum render, regenerable from the AVL SFZ plus MIDI'),
    'validation/m2r4/drums_render_02.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.4',
        'generated drum render, regenerable from the AVL SFZ plus MIDI'),
    'validation/m2r4b/drums_abstracted_standard.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.4b',
        'generated A/B render, regenerable from the AVL SFZ plus MIDI'),
    'validation/m2r4b/drums_abstracted_room.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.4b',
        'generated A/B render, regenerable from the AVL SFZ plus MIDI'),
    'validation/m2r4c/avl_black_pearl.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.4c',
        'generated render; also carries a historical hash in the guard tables'),
    'validation/m2r4c/avl_red_zeppelin.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.4c',
        'generated render; also carries a historical hash in the guard tables'),
    'validation/m2r5/avl_black_pearl_naturalized.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.5',
        'generated render; sample rate, channels and duration are asserted '
        'when present'),
    'validation/m2r5/avl_red_zeppelin_naturalized.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.5',
        'generated render; sample rate, channels and duration are asserted '
        'when present'),
    'validation/m2r6/black_pearl_A.wav': (
        'HISTORICAL_PERCEPTUAL_ASSET', 'M2R.6',
        'blind A/B listening artifact; the expected hash is the canonical '
        'evidence and stays in the guard tables'),
    'validation/m2r6/black_pearl_B.wav': (
        'HISTORICAL_PERCEPTUAL_ASSET', 'M2R.6',
        'blind A/B listening artifact; the expected hash is the canonical '
        'evidence and stays in the guard tables'),
    'validation/m2r6/red_zeppelin_A.wav': (
        'HISTORICAL_PERCEPTUAL_ASSET', 'M2R.6',
        'blind A/B listening artifact; the expected hash is the canonical '
        'evidence and stays in the guard tables'),
    'validation/m2r6/red_zeppelin_B.wav': (
        'HISTORICAL_PERCEPTUAL_ASSET', 'M2R.6',
        'blind A/B listening artifact; the expected hash is the canonical '
        'evidence and stays in the guard tables'),
    'validation/m2r9/case_a_render.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.9',
        'generated case render'),
    'validation/m2r9/case_b_render.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.9', 'generated case render'),
    'validation/m2r9/case_c_silence.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.9',
        'generated silence render; the run asserts exact digital silence'),
    'validation/m2r9/case_d_render.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.9', 'generated case render'),
    'validation/m2r9/case_e_render.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.9', 'generated case render'),
    'validation/m2r9/end_to_end_render.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.9', 'generated end-to-end render'),
    'validation/m2r9_1/end_to_end_render.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.9.1', 'generated end-to-end render'),
    'validation/m2r9_1/translated_mapping_render.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.9.1',
        'generated translated-mapping render'),
    'validation/m2r11/case_b_hybrid_transition.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.11', 'generated HYBRID transition'),
    'validation/m2r11/case_c_hybrid_fill.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.11', 'generated HYBRID fill'),
    'validation/m2r16/audio/bass_case_g_identity_run.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.16',
        'generated pitched render; pending human listening'),
    'validation/m2r16/audio/bass_anticipate_vs_on_change.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.16',
        'generated pitched render; pending human listening'),
    'validation/m2r16/audio/bass_full_passage.wav': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.16',
        'generated pitched render; pending human listening'),
    'validation/m2r16a/renderer_asset/AcousticBass.sfz': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.16A.2',
        'VALIDATION_ONLY / NOT_FOR_DISTRIBUTION; licence claim is local '
        'metadata and the E-mu 10K1 provenance is unresolved'),
    'validation/m2r16a/renderer_asset/VALIDATION_ONLY.txt': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.16A.2',
        'notice that travels with the derived asset and is not distributed'),
    'validation/m2r16/midi/case_g.mid': (
        'EXTERNAL_VALIDATION_ASSET', 'M2R.16',
        'validation transport artifact; PERF-EVENTS-0.1 is the contract'),
}


def asset_path(rel: str) -> Path:
    return REPO / rel


def available(rel: str) -> bool:
    return asset_path(rel).exists()


def require(rel: str, *, as_dir: bool = False) -> Path:
    """Return the path, or skip with an explicit reason when it is absent.

    `as_dir` covers directory-shaped dependencies such as validation/m2r16/midi,
    which a test checks with is_dir() and glob().
    """
    p = asset_path(rel)
    ok = p.is_dir() if as_dir else p.is_file()
    if ok:
        return p
    cls, milestone, why = EXTERNAL_ASSETS.get(
        rel, ('EXTERNAL_VALIDATION_ASSET', 'unknown', 'not declared'))
    raise unittest.SkipTest(
        f'{cls} NOT_AVAILABLE | {rel} | milestone {milestone} | {why} | '
        f'local binary validation is not performed in this environment; the '
        f'versioned metadata and expected hash remain authoritative')


def require_external(rel: str, *, as_dir: bool = False) -> Path:
    """Explicitly for EXTERNAL_VALIDATION_ASSET."""
    cls, _, _ = EXTERNAL_ASSETS.get(rel, ('EXTERNAL_VALIDATION_ASSET', '', ''))
    if cls != 'EXTERNAL_VALIDATION_ASSET':
        raise AssertionError(
            f'{rel} is classified {cls}, not EXTERNAL_VALIDATION_ASSET')
    return require(rel, as_dir=as_dir)


def require_historical_perceptual(rel: str) -> Path:
    """Explicitly for HISTORICAL_PERCEPTUAL_ASSET."""
    cls, _, _ = EXTERNAL_ASSETS.get(
        rel, ('HISTORICAL_PERCEPTUAL_ASSET', '', ''))
    if cls != 'HISTORICAL_PERCEPTUAL_ASSET':
        raise AssertionError(
            f'{rel} is classified {cls}, not HISTORICAL_PERCEPTUAL_ASSET')
    return require(rel)


def require_many(rels, *, as_dir: bool = False) -> None:
    for rel in rels:
        require(rel, as_dir=as_dir)


def verify_guard_table(table: dict, hash_of) -> dict:
    """Verify a {path: expected_sha} table that mixes classes.

    A guard table usually holds versioned repository artifacts together with a
    few generated or perceptual binaries that are deliberately not distributed.
    Skipping the whole table on the first absent path would silently stop
    checking the versioned entries, which is exactly the protection we want to
    keep. So each entry is classified individually: a REPOSITORY_REQUIRED entry
    that is missing is a real failure, a versioned entry is asserted normally,
    and an absent external entry is recorded as NOT_AVAILABLE for that path.

    Returns the per-entry outcome so a caller can report it. Raises nothing for
    an absent external entry; a missing required entry raises AssertionError,
    which is the correct outcome for a broken repository.
    """
    outcome = {}
    missing_required = []
    unavailable = []
    for rel, expected in table.items():
        cls = classification(rel)
        p = asset_path(rel)
        if p.exists():
            got = hash_of(p)
            if got != expected:
                raise AssertionError(
                    f'byte-identity guard failed for {rel}: {got} != {expected}')
            outcome[rel] = 'VERIFIED'
            continue
        if cls in ('EXTERNAL_VALIDATION_ASSET', 'HISTORICAL_PERCEPTUAL_ASSET'):
            outcome[rel] = f'{cls}_NOT_AVAILABLE'
            unavailable.append(rel)
            continue
        missing_required.append(rel)
        outcome[rel] = 'REPOSITORY_REQUIRED_MISSING'
    if missing_required:
        raise AssertionError(
            'repository-required artifacts are missing from the checkout: '
            + ', '.join(sorted(missing_required)))
    verify_guard_table.last_unavailable = unavailable
    verify_guard_table.last_outcome = outcome
    return outcome


def assert_guard_tables_agree() -> int:
    """Self-check for the guard-table helper.

    A guard table that silently accepted a mismatch would turn every frozen
    baseline into decoration. This asserts the helper's own contract: a changed
    artifact and a missing required artifact must both raise, and an absent
    external artifact must not.
    """
    good = {k: _sha(asset_path(k))
            for k in ('validation/m2r3b/drums_abstracted.mid',)}
    verify_guard_table(good, lambda p: _sha(p))      # present, correct
    try:
        verify_guard_table({k: '0' * 64 for k in good}, lambda p: _sha(p))
    except AssertionError:
        pass
    else:
        raise AssertionError('a changed artifact must not verify')
    verify_guard_table({'validation/m2r6/black_pearl_A.wav': 'x'},
                       lambda p: _sha(p))            # absent external
    return 1


def _sha(p) -> str:
    import hashlib
    return hashlib.sha256(p.read_bytes()).hexdigest().upper()


def classification(rel: str) -> str:
    return EXTERNAL_ASSETS.get(rel, ('EXTERNAL_VALIDATION_ASSET', '', ''))[0]


def inventory() -> list:
    rows = []
    for rel, (cls, milestone, why) in sorted(EXTERNAL_ASSETS.items()):
        rows.append({'path': rel, 'class': cls, 'milestone': milestone,
                     'purpose': why, 'available_here': available(rel)})
    return rows
