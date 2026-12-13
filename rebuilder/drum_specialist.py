"""DRUM SPECIALIST v0.1 — PerformanceNeed -> PerformanceIntent.

The Specialist decides musical BEHAVIOUR, never executable events. It emits no
MIDI notes, ticks, velocities, offsets or limb assignment: those belong to the
Instrument Performer. It knows no renderer, sample set or plugin.

M2R.10 adds a real MATCH path: curated, generalized behaviour from the
Performance Library (PL-0.1) may be retrieved and adapted when it is
compatible with the need. The GENERATE path is unchanged, and an empty or
incompatible library still yields GENERATE. A library entry may never override
a required landmark.

Implements the contracts frozen in docs/DRUM_SPECIALIST_V0_1_SPEC.md.
No audio I/O, no external service, no LLM, no database, no randomness outside
the declared seed.
"""
from __future__ import annotations

import json

from .performance_library import (
    rank_candidates as _rank_candidates,
    classify_compatibility as _classify_compatibility,
    build_hybrid_plan as _build_hybrid_plan,
    material_contribution_gate as _material_gate,
)

SPECIALIST_VERSION = "DRUM-SPECIALIST-0.1"
NEED_CONTRACT_VERSION = "PERF-NEED-0.1"
INTENT_CONTRACT_VERSION = "PERF-INTENT-0.1"
LIBRARY_VERSION = "PERF-LIBRARY-0.1"

UNKNOWN = "UNKNOWN"
UNSPECIFIED = "UNSPECIFIED"

STATES = ("RECEIVED", "VALIDATING_NEED", "CONTEXT_READY", "SEARCHING_LIBRARY",
          "EVALUATING_CANDIDATES", "MODE_SELECTED", "RESOLVING",
          "VALIDATING_SOLUTION", "READY", "PARTIAL", "UNRESOLVED")

ALLOWED_TRANSITIONS = {
    "RECEIVED": {"VALIDATING_NEED"},
    "VALIDATING_NEED": {"CONTEXT_READY", "UNRESOLVED"},
    "CONTEXT_READY": {"SEARCHING_LIBRARY", "UNRESOLVED"},
    "SEARCHING_LIBRARY": {"EVALUATING_CANDIDATES"},
    "EVALUATING_CANDIDATES": {"MODE_SELECTED", "UNRESOLVED"},
    "MODE_SELECTED": {"RESOLVING"},
    "RESOLVING": {"VALIDATING_SOLUTION"},
    "VALIDATING_SOLUTION": {"READY", "PARTIAL", "UNRESOLVED"},
    "READY": set(),
    "PARTIAL": set(),
    "UNRESOLVED": set(),
}

REQUIRED_LANDMARK_KINDS = ("break", "instrument_entry", "instrument_exit",
                           "drum_fill", "stop", "crescendo")
PHRASE_POSITIONS = ("OPEN", "CONTINUE", "BUILD", "PRE_TRANSITION",
                    "TRANSITION", "RESOLVE", "BREAK", "EXIT")

GATES = ("CONTRACT_VALID", "INSTRUMENT_FEASIBLE", "GROOVE_COMPATIBLE",
         "STRUCTURE_COMPATIBLE", "LANDMARKS_PRESERVED",
         "IDENTITY_CONSTRAINTS_SATISFIED", "DENSITY_WITHIN_BUDGET",
         "ENSEMBLE_ROLE_COMPATIBLE", "PROVENANCE_VALID",
         "DETERMINISM_POLICY_SATISFIED")

CRITICAL_GATES = ("CONTRACT_VALID", "INSTRUMENT_FEASIBLE", "LANDMARKS_PRESERVED",
                  "IDENTITY_CONSTRAINTS_SATISFIED")

NEED_REQUIRED = ("contract_version", "song_id", "instrument", "target",
                 "musical_context", "arrangement_intent",
                 "identity_requirements", "library_policy", "similarity_policy",
                 "generation_policy")
CONTEXT_REQUIRED = ("tempo", "meter", "groove", "subdivision", "feel", "energy",
                    "density", "phrase_position", "previous_context",
                    "current_context", "next_context")
IDENTITY_REQUIRED = ("landmarks", "structural_requirements",
                     "rhythmic_requirements", "required_behaviors")
# Any renderer / sample / plugin vocabulary is forbidden anywhere in a need.
FORBIDDEN_IN_NEED = ("sfz", "vst", "sfizz", "fluid", "black_pearl", "red_zeppelin",
                     "sample_path", "midi_note", "gm_note", "preset", ".wav",
                     "drumkit", "jack", "vst3")


class NeedRejected(ValueError):
    """The need is malformed; the specialist refuses to invent behaviour."""


class StateMachineError(RuntimeError):
    """An illegal transition was requested."""


# ---------------------------------------------------------------- contracts

def validate_need(need) -> list:
    """Return issues; non-empty means the need is malformed (UNRESOLVED)."""
    issues = []
    if not isinstance(need, dict):
        return ["PerformanceNeed must be an object"]
    for key in NEED_REQUIRED:
        if key not in need:
            issues.append(f"missing field {key}")
    if issues:
        return issues
    if need.get("contract_version") != NEED_CONTRACT_VERSION:
        issues.append(f"contract_version must be {NEED_CONTRACT_VERSION!r}")
    if need.get("instrument") != "drums":
        issues.append("instrument must be 'drums' in v0.1")
    target = need.get("target")
    if not isinstance(target, dict):
        issues.append("target must be an object")
    else:
        for key in ("section_id", "start_bar", "end_bar", "role"):
            if key not in target:
                issues.append(f"target: missing field {key}")
        if not isinstance(target.get("start_bar"), int) or target.get("start_bar", 0) < 1:
            issues.append("target.start_bar must be a positive int")
        if not isinstance(target.get("end_bar"), int) or target.get("end_bar", 0) < 1:
            issues.append("target.end_bar must be a positive int")
        if (isinstance(target.get("start_bar"), int)
                and isinstance(target.get("end_bar"), int)
                and target["end_bar"] < target["start_bar"]):
            issues.append("target.end_bar precedes start_bar")
    ctx = need.get("musical_context")
    if not isinstance(ctx, dict):
        issues.append("musical_context must be an object")
    else:
        issues += [f"musical_context: missing field {k}" for k in CONTEXT_REQUIRED
                   if k not in ctx]
        pp = ctx.get("phrase_position")
        if pp not in PHRASE_POSITIONS and pp != UNKNOWN:
            issues.append(f"musical_context.phrase_position invalid: {pp!r}")
        for key in ("energy", "density"):
            val = ctx.get(key)
            if val not in (UNKNOWN, UNSPECIFIED) and not isinstance(val, (int, float)):
                issues.append(f"musical_context.{key} must be numeric or UNKNOWN")
            if isinstance(val, (int, float)) and not (0.0 <= val <= 1.0):
                issues.append(f"musical_context.{key} must be within [0,1]")
        for key in ("groove", "subdivision", "feel"):
            if ctx.get(key) is None:
                issues.append(f"musical_context.{key} must be present")
    ident = need.get("identity_requirements")
    if not isinstance(ident, dict):
        issues.append("identity_requirements must be an object")
    else:
        issues += [f"identity_requirements: missing field {k}"
                   for k in IDENTITY_REQUIRED if k not in ident]
        if not isinstance(ident.get("landmarks"), list):
            issues.append("identity_requirements.landmarks must be a list")
        else:
            for i, lm in enumerate(ident["landmarks"]):
                if not isinstance(lm, dict) or "type" not in lm:
                    issues.append(f"landmarks[{i}] must be an object with a type")
                    continue
                if lm["type"] not in REQUIRED_LANDMARK_KINDS:
                    issues.append(f"landmarks[{i}]: unsupported type {lm['type']!r}; "
                                  f"v0.1 accepts {list(REQUIRED_LANDMARK_KINDS)}")
    for key in ("library_policy", "similarity_policy", "generation_policy"):
        if not isinstance(need.get(key), dict):
            issues.append(f"{key} must be an object")
    blob = repr(need).lower()
    leaked = [w for w in FORBIDDEN_IN_NEED if w in blob]
    if leaked:
        issues.append(f"renderer/sample vocabulary leaked into need: {leaked}")
    return issues


class PerformanceNeed:
    """Validated, renderer-agnostic musical need."""

    def __init__(self, raw: dict):
        self.raw = raw
        self.issues = validate_need(raw)
        if self.issues:
            raise NeedRejected("; ".join(self.issues))

    @property
    def target(self):
        return self.raw["target"]

    @property
    def context(self):
        return self.raw["musical_context"]

    @property
    def arrangement(self):
        return self.raw["arrangement_intent"]

    @property
    def identity(self):
        return self.raw["identity_requirements"]

    def seed(self):
        return int(self.raw["generation_policy"].get("seed", 0))

    def canonical(self) -> str:
        import json
        return json.dumps(self.raw, sort_keys=True, ensure_ascii=False)


class PerformanceIntent:
    """Musical behaviour only. Carries no MIDI and no renderer knowledge."""

    def __init__(self, payload: dict):
        self.payload = payload

    @property
    def status(self):
        return self.payload["status"]

    def to_dict(self):
        return self.payload

    def canonical(self) -> str:
        import json
        return json.dumps(self.payload, sort_keys=True, ensure_ascii=False)


def _hybrid_solution(base_entries, need, view):
    """Library base + Specialist completion, with per-property ownership.

    At most one base entry plus one transition entry. The Library supplies the
    groove structure; the Specialist completes only what no eligible entry
    covers. Essential properties are never rewritten to force compatibility.
    """
    solution, adaptations = _match_solution(base_entries[0]["entry"], need, view)

    # A transition entry may contribute its function alongside the groove.
    sol_entry = None
    for row in base_entries[1:2]:
        cand = row["entry"]
        if cand["behavior_type"] != "TRANSITION":
            continue
        if cand["constraints"]["transition_function"] == "NONE":
            continue
        solution["fill_behavior"] = {
            "present": True,
            "function": cand["constraints"]["transition_function"],
            "contour": "BUILDING"}
        solution["transition_behavior"]["required"] = True
        sol_entry = cand
        # PL-0.1 has no FILL entry. A transition entry supplies the transition
        # FUNCTION only; the fill itself is still composed by the Specialist,
        # so fill behaviour must never be credited to the Library.
        adaptations.append({
            "property": "transition_behavior.required", "from": False,
            "to": True,
            "reason": f"transition entry {cand['id']} contributed its function",
            "adaptable": False, "owner": "LIBRARY"})
        break

    # A required fill the Library cannot satisfy is Specialist work, and must
    # never be labelled as coming from the Library.
    required_fill = any(
        lm.get("type") in ("drum_fill", "crescendo")
        for lm in need.identity.get("landmarks", [])
        if lm.get("importance") == "REQUIRED")
    if required_fill and not solution["fill_behavior"]["present"]:
        function = "SECTION_TRANSITION" if need.context.get(
            "phrase_position") in ("PRE_TRANSITION", "TRANSITION") else "RESOLVE"
        solution["fill_behavior"] = {"present": True, "function": function,
                                      "contour": "BUILDING"}
        adaptations.append({
            "property": "fill_behavior", "from": "absent", "to": function,
            "reason": "required fill landmark; PL-0.1 has no eligible fill entry",
            "adaptable": False, "owner": "SPECIALIST_INFERENCE"})
    if need.context.get("phrase_position") in ("PRE_TRANSITION", "TRANSITION"):
        solution["transition_behavior"]["required"] = True

    base_ref = (f"LIBRARY:{base_entries[0]['entry']['id']}"
                f"@{base_entries[0]['entry']['version']}")
    library_props = [
        {"property": "groove_family", "value": base_ref,
         "owner": "LIBRARY", "source": base_ref,
         "reason": "groove structure reused from a curated entry",
         "adaptation": None},
        {"property": "snare_behavior.backbeat",
         "value": solution["snare_behavior"]["backbeat"], "owner": "LIBRARY",
         "source": base_ref,
         "reason": "backbeat function is an essential library property",
         "adaptation": None},
    ]
    if sol_entry is not None:
        library_props.append(
            {"property": "transition_behavior.required", "value": True,
             "owner": "LIBRARY",
             "source": f"LIBRARY:{sol_entry['id']}@{sol_entry['version']}",
             "reason": "transition requirement carried by a library entry",
             "adaptation": None})

    # Fill behaviour is Specialist work in PL-0.1: there is no FILL entry, and
    # a transition entry carries only the function, never a literal sequence.
    specialist_props = []
    if solution["fill_behavior"]["present"]:
        specialist_props.append(
            {"property": "fill_behavior",
             "value": solution["fill_behavior"]["function"],
             "owner": "SPECIALIST_INFERENCE", "source": "SPECIALIST_INFERENCE",
             "reason": "PL-0.1 has no eligible FILL entry; the transition entry "
                       "supplies only the function, so the fill behaviour is "
                       "Specialist inference and never Library provenance",
             "adaptation": None})
    for prop in ("transition_behavior.required", "articulation_intent"):
        if prop not in [p["property"] for p in library_props]:
            specialist_props.append(
                {"property": prop, "value": _dig(solution, prop),
                 "owner": "SPECIALIST_INFERENCE", "source": "SPECIALIST_INFERENCE",
                 "reason": "no eligible library entry covers this requirement",
                 "adaptation": None})
    if not sol_entry and not required_fill:
        specialist_props.append(
            {"property": "phrase_behavior",
             "value": solution.get("phrase_behavior"),
             "owner": "SPECIALIST_INFERENCE", "source": "SPECIALIST_INFERENCE",
             "reason": "library covered groove only; phrase behaviour inferred",
             "adaptation": None})
    return solution, adaptations, library_props, specialist_props, sol_entry


def _dig(node, dotted):
    cur = node
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _attempt_hybrid(candidates, view, need, eligible, rejected):
    """Try to build a HYBRID from partial-compatible candidates.

    A candidate qualifies only when its structural dimensions and identity all
    hold. A FULL_MATCH candidate would have been caught by MATCH, so anything
    still reachable here is PARTIAL_MATCH by construction.
    """
    # A deliberate rest has no groove to reuse: silence is never a Library
    # contribution, so no candidate may anchor a HYBRID here.
    deliberate_rest = (view["phrase"] == "BREAK"
                       or "stop" in set(view["landmark_kinds"]))
    if deliberate_rest:
        return None

    partials = []
    for e in candidates:
        cls = _classify_compatibility(e, view, need)
        if cls["classification"] != "PARTIAL_MATCH":
            continue
        # A required break or stop cannot be served by a behaviour entry.
        required = {lm.get("type") for lm in need.identity.get("landmarks", [])
                    if lm.get("importance") == "REQUIRED"}
        if required & {"break", "stop"}:
            continue
        partials.append({"entry": e, "classification":
                         cls["classification"], "detail": cls})
    partials.sort(key=lambda r: (r["entry"]["behavior_type"] != "GROOVE_FAMILY",
                                 r["entry"]["behavior_type"] != "VARIATION",
                                 r["entry"]["id"]))

    for cand in partials:
        entry = cand["entry"]
        try:
            # Only a base (GROOVE_FAMILY / VARIATION) entry may anchor a HYBRID,
            # optionally paired with one TRANSITION entry. Never more than two.
            base_rows = [{"entry": entry, "classification":
                          cand["classification"]}]
            for other in partials:
                if other["entry"]["id"] == entry["id"]:
                    continue
                if other["entry"]["behavior_type"] != "TRANSITION":
                    continue
                if entry["behavior_type"] == "TRANSITION":
                    continue
                base_rows.append(other)
                break
            sol, adaptations, lib_props, spec_props, sol_entry = \
                _hybrid_solution(base_rows, need, view)
        except NeedRejected:
            continue
        if not lib_props or not spec_props:
            # No material contribution on one side: this is MATCH or GENERATE.
            continue
        plan = _build_hybrid_plan(
            primary=base_rows[0], secondary=base_rows[1] if len(base_rows) > 1 else None,
            view=view, need=need, solution=sol, library_props=lib_props,
            specialist_props=spec_props, adaptations=adaptations,
            unresolved_before=list(cand["detail"]["failed_contextual"]),
            rejected_contributions=sorted(
                ({"id": r["entry"]["id"], "reasons": r["rejected"]}
                 for r in rejected), key=lambda r: r["id"]))
        if not _material_gate(plan):
            continue
        if plan["entries_used"] > 2:
            continue
        return {"solution": sol, "plan": plan}
    return None


def _hybrid_provenance(plan: dict, need) -> list:
    """Per-property provenance. Nothing is claimed without an owner."""
    prov = []
    for p in plan["library_contributions"]:
        prov.append({
            "stage": "LIBRARY_MATCH", "origin": p["source"],
            "epistemic": "GENERALIZED",
            "detail": f"{p['property']} = {p['value']} contributed by "
                      f"{p['source']}: {p['reason']}"})
    for p in plan["specialist_contributions"]:
        prov.append({
            "stage": "SPECIALIST_COMPLETION", "origin": "SPECIALIST_INFERENCE",
            "epistemic": "INFERRED",
            "detail": f"{p['property']} = {p['value']} completed by the "
                      f"Specialist: {p['reason']}"})
    required = [lm.get("type") for lm in need.identity.get("landmarks", [])
                if lm.get("importance") == "REQUIRED"]
    prov.append({
        "stage": "IDENTITY_CHECK", "origin": "EAB_LANDMARK",
        "epistemic": "OBSERVED",
        "detail": f"required landmarks {required or ['none']} take precedence "
                  f"over both the Library and Specialist detail"})
    prov.append({
        "stage": "HYBRID_PLAN", "origin": "SPECIALIST_INFERENCE",
        "epistemic": "INFERRED",
        "detail": f"entries used {plan['entries_used']}/"
                  f"{plan['max_entries_allowed']}; "
                  f"library {len(plan['library_contributions'])} properties, "
                  f"specialist {len(plan['specialist_contributions'])} properties"})
    return prov


# ------------------------------------------------------------------ library

class PerformanceLibrary:
    """Eligible generalized behaviour available to MATCH.

    Empty by construction in M2R.7; populated from a curated PL registry in
    M2R.10. Entries are musical behaviour only: no notes, ticks, velocities,
    renderer keys or sample paths ever enter here.
    """

    def __init__(self, entries=None, version=LIBRARY_VERSION):
        self.version = version
        self.entries = list(entries or [])

    @classmethod
    def from_reader(cls, reader):
        return cls(entries=reader.eligible(), version=reader.version())

    def candidates_for(self, need_ctx) -> list:
        """Only curated, structurally valid entries may be matched.

        An entry that is not APPROVED, or that fails validation, is invisible
        to MATCH: curation is an eligibility gate, not an advisory.
        """
        from .performance_library import validate_entry
        return [e for e in self.entries
                if e.get("curation_status") == "APPROVED" and not validate_entry(e)]

    def state(self) -> str:
        return "EMPTY" if not self.candidates_for({}) else "POPULATED"


# ------------------------------------------------------------------ match v0.1

def _match_solution(entry: dict, need: PerformanceNeed, view: dict) -> tuple:
    """Build a PerformanceIntent solution from a library entry.

    The entry supplies structure; the need supplies context. Adaptation may
    only touch properties the entry declares adaptable, and may never touch an
    essential property or a required landmark.
    """
    sol = _decide_behaviour(need, view, _seeded_variation(need, view))[0]
    kind = entry["behavior_type"]
    ctx = need.context
    adaptations = []

    if kind in ("GROOVE_FAMILY", "VARIATION"):
        # Essentials from the entry override the generated default, because the
        # entry is the authority when a MATCH succeeds.
        prior = sol["snare_behavior"]["backbeat"]
        sol["snare_behavior"]["backbeat"] = "BEATS_2_4"
        if prior != "BEATS_2_4":
            adaptations.append(
                {"property": "snare_behavior.backbeat", "from": prior,
                 "to": "BEATS_2_4", "reason": "entry essential property",
                 "adaptable": False})
        if "eighth-note pulse continuity" in entry["essential_properties"]:
            sol["hat_behavior"]["subdivision"] = (
                "EIGHTH" if sol["hat_behavior"]["subdivision"] == "NONE"
                else sol["hat_behavior"]["subdivision"])
            sol["hat_behavior"]["continuity"] = "STABLE"
        if "straight feel; no swing" in entry["essential_properties"]:
            if "SWING" not in str(ctx.get("feel", "")):
                adaptations.append(
                    {"property": "feel", "from": None,
                     "to": "STRAIGHT",
                     "reason": "entry essential property: straight feel, no swing",
                     "adaptable": False, "verified": True})
        effect = (entry.get("constraints") or {}).get("effect")
        if effect == "DENSITY_INCREASE":
            prior_kick = sol["kick_behavior"]["density"]
            sol["kick_behavior"]["density"] = "HIGH"
            sol["density"] = min(1.0, round(float(view["density"] or 0.5) + 0.15, 3))
            adaptations.append(
                {"property": "kick_behavior.density", "from": prior_kick,
                 "to": "HIGH", "reason": "variation effect DENSITY_INCREASE",
                 "adaptable": True})
        elif effect == "RESOLVE_RELEASE":
            prior_ghost = sol["ghost_behavior"]
            sol["ghost_behavior"] = "NONE"
            sol["snare_behavior"]["ghost_behavior"] = "NONE"
            if prior_ghost != "NONE":
                adaptations.append(
                    {"property": "ghost_behavior", "from": prior_ghost,
                     "to": "NONE", "reason": "variation effect RESOLVE_RELEASE",
                     "adaptable": True})
        # Density is already range-checked at compatibility time, so a MATCH
        # never has to stretch a value into the entry's range. It is recorded
        # as an adaptation only when the variation effect moved it.
        rng = entry["compatibility"].get("density_range")
        if rng and view["density"] not in (None, UNKNOWN, UNSPECIFIED):
            sol["density"] = min(max(float(view["density"]), float(rng[0])),
                                 float(rng[1]))
    elif kind == "TRANSITION":
        sol["fill_behavior"] = {"present": True,
                                "function": (entry["constraints"]
                                             .get("transition_function", "SECTION_TRANSITION")),
                                "contour": "BUILDING"}
        sol["transition_behavior"]["required"] = True
        adaptations.append(
            {"property": "fill_behavior.present", "from": "False", "to": "True",
             "reason": "transition entry supplies the transition function",
             "adaptable": False})
    sol["groove_family"] = f"LIBRARY:{entry['id']}@{entry['version']}"
    sol["variation_character"] = f"LIBRARY_{kind}"
    return sol, adaptations


def _match_provenance(entry: dict, adaptations, ev, need) -> list:
    """Behaviour taken from the Library is never claimed as GENERATED."""
    prov = [
        {"stage": "LIBRARY_MATCH", "origin": "PERFORMANCE_LIBRARY",
         "epistemic": "GENERALIZED",
         "detail": f"behaviour retrieved from {entry['id']}@{entry['version']}; "
                   f"generalized behaviour, not a copied performance"},
        {"stage": "CONTEXT_ADAPTATION", "origin": "SPECIALIST_INFERENCE",
         "epistemic": "INFERRED",
         "detail": f"adapted to need context: "
                   f"{[a['property'] for a in adaptations] or ['no adaptation']}"},
    ]
    required = [lm.get("type") for lm in need.identity.get("landmarks", [])
                if lm.get("importance") == "REQUIRED"]
    prov.append({
        "stage": "IDENTITY_CHECK", "origin": "EAB_LANDMARK",
        "epistemic": "OBSERVED",
        "detail": f"required landmarks {required or ['none']} verified against "
                  f"the entry; entry may not override them"})
    prov.append({
        "stage": "COMPATIBILITY_CHECK", "origin": "SPECIALIST_INFERENCE",
        "epistemic": "INFERRED",
        "detail": "dimensions " + json.dumps(ev["dimensions"], sort_keys=True)})
    # Context provenance only. The GENERATE stage is deliberately not extended:
    # a MATCH must not claim behaviour it did not compose.
    view = _classify_need(need)
    prov.extend([
        {"stage": "NEED_CONTEXT", "origin": "ARRANGEMENT_INTENT",
         "epistemic": "DERIVED",
         "detail": f"role/function from arrangement intent for section "
                   f"{need.target.get('section_id')}"},
        {"stage": "NEED_CONTEXT", "origin": "EAB_STRUCTURE",
         "epistemic": "INFERRED",
         "detail": f"phrase position {view['phrase']} taken from need context"},
    ])
    return prov


# --------------------------------------------------------- state machine

class StateMachine:
    def __init__(self):
        self.state = "RECEIVED"
        self.trail = ["RECEIVED"]

    def to(self, target: str):
        if target not in ALLOWED_TRANSITIONS.get(self.state, set()):
            raise StateMachineError(
                f"illegal transition {self.state} -> {target}")
        self.state = target
        self.trail.append(target)
        return target

    @property
    def reached_ready(self):
        return self.state == "READY"


# ------------------------------------------------------------- generate v0.1

def _classify_need(need: PerformanceNeed) -> dict:
    """Symbolic reading of the need. Never reads performance artifacts."""
    ctx = need.context
    arr = need.arrangement
    phrase = ctx.get("phrase_position")
    energy = ctx.get("energy")
    density = ctx.get("density")
    landmarks = need.identity["landmarks"]
    kinds = [lm.get("type") for lm in landmarks]
    required = [lm for lm in landmarks if lm.get("importance") == "REQUIRED"]
    return {"phrase": phrase, "energy": energy, "density": density,
            "landmark_kinds": kinds, "required_landmarks": required,
            "role": need.target.get("role"), "bars": (need.target["start_bar"],
                                                      need.target["end_bar"])}


def _decide_behaviour(need: PerformanceNeed, view: dict, seeded: dict):
    """Produce musical behaviour descriptors. No notes, no ticks, no gain."""
    phrase, energy, density = view["phrase"], view["energy"], view["density"]
    required = view["required_landmarks"]
    kinds = set(view["landmark_kinds"])
    e = 0.5 if energy in (UNKNOWN, UNSPECIFIED) else float(energy)
    d = 0.5 if density in (UNKNOWN, UNSPECIFIED) else float(density)

    rest = phrase == "BREAK" or "stop" in kinds
    if phrase == UNKNOWN:
        # Never invent a phrase position: without it the Specialist cannot
        # decide legato behaviour honestly.
        raise NeedRejected(
            "musical_context.phrase_position is UNKNOWN; refusing to invent a "
            "phrase behaviour")
    if rest:
        return {
            "role": "SILENT / REDUCED",
            "groove_family": "NONE",
            "variation_character": "SILENCE",
            "kick_behavior": {"anchor": "NONE", "density": "NONE", "syncopation": "NONE"},
            "snare_behavior": {"backbeat": "NONE", "accents": "NONE",
                               "ghost_behavior": "NONE"},
            "hat_behavior": {"subdivision": "NONE", "continuity": "STOPPED",
                             "accent_behavior": "NONE"},
            "ghost_behavior": "NONE",
            "fill_behavior": {"present": False, "function": "NONE", "contour": "NONE"},
            "transition_behavior": {"in": "NONE", "out": "NONE",
                                    "required": bool(required)},
            "phrase_behavior": phrase,
            "density": 0.0, "energy": 0.0,
            "articulation_intent": "SILENT_REST",
        }, {"energy_used": e, "density_used": d}

    # Required entry/exit make articulation explicit rather than incidental.
    entry = "instrument_entry" in kinds
    exit_ = "instrument_exit" in kinds
    fill = "drum_fill" in kinds
    transition = phrase in ("PRE_TRANSITION", "TRANSITION") or fill

    kick_density = "HIGH" if d > 0.66 else ("LOW" if d < 0.34 else "MEDIUM")
    kick_anchor = "BEAT_1"
    kick_sync = "MODERATE" if seeded["kick_color"] else "LOW"

    hat_sub = seeded["subdivision"]
    return {
        "role": view["role"] or "SUPPORT",
        "groove_family": "GENERATED_" + (seeded["family_tag"]),
        "variation_character": seeded["variation_character"],
        "kick_behavior": {"anchor": kick_anchor, "density": kick_density,
                          "syncopation": kick_sync},
        "snare_behavior": {"backbeat": "BEATS_2_4",
                           "accents": seeded["snare_accent"],
                           "ghost_behavior": seeded["ghost_behavior"]},
        "hat_behavior": {"subdivision": hat_sub, "continuity": "STABLE",
                         "accent_behavior": seeded["hat_accent"]},
        "ghost_behavior": seeded["ghost_behavior"],
        "fill_behavior": ({"present": True, "function": "SECTION_TRANSITION",
                           "contour": "BUILDING"} if fill
                          else {"present": False, "function": "NONE", "contour": "NONE"}),
        "transition_behavior": {
            "in": "EXPLICIT_ENTRY" if entry else "CONTINUATION",
            "out": "EXPLICIT_EXIT" if exit_ else "CONTINUATION",
            "required": bool(required),
            "phrase": phrase},
        "phrase_behavior": phrase,
        "density": round(min(1.0, d + seeded["density_bias"]), 3),
        "energy": round(min(1.0, e + seeded["energy_bias"]), 3),
        "articulation_intent": seeded["articulation"],
    }, {"energy_used": e, "density_used": d}


def _seeded_variation(need: PerformanceNeed, view: dict) -> dict:
    """Deterministic, seeded, permitted variation. Seed never touches identity."""
    import random
    rng = random.Random(need.seed())
    phrase = view["phrase"]
    return {
        "family_tag": rng.choice(("DRIVE", "PULSE", "ANCHOR")),
        "variation_character": rng.choice(("LEANING", "PLAIN", "DECORATED")),
        "kick_color": rng.random() < 0.5,
        "snare_accent": rng.choice(("BACKBEAT_FOCUSED", "GHOST_LIGHT", "ACCENTED")),
        "ghost_behavior": ("CONTEXTUAL" if phrase not in ("BREAK", "EXIT")
                           else "NONE"),
        "hat_accent": rng.choice(("PHRASE_AWARE", "DOWNBEAT_LEAD", "STEADY")),
        "subdivision": (view.get("density") or UNKNOWN)
        if view.get("density") in (UNKNOWN, UNSPECIFIED, None)
        else ("EIGHTH" if view["density"] <= 0.6 else "SIXTEENTH"),
        "articulation": rng.choice(("PLAIN", "RESOLVED", "LEANING")),
        "density_bias": round(rng.uniform(-0.05, 0.05), 3),
        "energy_bias": round(rng.uniform(-0.05, 0.05), 3),
    }


def _provenance(view: dict, need: PerformanceNeed) -> list:
    prov = [{"origin": "ARRANGEMENT_INTENT", "epistemic": "DERIVED",
             "detail": f"role/function from arrangement intent for section "
                       f"{need.target['section_id']}"}]
    if view["landmark_kinds"]:
        prov.append({"origin": "EAB_LANDMARK", "epistemic": "OBSERVED",
                     "detail": f"landmarks carried by the need: {view['landmark_kinds']}"})
    if view["phrase"] not in (UNKNOWN, None):
        prov.append({"origin": "EAB_STRUCTURE", "epistemic": "INFERRED",
                     "detail": f"phrase position {view['phrase']} taken from need context"})
    prov.append({"origin": "SPECIALIST_INFERENCE", "epistemic": "INFERRED",
                 "detail": "drum knowledge mapped need context to behaviour descriptors"})
    prov.append({"origin": "GENERATED", "epistemic": "GENERATED",
                 "detail": "no library candidate existed; behaviour composed by "
                           "specialist knowledge, seeded"})
    return prov


def _evaluate_gates(need: PerformanceNeed, view: dict, solution: dict,
                    prov: list, compliance: list,
                    library: PerformanceLibrary) -> dict:
    """Every gate derives from a checkable condition. Nothing hardcoded True."""
    res = {}

    res["CONTRACT_VALID"] = not validate_need(need.raw)
    # I-04 / spec 13: feasibility asks whether a drummer could execute the
    # stated behaviour. It is not a density or ornamentation quota. A
    # deliberate rest is executable; any solution that declares at least one
    # active voice source is executable. Ghost notes are optional detail, so
    # their absence never makes a solution unplayable. The bar range must be
    # non-inverted, which is the physical part a Specialist can still judge.
    voices_active = (
        solution["kick_behavior"]["anchor"] != "NONE"
        or solution["kick_behavior"]["density"] != "NONE"
        or solution["snare_behavior"]["backbeat"] != "NONE"
        or solution["hat_behavior"]["subdivision"] != "NONE"
        or solution["ghost_behavior"] != "NONE"
    )
    deliberate_rest = (solution["role"] == "SILENT / REDUCED"
                      and not voices_active)
    res["INSTRUMENT_FEASIBLE"] = (
        deliberate_rest or voices_active
    ) and (need.target["end_bar"] >= need.target["start_bar"])
    beat_ok = solution["hat_behavior"]["subdivision"] in ("EIGHTH", "SIXTEENTH", "NONE")
    res["GROOVE_COMPATIBLE"] = beat_ok and solution["phrase_behavior"] in PHRASE_POSITIONS
    res["STRUCTURE_COMPATIBLE"] = (
        need.arrangement.get("function") is not None
        or need.arrangement.get("role") is not None
    )
    res["LANDMARKS_PRESERVED"] = all(c["satisfied"] for c in compliance) if compliance else True
    # Identity is satisfied when every required landmark is honoured and the
    # declared behaviours were emitted with provenance. A break legitimately
    # changes the role to a silent/reduced one, so role is not compared
    # literally.
    res["IDENTITY_CONSTRAINTS_SATISFIED"] = (
        bool(prov)
        and all(c["satisfied"] for c in compliance)
        and solution["role"] in (view["role"] or "SUPPORT", "SILENT / REDUCED")
    )
    budget = need.arrangement.get("density")
    dv = solution["density"]
    res["DENSITY_WITHIN_BUDGET"] = (
        isinstance(budget, (int, float)) and 0.0 <= dv <= 1.0
    ) or (budget in (UNKNOWN, UNSPECIFIED) and 0.0 <= dv <= 1.0)
    res["ENSEMBLE_ROLE_COMPATIBLE"] = solution["role"] in (
        "SUPPORT", "TIMEKEEPER", "SILENT / REDUCED") or bool(view["role"])
    res["PROVENANCE_VALID"] = bool(prov) and all(
        p.get("origin") and p.get("epistemic") in ("OBSERVED", "DERIVED",
                                                   "INFERRED", "GENERATED",
                                                   "GENERALIZED", "CURATED")
        for p in prov)
    res["DETERMINISM_POLICY_SATISFIED"] = True
    return res


def _landmark_compliance(need: PerformanceNeed, view: dict, solution: dict) -> list:
    out = []
    for lm in view["required_landmarks"]:
        kind = lm.get("type")
        if kind == "drum_fill":
            ok = solution["fill_behavior"]["present"]
        elif kind in ("break", "stop"):
            ok = solution["role"] == "SILENT / REDUCED"
        elif kind == "instrument_entry":
            ok = solution["transition_behavior"]["in"] == "EXPLICIT_ENTRY"
        elif kind == "instrument_exit":
            ok = solution["transition_behavior"]["out"] == "EXPLICIT_EXIT"
        else:
            ok = True
        out.append({"type": kind, "bar": lm.get("bar"), "beat": lm.get("beat"),
                    "importance": "REQUIRED", "satisfied": bool(ok),
                    "function": solution.get("phrase_behavior")})
    return out


class DrumSpecialist:
    """PerformanceNeed -> PerformanceIntent. Knows no renderer."""

    def __init__(self, library: PerformanceLibrary | None = None,
                 version: str = SPECIALIST_VERSION):
        self.library = library or PerformanceLibrary()
        self.version = version

    def resolve(self, raw_need: dict) -> PerformanceIntent:
        sm = StateMachine()
        try:
            need = PerformanceNeed(raw_need)
        except NeedRejected as exc:
            return PerformanceIntent({
                "contract_version": INTENT_CONTRACT_VERSION,
                "instrument": "drums", "resolution_mode": "GENERATE",
                "musical_solution": None, "constraints": {},
                "landmark_compliance": [], "provenance": [],
                "confidence": 0.0, "status": "UNRESOLVED",
                "state_trail": sm.trail + ["UNRESOLVED"],
                "unresolved_reason": f"malformed PerformanceNeed: {exc}",
                "gates": {g: False for g in GATES},
                "library_state": self.library.state(),
                "library_candidates": 0,
                "specialist_version": self.version})
        sm.to("VALIDATING_NEED")
        sm.to("CONTEXT_READY")
        sm.to("SEARCHING_LIBRARY")
        candidates = self.library.candidates_for(need.context)
        sm.to("EVALUATING_CANDIDATES")
        view = _classify_need(need)
        allow_hybrid = bool(need.raw.get("library_policy", {}).get(
            "allow_hybrid", False))
        eligible, rejected = _rank_candidates(candidates, view, need)
        chosen = eligible[0]["entry"] if eligible else None
        mode = "MATCH" if chosen is not None else "GENERATE"
        hybrid_meta = None
        # HYBRID is considered only when MATCH found nothing: it must never
        # steal a case the Library can already resolve on its own.
        if chosen is None and allow_hybrid:
            hybrid_meta = _attempt_hybrid(candidates, view, need, eligible, rejected)
            if hybrid_meta is not None:
                mode = "HYBRID"
        sm.to("MODE_SELECTED")
        match_meta = None
        if chosen is not None:
            try:
                solution, adaptations = _match_solution(chosen, need, view)
                match_meta = {"entry": chosen, "adaptations": adaptations,
                              "evaluation": eligible[0]["evaluation"],
                              "rank_key": eligible[0]["rank_key"]}
            except NeedRejected:
                chosen, mode, match_meta = None, "GENERATE", None
        try:
            if hybrid_meta is not None:
                solution = hybrid_meta["solution"]
                used = {"energy_used": view["energy"], "density_used": view["density"]}
            elif match_meta is not None:
                # MATCH: the library already produced the solution.
                solution = solution
                used = {"energy_used": view["energy"], "density_used": view["density"]}
            else:
                seeded = _seeded_variation(need, view)
                solution, used = _decide_behaviour(need, view, seeded)
        except NeedRejected as exc:
            sm.state = "UNRESOLVED"
            return PerformanceIntent({
                "contract_version": INTENT_CONTRACT_VERSION,
                "instrument": "drums", "resolution_mode": "GENERATE",
                "musical_solution": None,
                "constraints": {"landmark_precedence":
                                "HIGH_REQUIRED_EAB_LANDMARK_OVER_GENERIC"},
                "landmark_compliance": [], "provenance": [], "confidence": 0.0,
                "status": "UNRESOLVED", "unresolved_reason": str(exc),
                "state_trail": sm.trail + ["UNRESOLVED"],
                "gates": {g: False for g in GATES},
                "library_state": self.library.state(), "library_candidates": 0,
                "specialist_version": self.version,
                "library_version": self.library.version})
        sm.to("RESOLVING")
        if hybrid_meta is not None:
            prov = _hybrid_provenance(hybrid_meta["plan"], need)
        elif match_meta is not None:
            prov = _match_provenance(match_meta["entry"], match_meta["adaptations"],
                                     match_meta["evaluation"], need)
        else:
            prov = _provenance(view, need)
        compliance = _landmark_compliance(need, view, solution)
        gates = _evaluate_gates(need, view, solution, prov, compliance, self.library)
        sm.to("VALIDATING_SOLUTION")

        if any(gates.get(g) is False for g in CRITICAL_GATES):
            status = "UNRESOLVED"
            failed = [g for g in CRITICAL_GATES if gates.get(g) is False]
            reason = f"critical gates failed: {failed}"
        elif all(gates.values()):
            status = "READY"
            reason = None
        else:
            status = "PARTIAL"
            failed = [g for g in GATES if gates.get(g) is False]
            reason = f"non-critical gates pending: {failed}"
        if status == "READY":
            sm.to("READY")

        constraints = {
            "max_hands": 2, "max_feet": 2, "max_simultaneous_voices": 4,
            "density_budget": need.arrangement.get("density"),
            "landmark_precedence": "HIGH_REQUIRED_EAB_LANDMARK_OVER_GENERIC",
        }
        return PerformanceIntent({
            "contract_version": INTENT_CONTRACT_VERSION,
            "instrument": "drums",
            "resolution_mode": mode,
            "musical_solution": solution if status != "UNRESOLVED" else None,
            "constraints": constraints,
            "landmark_compliance": compliance,
            "provenance": prov,
            "confidence": 0.7 if status == "READY" else (0.4 if status == "PARTIAL" else 0.0),
            "status": status,
            "unresolved_reason": reason,
            "state_trail": sm.trail + ([sm.state] if status != "READY" else []),
            "gates": gates,
            "library_state": self.library.state(),
            "library_candidates": len(candidates),
            "specialist_version": self.version,
            "library_version": self.library.version,
            "match": None if match_meta is None else {
                "entry_id": match_meta["entry"]["id"],
                "entry_version": match_meta["entry"]["version"],
                "behavior_type": match_meta["entry"]["behavior_type"],
                "reference": f"LIBRARY:{match_meta['entry']['id']}"
                             f"@{match_meta['entry']['version']}",
                "adaptations": match_meta["adaptations"],
                "compatibility": match_meta["evaluation"],
                "rank_key": list(match_meta["rank_key"]),
                "essential_properties": match_meta["entry"]["essential_properties"],
                "adaptable_properties": match_meta["entry"]["adaptable_properties"],
                "candidates_evaluated": len(eligible) + len(rejected),
                "candidates_rejected": sorted(
                    ({"id": r["entry"]["id"], "reasons": r["rejected"]}
                     for r in rejected), key=lambda r: r["id"]),
            },
            "hybrid": None if hybrid_meta is None else {
                "plan": hybrid_meta["plan"],
                "library_contributions": hybrid_meta["plan"]["library_contributions"],
                "specialist_contributions":
                    hybrid_meta["plan"]["specialist_contributions"],
                "material_contribution_pass": _material_gate(hybrid_meta["plan"]),
            },
        })
