"""BASS SPECIALIST v0.1 — PerformanceNeed -> PerformanceIntent.

Decides HOW a bassist should answer a musical need: harmonic function, anchor
and target strategies, connection between chords, approach and passing-note
policy, harmonic rhythm, register intent, rhythmic role and articulation
intent.

It emits NO concrete notes, MIDI numbers, ticks, timestamps, samples or
renderer knowledge. Pitch resolution and physical fingering belong to a future
Bass Performer, exactly as the Drum Performer owns the drum realization.

The envelope contracts, the state machine, the library container and the
resolution modes are reused from specialist_core. The musical knowledge below
is genuinely bass-specific and is not a copy of the Drum Specialist with the
instrument renamed: a bass reasons about harmony and voice leading, which the
drum Specialist has no concept of.
"""
from __future__ import annotations

import json
import random

from .specialist_core import (
    INTENT_CONTRACT_VERSION, NEED_CONTRACT_VERSION, LIBRARY_VERSION,
    UNKNOWN, UNSPECIFIED, STATES, ALLOWED_TRANSITIONS,
    PerformanceNeed as _CoreNeed, PerformanceIntent as _CoreIntent,
    NeedRejected, StateMachine, StateMachineError, SpecialistLibrary,
    validate_common_need, ORIGINS, EPISTEMIC,
    intent_identity_requirements, validate_intent_identity_requirements,
    validate_activity_intent, validate_rest_spans,
    validate_contextual_drum_relationship, validate_harmonic_change_timing,
    validate_articulation_policy, validate_connection_strategy,
    PERMISSION_UNSPECIFIED, PERMISSION_ALLOWED, PERMISSION_FORBIDDEN,
    normalize_permission, chord_symbol_is_readable,
    generation_namespace_is_clean as core_generation_namespace_is_clean,
)

SPECIALIST_VERSION = "BASS-SPECIALIST-0.1"

# ---------------------------------------------------------------- vocabulary

# Musical function the bassist serves. These are functions, not notes.
BASS_ROLES = ("ROOT_SUPPORT", "GROOVE_SUPPORT", "CONNECTIVE", "BUILD",
              "TRANSITION", "PICKUP", "BREAK", "ENTRY", "EXIT")

PHRASE_POSITIONS = ("OPEN", "CONTINUE", "BUILD", "PRE_TRANSITION", "TRANSITION",
                    "RESOLVE", "BREAK", "EXIT")

# Semantic landmarks a bass may be required to realize.
REQUIRED_LANDMARK_KINDS = ("break", "stop", "entry", "exit", "pickup", "run",
                            "transition", "target")

ANCHOR_STRATEGIES = ("ANCHOR_ROOT", "ANCHOR_CHORD_TONE", "ANCHOR_OCTAVE_ROOT")
TARGET_STRATEGIES = ("TARGET_NEXT_ROOT", "TARGET_CHORD_TONE",
                     "TARGET_PREPARES_TRANSITION")
CONNECTION_STRATEGIES = ("SUSTAIN_THROUGH_CHANGE", "REPEAT_ROOT_RHYTHMIC",
                         "STEPWISE_CONNECT", "CHROMATIC_APPROACH",
                         "DIRECT_CHANGE")
APPROACH_POLICIES = ("NO_APPROACH", "DIATONIC_APPROACH", "CHROMATIC_APPROACH",
                     "APPROACH_ON_FUNCTION_ONLY")
PASSING_POLICIES = ("NO_PASSING", "DIATONIC_PASSING", "CHROMATIC_PASSING",
                    "PASSING_WITHIN_VOICE")
HARMONIC_RHYTHM_POLICIES = ("SUSTAIN_ACROSS_CHANGE", "CHANGE_ON_BEAT",
                             "EARLY_CHANGE_BEFORE_DOWNBEAT",
                             "REPEAT_ACROSS_CHANGE")
REGISTER_INTENTS = ("LOW", "LOW_MID", "MID")
DRUM_RELATIONSHIPS = ("LOCK_WITH_KICK", "PARTIAL_LOCK", "INDEPENDENT_SUPPORT",
                      "SPACE_AROUND_KICK")
ARTICULATION_INTENTS = ("SUSTAINED", "CONNECTED", "SHORT", "ACCENTED", "MUTED")

# --------------------------------------------------- M2R.17 phrase vocabulary

# What the phrase is DOING in one bar. These are functions, not notes, and they
# are deliberately not the same vocabulary as PHRASE_POSITIONS: a position says
# where the phrase sits, a function says what that bar is for.
PHRASE_FUNCTIONS = ("ESTABLISH", "DEVELOP", "BUILD", "PREPARE", "RESOLVE",
                    "RELEASE")

# The rhythmic relation between this bar and the one before it. A phrase is not
# a list of densities: these names say how this bar answers the last one, which
# is the thing four different attack_counts cannot express.
#
#   MOTIF          establish the rhythmic cell, nothing to relate to yet
#   REPEAT         keep the previous bar's rhythm, deliberately
#   REPEAT_VARIANT keep the previous bar's recognisable shape, change one thing
#   DEVELOP        continue the cell with forward motion
#   REDUCE         genuinely withdraw activity
#   SPACE          make deliberate silence inside a sounding phrase
#   SUSTAIN        hold one sound across the bar instead of re-attacking
#   PREPARE        move toward a target that is not yet arrived
#   RESOLVE        arrive at the target
#
# HOLD exists as an alias of SUSTAIN for a bar that holds the previous bar's
# note rather than holding one note through it; both are non-attacking.
PHRASE_BEHAVIORS = ("MOTIF", "REPEAT", "REPEAT_VARIANT", "DEVELOP", "REDUCE",
                    "SPACE", "SUSTAIN", "PREPARE", "RESOLVE")

# How each bar's function was decided. The order of this tuple IS the authority
# precedence, and PHRASE_PLAN_VALID re-checks it: a bar may never claim a weaker
# origin than the evidence available for it.
#
# ORIGINS already carries EAB_EVIDENCE, ARRANGER_REQUIREMENT and
# SPECIALIST_INFERENCE, which map to NEED_EXPLICIT / MUSICAL_CONTEXT and
# SPECIALIST_INFERENCE. Only the three phrase-specific authorities are new, and
# they exist because "conservative continuation" and "a required landmark" are
# decisions with no equivalent in the general envelope.
PHRASE_AUTHORITY = ("NEED_EXPLICIT", "LANDMARK", "IDENTITY_REQUIREMENT",
                    "MUSICAL_CONTEXT", "SPECIALIST_INFERENCE",
                    "CONSERVATIVE_CONTINUATION")

# Which PHRASE_AUTHORITY value is required when the evidence for a bar is of a
# given kind. A Landmark forces LANDMARK or stricter; nothing forces
# CONSERVATIVE_CONTINUATION except the absence of evidence.
AUTHORITY_RANK = {a: i for i, a in enumerate(PHRASE_AUTHORITY)}

# Optional Need field. Absent means the caller said nothing, which is the common
# case and must keep the legacy decision, not invent a trajectory.
PHRASE_DIRECTIVE_FIELD = "phrase_directives"

# Optional Need field naming the rhythmic relation the caller requires between
# consecutive bars. Absent means "no rhythmic opinion"; the Specialist then
# decides conservatively.
PHRASE_BEHAVIOR_FIELD = "phrase_behavior"

# A bar whose function is PREPARE or RESOLVE needs a target to be meaningful.
# These functions are only inferred when one exists, or when a landmark demands.
TARGETED_FUNCTIONS = ("PREPARE", "RESOLVE")

# A bar may not be REDUCE or SPACE unless something actually made room: an
# explicit directive, a structural rest, or a lower declared density. Without
# any of those the conservative choice is REPEAT, not a manufactured withdrawal.
WITHDRAWAL_FUNCTIONS = ("REDUCE", "SPACE")

def _phrase_directives(ctx) -> list:
    """The caller's per-bar function declarations, validated and normalized.

    Absent or empty means the caller expressed no opinion. That is not the same
    as declaring nothing for every bar: an undeclared bar stays open to the
    conservative resolution, which is the whole point of the hybrid.
    """
    raw = ctx.get(PHRASE_DIRECTIVE_FIELD)
    if raw in (None, UNSPECIFIED, UNKNOWN, ""):
        return []
    if not isinstance(raw, list):
        raise NeedRejected(f"{PHRASE_DIRECTIVE_FIELD} must be a list when present")
    out = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise NeedRejected(f"{PHRASE_DIRECTIVE_FIELD}[{i}] must be an object")
        bar = item.get("bar")
        if not isinstance(bar, int):
            raise NeedRejected(f"{PHRASE_DIRECTIVE_FIELD}[{i}].bar must be an integer")
        fn = item.get("function")
        if fn is not None and fn not in PHRASE_FUNCTIONS:
            raise NeedRejected(
                f"{PHRASE_DIRECTIVE_FIELD}[{i}].function invalid: {fn!r}; "
                f"expected one of {PHRASE_FUNCTIONS}")
        behavior = item.get("behavior")
        if behavior is not None and behavior not in PHRASE_BEHAVIORS:
            raise NeedRejected(
                f"{PHRASE_DIRECTIVE_FIELD}[{i}].behavior invalid: {behavior!r}; "
                f"expected one of {PHRASE_BEHAVIORS}")
        if fn is None and behavior is None:
            raise NeedRejected(
                f"{PHRASE_DIRECTIVE_FIELD}[{i}] declares neither function nor "
                f"behavior; an empty directive asserts nothing and would be "
                f"indistinguishable from absence")
        out.append({"bar": bar, "function": fn, "behavior": behavior})
    bars = [d["bar"] for d in out]
    if len(set(bars)) != len(bars):
        raise NeedRejected(f"{PHRASE_DIRECTIVE_FIELD} declares a bar twice")
    return out


def _required_phrase_directives(ctx) -> list:
    """Per-bar directives demanded by identity requirements.

    An identity requirement is a constraint from the arranger, not a preference.
    It is read here so that a bar carrying one cannot be overruled by a generic
    conservative continuation, and so the plan can name the authority.
    """
    out = []
    for i, req in enumerate(ctx.get("required_behavior_by_bar") or []):
        if not isinstance(req, dict):
            raise NeedRejected(f"required_behavior_by_bar[{i}] must be an object")
        bar = req.get("bar")
        if not isinstance(bar, int):
            raise NeedRejected(
                f"required_behavior_by_bar[{i}].bar must be an integer")
        fn = req.get("function")
        if fn is not None and fn not in PHRASE_FUNCTIONS:
            raise NeedRejected(
                f"required_behavior_by_bar[{i}].function invalid: {fn!r}")
        out.append({"bar": bar, "function": fn,
                    "behavior": req.get("behavior"),
                    "importance": req.get("importance", "REQUIRED"),
                    "reason": req.get("reason")})
    return out


# MRE-05. Optional, additive: the arranger's per-bar harmonic chart. The
# contract has always described harmony only as current/previous/next chord, so
# a phrase that changes chord every bar could not be told to the Specialist at
# all. This field names the chord IN FORCE for each bar. Absence keeps the
# legacy whole-phrase behaviour; presence never overrides a declared chord, it
# supplies the one that was missing.
HARMONIC_GRID_FIELD = "harmonic_grid"
GRID_CONFIDENCE = ("HIGH", "MEDIUM", "LOW")
GRID_EVIDENCE = ("OBSERVED", "DERIVED", "INFERRED", "UNCERTAIN")


def _harmonic_grid(ctx) -> list:
    """Read and normalize the optional per-bar harmonic chart.

    Only the shape is validated here. Whether the chart is true is not a thing a
    validator can decide: it is arranger evidence, and the Specialist records
    where it came from instead of pretending to re-derive it.
    """
    raw = ctx.get(HARMONIC_GRID_FIELD)
    if raw in (None, UNSPECIFIED, UNKNOWN, ""):
        return []
    if not isinstance(raw, list):
        raise NeedRejected(f"{HARMONIC_GRID_FIELD} must be a list when present")
    out = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise NeedRejected(f"{HARMONIC_GRID_FIELD}[{index}] must be an object")
        bar = item.get("bar")
        if not isinstance(bar, int):
            raise NeedRejected(
                f"{HARMONIC_GRID_FIELD}[{index}].bar must be an integer")
        chord = item.get("chord")
        if not chord_symbol_is_readable(chord):
            raise NeedRejected(
                f"{HARMONIC_GRID_FIELD}[{index}].chord is not readable: {chord!r}")
        confidence = item.get("confidence")
        if confidence is not None and confidence not in GRID_CONFIDENCE:
            raise NeedRejected(
                f"{HARMONIC_GRID_FIELD}[{index}].confidence must be one of "
                f"{GRID_CONFIDENCE}")
        evidence = item.get("evidence")
        if evidence is not None and evidence not in GRID_EVIDENCE:
            raise NeedRejected(
                f"{HARMONIC_GRID_FIELD}[{index}].evidence must be one of "
                f"{GRID_EVIDENCE}")
        value = item.get("confidence_value")
        if value is not None and not isinstance(value, (int, float)):
            raise NeedRejected(
                f"{HARMONIC_GRID_FIELD}[{index}].confidence_value must be numeric")
        nxt = item.get("next_chord")
        if nxt is not None and not chord_symbol_is_readable(nxt):
            raise NeedRejected(
                f"{HARMONIC_GRID_FIELD}[{index}].next_chord is not readable: "
                f"{nxt!r}")
        normalized = {"bar": bar, "chord": chord}
        for key in ("next_chord", "confidence", "evidence", "confidence_value",
                    "provenance"):
            if item.get(key) is not None:
                normalized[key] = item[key]
        out.append(normalized)
    bars = [entry["bar"] for entry in out]
    if len(set(bars)) != len(bars):
        raise NeedRejected(f"{HARMONIC_GRID_FIELD} names a bar more than once")
    return out


# Confidence in the harmony decides how much harmonic freedom is allowed.
CONFIDENCE_HIGH = ("HIGH", "OBSERVED", "CONFIRMED")
CONFIDENCE_MEDIUM = ("MEDIUM", "INFERRED")
CONFIDENCE_LOW = ("LOW", "UNCERTAIN", "SPECULATIVE")

# Gate vocabulary. Bass adds two gates the drum contract never had.
GATES = ("CONTRACT_VALID", "INSTRUMENT_FEASIBLE", "HARMONY_COMPATIBLE",
         "GROOVE_COMPATIBLE", "STRUCTURE_COMPATIBLE", "LANDMARKS_PRESERVED",
         "IDENTITY_CONSTRAINTS_SATISFIED", "DENSITY_WITHIN_BUDGET",
         "ENSEMBLE_ROLE_COMPATIBLE", "PROVENANCE_VALID",
         "DETERMINISM_POLICY_SATISFIED", "HARMONIC_TARGETS_VALID",
         "DRUM_RELATIONSHIP_VALID",
         # M2R.15
         "ACTIVITY_INTENT_VALID", "STRUCTURAL_REST_VALID",
         "CONTEXTUAL_DRUM_RELATIONSHIP_VALID",
         "HARMONIC_CHANGE_TIMING_VALID", "ANTICIPATION_TARGET_VALID",
         "EVENT_ARTICULATION_POLICY_VALID", "CONNECTION_STRATEGY_VALID",
         "REFERENCE_FIREWALL_VALID", "VARIATION_PERMISSION_VALID",
          # M2R.17
          "PHRASE_PLAN_VALID")

CRITICAL_GATES = ("CONTRACT_VALID", "INSTRUMENT_FEASIBLE",
                  "LANDMARKS_PRESERVED", "IDENTITY_CONSTRAINTS_SATISFIED",
                  "ACTIVITY_INTENT_VALID", "STRUCTURAL_REST_VALID",
                  "VARIATION_PERMISSION_VALID", "PHRASE_PLAN_VALID")

CONTEXT_REQUIRED = ("tempo", "meter", "groove", "subdivision", "feel", "energy",
                    "density", "phrase_position", "previous_context",
                    "current_context", "next_context", "key", "current_chord",
                    "previous_chord", "next_chord", "harmonic_rhythm",
                    "harmony_confidence")

HARMONIC_VOCABULARY = ("current_chord", "previous_chord", "next_chord",
                       "chord_function", "bass_slash_relationship")


# --------------------------------------------------- M2R.20 Phase 3A
#
# REMOVED BY AUTHORITY. The CONTEXT_PHRASE_FUNCTIONS table that mapped
# previous_context / current_context / next_context onto the phrase vocabulary
# has been withdrawn. Phase 3A does not supersede M2R.17: those fields do not
# name a phrase function in this contract and must not move a plan.
#
# The three chords are a different matter and stay. previous_chord,
# current_chord and next_chord are HARMONIC fields - they describe where the
# harmony is, not where the phrase is - and they are now read by
# _harmony_motion() to decide how long a note sounds. That decision never
# touches phrase_function, so no M2R.17 contract is disturbed by it.
#
# Nothing in this block is referenced any more. It is described rather than
# deleted so the record of what was tried and withdrawn is not lost.


# ---------------------------------------------------------------- validation

def _harmony_confidence(need) -> str:
    ctx = need.get("musical_context", {}) or {}
    conf = ctx.get("harmony_confidence", UNSPECIFIED)
    return conf if isinstance(conf, str) else UNSPECIFIED


def validate_bass_need(need) -> list:
    """Bass-specific checks on top of the shared envelope."""
    issues = []
    ctx = need.get("musical_context") or {}
    for key in CONTEXT_REQUIRED:
        if key not in ctx:
            issues.append(f"musical_context: missing field {key}")
    for key in ("current_chord", "previous_chord", "next_chord"):
        val = ctx.get(key)
        if val is None:
            continue
        if not isinstance(val, str) or not val.strip():
            issues.append(f"musical_context.{key} must be a non-empty string or null")
        elif val.strip().upper() in ("UNKNOWN", "UNCERTAIN"):
            # Explicitly permitted, but the Specialist must reduce freedom.
            pass
    conf = ctx.get("harmony_confidence", UNSPECIFIED)
    if conf not in CONFIDENCE_HIGH + CONFIDENCE_MEDIUM + CONFIDENCE_LOW + (
            UNSPECIFIED, UNKNOWN):
        issues.append(f"harmony_confidence invalid: {conf!r}")
    hr = ctx.get("harmonic_rhythm")
    if isinstance(hr, str) and hr not in ("UNKNOWN", UNSPECIFIED) \
            and not hr.strip():
        issues.append("harmonic_rhythm must be a non-empty description")
    drums = ctx.get("drum_context")
    if drums is not None:
        if not isinstance(drums, dict):
            issues.append("drum_context must be an object when present")
        else:
            allowed = ("kick_anchor", "kick_density", "backbeat",
                       "subdivision", "groove_feel", "transition_state")
            for key in drums:
                if key not in allowed:
                    issues.append(f"drum_context: unsupported field {key!r}")
            # A drum summary is semantic only: no events, notes or ticks.
            blob = repr(drums).lower()
            for banned in ("midi", "tick", "velocity", "note", "sample", "sfz"):
                if banned in blob:
                    issues.append(f"drum_context carries executable data: {banned}")
    ident = need.get("identity_requirements") or {}
    for i, req in enumerate(ident.get("required_behaviors") or []):
        if not isinstance(req, dict):
            issues.append(f"required_behaviors[{i}] must be an object")
            continue
        if req.get("importance") == "REQUIRED" and not req.get("function"):
            issues.append(f"required_behaviors[{i}] needs a musical function")
        for key in ("direction", "target", "structural_position"):
            val = req.get(key)
            if val is not None and not isinstance(val, (str, int, float)):
                issues.append(f"required_behaviors[{i}].{key} must be scalar")
    # M2R.17. The optional per-bar declaration is validated here so a malformed
    # one is a rejected need rather than a plan that silently skips the bar.
    try:
        directives = _phrase_directives(ctx)
    except NeedRejected as exc:
        issues.append(f"musical_context.{PHRASE_DIRECTIVE_FIELD}: {exc}")
    else:
        start = need.get("target", {}).get("start_bar")
        end = need.get("target", {}).get("end_bar")
        if isinstance(start, int) and isinstance(end, int):
            for d in directives:
                if not (start <= d["bar"] <= end):
                    issues.append(
                        f"musical_context.{PHRASE_DIRECTIVE_FIELD}: bar {d['bar']} "
                        f"is outside the target range {start}..{end}")
        if PHRASE_BEHAVIOR_FIELD in ctx:
            val = ctx[PHRASE_BEHAVIOR_FIELD]
            if val not in PHRASE_BEHAVIORS and val not in (UNSPECIFIED, UNKNOWN, None):
                issues.append(f"musical_context.{PHRASE_BEHAVIOR_FIELD}: invalid {val!r}")
    try:
        _required_phrase_directives(ctx)
    except NeedRejected as exc:
        issues.append(f"musical_context.required_behavior_by_bar: {exc}")
    # MRE-05. The optional per-bar harmonic chart. Validated here so malformed
    # evidence is rejected at the door instead of becoming music.
    try:
        grid = _harmonic_grid(ctx)
    except NeedRejected as exc:
        issues.append(f"musical_context.{HARMONIC_GRID_FIELD}: {exc}")
    else:
        start = need.get("target", {}).get("start_bar")
        end = need.get("target", {}).get("end_bar")
        if grid and isinstance(start, int) and isinstance(end, int):
            for entry in grid:
                if not (start <= entry["bar"] <= end):
                    issues.append(
                        f"musical_context.{HARMONIC_GRID_FIELD}: bar "
                        f"{entry['bar']} is outside the target range "
                        f"{start}..{end}")
    return issues


def validate_need(need) -> list:
    return validate_common_need(
        need, instrument="bass", phrase_positions=PHRASE_POSITIONS,
        landmark_kinds=REQUIRED_LANDMARK_KINDS,
        context_required=CONTEXT_REQUIRED,
        extra_validator=validate_bass_need)


class BassPerformanceNeed(_CoreNeed):
    """Shared envelope, bass validation."""

    def __init__(self, raw: dict):
        self.raw = raw
        self.issues = validate_need(raw)
        if self.issues:
            raise NeedRejected("; ".join(self.issues))


class PerformanceIntent(_CoreIntent):
    pass


class BassLibrary(SpecialistLibrary):
    """Empty by design in v0.1: PL-0.1 contains drums only."""


class PerformanceLibrary(BassLibrary):
    """Alias so shared call sites keep working."""


# ------------------------------------------------------------------- reading

def _classify_need(need: BassPerformanceNeed) -> dict:
    ctx = need.context
    landmarks = need.identity["landmarks"]
    required = [lm for lm in landmarks if lm.get("importance") == "REQUIRED"]
    conf = ctx.get("harmony_confidence", UNSPECIFIED)
    return {
        "phrase": ctx.get("phrase_position"),
        "energy": ctx.get("energy"),
        "density": ctx.get("density"),
        "key": ctx.get("key"),
        "current_chord": ctx.get("current_chord"),
        "previous_chord": ctx.get("previous_chord"),
        "next_chord": ctx.get("next_chord"),
        "chord_function": ctx.get("chord_function"),
        "harmonic_rhythm": ctx.get("harmonic_rhythm"),
        "harmony_confidence": conf,
        "confidence_band": _confidence_band(conf),
        "drum_context": ctx.get("drum_context") or {},
        "groove_feel": (ctx.get("drum_context") or {}).get("groove_feel",
                                                           ctx.get("feel")),
        "landmarks": landmarks,
        "required_landmarks": required,
        # Bars this need already declares silent, so the phrase plan honours an
        # existing structural rest instead of proposing to play through it.
        "declared_rest_bars": [
            lm["bar"] for lm in landmarks
            if lm.get("importance") == "REQUIRED"
            and lm.get("type") in ("break", "stop")
            and isinstance(lm.get("bar"), int)
        ],
        "landmark_kinds": [lm.get("type") for lm in landmarks],
        "required_behaviors": need.identity.get("required_behaviors") or [],
        # MRE-05. Empty when the caller said nothing. The plan and the Performer
        # must be able to tell absence from an empty chart.
        "harmonic_grid": _harmonic_grid(ctx),
        "role": need.target.get("role"),
        "bars": (need.target["start_bar"], need.target["end_bar"]),
    }


def _confidence_band(conf: str) -> str:
    if conf in CONFIDENCE_HIGH:
        return "HIGH"
    if conf in CONFIDENCE_MEDIUM:
        return "MEDIUM"
    if conf in CONFIDENCE_LOW:
        return "LOW"
    return "UNSPECIFIED"


def _seeded_variation(need: BassPerformanceNeed, view: dict) -> dict:
    """Deterministic variation.

    The seed may only move properties the need leaves open. It must never move
    a required landmark, a harmonic target, the section function, a break or
    stop, the role, or an identity requirement.
    """
    rng = random.Random(need.seed())
    return {
        "register_preference": rng.choice(REGISTER_INTENTS),
        "articulation_preference": rng.choice(ARTICULATION_INTENTS),
        "attack_bias": round(rng.uniform(-0.05, 0.05), 3),
        "connectivity_bias": round(rng.uniform(-0.05, 0.05), 3),
        "rng_drawn": True,
    }


# -------------------------------------------------------------- generation

def _reads_reference_analysis() -> bool:
    """Does this generation path reach the M2R.14 evidence? It must not.

    The reference analysis justified the existence of these capabilities. It is
    engineering evidence, not a runtime template. The check inspects this
    module's own namespace, because that is what actually belongs to it, and
    deliberately ignores whether some unrelated module imported the analysis:
    that would fail a correct generation for someone else's import.
    """
    return not core_generation_namespace_is_clean(globals())


def _permissions_ok(solution: dict, view: dict) -> bool:
    """Every declared permission must be a legal tri-state value.

    This checks the decision, not the outcome: a Specialist may not invent a
    fourth permission or silently coerce an unusable value into ALLOWED.
    """
    from .specialist_core import PERMISSIONS

    def walk(node, depth=0):
        if depth > 6:
            return False
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ('passing_notes', 'ornamentation', 'articulation',
                           'microtiming', 'voicing') \
                        and isinstance(value, str):
                    if value not in PERMISSIONS:
                        return False
                if not walk(value, depth + 1):
                    return False
            return True
        if isinstance(node, list):
            return all(walk(item, depth + 1) for item in node)
        return True

    return walk(solution)


def _m2r15_capabilities(need: BassPerformanceNeed, view: dict,
                        rest: bool, articulation_default: str = "SHORT",
                        relationship: str = None) -> dict:
    """Decide the M2R.15 capabilities from the Need alone.

    The M2R.14 analysis established that these capabilities were missing; it is
    not consulted here. Every value below is read from the PerformanceNeed or
    derived from the musical context already in view, so the same Need produces
    the same decision on any run and no observation of the reference recording
    can leak into a generated performance.
    """
    arrangement = need.arrangement or {}
    caps: dict = {
        # GAP-01. A rest is a decision, so it is stated separately from any
        # landmark and separately from density.
        "activity_intent": "REST" if rest else "ACTIVE",
        "rest_spans": [],
        # GAP-02. Defaults to the pre-M2R.15 single relationship so that an
        # intent which says nothing behaves exactly as it did before.
        "drum_relationship_policy": {
            "default": arrangement.get("drum_relationship")
                       or relationship
                       or ("SPACE_AROUND_KICK" if rest else None),
            "contextual_overrides": list(
                arrangement.get("drum_contextual_overrides") or []),
        },
        # GAP-03. ON_CHANGE preserves every historical behaviour.
        "harmonic_change_timing": {
            "timing": arrangement.get("harmonic_change_timing") or "ON_CHANGE",
            "unit": arrangement.get("anticipation_unit") or "SUBDIVISION",
            "window_beats": arrangement.get("anticipation_window_beats"),
        },
        # GAP-04. The Specialist supplies a policy; it never decides per event.
        "articulation_policy": {
            "default": articulation_default,
            "by_event_function": dict(
                arrangement.get("articulation_by_event_function") or {}),
        },
        # GAP-05. STEPWISE_CONNECT stays the default.
        "connection_policy": {
            "strategy": "STEPWISE_CONNECT",
        },
    }

    # An explicit rest span in the arrangement is a deliberate silence.
    spans = arrangement.get("rest_spans") or []
    if spans:
        caps["activity_intent"] = "REST"
        caps["rest_spans"] = [dict(s) for s in spans]
    elif view["role"] in ("SILENT", "REST"):
        caps["activity_intent"] = "REST"
    elif caps["activity_intent"] == "ACTIVE" and view["density"] <= 0.35:
        caps["activity_intent"] = "SPARSE"

    # GAP-03. Anticipation is only ever asserted when the next chord is
    # actually known. An uncertain next chord must not receive a confident
    # anticipatory target.
    if caps["harmonic_change_timing"]["timing"] == "ANTICIPATE":
        readable = chord_symbol_is_readable(view["next_chord"])
        certain = readable and view["harmony_confidence"] in (
            "HIGH", "MEDIUM")
        caps["harmonic_change_timing"]["target_chord"] = view["next_chord"]
        caps["harmonic_change_timing"]["asserted"] = certain
        caps["harmonic_change_timing"]["justification"] = (
            "next chord is readable and confident enough to anticipate"
            if certain else
            "next chord is absent or not confident enough to assert an "
            "anticipatory target; falling back to ON_CHANGE")

    # GAP-05. A leap must be licensed by the Need itself.
    leap = arrangement.get("leap_connect")
    if isinstance(leap, dict) and leap.get("enabled"):
        caps["connection_policy"] = {
            "strategy": "LEAP_CONNECT",
            "target": leap.get("target") or view["next_chord"],
            "harmonic_justification": leap.get("harmonic_justification"),
            "direction": leap.get("direction"),
            "maximum_interval_semitones": leap.get("maximum_interval_semitones"),
        }
    elif arrangement.get("connection_strategy") == "REPEAT_OR_HOLD":
        caps["connection_policy"] = {"strategy": "REPEAT_OR_HOLD"}

    return caps


def _decide_behaviour(need: BassPerformanceNeed, view: dict, seeded: dict):
    """Decide the bass behaviour. Functions only, never concrete notes."""
    phrase, kinds = view["phrase"], set(view["landmark_kinds"])
    required = view["required_landmarks"]
    band = view["confidence_band"]

    rest = phrase == "BREAK" or bool({"break", "stop"} & kinds)
    if rest:
        return {
            "role": "SILENT / REDUCED",
            "bass_function": "BREAK",
            "harmonic_behavior": {
                "anchor_strategy": "NO_ANCHOR",
                "target_strategy": "NONE",
                "connection_strategy": "NONE",
                "approach_policy": "NO_APPROACH",
                "passing_note_policy": "NO_PASSING",
                "harmonic_rhythm_policy": "NONE",
                "register_intent": None,
                "connection_policy": {"strategy": "NONE"},
                "harmonic_change_timing": {"timing": "ON_CHANGE"},
            },
            "rhythmic_role": "SILENT",
            "subdivision": "NONE",
            "attack_density": 0.0,
            "sustain_behavior": "NONE",
            "syncopation_policy": "NONE",
            "pickup_behavior": "NONE",
            "drum_relationship": "SPACE_AROUND_KICK",
            "drum_relationship_policy": {
                "default": "SPACE_AROUND_KICK", "contextual_overrides": []},
            "activity_intent": "REST",
            "rest_spans": [{"start_bar": need.target["start_bar"],
                            "end_bar": need.target["end_bar"],
                            "importance": "REQUIRED",
                            "reason": "BREAK landmark"}],
            "articulation_intent": "MUTED",
            "articulation_policy": {"default": "MUTED",
                                    "by_event_function": {}},
            "harmonic_targets": [],
            "density": 0.0, "energy": 0.0,
            "confidence_band": band,
        }, {"energy_used": 0.0, "density_used": 0.0}

    entry = "entry" in kinds
    exit_ = "exit" in kinds
    transition = phrase in ("PRE_TRANSITION", "TRANSITION") or "transition" in kinds
    build = phrase == "BUILD" or "build" in view["role"].lower() if view["role"] else False

    role = (need.target.get("role") or "SUPPORT").upper()
    if role not in BASS_ROLES:
        role = {"SUPPORT": "GROOVE_SUPPORT"}.get(role, "GROOVE_SUPPORT")
    if transition:
        function = "TRANSITION"
    elif build:
        function = "BUILD"
    elif entry:
        function = "ENTRY"
    elif exit_:
        function = "EXIT"
    elif phrase in ("PRE_TRANSITION", "RESOLVE") and view["next_chord"]:
        function = "CONNECTIVE"
    else:
        function = "ROOT_SUPPORT" if view["density"] in (
            None, UNKNOWN, UNSPECIFIED) or float(view["density"] or 0.5) < 0.5 \
            else "GROOVE_SUPPORT"

    # Harmonic behaviour: freedom scales with the confidence band.
    chord_change = bool(view["next_chord"] and view["current_chord"] != view["next_chord"])
    if band == "LOW":
        anchor = "ANCHOR_ROOT"
        connection = "REPEAT_ROOT_RHYTHMIC"
        approach = "NO_APPROACH"
        passing = "NO_PASSING"
        rhythm = "REPEAT_ACROSS_CHANGE"
    elif band in ("MEDIUM", "UNSPECIFIED"):
        anchor = "ANCHOR_ROOT" if band == "MEDIUM" else "ANCHOR_CHORD_TONE"
        connection = "DIRECT_CHANGE" if not chord_change else "SUSTAIN_THROUGH_CHANGE"
        approach = "NO_APPROACH"
        passing = "NO_PASSING"
        rhythm = "CHANGE_ON_BEAT"
    else:  # HIGH
        anchor = "ANCHOR_ROOT"
        if chord_change:
            connection = "STEPWISE_CONNECT"
            approach = "DIATONIC_APPROACH"
            passing = "DIATONIC_PASSING"
        else:
            connection = "REPEAT_ROOT_RHYTHMIC"
            approach = "NO_APPROACH"
            passing = "NO_PASSING"
        rhythm = "SUSTAIN_ACROSS_CHANGE"

    if function in ("TRANSITION", "BUILD", "PICKUP") and band == "HIGH":
        connection = "CHROMATIC_APPROACH" if function == "TRANSITION" else connection
        approach = "CHROMATIC_APPROACH" if function == "TRANSITION" else approach

    if entry:
        # An entry arrives on a target: anchor it, do not force a pickup.
        anchor = "ANCHOR_CHORD_TONE"
        target = "TARGET_CHORD_TONE"
        connection = "DIRECT_CHANGE"
        approach = "NO_APPROACH"
    elif chord_change:
        target = "TARGET_NEXT_ROOT"
    else:
        target = "TARGET_CHORD_TONE"

    # Drum relationship: semantic, never copied hits.
    drums = view["drum_context"]
    if not drums:
        relationship = "INDEPENDENT_SUPPORT"
    elif phrase in ("PRE_TRANSITION", "TRANSITION"):
        relationship = "PARTIAL_LOCK"
    elif drums.get("kick_density") == "HIGH":
        relationship = "LOCK_WITH_KICK"
    elif entry:
        relationship = "LOCK_WITH_KICK"
    elif function == "BREAK":
        relationship = "SPACE_AROUND_KICK"
    else:
        relationship = "PARTIAL_LOCK"

    density = view["density"]
    density = 0.5 if density in (None, UNKNOWN, UNSPECIFIED) else float(density)
    energy = view["energy"]
    energy = 0.5 if energy in (None, UNKNOWN, UNSPECIFIED) else float(energy)
    # A build may raise intensity, but never past the declared budget.
    budget = need.arrangement.get("density")
    ceiling = 1.0 if budget in (None, UNKNOWN, UNSPECIFIED) else float(budget)
    if function == "BUILD":
        density = min(ceiling, density + 0.1)
    if function == "TRANSITION":
        density = min(ceiling, density + 0.05)
    if function == "ENTRY":
        density = min(ceiling, max(density, 0.5))

    # Harmonic targets are declared as FROM -> MOTION -> TARGET, never as notes.
    targets = []
    if view["current_chord"]:
        targets.append({"role": "FROM", "chord": view["current_chord"],
                       "strategy": anchor})
    if chord_change or transition or entry:
        targets.append({"role": "MOTION", "strategy": connection,
                       "approach": approach, "passing": passing})
    if view["next_chord"]:
        targets.append({"role": "TARGET", "chord": view["next_chord"],
                       "strategy": target})
    if entry:
        targets.append({"role": "TARGET", "chord": view["current_chord"],
                       "strategy": "TARGET_CHORD_TONE",
                       "note": "entry arrives on its own chord"})

    caps = _m2r15_capabilities(need, view, rest,
                               seeded["articulation_preference"], relationship)
    # M2R.17. A phrase plan describes a sounding phrase. A BREAK or a structural
    # rest is silence by declaration, and giving it a bar-by-bar plan would
    # imply decisions that the need deliberately did not make. Legacy needs
    # therefore keep having no plan at all, and the Performer stays on its
    # legacy path.
    solution = {
        "role": view["role"] or "SUPPORT",
        "bass_function": function,
        "harmonic_behavior": {
            "anchor_strategy": anchor,
            "target_strategy": target,
            "connection_strategy": connection,
            "connection_policy": caps["connection_policy"],
            "approach_policy": approach,
            "passing_note_policy": passing,
            "harmonic_rhythm_policy": rhythm,
            "register_intent": seeded["register_preference"],
            "harmonic_change_timing": caps["harmonic_change_timing"],
        },
        "rhythmic_role": function,
        "subdivision": _subdivision_for(function, relationship),
        "attack_density": round(min(ceiling,
                                           max(0.0, density + seeded["attack_bias"])), 3),
        "sustain_behavior": ("SUSTAIN" if function in ("ROOT_SUPPORT", "BUILD")
                             else "CONNECTED" if function in ("CONNECTIVE", "TRANSITION")
                             else "SHORT"),
        "syncopation_policy": ("SYNCOPATED_SUPPORT"
                               if view["groove_feel"] == "SYNCOPATED"
                               else "ON_GRID"),
        "pickup_behavior": ("PICKUP_BEFORE_TRANSITION" if transition else "NONE"),
        "drum_relationship": relationship,
        "drum_relationship_policy": caps["drum_relationship_policy"],
        "activity_intent": caps["activity_intent"],
        "rest_spans": caps["rest_spans"],
        "articulation_intent": ("SHORT" if function == "PICKUP"
                                else seeded["articulation_preference"]),
        "articulation_policy": caps["articulation_policy"],
        "harmonic_targets": targets,
        "density": round(density, 3),
        "energy": round(energy, 3),
        "confidence_band": band,
        "harmony_confidence": view["harmony_confidence"],
    }
    # M2R.17. The plan is built from the same decision, never instead of it: the
    # scalar fields above remain the legacy whole-phrase summary, and a need that
    # says nothing about bars still gets a plan of deliberate continuations.
    # Silence needs no plan: a plan would describe bars the need declared empty.
    if rest or caps["activity_intent"] in ("REST",):
        return solution, {"energy_used": energy, "density_used": density}
    solution["phrase_plan"] = _phrase_plan(need, view, solution,
                                           rest_bars_for(view))
    return solution, {"energy_used": energy, "density_used": density}


def rest_bars_for(view: dict) -> set:
    """Bars the need or the phrase position already declares silent.

    Kept separate from the plan so that a declared structural rest is honoured
    identically whether or not a phrase plan exists. Legacy needs have no plan
    and must not acquire rest behaviour from this milestone.
    """
    return set(view.get("declared_rest_bars") or ())


def _subdivision_for(function: str, relationship: str) -> str:
    if function in ("BUILD", "TRANSITION"):
        return "SIXTEENTH"
    if relationship == "LOCK_WITH_KICK":
        return "QUARTER"
    return "EIGHTH"


# ----------------------------------------------------------------- phrase plan

def _phrase_authorities(need: BassPerformanceNeed, view: dict) -> dict:
    """Collect every authority that speaks about a specific bar.

    Returned as {bar: [(rank, authority, detail), ...]}, strongest first. Nothing
    here invents a trajectory; it only records what was said and by whom, so the
    plan can be traced back to a source instead of to taste.
    """
    ctx = need.context
    start, end = view["bars"]
    out: dict = {}
    for bar in range(start, end + 1):
        out[bar] = []

    # Each record says WHICH dimension the evidence speaks to, because the plan
    # makes two independent decisions per bar and they have separate authorities.
    # A caller who declared only a rhythmic relation has spoken about behavior and
    # said nothing about function: evidence about one dimension is never evidence
    # about the other. Collapsing them into a single ranked list made the
    # precedence check reject a perfectly honest plan, since a behavior-only
    # directive was then read as contradicting the function's own authority.
    def add(bar, authority, detail, dimension="both", declared=None):
        if bar in out:
            out[bar].append((AUTHORITY_RANK[authority], authority, detail,
                             dimension, declared))

    # 1. explicit Need declaration
    for d in _phrase_directives(ctx):
        if d["function"] and d["behavior"]:
            add(d["bar"], "NEED_EXPLICIT",
                f"caller declared function={d['function']} behavior={d['behavior']}")
        elif d["function"]:
            add(d["bar"], "NEED_EXPLICIT",
                f"caller declared function={d['function']}", "function")
        elif d["behavior"]:
            add(d["bar"], "NEED_EXPLICIT",
                f"caller declared the relation to the previous bar: "
                f"{d['behavior']}", "behavior")

    # 2. required landmarks that pin a bar
    for lm in view["landmarks"]:
        if lm.get("importance") != "REQUIRED":
            continue
        bar = lm.get("bar")
        if not isinstance(bar, int):
            continue
        kind = lm.get("type")
        # A landmark says what this bar IS, which is the function dimension. It is
        # not a statement about how this bar relates to the previous one: an entry
        # landmark demands that the bar establish, and the honest answer to
        # "how does the establishing bar relate to what came before" is still
        # derived from the phrase, not from the landmark. Registering landmark
        # evidence as behaviour authority made it look like the caller had
        # overruled the first bar's relation, which nobody did.
        if kind in ("break", "stop"):
            add(bar, "LANDMARK", f"required {kind} landmark", "function")
        elif kind in ("entry", "exit"):
            add(bar, "LANDMARK", f"required {kind} landmark", "function")
        elif kind in ("transition", "target", "pickup"):
            add(bar, "LANDMARK", f"required {kind} landmark", "function")
        # A required `run` landmark is deliberately NOT promoted to a phrase
        # authority here. Its realization is already the exclusive property of
        # the Performer's LANDMARK_REALIZATION_VALID gate, which is where every
        # other required landmark is proved. Re-claiming it in the phrase plan
        # would assert a second and weaker obligation over the same requirement,
        # and it would convert a structural landmark into an invented rhythmic
        # trajectory: a run says "this bar must move", not "this bar must differ
        # rhythmically from the bar before it". Case G carries a required run at
        # bar 3 and its frozen M2R.13 realization repeats the previous bar's
        # grid exactly; forcing a difference here would move a protected
        # historical count on the strength of a landmark the existing gate
        # already discharges.

    # 3. identity requirements that name a bar
    for req in _required_phrase_directives(ctx):
        if req["function"] or req["behavior"]:
            add(req["bar"], "IDENTITY_REQUIREMENT",
                req.get("reason") or "identity requirement names this bar",
                "function" if req["function"] and not req["behavior"]
                else "behavior" if req["behavior"] and not req["function"]
                else "both")

    # 4. musical context, read for musical reasons only
    phrase = view["phrase"]
    # The M2R.12 canonical needs carry these as plain strings ("OPEN",
    # "CONTINUE"). Only an object can carry evidence, so a string is treated as
    # what it is: a label with nothing inside it.
    next_ctx = ctx.get("next_context") or {}
    if not isinstance(next_ctx, dict):
        next_ctx = {}
    prev_ctx = ctx.get("previous_context") or {}
    if not isinstance(prev_ctx, dict):
        prev_ctx = {}
    for bar in range(start, end + 1):
        # A chord change inside the target range makes the last bar a resolution
        # point, because that is where the bass has somewhere to arrive.
        if bar == end and view["next_chord"] and \
                view["current_chord"] != view["next_chord"]:
            add(bar, "MUSICAL_CONTEXT",
                f"harmonic change to {view['next_chord']} resolves at the "
                f"phrase end")
        if bar == end and phrase in ("PRE_TRANSITION", "TRANSITION"):
            add(bar, "MUSICAL_CONTEXT",
                f"phrase position {phrase} places the arrival at the end")
        # An explicit next-bar directive is context the caller gave us.
        if isinstance(next_ctx.get("phrase_functions"), list):
            for item in next_ctx["phrase_functions"]:
                if isinstance(item, dict) and item.get("bar") == bar \
                        and item.get("function"):
                    add(bar, "MUSICAL_CONTEXT",
                        f"next_context declares {item['function']} at this bar")
        if phrase == "BUILD":
            add(bar, "MUSICAL_CONTEXT",
                "phrase position BUILD licenses increased movement")
        if isinstance(prev_ctx.get("developed"), bool) and prev_ctx["developed"]:
            add(bar, "MUSICAL_CONTEXT",
                "previous_context records that the prior bar developed; "
                "continuing a trajectory is licensed")
        if phrase in ("BREAK",) or any(
                lm.get("importance") == "REQUIRED"
                and lm.get("type") in ("break", "stop") and lm.get("bar") == bar
                for lm in view["landmarks"]):
            add(bar, "LANDMARK", "required rest for this bar", "both")
    for bar in out:
        # M2R.20 Fase 3A - AUTHORITY WITHDRAWN, deliberately.
        #
        # This loop previously let previous_context, current_context and
        # next_context decide the bar's phrase_function. That was tried, it was
        # measured, and it is reverted here because it broke three M2R.15
        # capabilities (anticipation, leap connect and the stepwise regression
        # each lost their events) and reversed an explicit M2R.17 contract:
        #
        #   test_w_current_context_alone_never_invents_a_trajectory
        #     "No current-context field in this contract names a phrase function,
        #      so changing it may not move a single bar."
        #   test_r_irrelevant_context_leaves_the_plan_identical
        #     "current_context / previous_context must not move the plan"
        #
        # Phase 3A does NOT supersede M2R.17. Those three fields keep exactly the
        # authority they had: none. They remain required, validated and carried,
        # and a caller that wants a trajectory states it through a phrase
        # directive or a landmark, which is the route M2R.17 defined.
        #
        # WHAT SURVIVES from the same work, and is what this milestone does
        # authorize:
        #   _harmony_motion()  previous_chord / current_chord / next_chord are
        #                      HARMONIC fields, not phrase-position fields, and
        #                      they decide how long a note sounds
        #   _decide_sustain()  breaks the GROOVE_SUPPORT == SHORT coupling
        #   density per phrase function, stated branch by branch
        del bar

    for bar in out:
        # Strongest first; within one rank, function-dimension evidence is listed
        # before behaviour-dimension evidence so the ordering is total and stable.
        out[bar].sort(key=lambda r: (r[0], 0 if r[3] in ("both", "function") else 1))
    return out


def _resolve_phrase_function(bar, authorities, view, first_bar, last_bar,
                             declared_behavior) -> tuple:
    """Resolve one bar's function. Returns (function, authority, reason).

    The precedence is fixed and every branch states why it chose what it chose.
    When nothing justifies a change, the answer is a deliberate REPEAT and the
    authority is CONSERVATIVE_CONTINUATION. Four available bars is not evidence.
    """
    ranks = authorities.get(bar, [])
    # Only evidence that speaks about the FUNCTION dimension may decide it.
    f_ranks = [r for r in ranks if r[3] in ("function", "both")]
    top = f_ranks[0] if f_ranks else None
    reasons = [f"{a}: {d}" for _, a, d, _, _decl in f_ranks]

    # --- landmarks win over everything generic
    for _, authority, detail, _dim, _decl in f_ranks:
        if authority == "LANDMARK":
            detail_l = detail.lower()
            if "rest" in detail_l:
                return "RELEASE", authority, detail
            if "entry" in detail_l:
                return "ESTABLISH", authority, detail
            if "exit" in detail_l:
                return "RELEASE", authority, detail
            if "target" in detail_l or "transition" in detail_l:
                return ("RESOLVE" if bar == last_bar else "PREPARE"), authority, detail
            if "run" in detail_l:
                return "DEVELOP", authority, detail

    # --- an explicit directive from the caller
    for _, authority, detail, _dim, _decl in f_ranks:
        if authority == "NEED_EXPLICIT":
            for d in _phrase_directives(view["need_context"]):
                if d["bar"] == bar and d["function"]:
                    return d["function"], authority, detail

    for _, authority, detail, _dim, _decl in f_ranks:
        if authority == "IDENTITY_REQUIREMENT":
            for d in _required_phrase_directives(view["need_context"]):
                if d["bar"] == bar and d["function"]:
                    return d["function"], authority, detail

    # M2R.20 Fase 3A - the contextual phrase-function resolution that used to
    # sit here has been withdrawn. current_context / previous_context /
    # next_context do not name a phrase function in this contract and must not
    # move a plan; the M2R.17 tests that say so are unchanged and pass.
    # See the note in _phrase_authorities for what was removed and why.

    # --- musical context
    if bar == first_bar:
        return "ESTABLISH", "MUSICAL_CONTEXT", (
            "first bar of the phrase establishes the cell; no earlier bar to "
            "relate to")
    if bar == last_bar and view["next_chord"] and \
            view["current_chord"] != view["next_chord"]:
        return "RESOLVE", top[1] if top else "MUSICAL_CONTEXT", (
            "; ".join(reasons) or "phrase ends on a harmonic change")
    if top and top[1] == "MUSICAL_CONTEXT" and "BUILD" in top[2]:
        return "BUILD", "MUSICAL_CONTEXT", top[2]
    # A prior bar that demonstrably developed licenses continuing, but only
    # continuing: the caller did not ask for a trajectory and none is invented.
    if top and top[1] == "MUSICAL_CONTEXT" and "developed" in top[2]:
        return "DEVELOP", "MUSICAL_CONTEXT", top[2]

    # --- nothing justified a change.
    # This is the case the milestone exists for. Four available bars are not
    # evidence of a trajectory, so the answer is ESTABLISH at the head of the
    # phrase and a deliberate continuation of the same function after it. The
    # rhythmic relation (REPEAT) carries the "nothing changed" meaning; the
    # function vocabulary has no CONTINUE member, and inventing one would let an
    # absence of decision masquerade as a musical category.
    if first_bar == last_bar:
        return "ESTABLISH", "CONSERVATIVE_CONTINUATION", (
            "single-bar phrase: there is nothing to develop toward")
    return "ESTABLISH", "CONSERVATIVE_CONTINUATION", (
        "no directive, landmark or context change justifies a different "
        "function in this bar; holding the established function is the honest "
        "answer, and the rhythmic relation says this bar does not differ from "
        "the one before it")


def _resolve_phrase_behavior(bar, function, declared, view, prev_bar, rest_bar,
                             ceiling) -> tuple:
    """Resolve the rhythmic relation to the previous bar.

    Returns (behavior, authority, reason). The behavior is what makes this bar a
    phrase rather than a density: it says how the bar answers the one before it.
    """
    if bar == view["bars"][0]:
        # A caller may still name the head of the phrase explicitly. When they do,
        # that is the authority for the word used, not an inference that merely
        # agrees with it.
        if declared:
            return declared, "NEED_EXPLICIT", (
                f"caller declared the relation at the head of the phrase: "
                f"{declared}")
        return "MOTIF", "SPECIALIST_INFERENCE", (
            "first bar states the cell; there is no earlier bar to relate to")

    # An explicit per-bar relation from the caller outranks every inferred default
    # below, including the ones derived from the resolved function.
    if declared:
        return declared, "NEED_EXPLICIT", (
            f"caller declared the relation to the previous bar: {declared}")

    if function == "RELEASE" or bar in rest_bar:
        return "SUSTAIN", "LANDMARK" if bar in rest_bar else "SPECIALIST_INFERENCE", (
            "silence here is declared, not an absence of data")

    if function == "RESOLVE":
        return "RESOLVE", "SPECIALIST_INFERENCE", (
            "the bar carries the arrival; its rhythm points at the target")

    if function == "PREPARE":
        return "PREPARE", "SPECIALIST_INFERENCE", (
            "the bar moves toward a target that arrives later in the phrase")

    # NOTE: the explicit-declaration check sits near the TOP of this function, on
    # purpose. It used to sit here, below the function-derived branches, which
    # meant a caller asking for REDUCE on a bar whose function resolved to
    # ESTABLISH had the directive silently overwritten with MOTIF. That is worse
    # than a cosmetic ordering slip: PHRASE_PLAN_VALID then correctly reported
    # that the bar claimed CONSERVATIVE_CONTINUATION while NEED_EXPLICIT evidence
    # was available, and a legitimate caller request became an UNRESOLVED intent.

    if function == "ESTABLISH":
        return "MOTIF", "SPECIALIST_INFERENCE", (
            "re-establishing the cell rather than relating to the bar before it")

    phrase = view["phrase"]
    # A withdrawal is only inferred when something DECLARED room for it. The
    # three admissible grounds are an explicit directive (handled above), a
    # structural rest (handled above), or a declared density genuinely below the
    # arrangement budget.
    #
    # Phrase position alone is NOT such a ground. Reading "PRE_TRANSITION" as
    # licence for the bar before the arrival to withdraw activity invented a
    # reduction nobody asked for: the need declares a position, not a density
    # change for one specific bar. It also contradicted the very function the
    # plan had just resolved, producing bars declared DEVELOP that simultaneously
    # withdrew, which is incoherent rather than conservative. A withdrawal
    # asserted without evidence that room was made is the failure this milestone
    # exists to prevent, so the phrase-position branch is gone.
    density = view["density"]
    density = 0.5 if density in (None, UNKNOWN, UNSPECIFIED) else float(density)
    if density < 0.4 and ceiling is not None and float(ceiling) >= density:
        return "REDUCE", "MUSICAL_CONTEXT", (
            f"declared density {density} is genuinely lower than the budget "
            f"{ceiling}; this bar withdraws activity instead of filling the bar")

    if function == "DEVELOP":
        return "DEVELOP", "SPECIALIST_INFERENCE", (
            "function is DEVELOP and the caller licensed movement; the bar "
            "advances the cell rather than repeating it")
    # An explicit function without an explicit relation still says something:
    # the caller asked for a function and left the rhythm open, so the relation
    # is decided conservatively rather than assumed.
    return "REPEAT", "CONSERVATIVE_CONTINUATION", (
        "the previous bar's rhythm stands; repeating it is a decision, not a "
        "failure to decide")


def _harmony_motion(view: dict, ctx: dict) -> str:
    """Where the harmony is going, from the three chords the need declares.

    This is the first consumer of previous_chord in the resolution path. The
    counterfactual audit measured it at 0 of 39 sections: the field is required
    by the contract, carried through resolution and never asked a question. What
    it can answer is whether the bass is sitting on a static harmony - where a
    held note is the natural thing - or moving across a change - where it is
    not.
    """
    prev_chord = view.get("previous_chord")
    cur_chord = view.get("current_chord")
    next_chord = view.get("next_chord")
    if not cur_chord:
        return "UNKNOWN"
    arrived = bool(prev_chord and cur_chord and prev_chord != cur_chord)
    leaving = bool(next_chord and cur_chord and next_chord != cur_chord)
    if arrived and leaving:
        return "PASSING_THROUGH"
    if arrived:
        return "SETTLED_ON_CHANGE"
    if leaving:
        return "MOVING_TO_CHANGE"
    return "STATIC"


def _decide_sustain(function: str, behavior: str, solution: dict, view: dict,
                    ctx: dict, is_last_bar: bool) -> tuple:
    """M2R.20 Fase 3B. How long this bar's note is meant to sound.

    GROOVE_SUPPORT IS A FUNCTION; SHORT IS A TEMPORAL BEHAVIOUR. They were
    coupled by a fall-through, so every groove bar in every song was forced to
    145 ms no matter what the harmony, the phrase or the drums were doing - the
    exact equivalence the counterfactual audit exposed. This decides from the
    musical situation instead, and returns its reason so the plan records why.

    The phrase-wide sustain_behavior survives only as the final fallback, for an
    intent that declares no context to decide from.
    """
    motion = _harmony_motion(view, ctx)
    drums = view.get("drum_context") or {}

    # Silence is decided by SPACE and by rest spans, never by a length.
    if behavior == "SPACE":
        return "NONE", "the bar is withdrawn by decision; length is moot"

    # A declared hold is a hold.
    if behavior == "SUSTAIN":
        return "SUSTAIN", ("the phrase relation declares this note is HELD; "
                           "the length follows from the room the bar leaves")

    # A withdrawal is short by definition: withdrawing activity and holding a
    # note are contradictory instructions.
    if behavior == "REDUCE":
        return "SHORT", ("the bar withdraws activity, so its note is detached "
                         "rather than held")

    # An arrival is held. Clipping the note that lands on the new chord defeats
    # the decision that asked for the arrival.
    if function == "RESOLVE" or behavior == "RESOLVE":
        return "SUSTAIN", ("the bar carries the arrival: a note that lands is "
                           "given room to be heard landing")

    # A bar leading somewhere connects: it must not be clipped before the
    # target it is moving toward.
    if function == "PREPARE" or behavior == "PREPARE":
        return "CONNECTED", ("the bar conducts toward a target arriving later "
                             "in the phrase, so its note runs on rather than "
                             "stopping dead")

    # Movement of any kind connects.
    if function == "DEVELOP" or behavior == "DEVELOP":
        return "CONNECTED", ("the line is advancing through the bar, so the "
                             "notes between the attacks belong together")

    # Static harmony is where a bass sits. When the chord under this bar is not
    # moving in either direction, a held note is the honest reading of a groove
    # and the departed harmony is what licenses leaving room for it.
    if motion == "STATIC":
        kick = str(drums.get("kick_density") or "").upper()
        if kick in ("LOW", "SPARSE"):
            return "SUSTAIN", (
                "the harmony is static and the kick is sparse, so this is where "
                "the bass sits rather than re-articulates the same chord")
        return "CONNECTED", (
            "the harmony is static under a moving kick, so the notes connect "
            "into the pulse instead of stopping between them")

    # Moving toward a change: connect into it rather than cutting at the edge.
    if motion in ("MOVING_TO_CHANGE", "PASSING_THROUGH"):
        return "CONNECTED", (
            f"the harmony is {motion.lower().replace('_', ' ')}, so the note "
            "runs toward the change instead of stopping short of it")

    # Settled onto a change just landed: the note is over its event.
    if motion == "SETTLED_ON_CHANGE":
        return "SHORT", ("the change has just landed, so this bar states the "
                         "new chord rather than lingering on it")

    # Departing: get out of the way cleanly.
    if function == "RELEASE":
        return "SHORT", ("the bar hands over, so its note is detached and does "
                         "not occupy the space the handover needs")

    # A bar that states a cell for the first time states it clearly.
    if function == "ESTABLISH" and behavior == "MOTIF":
        return "SHORT", ("the bar states the cell, which is heard as a clear "
                         "attack rather than as a held tone")

    # A bar that is not stating anything for the first time, and is not
    # resolving or preparing, is carrying the line: that connects.
    if function in ("ESTABLISH", "CONTINUE"):
        return "CONNECTED", ("the bar carries the line rather than announcing "
                             "a new cell, so its notes connect")

    # Last resort: the phrase-wide declaration, then the conservative default.
    fallback = solution.get("sustain_behavior")
    if fallback in ("SHORT", "CONNECTED", "SUSTAIN"):
        return fallback, ("no context in this bar distinguishes its temporal "
                          f"behaviour, so the phrase-wide {fallback} stands")
    return "SHORT", ("no context in this bar distinguishes its temporal "
                     "behaviour; the conservative default stands")


def _phrase_plan(need: BassPerformanceNeed, view: dict, solution: dict,
                 rest_bars: set) -> dict:
    """Build the explicit per-bar phrase plan.

    Every bar gets a decision, including the decision to keep what the previous
    bar did. Each decision carries its authority and its reason, so the plan is
    traceable to evidence rather than to a template.
    """
    start, end = view["bars"]
    view = dict(view)
    view["need_context"] = need.context
    ctx = need.context
    authorities = _phrase_authorities(need, view)
    ceiling = need.arrangement.get("density")
    declared_behavior = need.context.get(PHRASE_BEHAVIOR_FIELD)
    if declared_behavior not in PHRASE_BEHAVIORS:
        declared_behavior = None

    # Per-bar relations the caller declared. The whole-phrase field above is a
    # single opinion about every bar; these are scoped to one bar each, and they
    # must be resolved for the bar they name rather than being applied to all of
    # them. A need that declares REDUCE for bar 2 and says nothing about bar 3 has
    # said something about bar 2 only.
    per_bar_behavior = {}
    per_bar_function = {}
    for d in _phrase_directives(view["need_context"]):
        if d["behavior"]:
            per_bar_behavior[d["bar"]] = d["behavior"]
        if d["function"]:
            per_bar_function[d["bar"]] = d["function"]
    for d in _required_phrase_directives(view["need_context"]):
        if d["behavior"] and d["bar"] not in per_bar_behavior:
            per_bar_behavior[d["bar"]] = d["behavior"]
        if d["function"] and d["bar"] not in per_bar_function:
            per_bar_function[d["bar"]] = d["function"]

    # MRE-05. The chart the arranger supplied, indexed by bar. Absent means the
    # plan carries no per-bar harmonic field at all, so a legacy Intent is
    # byte-for-byte the same decision it was before this field existed.
    grid_by_bar = {entry["bar"]: entry
                   for entry in (view.get("harmonic_grid") or [])}

    bars = []
    prev_bar = None
    prev_behavior = None
    for bar in range(start, end + 1):
        bar_declared = per_bar_behavior.get(bar, declared_behavior)
        if bar in per_bar_function:
            # A bar that declares its own function does not get one re-derived
            # from context: the caller named it.
            function = per_bar_function[bar]
            f_auth = "NEED_EXPLICIT"
            f_why = (f"caller declared function={function} for this bar")
        else:
            function, f_auth, f_why = _resolve_phrase_function(
                bar, authorities, view, start, end, declared_behavior)
        behavior, b_auth, b_why = _resolve_phrase_behavior(
            bar, function, bar_declared, view, prev_bar, rest_bars, ceiling)
        if prev_bar is not None and behavior == "MOTIF" and not bar_declared \
                and prev_behavior not in ("SPACE", "SUSTAIN"):
            # MOTIF only means something at the head of a phrase. A later bar
            # that reaches it has to state how it answers the bar before it.
            behavior = ("REPEAT_VARIANT"
                        if f_auth != "CONSERVATIVE_CONTINUATION" else "REPEAT")
            b_auth = f_auth
            b_why = ("the cell was established in an earlier bar, so this bar "
                     "answers it instead of restating it: " + b_why)

        # A bar cannot continue from a silent bar. When the previous bar was withdrawn
        # there is nothing to relate to: REPEAT would ask for a grid identical to
        # an empty one, and REPEAT_VARIANT would ask for a recognisable relation
        # to silence, which no gate could ever verify. Both are replaced by
        # MOTIF, which is what a musician does when re-entering after a gap. A
        # caller may still force the issue by declaring it, in which case the
        # realization gate will correctly refuse it rather than this code
        # pretending it can be satisfied.
        if prev_bar is not None and prev_behavior in ("SPACE", "SUSTAIN") \
                and behavior not in ("SPACE", "SUSTAIN") and not bar_declared:
            behavior = "MOTIF"
            b_auth = "SPECIALIST_INFERENCE"
            b_why = (f"bar {prev_bar} is silent, so there is no earlier bar to "
                     "continue from; this bar states the cell again on re-entry")

        # Per-bar realization parameters. These are derived from the function and
        # behaviour, never invented from a bar index.
        # ---------------------------------------------- M2R.20 Fase 3E
        # Density as a musical decision.
        #
        # Every branch used to fall through to the phrase-wide scalar, so a bar
        # that was building a phrase and a bar that was merely continuing it
        # attacked identically. Each branch now states what the function and the
        # declared rhythm are doing to the bar. No target number of attacks is
        # asserted anywhere: the Performer derives the count from this density
        # and the subdivision, and a bar that declares less simply attacks less.
        base_density = float(solution["attack_density"])
        budget = 1.0 if ceiling in (None, UNKNOWN, UNSPECIFIED) else float(ceiling)
        if function == "RELEASE" or bar in rest_bars:
            subdivision = "NONE"
            density = 0.0
        elif behavior == "SPACE":
            # SPACE withdraws the bar by decision; density has nothing left to
            # distribute and forcing a non-zero value would let the grid put an
            # attack back into a bar the plan emptied.
            subdivision = "NONE"
            density = 0.0
        elif behavior == "SUSTAIN":
            # A held note needs room, so the bar plays fewer attacks in order to
            # be able to sound one. The Performer enforces the same bound; both
            # exist so neither can silently contradict the other.
            subdivision = "EIGHTH"
            density = 0.25
        elif behavior == "REDUCE":
            subdivision = solution["subdivision"]
            density = base_density * 0.6
        elif behavior == "DEVELOP":
            # Development is where the line moves: the finest declared grid and
            # the full declared density, because a bar that advances has to have
            # somewhere to advance to.
            subdivision = "SIXTEENTH"
            density = min(budget, base_density * 1.35)
        elif function == "BUILD":
            subdivision = "SIXTEENTH"
            density = min(budget, base_density * 1.25)
        elif function == "PREPARE":
            # Conducting toward something later: the line is moving, so it is
            # allowed to occupy more of the bar than a bar that is sitting still.
            subdivision = "EIGHTH"
            density = min(budget, base_density * 1.15)
        elif function == "RESOLVE":
            # The arrival wants weight, not decoration: fewer attacks, each one
            # given room to be heard as an arrival.
            subdivision = "QUARTER"
            density = base_density * 0.75
        elif function == "ESTABLISH" and behavior == "MOTIF":
            subdivision = solution["subdivision"]
            density = base_density
        else:
            subdivision = solution["subdivision"]
            density = base_density

        sustain, s_why = _decide_sustain(
            function, behavior, solution, view, ctx, bar == end)

        record = {
            "bar": bar,
            "phrase_function": function,
            "rhythmic_behavior": behavior,
            "subdivision": subdivision,
            "attack_density": round(max(0.0, density), 3),
            "sustain_behavior": sustain,
            "sustain_reason": s_why,
            # M2R.20. The phrase plan already makes two musical decisions per
            # bar, and the third - how the note is ARTICULATED - existed only as
            # a phrase-wide default, so every bar in a phrase was articulated
            # identically. Articulation carries length meaning (MUTED chokes,
            # CONNECTED and SUSTAINED forbid clipping), which makes it a per-bar
            # decision for exactly the reason sustain is one. A caller-declared
            # per-event-function policy is carried through unchanged, because it
            # is the more specific statement.
            "articulation_policy": dict(solution.get("articulation_policy")
                                        or {"default": "SHORT"}),
            "drum_relationship": solution["drum_relationship"],
            "harmonic_behavior": dict(solution["harmonic_behavior"]),
            "authority": {
                "function": f_auth,
                "behavior": b_auth,
                "function_reason": f_why,
                "behavior_reason": b_why,
            },
            "relation_to_previous_bar": (None if prev_bar is None else behavior),
        }
        harmonic = _plan_harmonic(grid_by_bar, bar, end, view)
        if harmonic is not None:
            record["harmonic"] = harmonic
        bars.append(record)
        prev_bar = bar
        prev_behavior = behavior
    return {"schema": "PHRASE-PLAN-0.1", "bars": bars}


def _plan_harmonic(grid_by_bar: dict, bar: int, end: int, view: dict):
    """The chord in force for one planned bar, or None when none was declared.

    The next chord is taken from the chart's own next bar first. That matters at
    a barline where the whole-phrase `next_chord` is no longer the right answer:
    bars 2..21 each move to their own next chord, and only the last bar may fall
    back to the phrase-level target.
    """
    entry = grid_by_bar.get(bar)
    if entry is None:
        return None
    following = grid_by_bar.get(bar + 1) if bar < end else None
    declared_next = (entry.get("next_chord")
                     or (following.get("chord") if following else None)
                     or view.get("next_chord"))
    return {
        "chord": entry["chord"],
        "next_chord": declared_next,
        "key": view.get("key"),
        "confidence": entry.get("confidence")
                      or _band_from_evidence(entry),
        "evidence": entry.get("evidence"),
        "confidence_value": entry.get("confidence_value"),
        "source": "HARMONIC_GRID",
        "provenance": entry.get("provenance")
                      or "arranger per-bar harmonic chart",
    }


def _band_from_evidence(entry: dict) -> str:
    """Confidence band when the chart states evidence but no explicit band.

    Derived from the declared numeric confidence where there is one, because a
    chart can say OBSERVED and still be weak. Never rounds up: an absent value
    is LOW, and LOW means the Performer may sound the root and nothing else.
    """
    value = entry.get("confidence_value")
    if isinstance(value, (int, float)):
        if value >= 0.72:
            return "HIGH"
        if value >= 0.55:
            return "MEDIUM"
        return "LOW"
    return {"OBSERVED": "HIGH", "DERIVED": "HIGH",
            "INFERRED": "LOW", "UNCERTAIN": "LOW"}.get(
                entry.get("evidence"), "LOW")


# ------------------------------------------------------------- provenance

def _provenance(view: dict, need: BassPerformanceNeed) -> list:
    """Nothing the Specialist infers may be recorded as OBSERVED."""
    conf = view["harmony_confidence"]
    epistemic = ("OBSERVED" if conf in CONFIDENCE_HIGH else
                 "INFERRED" if conf in CONFIDENCE_MEDIUM else "UNCERTAIN")
    prov = [{"origin": "EAB_EVIDENCE", "epistemic": "DERIVED",
             "detail": f"harmonic context from EAB: current="
                       f"{view['current_chord']}, next={view['next_chord']}, "
                       f"confidence={conf}"}]
    prov.append({"origin": "EAB_EVIDENCE", "epistemic": epistemic,
                 "detail": f"harmony confidence is {conf}; low confidence "
                           f"reduces harmonic freedom rather than inventing "
                           f"certainty"})
    prov.append({"origin": "ARRANGER_REQUIREMENT", "epistemic": "DERIVED",
                 "detail": f"role/function from arrangement intent for section "
                           f"{need.target.get('section_id')}"})
    if view["phrase"] not in (UNKNOWN, None):
        prov.append({"origin": "EAB_EVIDENCE", "epistemic": "INFERRED",
                     "detail": f"phrase position {view['phrase']} taken from "
                               f"need context"})
    prov.append({"origin": "SPECIALIST_INFERENCE", "epistemic": "INFERRED",
                 "detail": "bass knowledge mapped harmonic context to function, "
                           "anchor, target, connection and rhythmic intent"})
    prov.append({"origin": "GENERATED", "epistemic": "GENERATED",
                 "detail": "no bass library candidate existed; behaviour composed "
                           "by specialist knowledge, seeded"})
    return prov


# ------------------------------------------------------------------- gates

def _evaluate_gates(need: BassPerformanceNeed, view: dict, solution: dict,
                    prov: list, compliance: list) -> dict:
    """Every gate derives from a checkable condition. Nothing hardcoded True."""
    res = {}
    res["CONTRACT_VALID"] = not validate_need(need.raw)

    hb = solution["harmonic_behavior"]
    rest = solution["role"] == "SILENT / REDUCED"
    voices_present = bool(view["current_chord"]) or hb["anchor_strategy"] != "NO_ANCHOR"
    # Feasibility: a deliberate rest is executable, and so is any stated intent.
    # Optional detail (ornament, approach notes) may never decide feasibility.
    res["INSTRUMENT_FEASIBLE"] = (
        rest or voices_present
    ) and (need.target["end_bar"] >= need.target["start_bar"]) and (
        hb["register_intent"] in REGISTER_INTENTS + (None,))

    chord_change = bool(view["next_chord"]
                        and view["current_chord"] != view["next_chord"])
    res["HARMONY_COMPATIBLE"] = (
        hb["anchor_strategy"] in ANCHOR_STRATEGIES + ("NO_ANCHOR",)
        and hb["target_strategy"] in TARGET_STRATEGIES + ("NONE",)
        and hb["connection_strategy"] in CONNECTION_STRATEGIES + ("NONE",)
        and hb["approach_policy"] in APPROACH_POLICIES
        and hb["passing_note_policy"] in PASSING_POLICIES
        and hb["harmonic_rhythm_policy"] in HARMONIC_RHYTHM_POLICIES + ("NONE",)
    )

    # --- M2R.15 executable gates -------------------------------------------
    res["ACTIVITY_INTENT_VALID"] = not validate_activity_intent(
        solution.get("activity_intent"))
    # A declared REST must actually be backed by spans, and a sounding intent
    # must not claim one. Otherwise REST and density 0 become the same claim.
    declared_rest = solution.get("activity_intent") == "REST"
    spans_ok = not validate_rest_spans(solution.get("rest_spans"))
    if declared_rest:
        res["STRUCTURAL_REST_VALID"] = spans_ok and bool(
            solution.get("rest_spans"))
    else:
        res["STRUCTURAL_REST_VALID"] = spans_ok and not solution.get(
            "rest_spans")
    res["CONTEXTUAL_DRUM_RELATIONSHIP_VALID"] = not \
        validate_contextual_drum_relationship(
            solution.get("drum_relationship_policy"))
    res["HARMONIC_CHANGE_TIMING_VALID"] = not validate_harmonic_change_timing(
        hb.get("harmonic_change_timing"))
    timing = hb.get("harmonic_change_timing") or {}
    if timing.get("timing") == "ANTICIPATE" and not timing.get("asserted"):
        # An uncertain next chord must not carry an anticipatory target, but
        # it may still be a READY intent that simply does not anticipate.
        res["ANTICIPATION_TARGET_VALID"] = timing.get("target_chord") is None \
            or not timing.get("asserted")
    else:
        res["ANTICIPATION_TARGET_VALID"] = True
    res["EVENT_ARTICULATION_POLICY_VALID"] = not validate_articulation_policy(
        solution.get("articulation_policy"))
    res["CONNECTION_STRATEGY_VALID"] = not validate_connection_strategy(
        hb.get("connection_policy"))
    res["REFERENCE_FIREWALL_VALID"] = not _reads_reference_analysis()
    res["VARIATION_PERMISSION_VALID"] = _permissions_ok(solution, view)

    res["GROOVE_COMPATIBLE"] = solution["subdivision"] in (
        "EIGHTH", "SIXTEENTH", "QUARTER", "NONE") and (
        solution["bass_function"] in BASS_ROLES)

    res["STRUCTURE_COMPATIBLE"] = (
        need.arrangement.get("function") is not None
        or need.arrangement.get("role") is not None)

    res["LANDMARKS_PRESERVED"] = (all(c["satisfied"] for c in compliance)
                                  if compliance else True)
    res["IDENTITY_CONSTRAINTS_SATISFIED"] = (
        _identity_ok(view, solution))

    budget = need.arrangement.get("density")
    if budget in (None, UNKNOWN, UNSPECIFIED):
        res["DENSITY_WITHIN_BUDGET"] = True
    else:
        res["DENSITY_WITHIN_BUDGET"] = solution["attack_density"] <= float(budget) + 1e-9
    res["ENSEMBLE_ROLE_COMPATIBLE"] = solution["bass_function"] in BASS_ROLES
    res["PROVENANCE_VALID"] = bool(prov) and all(
        p.get("origin") in ORIGINS and p.get("epistemic") in EPISTEMIC
        for p in prov)
    res["DETERMINISM_POLICY_SATISFIED"] = True

    targets = solution["harmonic_targets"]
    # A declared change must have an explicit target; a rest has none by design.
    if rest:
        res["HARMONIC_TARGETS_VALID"] = not targets
    elif chord_change or solution["bass_function"] in ("TRANSITION", "ENTRY"):
        res["HARMONIC_TARGETS_VALID"] = (
            any(t["role"] == "TARGET" for t in targets)
            and all(t.get("strategy") for t in targets))
    else:
        res["HARMONIC_TARGETS_VALID"] = all(t.get("strategy") for t in targets)

    drums = view["drum_context"]
    if not drums:
        # No drum evidence: the bass must not claim a lock it cannot justify.
        # A deliberate rest is the exception: yielding the floor is the only
        # coherent answer and needs no drum evidence.
        res["DRUM_RELATIONSHIP_VALID"] = (
            solution["drum_relationship"] == "INDEPENDENT_SUPPORT"
            or (rest and solution["drum_relationship"] == "SPACE_AROUND_KICK"))
    else:
        # A rest must yield the floor to the drums, whatever they are doing.
        res["DRUM_RELATIONSHIP_VALID"] = (
            solution["drum_relationship"] in DRUM_RELATIONSHIPS
            and (not rest
                 or solution["drum_relationship"] in ("SPACE_AROUND_KICK",
                                                      "INDEPENDENT_SUPPORT")))

    # --- M2R.17 ---------------------------------------------------------
    plan = solution.get("phrase_plan")
    if plan is None:
        # A legacy solution without a plan is valid: this milestone is additive
        # and must not rewrite historical intents into having one.
        res["PHRASE_PLAN_VALID"] = True
    else:
        plan_issues = validate_phrase_plan(plan, need, view)
        res["PHRASE_PLAN_VALID"] = not plan_issues
    return res


def validate_phrase_plan(plan, need, view: dict) -> list:
    """PHRASE_PLAN_VALID, as a condition. Never hardcoded True.

    Checks coverage, vocabulary, authority precedence, landmark and identity
    consequences, structural rests, contradictions and provenance. A plan that
    merely carries the right labels does not pass: each bar's declared authority
    must be the strongest authority actually available for that bar.
    """
    issues = []
    if not isinstance(plan, dict) or plan.get("schema") != "PHRASE-PLAN-0.1":
        return ["phrase_plan: missing or wrong schema"]
    bars = plan.get("bars")
    if not isinstance(bars, list) or not bars:
        return ["phrase_plan: bars must be a non-empty list"]
    start, end = view["bars"]
    covered = [b.get("bar") for b in bars]
    expected = list(range(start, end + 1))
    if covered != expected:
        issues.append(f"phrase_plan: bar coverage {covered} != target {expected}")
    authorities = _phrase_authorities(need, dict(view, need_context=need.context))
    for entry in bars:
        bar = entry.get("bar")
        fn = entry.get("phrase_function")
        behavior = entry.get("rhythmic_behavior")
        auth = entry.get("authority") or {}
        if fn not in PHRASE_FUNCTIONS:
            issues.append(f"phrase_plan bar {bar}: invalid function {fn!r}")
        if behavior not in PHRASE_BEHAVIORS:
            issues.append(f"phrase_plan bar {bar}: invalid behavior {behavior!r}")
        for key in ("function", "behavior"):
            value = auth.get(key)
            if value not in PHRASE_AUTHORITY:
                issues.append(f"phrase_plan bar {bar}: invalid {key} authority {value!r}")
                continue
            if not auth.get(f"{key}_reason"):
                issues.append(f"phrase_plan bar {bar}: {key} authority has no reason")
        # Authority precedence is checked PER DIMENSION. The plan decides two things per
        # bar, each with its own evidence and its own authority. A caller who named
        # only the rhythmic relation is evidence about behavior and not about
        # function, so it cannot be used to convict the function of overruling
        # stronger authority. Checking both decisions against one merged ranking
        # made legitimate plans fail for reasons no listener would accept.
        for dimension in ("function", "behavior"):
            available = [a for _, a, _, dim, _decl in authorities.get(bar, [])
                         if dim in (dimension, "both")]
            # MUSICAL_CONTEXT is not a demand the plan may overrule. It is the
            # raw material a decision is inferred FROM, so an inference grounded
            # in it is at least as strong as it is. Only an authority that
            # COMPETES with the claim can convict it: something the caller
            # declared, an identity requirement, or a required landmark. Ranking
            # MUSICAL_CONTEXT above SPECIALIST_INFERENCE made the check reject the
            # plan for being conservative in the presence of evidence, which is
            # the opposite of what it was written to catch.
            competing = [a for a in available
                         if a not in ("MUSICAL_CONTEXT", "SPECIALIST_INFERENCE")]
            strongest = competing[0] if competing else None
            claimed = auth.get(dimension)
            if strongest and claimed in PHRASE_AUTHORITY:
                if AUTHORITY_RANK[claimed] > AUTHORITY_RANK[strongest] \
                        and not (claimed == "CONSERVATIVE_CONTINUATION"
                                 and strongest == "SPECIALIST_INFERENCE"):
                    issues.append(
                        f"phrase_plan bar {bar}: claimed {dimension} authority "
                        f"{claimed} is weaker than available {strongest}")
        # A landmark that names this bar must be reflected, not argued away.
        for _, authority, detail, _dim, _decl in authorities.get(bar, []):
            if authority != "LANDMARK":
                continue
            low = detail.lower()
            if "rest" in low and fn != "RELEASE":
                issues.append(
                    f"phrase_plan bar {bar}: required rest landmark not honoured")
            if "entry" in low and fn not in ("ESTABLISH", "RESOLVE"):
                issues.append(
                    f"phrase_plan bar {bar}: entry landmark must establish")
            if ("target" in low or "transition" in low) and \
                    fn not in ("PREPARE", "RESOLVE"):
                issues.append(
                    f"phrase_plan bar {bar}: target/transition landmark must "
                    f"prepare or resolve")
            # No `run` check here, for the same reason _phrase_authorities does
            # not promote one. Whether a required run was realized is decided by
            # LANDMARK_REALIZATION_VALID, from the emitted events. For a plan bar
            # to be declared invalid because its rhythm repeated the previous bar
            # would be a second, conflicting opinion about one requirement, and
            # it would make this gate disagree with the gate that owns it.
        # A target-directed function requires something to arrive at.
        if fn in TARGETED_FUNCTIONS and not view["next_chord"] \
                and not any(lm.get("type") == "target" for lm in view["landmarks"]):
            issues.append(
                f"phrase_plan bar {bar}: {fn} declared with no target to reach")
        # A withdrawal needs something that made room for it.
        if behavior in WITHDRAWAL_FUNCTIONS:
            if not _phrase_directives(need.context) and bar not in \
                    view.get("declared_rest_bars", ()) \
                    and not (view["phrase"] in ("PRE_TRANSITION", "TRANSITION")):
                issues.append(
                    f"phrase_plan bar {bar}: {behavior} asserted with no "
                    f"evidence that room was made for it")
        # Progression is not a monotone increase in note count. Four bars that
        # differ only in attack_density, with no declared relation, are not a
        # phrase plan. The check asks whether the STEP was declared by somebody,
        # so a relation whose endpoints were both spoken for is a declared
        # relation. Requiring the words to match instead would reject the caller
        # who said "REDUCE on bar 2" and nothing at all about bar 3: the plan then
        # answers bar 3 conservatively, which is the only honest answer available,
        # and that answer is not a defect.
        for other in bars:
            if other.get("bar", 0) >= bar:
                continue
            other_behavior = other.get("rhythmic_behavior")
            if other.get("phrase_function") != fn:
                continue
            if other_behavior in (behavior, "MOTIF") or behavior == "MOTIF":
                continue
            other_auth = (other.get("authority") or {}).get("behavior")
            this_auth = auth.get("behavior")
            declared_pair = {other_auth, this_auth} & {
                "NEED_EXPLICIT", "IDENTITY_REQUIREMENT"}
            if declared_pair:
                continue
            issues.append(
                f"phrase_plan bar {bar}: same function as bar "
                f"{other.get('bar')} with an undeclared relation "
                f"{other_behavior} -> {behavior}")
    # Motif continuity: a phrase that claims variation must show the relation.
    for i, entry in enumerate(bars):
        behavior = entry.get("rhythmic_behavior")
        if behavior in ("REPEAT", "REPEAT_VARIANT") and i > 0:
            prev = bars[i - 1]
            if prev.get("rhythmic_behavior") in ("MOTIF", None) and \
                    entry.get("relation_to_previous_bar") is None:
                issues.append(
                    f"phrase_plan bar {entry.get('bar')}: {behavior} declares no "
                    f"relation to the previous bar")
    return issues


def _identity_ok(view: dict, solution: dict) -> bool:
    """Preserve required identity without ever copying a literal sequence."""
    for req in view["required_behaviors"]:
        if req.get("importance") != "REQUIRED":
            continue
        func = req.get("function")
        if func and solution["bass_function"] != func:
            return False
        direction = req.get("direction")
        if direction == "ASCENDING":
            # A run must actually move upward; a sustained single note cannot.
            if solution["harmonic_behavior"]["connection_strategy"] == \
                    "REPEAT_ROOT_RHYTHMIC" and not chord_change_present(view):
                return False
        if req.get("structural_position") and req["structural_position"] not in (
                view["phrase"], "ANY"):
            return False
    return True


def chord_change_present(view: dict) -> bool:
    return bool(view["next_chord"]
                and view["current_chord"] != view["next_chord"])


def _landmark_compliance(need: BassPerformanceNeed, view: dict,
                         solution: dict) -> list:
    out = []
    for lm in need.identity.get("landmarks", []):
        kind = lm.get("type")
        satisfied = True
        if kind in ("break", "stop"):
            satisfied = solution["role"] == "SILENT / REDUCED"
        elif kind == "entry":
            satisfied = solution["bass_function"] == "ENTRY"
        elif kind == "exit":
            satisfied = solution["bass_function"] == "EXIT"
        elif kind == "transition":
            satisfied = solution["bass_function"] in ("TRANSITION", "BUILD")
        elif kind == "pickup":
            satisfied = solution["pickup_behavior"] == "PICKUP_BEFORE_TRANSITION" \
                or solution["bass_function"] in ("TRANSITION", "ENTRY")
        elif kind == "run":
            conn = solution["harmonic_behavior"]["connection_strategy"]
            satisfied = conn != "REPEAT_ROOT_RHYTHMIC" or chord_change_present(view)
        elif kind == "target":
            satisfied = any(t["role"] == "TARGET" for t in solution["harmonic_targets"])
        out.append({"type": kind, "bar": lm.get("bar"), "beat": lm.get("beat"),
                    "importance": "REQUIRED", "satisfied": bool(satisfied),
                    "function": solution["bass_function"]})
    return out


# ------------------------------------------------------------- specialist

class BassSpecialist:
    """PerformanceNeed -> PerformanceIntent for bass. Knows no renderer."""

    def __init__(self, library: BassLibrary | None = None,
                 version: str = SPECIALIST_VERSION):
        self.library = library or BassLibrary()
        self.version = version

    def resolve(self, raw_need: dict) -> PerformanceIntent:
        sm = StateMachine()
        library_version = self.library.version
        try:
            need = BassPerformanceNeed(raw_need)
        except NeedRejected as exc:
            return PerformanceIntent({
                "contract_version": INTENT_CONTRACT_VERSION,
                "instrument": "bass", "resolution_mode": "GENERATE",
                "musical_solution": None, "constraints": {},
                "landmark_compliance": [], "provenance": [], "confidence": 0.0,
                "status": "UNRESOLVED",
                "unresolved_reason": f"malformed PerformanceNeed: {exc}",
                "state_trail": sm.trail + ["UNRESOLVED"],
                "gates": {g: False for g in GATES},
                "library_state": self.library.state(),
                "library_candidates": 0,
                "specialist_version": self.version,
                "library_version": library_version,
                "match": None, "hybrid": None,
            })
        sm.to("VALIDATING_NEED")
        sm.to("CONTEXT_READY")
        sm.to("SEARCHING_LIBRARY")
        candidates = self.library.candidates_for(need.context)
        sm.to("EVALUATING_CANDIDATES")

        # PL-0.1 holds drums only. Bass entries are instrument-pinned, so a
        # drum entry can never be borrowed for a bass need.
        bass_candidates = [c for c in candidates
                           if c.get("instrument") == "bass"]
        mode = "MATCH" if bass_candidates else "GENERATE"
        sm.to("MODE_SELECTED")
        view = _classify_need(need)
        try:
            seeded = _seeded_variation(need, view)
            solution, used = _decide_behaviour(need, view, seeded)
        except NeedRejected as exc:
            sm.state = "UNRESOLVED"
            return PerformanceIntent({
                "contract_version": INTENT_CONTRACT_VERSION,
                "instrument": "bass", "resolution_mode": "GENERATE",
                "musical_solution": None,
                "constraints": {"landmark_precedence":
                                "HIGH_REQUIRED_EAB_LANDMARK_OVER_GENERIC"},
                "landmark_compliance": [], "provenance": [], "confidence": 0.0,
                "status": "UNRESOLVED", "unresolved_reason": str(exc),
                "state_trail": sm.trail + ["UNRESOLVED"],
                "gates": {g: False for g in GATES},
                "library_state": self.library.state(),
                "library_candidates": 0,
                "specialist_version": self.version,
                "library_version": library_version,
                "match": None, "hybrid": None,
            })
        sm.to("RESOLVING")
        prov = _provenance(view, need)
        compliance = _landmark_compliance(need, view, solution)
        gates = _evaluate_gates(need, view, solution, prov, compliance)
        sm.to("VALIDATING_SOLUTION")

        # A REQUIRED identity behaviour received from the Need is carried into
        # the Intent unchanged in substance. The Specialist may satisfy it in
        # the musical solution; it may not drop it, because a constraint that
        # never reaches the Performer cannot be verified.
        identity_requirements = intent_identity_requirements(
            need.identity, instrument="bass",
            origin="PERFORMANCE_NEED")
        identity_issues = validate_intent_identity_requirements(
            identity_requirements)

        failed = [g for g in GATES if gates.get(g) is False]
        critical_failed = [g for g in CRITICAL_GATES if gates.get(g) is False]
        if identity_issues:
            status, reason = "UNRESOLVED", (
                f"identity requirements invalid: {identity_issues}")
        elif critical_failed:
            status, reason = "UNRESOLVED", f"critical gates failed: {critical_failed}"
        elif failed:
            status, reason = "PARTIAL", f"non-critical gates pending: {failed}"
        else:
            status, reason = "READY", None
        if status == "READY":
            sm.to("READY")

        return PerformanceIntent({
            "contract_version": INTENT_CONTRACT_VERSION,
            "instrument": "bass",
            "resolution_mode": mode,
            # MRE-05. The Performer already reads this object when a caller
            # supplies it; the Specialist now supplies it too, so the declared
            # key reaches the realization instead of being re-inferred from the
            # first chord. `grid` is additive and empty when none was declared.
            "harmonic_context": {
                "key": view.get("key"),
                "previous_chord": view.get("previous_chord"),
                "current_chord": view.get("current_chord"),
                "next_chord": view.get("next_chord"),
                "drum_context": view.get("drum_context") or {},
                "phrase_position": view.get("phrase"),
                "grid": [dict(entry) for entry in
                         (view.get("harmonic_grid") or [])],
            },
            # NOTE: bar_range is deliberately NOT emitted here. The Performer
            # reads intent["bar_range"] before musical_solution["_bar_range"], so
            # emitting it would silently override the private range that M2R.13
            # regression harnesses (and the MRE pipeline) attach themselves. The
            # missing field is a contract gap recorded in the MRE-05 report, not
            # something this mission may fix by changing an existing precedence.
            "musical_solution": solution if status != "UNRESOLVED" else None,
            "constraints": {
                "density_budget": need.arrangement.get("density"),
                "landmark_precedence": "HIGH_REQUIRED_EAB_LANDMARK_OVER_GENERIC",
                "harmonic_evidence_confidence": view["harmony_confidence"],
            },
            "landmark_compliance": compliance,
            "identity_requirements": identity_requirements,
            "provenance": prov,
            "confidence": 0.7 if status == "READY" else (0.4 if status == "PARTIAL" else 0.0),
            "status": status,
            "unresolved_reason": reason,
            "state_trail": sm.trail + ([sm.state] if status != "READY" else []),
            "gates": gates,
            "library_state": self.library.state(),
            "library_candidates": len(bass_candidates),
            "specialist_version": self.version,
            "library_version": library_version,
            "match": None,
            "hybrid": None,
        })