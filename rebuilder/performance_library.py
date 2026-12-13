"""M2R.10 Performance Library v0.1 — eligibility, schemas, registry and reader.

A Performance Library is NOT a bank of copied performances. It is a reusable
vocabulary of musical behaviour. Nothing here may contain timestamps, MIDI
notes, ticks, velocities, microtiming sequences, renderer keys, sample paths
or source event streams: a generalized behaviour is described by its musical
function, its essential and adaptable properties, and its provenance chain.

Purely local, symbolic and deterministic. No database, no embeddings, no
vector search, no ML or LLM retrieval.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

LIBRARY_VERSION = "PL-0.1"
ENTRY_VERSION = "1.0.0"
SCHEMA_VERSION = "PL-SCHEMA-0.1"

BEHAVIOR_TYPES = ("GROOVE_FAMILY", "VARIATION", "TRANSITION", "FILL")
EPISTEMIC_STAGES = ("OBSERVED", "DERIVED", "INFERRED", "GENERALIZED", "CURATED")
ELIGIBILITY = ("ELIGIBLE", "NOT_ELIGIBLE", "NEEDS_REVIEW")
CURATION_STATUS = ("APPROVED", "REJECTED", "PENDING")

# Dimensions evaluated separately. Never collapsed into one similarity score.
COMPAT_DIMENSIONS = (
    "METER_COMPATIBILITY",
    "SUBDIVISION_COMPATIBILITY",
    "FEEL_COMPATIBILITY",
    "ROLE_COMPATIBILITY",
    "SECTION_COMPATIBILITY",
    "ENERGY_COMPATIBILITY",
    "DENSITY_COMPATIBILITY",
    "PHRASE_POSITION_COMPATIBILITY",
)
IDENTITY_DIMENSIONS = ("LANDMARK_COMPATIBILITY", "IDENTITY_COMPATIBILITY")

# A candidate may never satisfy a match through any of these.
DISQUALIFYING_LANDMARKS = ("break", "stop", "instrument_entry", "instrument_exit",
                           "drum_fill", "section_transition")

# Fields a library entry may never contain, at any depth.
FORBIDDEN_CONTENT = (
    "midi", "tick", "ticks", "velocity", "velocities", "microtiming", "bpm_",
    "renderer", "sfz", "sfizz", "fluidsynth", "sample_path", "audio", "wav",
    "start_bar", "end_bar", "start_beat", "timestamp", "seconds", "event_id",
    "event_stream", "performance_need", "bar_performance_map", "program_change",
)

REGISTRY_ORDER_KEY = "id"


# --------------------------------------------------------------- hashing

def canonical_json(payload) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))


def content_hash(payload) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


# --------------------------------------------------- generalizability (etapa 1)

GENERALIZABILITY_QUESTIONS = (
    "WHAT_MUSICAL_FUNCTION_Does_IT_SERVE",
    "IS_IT_SONG_SPECIFIC",
    "DOES_IT_DEPEND_ON_A_PARTICULAR_LANDMARK",
    "CAN_IT_OPERATE_IN_ANOTHER_SONG_OR_SECTION",
    "WHICH_CONTEXT_IS_REQUIRED",
    "WHICH_PROPERTIES_ARE_ESSENTIAL",
    "WHICH_PROPERTIES_ARE_ADAPTABLE",
    "WHAT_MUST_NOT_BE_COPIED",
    "WHAT_IS_THE_PROVENANCE",
    "WHAT_EVIDENCE_SUPPORTS_REUSABILITY",
)


def assess_generalizability(candidate: dict) -> dict:
    """Answer the ten questions for one candidate behaviour.

    A candidate is ELIGIBLE only when every answer is explicit and positive.
    Anything undetermined is NEEDS_REVIEW: an ambiguous candidate is never
    auto-promoted.
    """
    answers = candidate.get("assessment", {})
    # A missing answer and an explicitly negative answer are different: only the
    # missing one blocks eligibility. Empty string still counts as undetermined.
    missing = [q for q in GENERALIZABILITY_QUESTIONS
               if q not in answers or answers[q] is None or answers[q] == ""]
    disqualified = (
        answers.get("IS_IT_SONG_SPECIFIC") is True
        or answers.get("CAN_IT_OPERATE_IN_ANOTHER_SONG_OR_SECTION") is False
        or answers.get("DOES_IT_DEPEND_ON_A_PARTICULAR_LANDMARK") is True)
    if disqualified:
        # A demonstrable disqualifier outranks the missing-answer check, so a
        # song-specific behaviour is never parked in review as if undecided.
        verdict = "NOT_ELIGIBLE"
    elif missing:
        verdict = "NEEDS_REVIEW"
    else:
        verdict = "ELIGIBLE"
    return {"candidate_id": candidate.get("id"),
            "behavior_type": candidate.get("behavior_type"),
            "answers": {q: answers.get(q) for q in GENERALIZABILITY_QUESTIONS},
            "unanswered": missing,
            "verdict": verdict,
            "policy": "never auto-promote an undetermined candidate"}


# ------------------------------------------------------------- validation

def validate_provenance(chain) -> list:
    issues = []
    if not isinstance(chain, list) or not chain:
        return ["provenance must be a non-empty list"]
    stages = [p.get("stage") for p in chain]
    for required in ("SOURCE_EVIDENCE", "ABSTRACTION", "GENERALIZATION",
                     "CURATION"):
        if required not in stages:
            issues.append(f"provenance missing stage {required}")
    for p in chain:
        if p.get("epistemic") not in EPISTEMIC_STAGES:
            issues.append(f"bad epistemic {p.get('epistemic')!r}")
        if not p.get("detail"):
            issues.append("provenance entry without detail")
    # Generalized behaviour may never be claimed as directly observed.
    for p in chain:
        if p.get("epistemic") == "OBSERVED" and p.get("stage") in (
                "GENERALIZATION", "CURATION", "LIBRARY_ENTRY"):
            issues.append(
                f"stage {p['stage']} may not claim OBSERVED for generalized "
                f"behaviour")
    return issues


def validate_compatibility(comp) -> list:
    issues = []
    if not isinstance(comp, dict):
        return ["compatibility must be an object"]
    for key in ("meter", "subdivision", "feel", "roles", "section_types",
                "energy_range", "density_range", "phrase_positions"):
        if key not in comp:
            issues.append(f"compatibility missing {key}")
    for key in ("energy_range", "density_range"):
        rng = comp.get(key)
        if isinstance(rng, list) and len(rng) == 2:
            if rng[0] > rng[1]:
                issues.append(f"{key} inverted")
        elif rng is not None:
            issues.append(f"{key} must be a [low, high] pair")
    for key in ("meter", "subdivision", "feel", "roles", "section_types",
                "phrase_positions"):
        val = comp.get(key)
        if val is not None and not isinstance(val, list):
            issues.append(f"{key} must be a list when present")
    return issues


def validate_entry(entry: dict, schema_name: str = None) -> list:
    """Structural validation. Knows nothing about any particular song."""
    issues = []
    if not isinstance(entry, dict):
        return ["entry must be an object"]
    for key in ("id", "version", "instrument", "behavior_type",
                "musical_function", "compatibility", "essential_properties",
                "adaptable_properties", "constraints", "identity_policy",
                "provenance", "source_abstraction", "validation_evidence",
                "curation_status"):
        if key not in entry:
            issues.append(f"missing field {key}")
    if issues:
        return issues
    if entry["behavior_type"] not in BEHAVIOR_TYPES:
        issues.append(f"bad behavior_type {entry['behavior_type']!r}")
    if entry["curation_status"] not in CURATION_STATUS:
        issues.append(f"bad curation_status {entry['curation_status']!r}")
    if entry["instrument"] != "drums":
        issues.append("only drums are in scope for PL-0.1")
    if not entry["musical_function"]:
        issues.append("musical_function must describe a reusable function")
    if not isinstance(entry["essential_properties"], list) or \
            not entry["essential_properties"]:
        issues.append("essential_properties must be a non-empty list")
    issues += validate_compatibility(entry["compatibility"])
    issues += validate_provenance(entry["provenance"])
    if not entry["source_abstraction"].get("source_artifact"):
        issues.append("source_abstraction must reference its source artifact")
    if not entry["validation_evidence"]:
        issues.append("validation_evidence must not be empty")
    if entry["identity_policy"].get("may_override_required_landmark") is not False:
        issues.append(
            "identity_policy.may_override_required_landmark must be false")
    issues += leakage_findings(entry)
    if schema_name and schema_name not in entry.get("$schema_refs", []):
        issues.append(f"missing schema reference {schema_name}")
    return issues


# ------------------------------------------------- source leakage audit

def _walk_keys(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k, v, f"{path}.{k}" if path else k
            yield from _walk_keys(v, f"{path}.{k}" if path else k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk_keys(v, f"{path}[{i}]")


def leakage_findings(entry: dict) -> list:
    """Refuse literal performance content at any depth.

    Guards against a Library quietly turning into a copy of the source song.
    """
    findings = []
    for key, value, path in _walk_keys(entry):
        low = str(key).lower()
        for banned in FORBIDDEN_CONTENT:
            if low == banned or low.endswith("_" + banned) or \
                    low.startswith(banned + "_"):
                findings.append(f"{path}: forbidden content field {key!r}")
        if isinstance(value, str):
            v = value.lower()
            if ".wav" in v or ".mid" in v or ".sfz" in v:
                findings.append(f"{path}: audio/midi/sfz reference {value!r}")
            if "sfizz" in v or "fluidsynth" in v or "audio/" in v:
                findings.append(f"{path}: renderer reference in {value!r}")
    return findings


def audit_source_leakage(entries) -> dict:
    """Run the leakage audit over a whole entry set."""
    per_entry = {}
    for e in entries:
        found = leakage_findings(e)
        per_entry[e.get("id", "<unknown>")] = found
    total = sum(len(v) for v in per_entry.values())
    return {"entries_checked": len(per_entry),
            "findings": per_entry,
            "total_findings": total,
            "pass": total == 0}


# ------------------------------------------------------------- entry builder

def build_entry(*, id, behavior_type, musical_function, compatibility,
                essential_properties, adaptable_properties, constraints,
                source_abstraction, validation_evidence, provenance,
                generalization_notes, must_not_copy, context_required,
                entry_version=ENTRY_VERSION) -> dict:
    """Assemble a library entry from abstracted evidence only."""
    return {
        "id": id,
        "version": entry_version,
        "library_version": LIBRARY_VERSION,
        "schema_version": SCHEMA_VERSION,
        "instrument": "drums",
        "behavior_type": behavior_type,
        "musical_function": musical_function,
        "compatibility": compatibility,
        "essential_properties": essential_properties,
        "adaptable_properties": adaptable_properties,
        "constraints": constraints,
        "identity_policy": {
            "may_override_required_landmark": False,
            "precedence": "HIGH_REQUIRED_EAB_LANDMARK_OVER_GENERIC",
            "on_conflict": "REJECT_CANDIDATE",
        },
        "provenance": provenance,
        "source_abstraction": source_abstraction,
        "validation_evidence": validation_evidence,
        "generalization_notes": generalization_notes,
        "context_required": context_required,
        "must_not_copy": must_not_copy,
        "curation_status": "APPROVED",
        "curation_policy": "deterministic: ELIGIBLE + VALID provenance "
                           "+ VALID schema + explicit approval",
    }


def provenance_chain(*, source_detail, abstraction_detail,
                     generalization_detail, curation_detail,
                     source_artifacts) -> list:
    """SOURCE EVIDENCE -> ABSTRACTION -> GENERALIZATION -> CURATION.

    Generalized behaviour is never labelled OBSERVED.
    """
    return [
        {"stage": "SOURCE_EVIDENCE", "epistemic": "OBSERVED",
         "detail": source_detail, "artifacts": source_artifacts},
        {"stage": "ABSTRACTION", "epistemic": "DERIVED",
         "detail": abstraction_detail, "artifacts": source_artifacts},
        {"stage": "GENERALIZATION", "epistemic": "GENERALIZED",
         "detail": generalization_detail, "artifacts": []},
        {"stage": "CURATION", "epistemic": "CURATED",
         "detail": curation_detail, "artifacts": []},
    ]


# -------------------------------------------------------------- registry

def build_registry(entries, library_version=LIBRARY_VERSION) -> dict:
    """Canonical source of active entries. Deterministic ordering."""
    active = sorted((e for e in entries
                     if e.get("curation_status") == "APPROVED"),
                    key=lambda e: e[REGISTRY_ORDER_KEY])
    return {
        "library_version": library_version,
        "schema_version": SCHEMA_VERSION,
        "instrument": "drums",
        "ordering": "ascending by id; registry order never affects MATCH",
        "entry_count": len(active),
        "entries": [
            {"id": e["id"], "version": e["version"],
             "behavior_type": e["behavior_type"],
             "musical_function": e["musical_function"],
             "curation_status": e["curation_status"],
             "content_hash": content_hash(e)}
            for e in active],
    }


def validate_registry(registry: dict, entries=None) -> list:
    issues = []
    if not isinstance(registry, dict):
        return ["registry must be an object"]
    for key in ("library_version", "entry_count", "entries"):
        if key not in registry:
            issues.append(f"registry missing {key}")
    if issues:
        return issues
    if registry["entry_count"] != len(registry["entries"]):
        issues.append("entry_count disagrees with entries")
    ids = [e["id"] for e in registry["entries"]]
    if ids != sorted(ids):
        issues.append("registry entries are not in deterministic id order")
    if len(set(ids)) != len(ids):
        issues.append("duplicate entry id in registry")
    by_id = {e["id"]: e for e in (entries or [])}
    for row in registry["entries"]:
        for key in ("version", "behavior_type", "curation_status",
                    "content_hash"):
            if key not in row:
                issues.append(f"registry row {row.get('id')} missing {key}")
        entry = by_id.get(row["id"])
        if entry is not None:
            if content_hash(entry) != row["content_hash"]:
                issues.append(f"content hash mismatch for {row['id']}")
            if row["version"] != entry["version"]:
                issues.append(f"version mismatch for {row['id']}")
    return issues


# ---------------------------------------------------------------- reader

class LibraryReader:
    """Minimal, deterministic, symbolic reader. No retrieval machinery."""

    def __init__(self, root: Path, registry: dict = None, entries=None):
        self.root = Path(root)
        self.registry = registry if registry is not None else \
            json.loads((self.root / "registry.json").read_text(encoding="utf-8"))
        if entries is None:
            entries = []
            for row in self.registry["entries"]:
                for candidate in sorted(self.root.rglob("*.json")):
                    data = json.loads(candidate.read_text(encoding="utf-8"))
                    if isinstance(data, dict) and data.get("id") == row["id"]:
                        entries.append(data)
                        break
        self.entries = list(entries)

    @classmethod
    def from_disk(cls, root: Path):
        root = Path(root)
        if not root.is_dir():
            raise FileNotFoundError(f"library root not found: {root}")
        registry = json.loads((root / "registry.json").read_text(encoding="utf-8"))
        return cls(root, registry)

    def state(self) -> str:
        return "EMPTY" if not self.entries else "POPULATED"

    def version(self) -> str:
        return self.registry["library_version"]

    def validate(self) -> list:
        issues = validate_registry(self.registry, self.entries)
        for e in self.entries:
            for issue in validate_entry(e):
                issues.append(f"{e.get('id')}: {issue}")
        return issues

    def eligible(self) -> list:
        """Only entries that are approved and structurally valid."""
        out = []
        for e in self.entries:
            if e.get("curation_status") != "APPROVED":
                continue
            if validate_entry(e):
                continue
            out.append(e)
        return sorted(out, key=lambda e: e["id"])

    def by_id(self, entry_id: str):
        for e in self.entries:
            if e["id"] == entry_id:
                return e
        return None


# -------------------------------------------------------- match evaluation

def _ordered(value, reference):
    """Categorical/ordered compatibility without invented numeric thresholds."""
    if value is None or reference is None:
        return True
    if isinstance(value, list):
        return reference in value
    if isinstance(reference, list):
        return value in reference
    return value == reference


def _in_range(value, rng) -> bool:
    if value is None or rng is None:
        return True
    try:
        return float(rng[0]) <= float(value) <= float(rng[1])
    except (TypeError, ValueError, IndexError):
        return True


def evaluate_compatibility(entry: dict, view: dict, need) -> dict:
    """Evaluate every dimension separately. No single similarity score."""
    comp = entry["compatibility"]
    ctx = need.context
    arr = need.arrangement
    dims = {
        "METER_COMPATIBILITY": _ordered(ctx.get("meter"), comp.get("meter")),
        "SUBDIVISION_COMPATIBILITY": _ordered(ctx.get("subdivision"),
                                              comp.get("subdivision")),
        "FEEL_COMPATIBILITY": _ordered(ctx.get("feel"), comp.get("feel")),
        "ROLE_COMPATIBILITY": _ordered(need.target.get("role"),
                                       comp.get("roles")),
        "SECTION_COMPATIBILITY": _ordered(
            (need.identity.get("structural_requirements") or [None])[0],
            comp.get("section_types")),
        "ENERGY_COMPATIBILITY": _in_range(ctx.get("energy"),
                                          comp.get("energy_range")),
        "DENSITY_COMPATIBILITY": _in_range(
            arr.get("density") if arr.get("density") is not None
            else ctx.get("density"), comp.get("density_range")),
        "PHRASE_POSITION_COMPATIBILITY": _ordered(ctx.get("phrase_position"),
                                                  comp.get("phrase_positions")),
    }
    ident = {
        "LANDMARK_COMPATIBILITY": not _conflicts_landmarks(entry, need),
        "IDENTITY_COMPATIBILITY": not _violates_identity(entry, need),
    }
    return {"dimensions": dims, "identity": ident,
            "all_compatible": all(dims.values()),
            "identity_ok": all(ident.values())}


def _conflicts_landmarks(entry: dict, need) -> bool:
    """A library pattern may never override a required landmark."""
    required = {lm.get("type") for lm in need.identity.get("landmarks", [])
                if lm.get("importance") == "REQUIRED"}
    if not required:
        return False
    # A required rest is realized by silence. No behaviour entry can stand in
    # for it, so every such candidate is in conflict.
    if required & {"break", "stop"}:
        return True
    # A behavioural candidate that encodes a specific structural behaviour can
    # only be adapted when the need does not demand a different one.
    conflicting = required & set(DISQUALIFYING_LANDMARKS)
    if conflicting and entry["behavior_type"] in ("GROOVE_FAMILY", "VARIATION"):
        declared = set(entry.get("context_required", {}).get(
            "landmark_expectations", []) or [])
        return bool(conflicting & declared)
    return False


def _violates_identity(entry: dict, need) -> bool:
    policy = entry.get("identity_policy") or {}
    if policy.get("may_override_required_landmark") is not False:
        return True
    required = set(need.identity.get("required_behaviors") or [])
    if required:
        # The need may not demand a behaviour the entry forbids structurally.
        forbidden = set(entry.get("constraints", {}).get(
            "forbids_required_behaviors", []) or [])
        if required & forbidden:
            return True
    # A behaviour entry can never carry a required rest or a stop: those are
    # realized by silence, not by a reusable behaviour.
    landmarks = {lm.get("type") for lm in need.identity.get("landmarks", [])
                 if lm.get("importance") == "REQUIRED"}
    if landmarks & {"break", "stop"}:
        return True
    return False


def classify_compatibility(entry: dict, view: dict, need) -> dict:
    """FULL_MATCH / PARTIAL_MATCH / INCOMPATIBLE, by explicit constraints.

    Never a similarity score. Structural dimensions (meter, subdivision, feel,
    role) are ESSENTIAL: a mismatch there cannot be adapted away, so the
    candidate is INCOMPATIBLE. Contextual dimensions (energy, density,
    section, phrase position) may be satisfiable by Specialist inference, so a
    mismatch there leaves the candidate PARTIAL at worst.
    """
    ev = evaluate_compatibility(entry, view, need)
    dims, identity = ev["dimensions"], ev["identity"]
    structural = {k: dims[k] for k in
                  ("METER_COMPATIBILITY", "SUBDIVISION_COMPATIBILITY",
                   "FEEL_COMPATIBILITY", "ROLE_COMPATIBILITY")}
    contextual = {k: dims[k] for k in
                  ("SECTION_COMPATIBILITY", "ENERGY_COMPATIBILITY",
                   "DENSITY_COMPATIBILITY", "PHRASE_POSITION_COMPATIBILITY")}
    failed_structural = sorted(k for k, v in structural.items() if not v)
    failed_contextual = sorted(k for k, v in contextual.items() if not v)
    failed_identity = sorted(k for k, v in identity.items() if not v)

    if failed_structural or failed_identity:
        classification = "INCOMPATIBLE"
    elif not failed_contextual:
        classification = "FULL_MATCH"
    else:
        classification = "PARTIAL_MATCH"
    return {"entry_id": entry["id"], "behavior_type": entry["behavior_type"],
            "classification": classification,
            "structural": structural, "contextual": contextual,
            "identity": identity,
            "failed_structural": failed_structural,
            "failed_contextual": failed_contextual,
            "failed_identity": failed_identity,
            "essential_properties": entry.get("essential_properties", []),
            "adaptable_properties": entry.get("adaptable_properties", []),
            "policy": "structural mismatch cannot be adapted; contextual "
                      "mismatch may be resolved by Specialist inference"}


def rank_candidates(entries, view, need) -> list:
    """Deterministic selection. Ties broken explicitly, never by input order."""
    scored = []
    for e in entries:
        ev = evaluate_compatibility(e, view, need)
        if not (ev["all_compatible"] and ev["identity_ok"]):
            scored.append((e, ev, None))
            continue
        # Specificity: narrower compatible entries are preferred, then id.
        comp = e["compatibility"]
        breadth = sum(len(comp.get(k) or []) for k in
                      ("meter", "subdivision", "feel", "roles",
                       "section_types", "phrase_positions"))
        scored.append((e, ev, (-breadth, e["id"])))
    eligible = [t for t in scored if t[2] is not None]
    rejected = [t for t in scored if t[2] is None]
    eligible.sort(key=lambda t: t[2])
    ordered = [{"entry": e, "evaluation": ev, "rank_key": list(key)}
               for e, ev, key in eligible]
    # Selection is explicit: the first ranked candidate wins. Ties were already
    # broken deterministically by the rank key, never by input order.
    if ordered:
        ordered[0]["selected"] = True
    for row in ordered[1:]:
        row["selected"] = False
    return ordered, \
           [{"entry": e, "evaluation": ev, "rejected": _reject_reason(ev)}
            for e, ev, _ in rejected]


def _reject_reason(ev: dict) -> list:
    reasons = [k for k, v in ev["dimensions"].items() if not v]
    reasons += [f"IDENTITY::{k}" for k, v in ev["identity"].items() if not v]
    return reasons


# ------------------------------------------------------- hybrid resolution

# Owners recorded per property. A property may only be claimed by one owner.
OWNER_LIBRARY = "LIBRARY"
OWNER_SPECIALIST = "SPECIALIST_INFERENCE"
OWNER_EAB = "EAB_LANDMARK"
OWNER_GENERATED = "GENERATED"

MAX_HYBRID_ENTRIES = 2

# Properties a Library entry may legitimately contribute. Anything outside this
# set is Specialist territory by construction.
LIBRARY_CONTRIBUTABLE = frozenset({
    "groove_family", "snare_behavior.backbeat", "hat_behavior.subdivision",
    "hat_behavior.continuity", "kick_behavior.anchor", "kick_behavior.density",
    "ghost_behavior", "snare_behavior.ghost_behavior", "variation_character",
})

# Requirements a Specialist must complete because no eligible Library entry
# covers them. PL-0.1 has no fill entries, so a required fill is always here.
SPECIALIST_REQUIREMENTS = ("fill_behavior", "transition_behavior",
                           "articulation_intent")


def build_hybrid_plan(*, primary, secondary, view, need, solution,
                      library_props, specialist_props, adaptations,
                      unresolved_before, rejected_contributions) -> dict:
    """Audit record of what came from the Library and what the Specialist added.

    Making the split explicit is the point: a HYBRID that cannot name both
    contributors is not a HYBRID.
    """
    entry = primary["entry"]
    return {
        "plan_version": "HYBRID-PLAN-0.1",
        "library_version": primary.get("library_version"),
        "candidate_entry": {"id": entry["id"], "version": entry["version"],
                            "behavior_type": entry["behavior_type"],
                            "reference": f"LIBRARY:{entry['id']}@{entry['version']}",
                            "classification": primary["classification"]},
        "secondary_entry": None if not secondary else {
            "id": secondary["entry"]["id"],
            "version": secondary["entry"]["version"],
            "behavior_type": secondary["entry"]["behavior_type"],
            "reference": f"LIBRARY:{secondary['entry']['id']}"
                         f"@{secondary['entry']['version']}",
            "classification": secondary["classification"]},
        "entries_used": 1 + (1 if secondary else 0),
        "max_entries_allowed": MAX_HYBRID_ENTRIES,
        "library_contributions": library_props,
        "specialist_contributions": specialist_props,
        "unresolved_requirements": unresolved_before,
        "resolved_requirements": SPECIALIST_REQUIREMENTS,
        "landmark_requirements": [
            {"type": lm.get("type"), "bar": lm.get("bar"),
             "importance": lm.get("importance")}
            for lm in need.identity.get("landmarks", [])
            if lm.get("importance") == "REQUIRED"],
        "identity_requirements": list(need.identity.get("required_behaviors") or []),
        "adaptations": adaptations,
        "rejected_contributions": rejected_contributions,
        "material_contribution": {
            "library": bool(library_props),
            "specialist": bool(specialist_props),
            "gate": "HYBRID requires BOTH a material Library contribution and a "
                    "material Specialist contribution"},
        "policy": "PL-0.1 is read-only in M2R.11; no entry is added or modified",
    }


def material_contribution_gate(plan: dict) -> bool:
    """HYBRID needs real work from both sides, or it is MATCH or GENERATE.

    Re-evaluated from the recorded contributions, never from the summary flag,
    so a plan cannot claim a contribution it does not list.
    """
    library = [p for p in (plan.get("library_contributions") or [])
               if p.get("source", "").startswith("LIBRARY:")]
    specialist = [p for p in (plan.get("specialist_contributions") or [])
                  if p.get("owner") == "SPECIALIST_INFERENCE"]
    return bool(library) and bool(specialist)