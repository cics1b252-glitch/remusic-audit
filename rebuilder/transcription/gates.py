"""M3.2 Phase 1 technical gates.

Nine gates, all evaluated from the produced evidence. No gate asserts
accuracy: human/L4 ground truth has not been performed, and fixture
agreement is NOT accuracy.

GENERIC_CORE_NO_BASS_LOGIC     the generic modules contain no instrument rule
BASS_PROFILE_DECLARATIVE_ONLY  the profile contains no algorithm
ONSET_AND_PITCH_INDEPENDENT    the two channels never read one another
MEASURED_VALUES_PRESERVED      measured onsets/offsets survive into the notes
GRID_SCRAMBLED_CONTROL         a wrong grid changes no measured value
NO_ARTICULATION_FABRICATION    articulation is never asserted
NO_TECHNIQUE_FABRICATION       technique is never asserted
DETERMINISM                    identical input gives identical output
PROVENANCE_COMPLETE            every note carries provenance and a source
"""
from __future__ import annotations

import ast
import inspect
import re
from pathlib import Path

from . import engine, features, onsets as onsets_mod
from . import offsets as offsets_mod, pitch as pitch_mod
from .decoders import note_hmm
from .profiles import bass as bass_profile

GENERIC_MODULES = (engine, features, onsets_mod, offsets_mod,
                   pitch_mod, note_hmm)

# Instruments and playing techniques. A whole-word match of any of
# these inside a generic module means instrument knowledge has leaked
# into the generic core.
BASS_MARKERS = ("bass", "guitar", "piano", "violin", "cello",
                "trumpet", "saxophone", "sax", "flute", "vocal",
                "drum", "kick", "snare", "pluck", "fret", "bow",
                "reed", "slap", "pop", "pick", "strum", "hammer",
                "string")


def _source(module) -> str:
    try:
        return inspect.getsource(module)
    except (OSError, TypeError):
        return ""


def check_generic_core_no_bass_logic() -> dict:
    findings = []
    for module in GENERIC_MODULES:
        source = _source(module)
        for marker in BASS_MARKERS:
            pattern = rf"\b{re.escape(marker)}\b"
            for match in re.finditer(pattern, source,
                                       flags=re.IGNORECASE):
                line = source[:match.start()].count("\n") + 1
                findings.append({"module": module.__name__,
                                 "marker": marker, "line": line})
    return {"findings": findings, "finding_count": len(findings),
            "modules_checked": [m.__name__ for m in GENERIC_MODULES],
            "rule": "no instrument or technique name may appear, even "
                    "in a comment, in a generic module"}


def check_bass_profile_declarative_only() -> dict:
    source = _source(bass_profile)
    tree = ast.parse(source)
    allowed_top = (ast.Import, ast.ImportFrom, ast.Assign, ast.Expr,
                     ast.AnnAssign, ast.FunctionDef)
    unexpected_top = [type(n).__name__ for n in tree.body
                      if not isinstance(n, allowed_top)]
    # Inside functions, only a lookup is permitted: no loops, no
    # conditionals, no context managers.
    deep = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        for sub in ast.walk(node):
            if isinstance(sub, (ast.For, ast.While, ast.If,
                                  ast.With)):
                deep.append({"function": node.name,
                             "construct": type(sub).__name__})
    return {
        "top_level_constructs": unexpected_top,
        "algorithm_constructs": deep,
        "numeric_literals": sum(
            1 for n in ast.walk(tree)
            if isinstance(n, ast.Constant)
            and isinstance(n.value, (int, float))),
        "contains_algorithm": bool(unexpected_top) or bool(deep),
        "note": ("the module constructs one InstrumentProfile literal "
                 "and provides one lookup; it defines no algorithm"),
    }


def check_onset_pitch_independent() -> dict:
    onsets_source = _source(onsets_mod)
    pitch_source = _source(pitch_mod)
    violations = []
    for token in ("PitchObservation", "estimate_pitch", "midi",
                    "f0_hz", "voicing"):
        if token in onsets_source:
            violations.append({"module": "onsets",
                               "references": token})
    for token in ("OnsetObservation", "detect_onsets",
                    "onset_confidence", "flux", "novelty"):
        if token in pitch_source:
            violations.append({"module": "pitch",
                               "references": token})
    return {"violations": violations,
            "violation_count": len(violations),
            "rule": "the onset channel must not reference pitch "
                    "objects and the pitch channel must not reference "
                    "onset objects"}


def check_measured_values_preserved(runs) -> dict:
    problems = []
    for name, run in runs.items():
        result = run["result"]
        onset_by_frame = {o.frame_index: o for o in result.onsets}
        for note in result.notes:
            backing = onset_by_frame.get(note.onset.frame_index)
            if (backing is not None
                    and abs(note.onset.onset_seconds
                              - backing.onset_seconds) > 1e-9):
                problems.append({"fixture": name, "note": note.note_id,
                                 "issue": "note onset differs from its "
                                          "onset observation"})
            if note.offset.offset_seconds < note.onset.onset_seconds:
                problems.append({"fixture": name, "note": note.note_id,
                                 "issue": "offset precedes onset"})
            if note.pitch.f0_hz is None:
                problems.append({"fixture": name, "note": note.note_id,
                                 "issue": "no measured F0"})
    return {"problems": problems, "problem_count": len(problems)}


def check_grid_scrambled_control(runs) -> dict:
    details = {}
    failures = []
    for name, run in runs.items():
        baseline = run["signature"]
        scrambled = run["scrambled_signature"]
        gridless = run["no_grid_signature"]
        same_scrambled = baseline == scrambled
        same_gridless = baseline == gridless
        details[name] = {
            "notes_with_true_grid": len(baseline),
            "notes_with_scrambled_grid": len(scrambled),
            "notes_with_no_grid": len(gridless),
            "measured_values_identical_under_scrambled_grid":
                same_scrambled,
            "measured_values_identical_with_no_grid": same_gridless,
            "confidence_adjustments_true_grid":
                run["result"].grid_confidence_adjustments,
            "confidence_adjustments_scrambled_grid":
                run["scrambled"].grid_confidence_adjustments,
        }
        if not same_scrambled:
            failures.append({"fixture": name,
                             "issue": "a wrong grid changed the "
                                      "measured onsets, pitches or "
                                      "offsets"})
        if not same_gridless:
            failures.append({"fixture": name,
                             "issue": "removing the grid changed the "
                                      "measured onsets, pitches or "
                                      "offsets"})
    return {"per_fixture": details, "failures": failures,
            "failure_count": len(failures),
            "rule": "grid evidence may change CONFIDENCE only; it may "
                    "never change which attacks exist, their pitch, or "
                    "their offsets"}


def check_no_articulation_fabrication(runs) -> dict:
    claimed = []
    for name, run in runs.items():
        for note in run["result"].notes:
            if note.articulation is not None:
                claimed.append({"fixture": name, "note": note.note_id})
    return {"claimed": claimed, "count": len(claimed),
            "rule": "a detected re-attack is evidence that an attack "
                    "occurred, not a technique name"}


def check_no_technique_fabrication(runs) -> dict:
    claimed = []
    for name, run in runs.items():
        for note in run["result"].notes:
            if note.technique is not None:
                claimed.append({"fixture": name, "note": note.note_id})
    return {"claimed": claimed, "count": len(claimed)}


def check_determinism(runs) -> dict:
    from . import transcribe_monophonic
    import soundfile as sf

    repo = Path(__file__).resolve().parent.parent.parent
    stem = repo / "analysis" / "reference_crops" \
        / "bass_145-190_REFERENCE_ONLY.wav"
    problems = []
    for name, run in runs.items():
        spec = run["spec"]
        y, sr = sf.read(str(stem))
        y = (y.mean(axis=1) if y.ndim > 1 else y).astype("float32")
        a = max(0, int(round((spec["start_seconds"] - 145.0) * sr)))
        b = min(len(y), int(round((spec["end_seconds"] - 145.0) * sr)))
        repeat = transcribe_monophonic(y[a:b], sr, bass_profile.BASS,
                                          start_seconds=spec["start_seconds"],
                                          grid_positions=[])
        again = transcribe_monophonic(y[a:b], sr, bass_profile.BASS,
                                        start_seconds=spec["start_seconds"],
                                        grid_positions=[])
        if [(n.onset.onset_seconds, n.pitch.midi, n.offset.offset_seconds)
                for n in repeat.notes] != \
           [(n.onset.onset_seconds, n.pitch.midi, n.offset.offset_seconds)
                for n in again.notes]:
            problems.append({"fixture": name,
                             "issue": "repeat run differs"})
    return {"problems": problems, "problem_count": len(problems)}


def check_provenance_complete(runs) -> dict:
    problems = []
    for name, run in runs.items():
        for note in run["result"].notes:
            if not note.provenance:
                problems.append({"fixture": name, "note": note.note_id,
                                 "issue": "missing note provenance"})
            if not note.onset.provenance:
                problems.append({"fixture": name, "note": note.note_id,
                                 "issue": "missing onset provenance"})
            if not note.offset.provenance:
                problems.append({"fixture": name, "note": note.note_id,
                                 "issue": "missing offset provenance"})
            if not note.confidence.calibration:
                problems.append({"fixture": name, "note": note.note_id,
                                 "issue": "confidence not labelled as "
                                          "uncalibrated"})
    return {"problems": problems, "problem_count": len(problems)}


def run_technical_gates(runs, profile) -> dict:
    results = {
        "GENERIC_CORE_NO_BASS_LOGIC": check_generic_core_no_bass_logic(),
        "BASS_PROFILE_DECLARATIVE_ONLY":
            check_bass_profile_declarative_only(),
        "ONSET_AND_PITCH_INDEPENDENT": check_onset_pitch_independent(),
        "MEASURED_VALUES_PRESERVED": check_measured_values_preserved(runs),
        "GRID_SCRAMBLED_CONTROL": check_grid_scrambled_control(runs),
        "NO_ARTICULATION_FABRICATION":
            check_no_articulation_fabrication(runs),
        "NO_TECHNIQUE_FABRICATION": check_no_technique_fabrication(runs),
        "DETERMINISM": check_determinism(runs),
        "PROVENANCE_COMPLETE": check_provenance_complete(runs),
    }
    gates = []
    for name, evidence in results.items():
        counts = [v for k, v in evidence.items()
                  if isinstance(v, int)
                  and k in ("finding_count", "violation_count",
                              "problem_count", "failure_count",
                              "count")]
        failed = any(c > 0 for c in counts)
        failed = failed or bool(evidence.get("contains_algorithm"))
        gates.append({"gate": name,
                      "status": "FAIL" if failed else "PASS",
                      "evidence": evidence})
    failed = [g["gate"] for g in gates if g["status"] == "FAIL"]
    return {"gates": gates, "failed": failed, "all_pass": not failed,
            "profile": profile.describe()}
