"""Shared Specialist architecture (M2R.12).

Extracted from the frozen drum Specialist WITHOUT changing its behaviour:
these pieces were already instrument-agnostic, and duplicating them for a
second instrument would have created two contracts that drift apart.

Genuinely generic: the PerformanceNeed / PerformanceIntent envelope and its
validator, the state machine, the library container, the resolution modes and
the provenance vocabulary.

Deliberately NOT here: phrase positions, landmark kinds, feasibility gates and
musical decision logic. Those are instrument knowledge and belong to each
Specialist.

The drum Specialist keeps its own constants and behaviour; this module does not
re-export or override them.
"""
from __future__ import annotations

import json

SPECIALIST_ARCHITECTURE_VERSION = "SPECIALIST-ARCH-0.1"

NEED_CONTRACT_VERSION = "PERF-NEED-0.1"
INTENT_CONTRACT_VERSION = "PERF-INTENT-0.1"
LIBRARY_VERSION = "PERF-LIBRARY-0.1"

UNKNOWN = "UNKNOWN"
UNSPECIFIED = "UNSPECIFIED"

RESOLUTION_MODES = ("MATCH", "HYBRID", "GENERATE")
INTENT_STATUSES = ("READY", "PARTIAL", "UNRESOLVED")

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

NEED_REQUIRED = ("contract_version", "song_id", "instrument", "target",
                 "musical_context", "arrangement_intent",
                 "identity_requirements", "library_policy",
                 "similarity_policy", "generation_policy")
IDENTITY_REQUIRED = ("landmarks", "structural_requirements",
                     "rhythmic_requirements", "required_behaviors")

# Provenance origins shared by every Specialist. A Specialist may never create
# OBSERVED evidence: it only reads what the EAB already established.
ORIGINS = ("EAB_EVIDENCE", "ARRANGER_REQUIREMENT", "SPECIALIST_INFERENCE",
           "GENERATED", "PERFORMANCE_LIBRARY")
EPISTEMIC = ("OBSERVED", "DERIVED", "INFERRED", "GENERALIZED", "CURATED",
             "GENERATED", "UNCERTAIN")

# Renderer vocabulary that must never appear inside a need or an intent.
FORBIDDEN_IN_NEED = ("sfz", "vst", "sfizz", "fluid", "black_pearl",
                     "red_zeppelin", "sample", "preset", "drumkit", ".wav",
                     "jack")


class NeedRejected(ValueError):
    """The need cannot be validated."""


class StateMachineError(RuntimeError):
    """An illegal state transition was attempted."""


def validate_common_need(need, *, instrument: str,
                         phrase_positions: tuple,
                         landmark_kinds: tuple,
                         context_required: tuple,
                         extra_validator=None) -> list:
    """Envelope validation shared by every Specialist.

    Instrument knowledge (phrase positions, landmark kinds, required musical
    context) is supplied by the caller, so this stays generic.
    """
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
    if need.get("instrument") != instrument:
        issues.append(f"instrument must be {instrument!r} for this Specialist")
    target = need.get("target")
    if not isinstance(target, dict):
        issues.append("target must be an object")
    else:
        for key in ("section_id", "start_bar", "end_bar", "role"):
            if key not in target:
                issues.append(f"target: missing field {key}")
        for key in ("start_bar", "end_bar"):
            val = target.get(key)
            if not isinstance(val, int) or val < 1:
                issues.append(f"target.{key} must be a positive int")
        if (isinstance(target.get("start_bar"), int)
                and isinstance(target.get("end_bar"), int)
                and target["end_bar"] < target["start_bar"]):
            issues.append("target.end_bar precedes start_bar")
    ctx = need.get("musical_context")
    if not isinstance(ctx, dict):
        issues.append("musical_context must be an object")
    else:
        issues += [f"musical_context: missing field {k}" for k in context_required
                   if k not in ctx]
        pp = ctx.get("phrase_position")
        if pp is not None and pp not in phrase_positions and pp != UNKNOWN:
            issues.append(f"musical_context.phrase_position invalid: {pp!r}")
        for key in ("energy", "density"):
            if key in ctx:
                val = ctx.get(key)
                if val not in (UNKNOWN, UNSPECIFIED) and not isinstance(
                        val, (int, float)):
                    issues.append(f"musical_context.{key} must be numeric or "
                                  f"{UNKNOWN}")
                elif isinstance(val, (int, float)) and not (0.0 <= val <= 1.0):
                    issues.append(f"musical_context.{key} must be within [0,1]")
        for key in ("groove", "subdivision", "feel"):
            if key in ctx and ctx.get(key) is None:
                issues.append(f"musical_context.{key} must be present")
    ident = need.get("identity_requirements")
    if not isinstance(ident, dict):
        issues.append("identity_requirements must be an object")
    else:
        issues += [f"identity_requirements: missing field {k}"
                   for k in IDENTITY_REQUIRED if k not in ident]
        landmarks = ident.get("landmarks")
        if not isinstance(landmarks, list):
            issues.append("identity_requirements.landmarks must be a list")
        else:
            for i, lm in enumerate(landmarks):
                if not isinstance(lm, dict) or "type" not in lm:
                    issues.append(f"landmarks[{i}] must be an object with a type")
                    continue
                if lm["type"] not in landmark_kinds:
                    issues.append(f"landmarks[{i}]: unsupported type "
                                  f"{lm['type']!r}; accepted "
                                  f"{list(landmark_kinds)}")
    for key in ("library_policy", "similarity_policy", "generation_policy"):
        if not isinstance(need.get(key), dict):
            issues.append(f"{key} must be an object")
    blob = repr(need).lower()
    leaked = [w for w in FORBIDDEN_IN_NEED if w in blob]
    if leaked:
        issues.append(f"renderer/sample vocabulary leaked into need: {leaked}")
    if extra_validator is not None:
        issues += list(extra_validator(need) or [])
    return issues


class PerformanceNeed:
    """Validated, renderer-agnostic musical need."""

    def __init__(self, raw: dict):
        self.raw = raw
        self.issues = validate_common_need(raw, instrument="drums",
                                          phrase_positions=(),
                                          landmark_kinds=(),
                                          context_required=())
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
        return json.dumps(self.raw, sort_keys=True, ensure_ascii=False)


# Fields a required_behavior may declare. The Need owns these names; the Intent
# receives them under explicit, instrument-neutral names. A field absent from
# the Need stays absent here: a missing constraint is never invented.
BEHAVIOR_CONSTRAINT_FIELDS = {
    "direction": "melodic_direction",
    "target": "target",
    "harmonic_relationship": "harmonic_relationship",
    "rhythmic_contour": "rhythmic_contour",
}

# Variation permission is tri-state. The M2R.13.1 booleans conflated
# "forbidden" with "nobody said", which is an epistemic claim the model could
# not support.
PERMISSION_UNSPECIFIED = "UNSPECIFIED"
PERMISSION_ALLOWED = "ALLOWED"
PERMISSION_FORBIDDEN = "FORBIDDEN"
PERMISSIONS = (PERMISSION_UNSPECIFIED, PERMISSION_ALLOWED,
               PERMISSION_FORBIDDEN)

# How far a Performer may vary while still realizing the requirement. Every
# dimension is UNSPECIFIED unless the Need actually stated it: the M2R.13.1
# version defaulted these to booleans, which asserted "forbidden" for
# something nobody had said. A dimension nobody mentioned is not a prohibition.
# It means the module's conservative default applies, and provenance says
# DEFAULT_POLICY rather than ARRANGER_REQUIREMENT.
DEFAULT_VARIATION_ALLOWED = {
    "passing_notes": PERMISSION_UNSPECIFIED,
    "ornamentation": PERMISSION_UNSPECIFIED,
    "articulation": PERMISSION_UNSPECIFIED,
    "microtiming": PERMISSION_UNSPECIFIED,
    "voicing": PERMISSION_UNSPECIFIED,
}


def intent_identity_requirements(identity: dict, *, instrument: str,
                                 origin: str) -> list:
    """Carry REQUIRED identity behaviours from a Need into a PerformanceIntent.

    A Specialist may interpret an identity requirement and may satisfy it in
    the musical solution, but it may not drop it: a constraint that reaches the
    Specialist and never reaches the Performer cannot be verified, only
    silently forgotten. This mapping is instrument-neutral, so it serves a bass
    run, a guitar riff, a piano motif, a drum function or a solo phrase
    without any of them needing its own contract.

    Only REQUIRED behaviours are carried. An empty list means the Need
    declared none, which is different from the field being absent.
    """
    out = []
    if not isinstance(identity, dict):
        return out
    for index, behaviour in enumerate(identity.get("required_behaviors") or []):
        if not isinstance(behaviour, dict):
            continue
        if behaviour.get("importance") != "REQUIRED":
            continue
        constraints = {}
        for source, dest in BEHAVIOR_CONSTRAINT_FIELDS.items():
            if behaviour.get(source) is not None:
                constraints[dest] = behaviour[source]
        # A permission the Need actually stated is an arranger requirement. A
        # permission it did not state stays UNSPECIFIED and is marked as such,
        # so the provenance never claims the arranger forbade something they
        # were silent about.
        declared_permissions = {}
        for field in ('passing_notes', 'ornamentation', 'articulation',
                      'microtiming', 'voicing'):
            if behaviour.get(field) is not None:
                declared_permissions[field] = normalize_permission(
                    behaviour[field])
        variation = dict(DEFAULT_VARIATION_ALLOWED)
        variation.update(declared_permissions)
        origin_label = ("ARRANGER_REQUIREMENT" if declared_permissions
                        else "DEFAULT_POLICY_NOT_DECLARED_BY_NEED")
        requirement = {
            "requirement_id": (f"{instrument.upper()}-IDENTITY-{index:02d}"),
            "type": behaviour.get("type"),
            "importance": "REQUIRED",
            "musical_function": behaviour.get("function"),
            "structural_position": behaviour.get("structural_position"),
            "constraints": constraints,
            "variation_allowed": variation,
            "variation_allowed_origin": origin_label,
            "source_origin": origin,
        }
        # Absent stays absent: an explicit None would read as a declared value.
        for optional in ("type", "musical_function", "structural_position"):
            if requirement[optional] is None:
                del requirement[optional]
        out.append(requirement)
    return out


def identity_requirement_ids(requirements) -> list:
    """Requirement ids in declaration order, for end-to-end traceability."""
    if not isinstance(requirements, list):
        return []
    return [r.get("requirement_id") for r in requirements
            if isinstance(r, dict) and r.get("requirement_id")]


def validate_intent_identity_requirements(requirements) -> list:
    """Structural check for the Intent-side identity block.

    Deliberately permissive about content: this validates that what IS present
    is coherent, never that a constraint exists. An absent block is legal for
    backward compatibility with intents produced before M2R.13.1.
    """
    issues = []
    if requirements is None:
        return issues
    if not isinstance(requirements, list):
        return ["identity_requirements must be a list when present"]
    for i, req in enumerate(requirements):
        if not isinstance(req, dict):
            issues.append(f"identity_requirements[{i}] must be an object")
            continue
        for field in ("requirement_id", "importance", "constraints"):
            if field not in req:
                issues.append(f"identity_requirements[{i}] missing {field}")
        if req.get("importance") != "REQUIRED":
            issues.append(f"identity_requirements[{i}].importance must be "
                          f"REQUIRED")
        if not isinstance(req.get("constraints"), dict):
            issues.append(f"identity_requirements[{i}].constraints must be an "
                          f"object")
    return issues


# ------------------------------------------------ M2R.15 semantic extensions
# Every addition here is additive to PERF-NEED-0.1 / PERF-INTENT-0.1 and is
# justified by a model gap recorded in M2R.14. Nothing was copied from the
# observed performance: these are capabilities, not templates.

# GAP-01. REST is a deliberate musical decision to not play. It is not BREAK
# (a structural landmark), not UNRESOLVED (an inability), and not density 0
# (a quantity). SPARSE is the middle: play, but with room.
ACTIVITY_INTENTS = ("ACTIVE", "SPARSE", "REST")

# GAP-02. The M2R.14 evidence showed kick alignment of 0.80 in one drum
# groove family and 0.25 in another. A single relationship for a whole intent
# cannot express that, so the relationship may vary by musical context.
DRUM_RELATIONSHIPS = ("LOCK_WITH_KICK", "PARTIAL_LOCK",
                      "INDEPENDENT_SUPPORT", "SPACE_AROUND_KICK")
# Contexts are musical, never positional. A bar number would encode this one
# song and would not survive the move to another excerpt.
DRUM_CONTEXT_TYPES = ("PHRASE_POSITION", "GROOVE_FAMILY",
                      "TRANSITION_STATE", "SECTION")

# GAP-03. Default is ON_CHANGE so that declaring nothing preserves every
# historical behaviour. ANTICIPATE is never a default.
HARMONIC_CHANGE_TIMINGS = ("ON_CHANGE", "ANTICIPATE", "DELAY", "CONTEXTUAL")
# Anticipation is expressed in musical time, not milliseconds. The observed
# leads in M2R.14 were 0.095-0.107 s at 116.06597 BPM, i.e. about 0.2 beat, so
# a subdivision is the natural unit rather than the raw millisecond figure.
ANTICIPATION_UNITS = ("SUBDIVISION", "BEAT")

# GAP-05. LEAP_CONNECT is a capability, never a default. STEPWISE_CONNECT stays
# the default so that every pre-M2R.15 intent is unaffected.
CONNECTION_STRATEGIES = ("STEPWISE_CONNECT", "REPEAT_OR_HOLD", "LEAP_CONNECT",
                         "NONE")

# GAP-04. Articulation may differ per event function. The Specialist supplies
# the policy; the Performer resolves each event and records why.
ARTICULATION_INTENTS = ("SHORT", "SUSTAINED", "CONNECTED", "ACCENTED", "MUTED")
ARTICULATABLE_ROLES = ("ANCHOR", "SUPPORT", "TARGET", "PASSING", "APPROACH",
                       "TRANSITION_TARGET")


def generation_namespace_is_clean(namespace) -> bool:
    """Does this module's namespace hold anything from the reference analysis?

    The M2R.14 analysis is engineering evidence. It may justify a capability but
    it may never become a runtime input, and the cheapest honest way to see
    whether it did is to inspect what the generation module actually holds.

    This is deliberately not a check on ``sys.modules``. Whether some unrelated
    module imported the analysis is not a property of this module, and treating
    it as one makes a valid generation fail for an unrelated reason. What does
    belong to this module is every name in its own namespace, so a leaked
    ``from .bass_analysis import ...`` is caught here.

    The exhaustive source scan lives in the test suite, where reading files is
    free.
    """
    forbidden = ("bass_analysis", "bass_performance_observations",
                 "bass_performance_abstraction",
                 "bass_generalizability_candidates")
    for name, value in list(namespace.items()):
        if name.startswith("__"):
            continue
        origin = f"{getattr(value, '__module__', '') or ''} " \
                 f"{getattr(value, '__name__', '') or ''}"
        if isinstance(value, bytes):
            origin += value.decode("utf-8", "replace")
        elif isinstance(value, str):
            # A path or filename bound into the module is just as much a
            # runtime dependency as the module object itself.
            origin += value
        if any(token in origin for token in forbidden):
            return False
    return True


def chord_symbol_is_readable(symbol) -> bool:
    """Can this chord symbol be relied on as a harmony statement?

    A Specialist needs this to decide whether it may commit to a harmonic
    outcome, and it must be answerable without any pitch machinery: deciding
    what to assert is not the same as deciding which note to play.
    """
    if not isinstance(symbol, str) or not symbol.strip():
        return False
    text = symbol.strip()
    if text.upper() in ("UNKNOWN", "UNCERTAIN", "N", "NONE", "?"):
        return False
    if text[0].upper() not in "CDEFGAB":
        return False
    # A bare letter is a complete major triad symbol ("C", "G"). It is only
    # unreadable if what follows the root is not a plausible quality.
    remainder = text[1:].strip().lower()
    if not remainder:
        return True
    return remainder in ("m", "min", "minor", "maj", "major", "dim", "sus",
                         "sus4", "aug", "m7", "min7", "maj7", "7", "9", "6",
                         "m6", "add9")


def normalize_permission(value):
    """Map any historical or incoming spelling onto the tri-state.

    A bare boolean from a pre-M2R.15 intent is read as an explicit decision,
    because that is how it executed. Where it came from a default rather than
    from the Need, the caller is expected to say so in provenance instead of
    presenting it as an arranger requirement.
    """
    if value is None:
        return PERMISSION_UNSPECIFIED
    if isinstance(value, str):
        upper = value.upper()
        if upper in PERMISSIONS:
            return upper
        if upper in ("TRUE", "YES", "PERMITTED"):
            return PERMISSION_ALLOWED
        if upper in ("FALSE", "NO", "DENIED"):
            return PERMISSION_FORBIDDEN
        return PERMISSION_UNSPECIFIED
    if isinstance(value, bool):
        return PERMISSION_ALLOWED if value else PERMISSION_FORBIDDEN
    return PERMISSION_UNSPECIFIED


def permission_map(values) -> dict:
    """Every variation dimension carries a permission, unspecified by default."""
    source = values if isinstance(values, dict) else {}
    return {key: normalize_permission(source.get(key))
            for key in ('passing_notes', 'ornamentation', 'articulation',
                        'microtiming', 'voicing')}


def permission_allows(permissions, dimension) -> bool:
    """Does `dimension` permit variation?

    UNSPECIFIED does not forbid. It means nobody stated a preference, so the
    module's conservative default applies and provenance says so rather than
    claiming an arranger requirement.
    """
    if normalize_permission(permissions.get(dimension)) == PERMISSION_FORBIDDEN:
        return False
    return True


def validate_activity_intent(value) -> list:
    issues = []
    if value is None:
        return issues
    if value not in ACTIVITY_INTENTS:
        issues.append(f"activity_intent must be one of {ACTIVITY_INTENTS}, "
                      f"got {value!r}")
    return issues


def validate_rest_spans(spans) -> list:
    """A rest span must be structurally described, never an arbitrary timeline."""
    issues = []
    if spans is None:
        return issues
    if not isinstance(spans, list):
        return ["rest_spans must be a list when present"]
    for i, span in enumerate(spans):
        if not isinstance(span, dict):
            issues.append(f"rest_spans[{i}] must be an object")
            continue
        for field in ('start_bar', 'end_bar', 'importance'):
            if field not in span:
                issues.append(f"rest_spans[{i}] missing {field}")
        if 'start_bar' in span and 'end_bar' in span:
            try:
                if int(span['end_bar']) < int(span['start_bar']):
                    issues.append(f"rest_spans[{i}] ends before it starts")
            except (TypeError, ValueError):
                issues.append(f"rest_spans[{i}] bar range is not numeric")
    return issues


def validate_contextual_drum_relationship(spec) -> list:
    issues = []
    if spec is None:
        return issues
    default = spec.get('default')
    if default is not None and default not in DRUM_RELATIONSHIPS:
        issues.append(f"drum relationship default {default!r} is not permitted")
    overrides = spec.get('contextual_overrides') or []
    if not isinstance(overrides, list):
        return ["contextual_overrides must be a list when present"]
    for i, override in enumerate(overrides):
        if not isinstance(override, dict):
            issues.append(f"contextual_overrides[{i}] must be an object")
            continue
        if override.get('relationship') not in DRUM_RELATIONSHIPS:
            issues.append(f"contextual_overrides[{i}].relationship "
                          f"{override.get('relationship')!r} is not permitted")
        ctx = override.get('context_type')
        if ctx not in DRUM_CONTEXT_TYPES:
            issues.append(f"contextual_overrides[{i}].context_type {ctx!r} "
                          f"must be a musical context, not a position")
        if not override.get('context_value'):
            issues.append(f"contextual_overrides[{i}] needs a context_value")
        if override.get('bar_from') is not None \
                or override.get('bar_to') is not None:
            issues.append(f"contextual_overrides[{i}] must not encode bar "
                          f"numbers; that would be song-specific")
    return issues


def validate_harmonic_change_timing(spec) -> list:
    issues = []
    if spec is None:
        return issues
    if isinstance(spec, str):
        if spec not in HARMONIC_CHANGE_TIMINGS:
            issues.append(f"harmonic_change_timing {spec!r} is not permitted")
        return issues
    if not isinstance(spec, dict):
        return ["harmonic_change_timing must be a string or an object"]
    timing = spec.get('timing')
    if timing is not None and timing not in HARMONIC_CHANGE_TIMINGS:
        issues.append(f"harmonic_change_timing.timing {timing!r} "
                      f"is not permitted")
    unit = spec.get('unit')
    if unit is not None and unit not in ANTICIPATION_UNITS:
        issues.append(f"harmonic_change_timing.unit {unit!r} is not permitted")
    window = spec.get('window_beats')
    if window is not None:
        try:
            if float(window) <= 0:
                issues.append("harmonic_change_timing.window_beats must be "
                              "positive")
        except (TypeError, ValueError):
            issues.append("harmonic_change_timing.window_beats must be numeric")
    return issues


def validate_articulation_policy(policy) -> list:
    issues = []
    if policy is None:
        return issues
    if not isinstance(policy, dict):
        return ["articulation_policy must be an object when present"]
    default = policy.get('default')
    if default is not None and default not in ARTICULATION_INTENTS:
        issues.append(f"articulation default {default!r} is not permitted")
    by_role = policy.get('by_event_function') or {}
    if not isinstance(by_role, dict):
        return ["articulation by_event_function must be an object"]
    for role, value in by_role.items():
        if value not in ARTICULATION_INTENTS:
            issues.append(f"articulation for {role} is {value!r}, not permitted")
        if role not in ARTICULATABLE_ROLES:
            issues.append(f"articulation target role {role!r} is not a "
                          f"Performer event function")
    return issues


def validate_connection_strategy(spec) -> list:
    issues = []
    if spec is None:
        return issues
    if isinstance(spec, str):
        if spec not in CONNECTION_STRATEGIES:
            issues.append(f"connection strategy {spec!r} is not permitted")
        return issues
    if not isinstance(spec, dict):
        return ["connection strategy must be a string or an object"]
    strategy = spec.get('strategy')
    if strategy is not None and strategy not in CONNECTION_STRATEGIES:
        issues.append(f"connection strategy {strategy!r} is not permitted")
    if strategy == 'LEAP_CONNECT':
        for field in ('target', 'harmonic_justification'):
            if not spec.get(field):
                issues.append(f"LEAP_CONNECT requires {field}: a leap without "
                              f"a stated target is an arbitrary leap")
        maximum = spec.get('maximum_interval_semitones')
        if maximum is not None:
            try:
                if int(maximum) <= 0:
                    issues.append("LEAP_CONNECT maximum interval must be "
                                  "positive")
            except (TypeError, ValueError):
                issues.append("LEAP_CONNECT maximum interval must be numeric")
    return issues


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
        return json.dumps(self.payload, sort_keys=True, ensure_ascii=False)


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


class SpecialistLibrary:
    """Curated behaviour container shared by every Specialist.

    Curation is an eligibility gate: an entry that is not APPROVED, or that
    fails validation, is invisible to resolution.
    """

    def __init__(self, entries=None, version=LIBRARY_VERSION,
                 instrument="drums", validate=None):
        self.version = version
        self.instrument = instrument
        self._validate = validate
        self.entries = list(entries or [])

    @classmethod
    def from_reader(cls, reader, validate=None):
        return cls(entries=reader.eligible(), version=reader.version(),
                   instrument=reader.registry.get("instrument", "drums"),
                   validate=validate)

    def candidates_for(self, need_ctx) -> list:
        if self._validate is not None:
            return [e for e in self.entries
                    if e.get("curation_status") == "APPROVED"
                    and not self._validate(e)]
        return [e for e in self.entries if e.get("curation_status") == "APPROVED"]

    def state(self) -> str:
        return "EMPTY" if not self.candidates_for({}) else "POPULATED"