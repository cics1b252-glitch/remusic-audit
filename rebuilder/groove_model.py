"""M2R.2B groove abstraction layer: evidence -> musical performance model.

Detected drum hits are evidence, not performance instructions.
Groove identity is represented by stable musical behavior plus controlled
variation. No audio I/O. This module only validates; the M2R.2B artifact
holds the abstraction instance.
"""
from __future__ import annotations

ABSTRACTION_VERSION = "M2R.2B-0.1"
EVENT_CLASSES = ("ESSENTIAL", "SUPPORTING", "ORNAMENTAL", "UNCERTAIN")
PROVENANCE_KINDS = ("DERIVED_FROM_EVIDENCE", "INFERRED_MUSICAL_STRUCTURE")

SKELETON_REQUIRED = ("id", "meter", "subdivision", "feel", "pulse",
                     "kick_anchors", "snare_backbeat", "hat_pulse",
                     "essential_events", "optional_event_zones", "density",
                     "syncopation", "intensity", "confidence", "provenance")
FAMILY_REQUIRED = ("id", "name", "skeleton_id", "bars", "role",
                   "allowed_variations", "intensity_range", "density_range",
                   "entry_behavior", "continuation_behavior", "exit_behavior",
                   "confidence", "provenance")
VARIATION_REQUIRED = ("id", "family_id", "type", "add", "remove", "modify",
                      "usage_context", "probability", "confidence",
                      "provenance")
FILL_REQUIRED = ("id", "start_bar", "start_beat", "duration_beats",
                 "function", "entry_from_family", "resolution_to_family",
                 "rhythmic_shape", "density_curve", "components",
                 "target_accent", "importance", "confidence", "provenance")
TRANSITION_REQUIRED = ("id", "type", "bar", "beat", "from_family",
                       "to_family", "behavior", "target_intensity",
                       "confidence", "provenance")
MAP_ENTRY_REQUIRED = ("bar", "family", "variations", "fill", "transition")


def _req(mapping, required, where):
    return [f"{where}: missing field {k}" for k in required if k not in mapping]


def _prov_ok(value, where, issues):
    if not isinstance(value, list) or not value:
        issues.append(f"{where}: empty provenance")
        return
    for p in value:
        if not isinstance(p, dict) or p.get("kind") not in PROVENANCE_KINDS:
            issues.append(f"{where}: provenance entry must carry kind "
                          f"{PROVENANCE_KINDS}: {p!r}")
        elif not str(p.get("detail", "")).strip():
            issues.append(f"{where}: provenance entry lacks detail")


def validate_abstraction(doc) -> list:
    """Structural validation of a drum groove abstraction. [] means valid."""
    issues = []
    if not isinstance(doc, dict):
        return ["abstraction must be an object"]
    if doc.get("version") != ABSTRACTION_VERSION:
        issues.append(f"version must be {ABSTRACTION_VERSION!r}")
    for key in ("source_evidence", "skeletons", "groove_families",
                "variations", "fills", "transitions", "bar_performance_map",
                "readiness", "analysis_summary"):
        if key not in doc:
            issues.append(f"abstraction: missing key {key}")
    if issues:
        return issues
    se = doc["source_evidence"]
    if not isinstance(se.get("detected_hits"), int):
        issues.append("source_evidence.detected_hits must be an int")
    for i, sk in enumerate(doc["skeletons"]):
        issues += _req(sk, SKELETON_REQUIRED, f"skeletons[{i}]")
        _prov_ok(sk.get("provenance"), f"skeletons[{i}]", issues)
    fams = {}
    for i, fam in enumerate(doc["groove_families"]):
        issues += _req(fam, FAMILY_REQUIRED, f"families[{i}]")
        _prov_ok(fam.get("provenance"), f"families[{i}]", issues)
        if fam.get("id") in fams:
            issues.append(f"families[{i}]: duplicate id {fam.get('id')!r}")
        fams[fam.get("id")] = fam
        if not fam.get("bars"):
            issues.append(f"families[{i}]: empty bars")
    var_ids = set()
    for i, var in enumerate(doc["variations"]):
        issues += _req(var, VARIATION_REQUIRED, f"variations[{i}]")
        _prov_ok(var.get("provenance"), f"variations[{i}]", issues)
        if var.get("family_id") not in fams:
            issues.append(f"variations[{i}]: unknown family {var.get('family_id')!r}")
        var_ids.add(var.get("id"))
    for i, fill in enumerate(doc["fills"]):
        issues += _req(fill, FILL_REQUIRED, f"fills[{i}]")
        _prov_ok(fill.get("provenance"), f"fills[{i}]", issues)
        if fill.get("entry_from_family") not in fams:
            issues.append(f"fills[{i}]: unknown entry family")
        if fill.get("resolution_to_family") not in fams:
            issues.append(f"fills[{i}]: unknown resolution family")
    for i, tr in enumerate(doc["transitions"]):
        issues += _req(tr, TRANSITION_REQUIRED, f"transitions[{i}]")
        _prov_ok(tr.get("provenance"), f"transitions[{i}]", issues)
        for side in ("from_family", "to_family"):
            if tr.get(side) is not None and tr[side] not in fams:
                issues.append(f"transitions[{i}]: unknown {side}")
    mp = doc["bar_performance_map"]
    if not isinstance(mp, list) or len(mp) != 22:
        issues.append("bar_performance_map must list exactly 22 bars")
    else:
        if [e.get("bar") for e in mp] != list(range(1, 23)):
            issues.append("bar_performance_map must cover bars 1..22 in order")
        for i, entry in enumerate(mp):
            issues += _req(entry, MAP_ENTRY_REQUIRED, f"map[{i}]")
            fam = entry.get("family")
            if fam is not None and fam not in fams:
                issues.append(f"map[{i}]: unknown family {fam!r}")
            for vid in entry.get("variations", []):
                if vid not in var_ids:
                    issues.append(f"map[{i}]: unknown variation {vid!r}")
    issues += check_continuity(doc)
    ready = doc.get("readiness")
    if not isinstance(ready, dict) or not isinstance(ready.get("drum_abstraction_ready"), bool):
        issues.append("readiness.drum_abstraction_ready must be boolean")
    return issues


def check_continuity(doc) -> list:
    """Every family change between sounding bars needs an explicit reason.

    Microtiming, ghost notes, missing single hits or velocity alone can never
    justify a change; the reason must cite musical evidence (density,
    intensity, structural boundary, arrangement role).
    """
    issues = []
    mp = doc.get("bar_performance_map", [])
    prev = None
    for entry in mp:
        fam = entry.get("family")
        if fam is None:
            continue
        if prev is not None and fam != prev[0]:
            reason = str(entry.get("family_change_reason", ""))
            if not reason.strip():
                issues.append(f"bar {entry.get('bar')}: family change "
                              f"{prev[0]} -> {fam} without reason")
            elif any(w in reason.lower() for w in ("microtiming", "velocity",
                                                   "desvio temporal", "timing deviation")):
                issues.append(f"bar {entry.get('bar')}: family change justified "
                              f"by timing trivia, not musical evidence")
        prev = (fam, entry.get("bar"))
    return issues


def continuity_stats(doc) -> dict:
    mp = doc.get("bar_performance_map", [])
    same, changes, var_changes = 0, 0, 0
    prev_fam, prev_var = None, None
    for entry in mp:
        fam = entry.get("family")
        var = tuple(entry.get("variations", []))
        if fam is not None and prev_fam is not None:
            if fam == prev_fam:
                same += 1
            else:
                changes += 1
        if var != prev_var and prev_var is not None:
            var_changes += 1
        if fam is not None:
            prev_fam = fam
        prev_var = var
    return {"bars_with_same_family_as_previous": same,
            "family_changes": changes,
            "variation_changes": var_changes}
