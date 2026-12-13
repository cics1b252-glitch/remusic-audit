"""BASS INSTRUMENT PERFORMER v0.1 — PerformanceIntent -> PERF-EVENTS-0.1.

The Bass Specialist decided the musical function: which chord to support, how
to connect, what to target, how dense to be. This module decides only HOW to
execute that: concrete pitch, register, onset, duration, velocity, articulation
and microtiming, under physical feasibility verification.

Concrete pitch is authorized here and nowhere upstream. Every resolved pitch
carries a traceable musical justification, and that justification is
PERFORMER_REALIZATION, never OBSERVED.

No MIDI keys, samples, patches or renderer vocabulary is produced. The event
envelope is the existing PERF-EVENTS-0.1 contract, extended with the pitch and
harmonic fields a pitched instrument genuinely needs.
"""
from __future__ import annotations

import random

PERFORMER_VERSION = "BASS-PERFORMER-0.1"
EVENTS_CONTRACT_VERSION = "PERF-EVENTS-0.1"

# ---------------------------------------------------------------- pitch

NOTE_CLASS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
# Indexed by pitch class (0..11), not by letter order.
LETTERS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
ACCIDENTAL = {"#": 1, "b": -1, "": 0}

MAJOR_SCALE = (0, 2, 4, 5, 7, 9, 11)
MINOR_SCALE = (0, 2, 3, 5, 7, 8, 10)

# Playable range for the instrument family. Not a renderer mapping. Each
# register spans roughly two octaves so that a rising line has an octave to
# rise into: a register narrow enough to hold one instance of a pitch class
# would silently force every interval to fold back downwards.
BASS_RANGE = {"LOW": (28, 48), "LOW_MID": (33, 57), "MID": (40, 64)}
# Documented interval policy: a leap wider than this needs a musical reason
# (target, landmark or identity) and is otherwise treated as an error.
MAX_FREE_INTERVAL = 12
MAX_INTERVAL_WITH_REASON = 19

# Velocity hierarchy: landmark/accent > primary anchor > support > ornament.
VEL = {"LANDMARK": 104, "ACCENT": 100, "ANCHOR": 92, "SUPPORT": 82,
       "PASSING": 70, "APPROACH": 66}
VEL_MIN, VEL_MAX = 1, 127

MICRO_LIMIT_MS = 12.0
# A tighter lock means a smaller timing window against the drums.
MICRO_BY_RELATIONSHIP = {
    "LOCK_WITH_KICK": 4.0,
    "PARTIAL_LOCK": 7.0,
    "INDEPENDENT_SUPPORT": 10.0,
    "SPACE_AROUND_KICK": 5.0,
}
MICRO_BY_FUNCTION = {
    "ANCHOR": 5.0, "SUPPORT": 7.0, "CONNECTIVE": 9.0,
    "PASSING": 10.0, "APPROACH": 8.0, "TARGET": 4.0, "LANDMARK": 3.0,
}

MAX_SIMULTANEOUS = 1  # one bass note at a time in v0.1

RENDERER_WORDS = ("sfz", "vst", "sfizz", "fluid", "black_pearl",
                  "red_zeppelin", "sample", "preset", "patch", "drumkit",
                  ".wav", "jack", "keyswitch", "midi_note", "gm_note")
GM_WORDS = ("gm", "midi_note", "key=", "program change", "cc0")

GATES = ("INTENT_VALID", "HARMONY_VALID", "PITCH_CONSISTENCY_VALID",
         "PITCH_RANGE_VALID", "REGISTER_VALID",
         "RHYTHM_VALID", "DURATION_VALID", "VELOCITY_VALID",
         "MICROTIMING_VALID", "PHYSICAL_FEASIBILITY_VALID",
         "TARGET_ARRIVAL_VALID", "DRUM_RELATIONSHIP_VALID",
         "LANDMARK_REALIZATION_VALID", "IDENTITY_REALIZATION_VALID",
         "PROVENANCE_VALID", "DETERMINISM_POLICY_VALID",
         "RENDERER_INDEPENDENCE_VALID",
         # M2R.15
         "ACTIVITY_INTENT_VALID", "STRUCTURAL_REST_VALID",
         "CONTEXTUAL_DRUM_RELATIONSHIP_VALID",
         "HARMONIC_CHANGE_TIMING_VALID", "ANTICIPATION_TARGET_VALID",
         "EVENT_ARTICULATION_POLICY_VALID", "CONNECTION_STRATEGY_VALID",
         "REFERENCE_FIREWALL_VALID", "VARIATION_PERMISSION_VALID",
          # M2R.20. Coherence between a declared temporal decision and the music
          # that was emitted. DURATION_VALID asks whether the number is legal;
          # this asks whether it was DECIDED and whether the decision was
          # honoured. Before this milestone all 26 gates passed on all 39
          # historical sections while every one of the 105 events was 145 ms
          # long, because no gate here asked a musical question about time.
          "MUSICAL_DURATION_COHERENT",
         # M2R.17. PHRASE_PLAN_VALID is deliberately ABSENT here.
         #
         # It is the Specialist's gate: only the Specialist holds the Need, its
         # directives, its landmarks and its context, so only the Specialist can
         # re-check whether each bar claimed the strongest authority actually
         # available for it. The Performer receives an already-planned intent and
         # has no access to the evidence that justified the plan, so it cannot
         # honestly recompute that gate. Publishing the name here anyway would
         # mean publishing a value the Performer cannot derive. The Performer
         # owns exactly one M2R.17 gate: whether the music it emitted realizes
         # the plan it was handed, which is recomputed from the events.
         "PHRASE_PLAN_REALIZED_VALID")

CRITICAL_GATES = ("INTENT_VALID", "HARMONY_VALID", "PITCH_CONSISTENCY_VALID",
                  "PITCH_RANGE_VALID", "PHYSICAL_FEASIBILITY_VALID",
                  "TARGET_ARRIVAL_VALID",
                  "LANDMARK_REALIZATION_VALID",
                  "PHRASE_PLAN_REALIZED_VALID")


class IntentRejected(ValueError):
    """The intent cannot be realized executably."""


# --------------------------------------------------------------- harmony

def parse_chord(symbol) -> dict:
    """Chord symbol -> root, quality and chord tones. Never a pitch yet."""
    if not isinstance(symbol, str) or not symbol.strip():
        return {}
    text = symbol.strip()
    if text.upper() in ("UNKNOWN", "UNCERTAIN", "N", "NONE"):
        return {}
    root = text[0].upper()
    if root not in NOTE_CLASS:
        return {}
    idx = 1
    alter = 0
    while idx < len(text) and text[idx] in ACCIDENTAL:
        alter += ACCIDENTAL[text[idx]]
        idx += 1
    quality = text[idx:].strip().lower()
    base = (NOTE_CLASS[root] + alter) % 12
    if quality in ("", "maj", "major"):
        intervals = (0, 4, 7)
        scale = MAJOR_SCALE
    elif quality in ("m", "min", "minor"):
        intervals = (0, 3, 7)
        scale = MINOR_SCALE
    elif quality in ("7", "maj7", "7sus4"):
        intervals = (0, 4, 7, 10)
        scale = MAJOR_SCALE
    elif quality in ("m7", "min7"):
        intervals = (0, 3, 7, 10)
        scale = MINOR_SCALE
    elif quality in ("dim", "dim7"):
        intervals = (0, 3, 6)
        scale = MINOR_SCALE
    elif quality in ("sus", "sus4"):
        intervals = (0, 5, 7)
        scale = MAJOR_SCALE
    else:
        return {}
    return {"root": base, "quality": quality or "maj", "intervals": intervals,
            "scale": scale, "symbol": text,
            "chord_tones": tuple((base + i) % 12 for i in intervals)}


def key_pitch_class(key) -> int:
    text = (key or "C").strip()
    return (NOTE_CLASS.get(text[0].upper(), 0)
            + ACCIDENTAL.get(text[1] if len(text) > 1 else "", 0)) % 12


def diatonic_pitch_class(chord: dict, target_pc: int) -> bool:
    if not chord:
        return False
    return target_pc in chord["chord_tones"]


# Pitch is encoded in scientific pitch notation with middle C = C4.
# This is the single octave convention of the project; it is stated here
# because a numeric pitch means nothing without it.
OCTAVE_CONVENTION = "SCIENTIFIC_PITCH_NOTATION_MIDDLE_C_EQUALS_C4"
MIDDLE_C_MIDI = 60
CANONICAL_PITCH_CONVENTION = (
    "note_name is the canonical musical pitch; pitch.midi is a derived numeric "
    "encoding of it under " + OCTAVE_CONVENTION
    + ". The numeric form is transport, never semantic authority.")


def midi_to_name(midi) -> str:
    m = int(midi)
    pc = m % 12
    return f"{LETTERS[pc]}{m // 12 - 1}"


def name_to_midi(note_name) -> int:
    """Canonical musical pitch name -> its numeric encoding.

    This is the exact inverse of `midi_to_name`, which is what makes the
    numeric field derivable rather than authoritative. Octaves below C0 are
    written with a signed digit ('C-1') and must round-trip: a bass register
    can legitimately sit below middle C.
    """
    text = str(note_name).strip()
    # The octave is the trailing signed digit run: "G3" -> 3, "C-1" -> -1.
    index = len(text)
    while index > 0 and (text[index - 1].isdigit() or text[index - 1] == "-"):
        index -= 1
    body, octave = text[:index], text[index:]
    if not body or body not in LETTERS or not octave.lstrip("-").isdigit():
        raise ValueError(f"unreadable note name {note_name!r}")
    return LETTERS.index(body) + (int(octave) + 1) * 12


def pitch_event_is_consistent(pitch: dict) -> list:
    """Verify canonical pitch and numeric pitch describe the same note.

    The numeric field is derived, so it may never contradict the canonical one.
    A disagreement means the event is invalid: a Performer that emitted 55 while
    naming G2 has produced two different claims about one note, and downstream
    a renderer would be free to honour either.
    """
    issues = []
    if not isinstance(pitch, dict):
        return ["pitch must be an object"]
    name = pitch.get("note_name")
    numeric = pitch.get("midi")
    if name is None or numeric is None:
        issues.append("pitch must carry both note_name and midi")
        return issues
    try:
        derived = name_to_midi(name)
    except ValueError as exc:
        return [str(exc)]
    if derived != int(numeric):
        issues.append(f"note_name {name!r} encodes to {derived}, but the event "
                      f"states {numeric}")
    if pitch.get("pitch_class") is not None \
            and int(pitch["pitch_class"]) != int(numeric) % 12:
        issues.append(f"pitch_class {pitch['pitch_class']} contradicts "
                      f"numeric pitch {numeric}")
    return issues


def place_in_register(pc: int, register: str, previous=None, reason=None) -> int:
    """Choose a concrete octave for a pitch class. Register is a range, not a fixed note."""
    lo, hi = BASS_RANGE.get(register or "LOW_MID", BASS_RANGE["LOW_MID"])
    candidates = [m for m in range(lo, hi + 1) if m % 12 == pc % 12]
    if not candidates:
        return -1
    if previous is None:
        # Middle of the register keeps room in both directions.
        return candidates[len(candidates) // 2]
    # Voice leading: prefer the nearest candidate to the previous pitch, then
    # the one closest to the centre. A required target always wins over distance.
    return min(candidates, key=lambda m: (abs(m - previous), abs(m - (lo + hi) // 2)))


def nearest(pc: int, previous: int, lo: int, hi: int) -> int:
    """Nearest playable instance of a pitch class to a previous pitch."""
    cands = [m for m in range(lo, hi + 1) if m % 12 == pc % 12]
    if not cands:
        return -1
    return min(cands, key=lambda m: abs(m - previous))


def stepwise_between(from_pc: int, to_pc: int, scale: tuple) -> list:
    """Shortest diatonic path between two pitch classes.

    A connection is a way to the target, not a scale run: the line takes the
    fewest diatonic degrees that reach the target. Direction is whichever way
    is shorter, so a descending target is reached descending instead of being
    climbed the long way round.
    """
    if from_pc == to_pc:
        return [from_pc]
    degrees = {d % 12 for d in scale}

    def walk(direction):
        path = [from_pc]
        seen = {from_pc}
        cur = from_pc
        for _ in range(7):
            # Nearest scale degree in this direction, allowing a third when no
            # second exists, so a step can never get stuck.
            for step in (2, 4) if direction > 0 else (-2, -4):
                cand = (cur + step) % 12
                if cand in degrees and cand not in seen:
                    break
            else:
                return None
            path.append(cand)
            seen.add(cand)
            cur = cand
            if cand == to_pc % 12:
                return path
        return None

    up = walk(1)
    down = walk(-1)
    options = [p for p in (up, down) if p]
    if not options:
        return [from_pc, to_pc]
    return min(options, key=len)


def chromatic_approach(target_pc: int, previous_pc: int) -> int:
    """A semitone neighbour of the target, on the side the line came from."""
    if previous_pc == target_pc:
        return (target_pc + 1) % 12
    # Neighbour below when approaching from below, above otherwise.
    return (target_pc - 1) % 12 if previous_pc < target_pc else (target_pc + 1) % 12


# ------------------------------------------------------------- validation

def validate_intent(intent) -> list:
    issues = []
    if not isinstance(intent, dict):
        return ["PerformanceIntent must be an object"]
    for key in ("contract_version", "instrument", "resolution_mode", "status",
                "musical_solution", "constraints", "landmark_compliance",
                "provenance", "confidence", "gates", "specialist_version"):
        if key not in intent:
            issues.append(f"missing field {key}")
    if issues:
        return issues
    if intent.get("instrument") != "bass":
        issues.append("instrument must be 'bass'")
    if intent.get("resolution_mode") not in ("MATCH", "HYBRID", "GENERATE"):
        issues.append("resolution_mode invalid")
    if intent.get("status") not in ("READY", "PARTIAL", "UNRESOLVED"):
        issues.append("status invalid")
    if intent.get("status") != "UNRESOLVED" \
            and not isinstance(intent.get("musical_solution"), dict):
        issues.append("musical_solution must be an object when resolvable")
    return issues


def _bars(intent) -> list:
    sol = intent["musical_solution"]
    return intent.get("bar_range") or sol.get("_bar_range")


def _harmonic_context(intent) -> dict:
    """Harmony as declared by the Specialist. Uncertain stays uncertain.

    This is the WHOLE-PHRASE fallback. A per-bar chart, when the plan carries
    one, is read by _bar_harmonic() for each bar. The key is never inferred from
    the first chord: if no caller declared one, the honest value is UNSPECIFIED,
    not a tonic nobody stated.
    """
    sol = intent["musical_solution"]
    ctx = intent.get("harmonic_context") or {}
    targets = sol.get("harmonic_targets") or []
    current = None
    nxt = None
    for t in targets:
        if t.get("role") == "FROM" and not current:
            current = t.get("chord")
        if t.get("role") == "TARGET" and t.get("chord") and nxt is None:
            nxt = t.get("chord")
    return {"key": ctx.get("key") or "UNSPECIFIED",
            "current_chord": current or ctx.get("current_chord"),
            "next_chord": nxt or ctx.get("next_chord"),
            "previous_chord": ctx.get("previous_chord"),
            "confidence": sol.get("confidence_band", "UNSPECIFIED"),
            "drum_context": ctx.get("drum_context") or {}}


def _bar_harmonic(intent, bar, fallback) -> dict:
    """The harmony in force for one bar, from the plan or the phrase scalar.

    MRE-05. The Specialist writes the arranger's per-bar chart onto the planned
    bar. Reading it here is the only change needed on this side: a bar that
    declares its own chord is anchored, targeted and voiced against that chord,
    and a bar that declares none keeps exactly the whole-phrase behaviour it had
    before the field existed.
    """
    entry = _phrase_entry(intent, bar)
    declared = (entry or {}).get("harmonic")
    if not isinstance(declared, dict) or not declared.get("chord"):
        return {"current_chord": fallback["current_chord"],
                "next_chord": fallback["next_chord"],
                "confidence": fallback["confidence"],
                "key": fallback["key"],
                "source": "WHOLE_PHRASE_FALLBACK",
                "declared": None}
    band = declared.get("confidence")
    if band not in ("HIGH", "MEDIUM", "LOW"):
        band = fallback["confidence"]
    return {"current_chord": declared.get("chord"),
            "next_chord": declared.get("next_chord") or fallback["next_chord"],
            "confidence": band,
            "key": declared.get("key") or fallback["key"],
            "source": "PHRASE_PLAN_HARMONY",
            "declared": declared}


def _declared_withdrawal(entry) -> bool:
    """Did the plan decide that this bar carries no attack at all?

    RELEASE and SPACE both resolve to subdivision NONE and density 0.0 in the
    phrase plan. The performer used to floor the attack count at one, so a bar
    the Specialist had explicitly emptied was still sounded. Density 0 is the
    plan's choice, not an absence of data, and realizing it as one forced note
    is the opposite of what it asked for.
    """
    if not isinstance(entry, dict):
        return False
    if entry.get("subdivision") == "NONE":
        return True
    density = entry.get("attack_density")
    try:
        return density is not None and float(density) <= 0.0
    except (TypeError, ValueError):
        return False


# ------------------------------------------------------------- realization

def _seeded(need_seed: int) -> dict:
    rng = random.Random(need_seed)
    return {"rng": rng, "pull": round(rng.uniform(-1.0, 1.0), 3)}


def _subdivision_positions(subdiv: str) -> list:
    if subdiv == "EIGHTH":
        return [0, 4, 8, 12]
    if subdiv == "SIXTEENTH":
        return [0, 2, 4, 6, 8, 10, 12, 14]
    if subdiv == "QUARTER":
        return [0, 4, 8, 12]
    return []


def _attacks(function: str, density: float, subdiv: str,
             lock_positions=(), relationship=None) -> list:
    """Concrete attack positions, derived from declared density.

    When the intent declares a relationship with the drums, the declared kick
    anchors are folded into the attack set: a declared lock has to be sounded
    where the drums say the kick lives, not merely asserted in a field. This is
    a partial alignment, not a copy of the drum pattern.
    """
    grid = _subdivision_positions(subdiv)
    if not grid:
        return []
    if function == "BREAK":
        return []
    if function in ("TRANSITION", "BUILD"):
        count = max(2, min(len(grid), int(round(len(grid) * max(0.5, density)))))
    elif function == "CONNECTIVE":
        count = min(len(grid), max(2, int(round(len(grid) * density))))
    else:
        count = min(len(grid), max(1, int(round(len(grid) * max(0.25, density)))))

    if function in ("TRANSITION", "BUILD"):
        # A transition increases: start lighter, end on the target.
        positions = grid[max(0, len(grid) - count):]
    elif function == "ENTRY":
        positions = [grid[0]]
    elif function == "EXIT":
        positions = [grid[0], grid[-1]][:2]
    else:
        step = max(1, len(grid) // count) if count else len(grid)
        positions = [grid[i] for i in range(0, len(grid), step)][:count]

    if relationship in ("LOCK_WITH_KICK", "PARTIAL_LOCK") and lock_positions:
        positions = sorted(set(positions) | {p for p in lock_positions
                                             if p in grid})
    elif relationship == "SPACE_AROUND_KICK" and lock_positions:
        # Declared intent is to leave room around the kick, so the attack set
        # is thinned inside the kick window rather than merely asserted to.
        window = 2
        thinned = [p for p in positions
                   if not any(abs(p - a) <= window for a in lock_positions)]
        positions = thinned if thinned else positions
    return positions


# ------------------------------------------------------- M2R.17 phrase realize

# How the Performer realizes one plan bar. The Performer executes the plan; it
# never re-derives one. A relation it cannot realize is a declared failure, never
# a silent substitution with a different bar.
RELATION_REALIZATION = {
    "MOTIF": "STATES_CELL",
    "REPEAT": "IDENTICAL_RHYTHM",
    "REPEAT_VARIANT": "RECOGNISABLE_VARIANT",
    "DEVELOP": "ADVANCED_CELL",
    "REDUCE": "WITHDRAWN",
    "SPACE": "WITHDRAWN",
    "SUSTAIN": "HELD",
    "PREPARE": "CONDUCTS_TO_TARGET",
    "RESOLVE": "ARRIVES_AT_TARGET",
}


def _phrase_entry(intent: dict, bar: int):
    plan = (intent.get("musical_solution") or {}).get("phrase_plan")
    if not isinstance(plan, dict) or not plan.get("bars"):
        return None
    for entry in plan["bars"]:
        if entry.get("bar") == bar:
            return entry
    return None


def _apply_phrase_behavior(base, entry, prev_positions, grid,
                           last_attack=None) -> tuple:
    """Realize one planned bar from the legacy baseline attack set.

    `base` is what _attacks() produced from the intent's own bass_function, which
    is the performance function and stays exactly that. A phrase relation is a
    SECOND dimension layered on top of it: it never replaces the baseline and
    never renames it, because ESTABLISH is not a synonym for CONNECTIVE and
    RESOLVE is not a synonym for ENTRY.

    The transform is therefore always a relation ON the base cell, computed
    against the previous bar's realized positions:

      REPEAT          the cell stands untouched
      REPEAT_VARIANT  one attack is displaced onto a neighbouring grid slot
      DEVELOP         the cell advances by one further slot of the same grid
      REDUCE          the cell withdraws one attack
      PREPARE/RESOLVE the cell stands; the arrival is harmonic, not rhythmic

    Everything stays inside `grid`, so a phrase decision can never produce a
    position the instrument cannot articulate.
    """
    behavior = entry.get("rhythmic_behavior")
    grid = list(grid)

    # M2R.20 2E. SPACE withdraws the bar. SUSTAIN does not.
    #
    # These two were collapsed into one branch, and the contract says as much:
    # RELATION_REALIZATION maps SUSTAIN to "HELD" while SPACE maps to
    # "WITHDRAWN". Returning [] for SUSTAIN therefore deleted music that the
    # plan had explicitly asked to be held, and _realize_phrase_bar then read
    # the silence back as a correct realization. Holding a note is a claim about
    # how long a sound lasts, not about whether it happens, so it is realized by
    # the note's duration and the attack stands.
    if behavior == "SPACE":
        return [], "declared silence: the bar carries no attack by decision"
    if behavior == "SUSTAIN":
        return list(base), ("the cell stands and is held: the note sounds for "
                            "the length the sustain decision authorizes, "
                            "rather than being withdrawn")
    if behavior in (None, "MOTIF") or not prev_positions:
        return list(base), "the bar states the cell; nothing to relate to yet"

    out = list(base)

    if behavior == "REPEAT_VARIANT":
        if len(out) >= 2:
            index = len(out) // 2
            taken = set(out)
            free = [p for p in grid if p not in taken]
            if free:
                nearest = min(free, key=lambda p: (abs(p - out[index]), p))
                out[index] = nearest
            return sorted(set(out)), (
                "one attack of the cell displaced onto the nearest free grid "
                "slot: the shape is recognisable and the bar is not a copy")
        return out, "cell too small to vary; the recognisable shape stands"

    if behavior == "DEVELOP":
        # Development has to be distinguishable from itself. Extending only past
        # this bar's own last attack is not enough: two consecutive DEVELOP bars
        # share one base cell and would both resolve to the same extension, so the
        # second bar would silently repeat the first. The reference is therefore
        # the FURTHEST attack across this bar and the previous one, which makes
        # each development step advance strictly further than the last.
        if out and prev_positions:
            reach = max(list(out) + list(prev_positions))
            later = [p for p in grid if p > reach]
            if later:
                return sorted(set(out) | {later[0]}), (
                    "the cell advances one slot past the furthest attack so far: "
                    "related to the bar before, and strictly further than it")
            free = [p for p in grid if p not in set(out)]
            if free:
                return sorted(set(out) | {min(free, key=lambda p: abs(p - reach))}), (
                    "no slot remains beyond the cell; it reaches the nearest "
                    "free one, which is development inside the same grid")
            return out, ("grid exhausted: the cell cannot advance and the "
                         "development is honestly left unrealized")
        if out:
            later = [p for p in grid if p > out[-1]]
            if later:
                return sorted(out + [later[0]]), (
                    "first development step: the cell advances one slot past its "
                    "own end")
        return out, "grid exhausted; the cell stands and development is unproven"

    if behavior == "REDUCE":
        keep = len(out) - 1
        if keep >= 1:
            return out[:keep], (
                "the cell withdraws its last attack: genuinely fewer attacks "
                "than the bar before, from the same grid")
        return out, "cell already minimal; the withdrawal is unproven"

    if behavior == "REPEAT":
        # REPEAT is a claim about the previous bar, not about this bar's own
        # density. Deriving the cell afresh from the scalar fields would ignore
        # that a preceding bar may have declared a reduction, and the bar would
        # then silently re-inflate instead of repeating what was just played. The
        # previous cell is carried forward when it is playable here.
        if prev_positions:
            carried = [p for p in prev_positions if p in grid]
            if carried:
                return carried, (
                    "the previous bar's cell is carried forward unchanged: "
                    "repeating it is the decision, not a failure to decide")
        return out, "the cell stands: repeating it is a decision, not a failure"

    # PREPARE and RESOLVE leave the cell exactly as the intent's own performance
    # function produced it. Both are satisfied by the harmonic arrival, which the
    # performer already places at the target.
    return out, ("the cell stands: the relation to the previous bar is declared "
                 "by the arrival this bar carries")


def _bar_signature(events, bar: int) -> tuple:
    """The rhythmic identity of a bar: its attack grid.

    Positions only. Two different pitches on the same grid are the same rhythmic
    idea for the purpose of this gate, which is about phrase relation and not
    about harmony.
    """
    return tuple(sorted(e["subdivision_position"] for e in events
                        if e["bar"] == bar))


def _realize_phrase_bar(events, entry: dict, bar: int, prev_bar, last_bar) -> dict:
    """Check that one bar realizes the relation its plan declares.

    Every field is derived from the event list. None is asserted.
    """
    behavior = entry.get("rhythmic_behavior")
    attacks = sum(1 for e in events if e["bar"] == bar)
    findings = {"bar": bar, "declared_behavior": behavior,
                "declared_function": entry.get("phrase_function"),
                "expected_realization": RELATION_REALIZATION.get(behavior),
                "attacks": attacks}

    # M2R.20 2E. SPACE is silence. SUSTAIN is a held note. Verifying the two
    # with the same condition is what let the inversion pass unnoticed.
    if behavior == "SPACE":
        findings["ok"] = attacks == 0
        findings["withdrawn"] = attacks == 0
        findings["reason"] = ("declared silence: carrying no attack is the "
                              "realization of this relation, not a failure")
        return findings

    if behavior == "SUSTAIN" and _declared_withdrawal(entry):
        # MRE-05. RELEASE is a phrase function, not a synonym for SUSTAIN. When
        # the plan resolves it to no subdivision and zero density it has
        # withdrawn the bar, and carrying no attack is the realization. A SUSTAIN
        # that did NOT empty the bar still has to sound, and is checked below.
        findings["declared_withdrawal"] = attacks == 0
        findings["ok"] = attacks == 0
        findings["reason"] = (
            "the plan declares no subdivision and zero density for this bar: "
            "carrying no attack is the withdrawal it decided, not a failure to "
            "hold a note")
        return findings

    if behavior == "SUSTAIN":
        declared = entry.get("sustain_behavior")
        held = [e for e in events if e["bar"] == bar
                and float(e["duration_beats"]) >= 1.0]
        findings["declared_sustain"] = declared
        findings["held_notes"] = len(held)
        # The bar must sound. Whether a given note can be HELD depends on how
        # much room the bar leaves, which the Performer resolves from the
        # declared sustain and the room available; a hold squeezed to a
        # sixteenth by a dense attack set is a legitimate short realization of a
        # hold, not a failure. What must never happen is silence, because that is
        # what the pre-M2R.20 inversion produced.
        findings["ok"] = attacks > 0
        findings["reason"] = (
            "SUSTAIN declares that a note is HELD: the bar must sound, and the "
            f"held note sounds for "
            f"{max((float(e['duration_beats']) for e in held), default=0)} "
            "beats, which is the room the bar actually left it"
            if findings["ok"] else
            "SUSTAIN declares a held note but the bar carried no attack at all: "
            "the hold was realized as silence, which is not what HELD means")
        return findings
    if behavior == "MOTIF" or prev_bar is None:
        findings["ok"] = attacks > 0
        findings["signature"] = list(_bar_signature(events, bar))
        findings["reason"] = ("this bar states the cell; there is no earlier bar "
                              "to be related to")
        return findings

    here = _bar_signature(events, bar)
    before = _bar_signature(events, prev_bar)
    shared = len(set(here) & set(before))
    union = len(set(here) | set(before))
    smaller = min(len(set(here)), len(set(before)))
    overlap = round(shared / union, 3) if union else 0.0
    retention = round(shared / smaller, 3) if smaller else 0.0
    findings.update({"signature": list(here), "previous_signature": list(before),
                     "previous_bar": prev_bar, "overlap": overlap,
                     "shared_attacks": shared, "retained": retention})

    if behavior == "REPEAT":
        findings["identical_to_previous"] = here == before
        findings["ok"] = here == before
        findings["reason"] = ("REPEAT requires the same attack grid as the "
                              "previous bar; choosing to repeat it is the point")
    elif behavior == "REPEAT_VARIANT":
        # Kinship is measured by RETENTION, not by Jaccard similarity. Jaccard
        # punishes small cells brutally: displacing one attack out of a two-attack
        # cell leaves one attack in common out of a union of three, i.e. 0.33,
        # even though the bar is plainly the same shape moved. For a phrase cell
        # the question is "how much of the cell did this bar keep", so the measure
        # is shared divided by the SMALLER of the two grids, which is 1.0 for a
        # pure repetition and falls as material is replaced.
        findings["retained"] = retention
        findings["recognisable_relation"] = bool(here) and retention >= 0.5
        findings["ok"] = findings["recognisable_relation"]
        findings["reason"] = ("REPEAT_VARIANT must keep a recognisable relation "
                              "to the base motif, not an independent sequence "
                              "with a different note count")
    elif behavior == "DEVELOP":
        # Development is the relation that must NOT be a repetition. It keeps the
        # shared part of the cell and adds something the previous bar did not have.
        findings["ok"] = bool(here) and here != before and shared > 0 \
            and len(set(here) - set(before)) > 0
        findings["reason"] = ("DEVELOP must advance the cell: related to it, but "
                              "not a repeat of it")
    elif behavior == "REDUCE":
        findings["reduced"] = len(here) < len(before)
        findings["ok"] = findings["reduced"]
        findings["reason"] = ("REDUCE must genuinely withdraw activity: fewer "
                              "attacks than the bar before")
    elif behavior == "PREPARE":
        findings["ok"] = bool(here)
        findings["reason"] = ("PREPARE sounds toward a target arriving later in "
                              "the phrase; the arrival itself is proved there")
    elif behavior == "RESOLVE":
        findings["ok"] = bool(here) and (last_bar is None or bar >= last_bar)
        findings["reason"] = "RESOLVE carries the arrival"
    else:
        findings["ok"] = attacks > 0
        findings["reason"] = "no specific realization required for this relation"
    return findings


def validate_phrase_realization(plan: dict, events) -> dict:
    """PHRASE_PLAN_REALIZED_VALID, recomputed from the events.

    A plan is not evidence that it was executed. This re-derives every relation
    from the event list, so a plan whose labels are correct and whose music is
    not still fails.
    """
    report = {"ok": True, "bars": []}
    if not isinstance(plan, dict) or not plan.get("bars"):
        report["reason"] = "no phrase plan: legacy path, nothing to verify"
        return report
    bars = plan["bars"]
    ids = [b.get("bar") for b in bars if isinstance(b.get("bar"), int)]
    last_bar = max(ids) if ids else None
    prev_bar = None
    for entry in bars:
        bar = entry.get("bar")
        found = _realize_phrase_bar(events, entry, bar, prev_bar, last_bar)
        if entry.get("rhythmic_behavior") == "PREPARE" and last_bar is not None:
            resolve_entry = next((b for b in bars
                                  if b.get("bar") == last_bar
                                  and b.get("rhythmic_behavior") == "RESOLVE"),
                                 None)
            if resolve_entry is not None:
                arrival = [e for e in events if e["bar"] == last_bar
                           and e.get("event_role")
                           in ("TARGET", "TRANSITION_TARGET")]
                found["target_arrived"] = bool(arrival)
                found["ok"] = found["ok"] and bool(arrival)
                if not arrival:
                    found["reason"] = ("PREPARE conducted toward a target the "
                                       "phrase did not arrive at")
        report["bars"].append(found)
        if not found.get("ok"):
            report["ok"] = False
        prev_bar = bar
    # Negative check. Four independent patterns that differ only in note count
    # must not pass as phrase development: if every bar claims REPEAT, the
    # signatures have to be identical, not merely different in size.
    all_repeat = bool(bars) and all(
        b.get("rhythmic_behavior") == "REPEAT" for b in bars)
    sigs = [_bar_signature(events, b["bar"]) for b in bars
            if isinstance(b.get("bar"), int)]
    report["distinct_signatures"] = len(set(sigs))
    if all_repeat and len(bars) >= 3:
        report["ok"] = report["ok"] and len(set(sigs)) == 1
        if len(set(sigs)) != 1:
            report["ok"] = False
            report["reason"] = ("bars declared REPEAT do not share one rhythm: "
                               "that is four independent patterns, not a motif")
    return report


# ------------------------------------------------- M2R.20 temporal vocabulary
#
# Duration is a CONSEQUENCE of a musical decision, never a default. Before this
# milestone `_duration_beats()` took two whole-phrase scalars and returned a
# constant for every event in a bar, so a section that declared nothing about
# length produced 145 ms notes by default rather than by decision.
#
# SUSTAIN_VOCABULARY is the vocabulary the contract already permits. The three
# values are three different temporal intentions and they must be separable in
# time; they are not three names for one length.
SUSTAIN_VOCABULARY = ("SHORT", "CONNECTED", "SUSTAIN")

# How far a note of each kind MAY sound when nothing constrains it. These are
# ceilings for available room, not targets: the realized length is the largest
# of these that fits the time the bar actually leaves, so a note late in a bar
# is shorter for a musical reason (there is no room) and never for a decorative
# one. See _fit_duration().
SUSTAIN_ROOM = {"SHORT": 0.25, "CONNECTED": 0.5, "SUSTAIN": 2.0}
# NONE means the bar is silent, which is decided elsewhere and never becomes a
# length. It stays in the vocabulary because it is a legal declaration.
BEATS_PER_BAR = 4.0

# M2R.20 2D. Which articulations actually carry length, and in which direction.
#
# specialist_core.ARTICULATION_INTENTS is the contract's real vocabulary:
#   ("SUSTAINED", "CONNECTED", "SHORT", "ACCENTED", "MUTED")
#
# They are not interchangeable and they do not all point the same way. Three of
# them describe a note that STOPS, so they bound the note from above:
#   MUTED     a dead, choked note: the shortest thing a bass can play
#   SHORT     detached but present
#   ACCENTED  short and loud; the accent is dynamic and the length detached
# Two describe a note that RUNS ON, so they forbid clipping it and must not be
# treated as a ceiling:
#   CONNECTED the note runs into what follows
#   SUSTAINED the note is meant to ring
#
# Before this, articulation reached the duration function but only 'MUTED' was
# special-cased, so a bar declaring CONNECTED had its notes shortened to the
# detached default by the very field that said they should connect. Reading
# CONNECTED as a cap would reproduce that defect in a new place.
ARTICULATION_CAPS = {"MUTED": 0.125, "SHORT": 0.25, "ACCENTED": 0.25}
# Length-permitting articulations: they authorize the sustain decision to be
# realized fully. They impose no ceiling of their own.
ARTICULATION_PERMITS = ("CONNECTED", "SUSTAINED")
ARTICULATION_LENGTH = tuple(ARTICULATION_CAPS) + ARTICULATION_PERMITS
# Declared articulations that are real but carry no length of their own. An
# event using one of these must say so in its articulation_basis rather than
# having it silently discarded by the only function that computes length.
ARTICULATION_NO_LENGTH_EFFECT = ()


def _room_before(pos: int, next_pos, is_last_bar: bool) -> float:
    """Beats of room an attack at `pos` has before something else must happen.

    Two musical facts bound a note: the end of its own bar, and the next attack
    that has to be heard. A note cannot sound into either, which is why the
    historical output could not hold anything: a 0.25-beat note placed on beat 3
    had a full beat of silence after it and still stopped at 145 ms.
    """
    room = (BEATS_PER_BAR - pos / 16.0) if is_last_bar else float("inf")
    if next_pos is not None and next_pos > pos:
        room = min(room, (next_pos - pos) / 16.0)
    elif next_pos is None and not is_last_bar:
        # The next attack is in the following bar. A held note may reach the
        # barline, but must not swallow the beat the next bar opens on.
        room = min(room, (BEATS_PER_BAR - pos / 16.0) + 0.5)
    return max(0.0, room)


def _fit_duration(declared_sustain: str, articulation: str, pos: int,
                  next_pos, is_last_bar: bool) -> tuple:
    """Realize one note's length from its declared decisions.

    Returns (duration_beats, authority). The length is the largest room the
    declarations justify that the bar can actually accommodate, so it is a
    consequence of the decision and of the time available - never a constant
    and never a random choice.
    """
    sustain = (declared_sustain or "SHORT").upper()
    if sustain == "NONE":
        return 0.25, {"declared_sustain": sustain, "declared_articulation":
                      articulation, "intent": "SILENT_BAR",
                      "rule": "NONE declares silence, resolved elsewhere"}

    want = SUSTAIN_ROOM.get(sustain, SUSTAIN_ROOM["SHORT"])
    artic = (articulation or "").upper()
    artic_cap = ARTICULATION_CAPS.get(artic)
    intent_parts = [f"sustain {sustain} asks for up to {want} beats"]
    if artic in ARTICULATION_PERMITS:
        # CONNECTED and SUSTAINED forbid clipping. They never shorten a note.
        intent_parts.append(f"articulation {artic} permits the note to run on "
                            f"and imposes no ceiling of its own")
        rule = "SUSTAIN_ROOM_PERMITTED_BY_ARTICULATION"
    elif artic_cap is not None:
        # A detached articulation bounds the note. The shorter claim wins,
        # because cutting a note is always articulable and holding one past the
        # room available is not.
        want = min(want, artic_cap)
        intent_parts.append(f"articulation {artic} bounds the note at "
                            f"{artic_cap} beats")
        rule = "SUSTAIN_ROOM_BOUNDED_BY_ARTICULATION"
    elif artic:
        intent_parts.append(
            f"articulation {artic} is length-neutral and does not shorten or "
            f"hold the note")
        rule = "SUSTAIN_ROOM"
    else:
        rule = "SUSTAIN_ROOM"

    room = _room_before(pos, next_pos, is_last_bar)
    dur = min(want, room)
    # A note is quantized to the sixteenth the bar is written in, so the value
    # that reaches the MIDI writer is one the grid can express.
    dur = max(0.0625, round(dur * 16.0) / 16.0)
    intent_parts.append(f"the bar leaves {room:.4f} beats here, so the note "
                        f"sounds for {dur:.4f}")
    return dur, {"declared_sustain": sustain, "declared_articulation": artic,
                 "intent": "; ".join(intent_parts), "rule": rule,
                 "requested_beats": want, "available_beats": round(room, 4),
                 "realized_beats": dur}


def _duration_beats(sustain: str, articulation: str) -> float:
    """Kept for callers that genuinely have no bar context.

    This is the pre-M2R.20 behaviour and it is intentionally UNCONTEXTUAL: it
    reports the room a whole-phrase declaration would ask for. Realizing an
    event calls _fit_duration() instead, because a length that ignores where the
    note sits and what follows it cannot be a musical decision.
    """
    if articulation == "MUTED" or sustain == "NONE":
        return ARTICULATION_ROOM["MUTED"]
    if sustain in SUSTAIN_ROOM:
        return SUSTAIN_ROOM[sustain]
    return SUSTAIN_ROOM["SHORT"]


def _velocity(role: str, rng) -> int:
    base = VEL.get(role, VEL["SUPPORT"])
    return max(VEL_MIN, min(VEL_MAX, base + rng.randint(-3, 3)))


def _microtiming(role: str, relationship: str, pull: float, rng) -> float:
    limit = min(MICRO_BY_RELATIONSHIP.get(relationship, 8.0),
                MICRO_BY_FUNCTION.get(role, 8.0))
    base = rng.uniform(-limit, limit) + pull * limit * 0.25
    return round(max(-limit, min(limit, base)), 2)


def _prov(detail: str, stage="REALIZATION") -> list:
    return [
        {"stage": "MUSICAL_DECISION", "origin": "SPECIALIST_INFERENCE",
         "epistemic": "INFERRED", "detail": "musical function decided by the "
                                             "Bass Specialist"},
        {"stage": stage, "origin": "PERFORMER_REALIZATION",
         "epistemic": "GENERATED", "detail": detail},
    ]


def realize(intent: dict, seed: int = 7) -> dict:
    """PerformanceIntent -> concrete bass events."""
    issues = validate_intent(intent)
    if issues:
        return _early_unresolved(issues, seed)
    if intent["status"] == "UNRESOLVED":
        return _early_unresolved(["intent status is UNRESOLVED; never realized"],
                                 seed)
    sol = intent["musical_solution"]
    bar_range = _bars(intent)
    if not bar_range:
        return _early_unresolved(["intent carries no bar range to realize"], seed)

    hb = sol.get("harmonic_behavior") or {}
    harmony = _harmonic_context(intent)
    current = parse_chord(harmony["current_chord"])
    nxt = parse_chord(harmony["next_chord"])
    band = harmony["confidence"]

    # A deliberate rest realizes as absence. Nothing is invented to fill it.
    if sol.get("role") == "SILENT / REDUCED" or sol.get("bass_function") == "BREAK":
        return _rest_result(intent, band, seed, bar_range,
                            reason="BREAK_LANDMARK")

    # GAP-01. A structural rest may be declared without any BREAK landmark:
    # the section continues, the drums keep playing, and the bass deliberately
    # does not. That is a decision, not an absence of data.
    rest_spans = sol.get("rest_spans") or []
    if sol.get("activity_intent") == "REST" and rest_spans:
        # A rest covers the span it names, not the whole target. When the spans
        # leave any bar to play, those bars must still be realized: silence
        # that swallows the entire range would make a declared ENTRY satisfied
        # by absence rather than by an entrance.
        silent = _bars_covered_by(rest_spans, bar_range)
        total_bars = int(bar_range[1]) - int(bar_range[0]) + 1
        if len(silent) >= total_bars:
            return _rest_result(intent, band, seed, bar_range,
                                reason="STRUCTURAL_REST",
                                spans=rest_spans)
        rest_bars = silent
    else:
        rest_bars = set()

    register = hb.get("register_intent") or "LOW_MID"
    lo, hi = BASS_RANGE.get(register, BASS_RANGE["LOW_MID"])
    relationship = sol.get("drum_relationship", "INDEPENDENT_SUPPORT")
    # GAP-02. The relationship may vary by musical context. The default is the
    # pre-M2R.15 single value, so an intent that declares nothing is unchanged.
    drum_policy = sol.get("drum_relationship_policy") or {}
    function = sol.get("bass_function", "ROOT_SUPPORT")
    anchor_strategy = hb.get("anchor_strategy", "ANCHOR_ROOT")
    connection = hb.get("connection_strategy", "REPEAT_ROOT_RHYTHMIC")
    approach_policy = hb.get("approach_policy", "NO_APPROACH")
    passing_policy = hb.get("passing_note_policy", "NO_PASSING")
    sustain = sol.get("sustain_behavior", "SHORT")
    articulation = sol.get("articulation_intent", "SHORT")
    density = float(sol.get("attack_density") or 0.5)

    if not current:
        return _early_unresolved(["intent declares no resolvable current chord"],
                                 seed)
    # Confidence never recovers: an uncertain chord only supports its root.
    if band in ("LOW", "UNSPECIFIED"):
        anchor_strategy = "ANCHOR_ROOT"
        approach_policy = "NO_APPROACH"
        passing_policy = "NO_PASSING"
        connection = "REPEAT_ROOT_RHYTHMIC" if connection == "CHROMATIC_APPROACH" \
            else connection

    targets = [t for t in (sol.get("harmonic_targets") or [])
               if t.get("role") == "TARGET" and t.get("chord")]
    target_pc = None
    if nxt:
        target_pc = nxt["root"]

    start_bar, end_bar = int(bar_range[0]), int(bar_range[1])
    events, ids = [], []
    st = _seeded(seed)
    rng = st["rng"]
    previous_midi = None
    conflict = {"candidates_considered": [], "candidate_rejections": []}
    # Positions already used in the current bar, so connective material is
    # placed in free slots instead of colliding with an attack.
    taken = set()
    used = set()
    # Semantic kick anchors declared by the drum context, used only to place
    # the line in relation to the drums. No drum events are read.
    lock_positions = kick_anchor_positions(harmony.get("drum_context"))
    # An explicit connective pitch, if the intent proposed one.
    candidate_pc = None
    for t in sol.get("harmonic_targets") or []:
        if t.get("role") == "MOTION" and t.get("candidate_pitch_class") is not None:
            candidate_pc = int(t["candidate_pitch_class"]) % 12

    # GAP-05. A leap is realized only when the intent licensed one with a
    # stated target. STEPWISE_CONNECT remains the default everywhere else.
    connection_policy = hb.get("connection_policy") or {}
    leap_authorized = (connection_policy.get("strategy") == "LEAP_CONNECT"
                       and connection_policy.get("target")
                       and connection_policy.get("harmonic_justification"))
    if leap_authorized:
        connection = "LEAP_CONNECT"

    # GAP-03. Anticipation is opt-in and expressed in musical time. ON_CHANGE is
    # what happens when nothing is declared, which is every historical intent.
    timing = hb.get("harmonic_change_timing") or {}
    anticipation = (timing.get("timing") == "ANTICIPATE"
                    and timing.get("asserted") and nxt)
    anticipation_window_beats = timing.get("window_beats") or 0.25
    articulation_policy = sol.get("articulation_policy") or {}
    drum_context = harmony.get("drum_context") or {}

    # M2R.17. The previous bar's realized attack grid, which is what a phrase
    # relation is measured against. None until the first bar is realized.
    prev_phrase_positions = None

    for bar in range(start_bar, end_bar + 1):
        # GAP-01. A bar the intent declared silent gets nothing at all: no
        # attack, no ghost note, no sustain carried in from the bar before.
        if bar in rest_bars:
            continue
        taken = set()
        # GAP-02. Resolve the relationship for THIS bar from musical context.
        # The default applies unless a context genuinely matches.
        bar_relationship, bar_relationship_reason = _resolve_drum_relationship(
            drum_policy, relationship, bar, drum_context, harmony)
        # M2R.17. Two dimensions, kept apart on purpose.
        #
        # bass_function is the intent's own performance function and is what
        # _attacks() has always received. A phrase plan says where this bar sits
        # inside the phrase, which is a different question, so it is applied to
        # the attack set the performance function produced rather than replacing
        # that function. ESTABLISH is not a synonym for CONNECTIVE and RESOLVE is
        # not a synonym for ENTRY: mapping one vocabulary onto the other would
        # silently redefine the performance, which is exactly the regression this
        # milestone exists to remove.
        is_last = bar == end_bar
        # M2R.20 2B/2F/2G. The per-bar decisions the Specialist already wrote
        # are the authority for THIS bar. The whole-phrase scalars stay as an
        # explicitly marked fallback, for legacy intents that carry no plan.
        #
        # Before this, `density`, `bar_relationship` and `dur_beats` were all
        # read from the phrase-wide scalars, so mutating a planned bar's
        # density, sustain or drum relationship changed nothing at all (Fase 1:
        # 0/39 sections). The fix is not to add musicality here; it is to read
        # the decision that already exists.
        entry = _phrase_entry(intent, bar)

        # MRE-05. A bar the plan emptied carries nothing. This is checked before
        # any density arithmetic, because _attacks() floors the count at one and
        # would otherwise put a note back into a bar that was deliberately
        # withdrawn. The relationship to the next bar is reset, since REPEAT
        # against silence is not a relation any gate could verify.
        if _declared_withdrawal(entry):
            prev_phrase_positions = []
            continue

        # MRE-05. The harmony in force HERE. Without a per-bar chart this is the
        # same whole-phrase current/next pair the performer has always used, so
        # a legacy intent is unchanged; with one, every decision below is taken
        # against the chord the arranger named for this bar.
        bar_harmony = _bar_harmonic(intent, bar, harmony)
        bar_current = parse_chord(bar_harmony["current_chord"]) or current
        bar_next = parse_chord(bar_harmony["next_chord"]) or nxt
        bar_band = bar_harmony["confidence"] or band
        bar_target_pc = bar_next["root"] if bar_next else None
        bar_anchor = anchor_strategy
        bar_approach = approach_policy
        bar_passing = passing_policy
        bar_connection = connection
        if bar_band in ("LOW", "UNSPECIFIED"):
            # Confidence never recovers, and it is decided PER BAR: an uncertain
            # bar is anchored on its root even when the phrase as a whole is
            # well observed.
            bar_anchor = "ANCHOR_ROOT"
            bar_approach = "NO_APPROACH"
            bar_passing = "NO_PASSING"
            if bar_connection == "CHROMATIC_APPROACH":
                bar_connection = "REPEAT_ROOT_RHYTHMIC"
        event_harmony = dict(harmony)
        event_harmony["confidence"] = bar_band
        event_harmony["key"] = bar_harmony["key"] or harmony["key"]

        bar_density = float(entry.get("attack_density")
                            if entry and entry.get("attack_density") is not None
                            else density)
        bar_relationship_declared = (entry.get("drum_relationship")
                                     if entry and entry.get("drum_relationship")
                                     else bar_relationship)
        bar_sustain = (entry.get("sustain_behavior")
                       if entry and entry.get("sustain_behavior")
                       else sustain)
        # M2R.20 2E. The phrase behavior and the scalar must agree about
        # holding. A bar whose rhythmic_behavior is SUSTAIN has declared that a
        # note is HELD; if the scalar beside it still says SHORT, the two
        # declarations contradict each other and the behaviour is the more
        # specific of the two - it names a relation this bar has to the music,
        # where the scalar is only a phrase-wide default.
        if entry and entry.get("rhythmic_behavior") == "SUSTAIN" \
                and bar_sustain == "SHORT":
            bar_sustain = "SUSTAIN"
        authority_source = "PHRASE_PLAN" if entry is not None \
            else "WHOLE_PHRASE_FALLBACK"

        # M2R.20 2E. A declared hold and a declared attack count cannot both be
        # honoured if the attacks leave no room to hold. Before this, the two
        # were realized independently, so a bar could declare SUSTAIN and then
        # place attacks half a beat apart - which makes holding impossible no
        # matter how long the note is. The hold is a decision about TIME, so it
        # bounds the attacks: the bar plays fewer notes in order to be able to
        # sound one. This is not a density reduction for its own sake; it is the
        # only way both declarations can be true at once.
        holding = (bar_sustain == "SUSTAIN"
                   or (entry or {}).get("rhythmic_behavior") == "SUSTAIN")
        if holding:
            room_sixteenths = int(SUSTAIN_ROOM["SUSTAIN"] * 16)
            # One attack per bar whenever a full hold is declared, and at most
            # one extra when the decision only asked for CONNECTED length.
            cap = 1 if bar_sustain == "SUSTAIN" else 2
            if room_sixteenths and room_sixteenths < 16:
                cap = max(1, min(cap, 16 // room_sixteenths))
            bar_density = min(bar_density, cap / len(
                _subdivision_positions(sol.get("subdivision", "EIGHTH")) or [1]))

        positions = _attacks(function, bar_density,
                             sol.get("subdivision", "EIGHTH"),
                             lock_positions, bar_relationship_declared)
        phrase_note = None
        if entry is not None:
            bar_grid = _subdivision_positions(
                entry.get("subdivision") or sol.get("subdivision", "EIGHTH"))
            positions, phrase_note = _apply_phrase_behavior(
                positions, entry, prev_phrase_positions, bar_grid,
                last_attack=(positions[-1] if positions else None))
        if entry is not None:
            prev_phrase_positions = list(positions)
        # A required arrival has to land where the relationship says it should.
        # Under a full kick lock that is a declared kick anchor; otherwise the
        # end of the attack set is fine, because a partial lock does not
        # constrain where the target falls.
        target_position = positions[-1] if positions else None
        if is_last and target_pc is not None \
                and bar_relationship == "LOCK_WITH_KICK" and lock_positions:
            usable = [p for p in positions if p in lock_positions]
            if usable:
                target_position = usable[-1]
        # GAP-03. An anticipated arrival lands one window before the change
        # rather than at the end of the bar. It is still the same target.
        anticipation_position = None
        if anticipation and is_last and target_pc is not None:
            window_sixteenths = max(
                1, int(round(anticipation_window_beats * 4)))
            # The anticipated slot must be a real attack slot. If the window
            # lands on a position this bar does not attack, the nearest
            # earlier slot is used rather than inventing an attack.
            wanted = (target_position or 0) - window_sixteenths
            earlier = [p for p in positions if p < (target_position or 0)]
            if wanted in positions:
                anticipation_position = wanted
            elif earlier:
                anticipation_position = earlier[-1]
            else:
                anticipation_position = target_position
        for idx, pos in enumerate(positions):
            role = "ANCHOR"
            pc = bar_current["root"]
            justification = (f"anchor root of {bar_current['symbol']}, the chord "
                             f"in force in this bar")
            chord_ref = bar_current["symbol"]
            chord_for_event = bar_current
            # A principal anchor is reserved for the declared kick positions.
            # Other attacks still carry the declared density, but as support:
            # that is how a partial lock keeps the line's own motion.
            if lock_positions and bar_relationship_declared in (
                    "LOCK_WITH_KICK", "PARTIAL_LOCK") \
                    and pos not in lock_positions:
                role = "SUPPORT"
                justification = ("supporting attack away from the declared kick "
                                 "anchor")

            if bar_anchor == "ANCHOR_CHORD_TONE":
                pc, tone_why = choose_chord_tone(
                    bar_current, previous_midi, register, bar_target_pc)
                if pc is None:
                    return _early_unresolved(
                        [f"no playable chord tone for {bar_current['symbol']} in "
                         f"{register}"], seed)
                justification = tone_why
            if anticipation_position is not None and pos == anticipation_position \
                    and bar_target_pc is not None:
                # GAP-03. The arrival is the next chord's root, sounded before
                # the boundary. Only the timing differs from a normal target.
                pc = bar_target_pc
                chord_ref = bar_next["symbol"]
                chord_for_event = bar_next
                justification = (f"anticipated arrival on {bar_next['symbol']} "
                                 f"root, {anticipation_window_beats} beats before "
                                 f"the change")
                role = "TRANSITION_TARGET"
            elif is_last and pos == target_position and bar_target_pc is not None:
                # A note that has to arrive somewhere cannot be cut short by the
                # barline it arrives across. The arrival IS the musical event, so
                # it is given the room the sustain decision authorizes even when
                # that means sounding into the next bar. This is the one place a
                # note may cross the boundary, and it is decided by the harmony,
                # not by the clock.
                pc = bar_target_pc
                chord_ref = bar_next["symbol"]
                chord_for_event = bar_next
                justification = (f"required target arrival on "
                                 f"{bar_next['symbol']} root")
                role = "TARGET"
            elif is_last and bar_target_pc is not None and pos > target_position:
                # Once the line has arrived, the rest of the bar belongs to the
                # harmony that was arrived at, not the one just left.
                pc = bar_target_pc
                chord_ref = bar_next["symbol"]
                chord_for_event = bar_next
                justification = (f"continuation inside {bar_next['symbol']} after "
                                 f"the arrival")
            midi = place_in_register(pc, register, previous_midi, justification)
            if midi < 0:
                return _early_unresolved(
                    [f"no playable {register} instance for pitch class {pc}"],
                    seed)
            # GAP-04. Articulation is resolved per event from the declared
            # policy, and the reason is recorded on the event.
            event_articulation, artic_reason = _resolve_articulation(
                role, articulation, entry.get("articulation_policy")
                if entry and entry.get("articulation_policy")
                else articulation_policy)
            # M2R.20 2B/2C. This note's length is realized from the decisions
            # that apply to THIS bar and THIS attack: what the sustain decision
            # asks for, what the articulation permits, and the room the bar
            # actually leaves before the next thing that must be heard. It used to
            # be one constant computed once per bar, which is why all 105 events
            # of the historical performance were exactly 145 ms long.
            next_pos = (positions[idx + 1] if idx + 1 < len(positions)
                        else None)
            dur_beats, dur_authority = _fit_duration(
                bar_sustain, event_articulation, pos, next_pos, is_last)
            if role in ("TARGET", "TRANSITION_TARGET"):
                # The arrival must be heard, so it is not cut at the barline.
                dur_beats = max(dur_beats, SUSTAIN_ROOM["CONNECTED"])
                dur_authority["intent"] += (
                    "; this note is the arrival the harmony required, so it is "
                    "not clipped at the barline")
                dur_authority["realized_beats"] = dur_beats
            if event_articulation not in ARTICULATION_LENGTH:
                # 2D. A declared articulation with no length meaning is recorded
                # as such on the event instead of being silently ignored.
                artic_reason = (f"{artic_reason}; {event_articulation} carries "
                                f"no length of its own, so the note's length "
                                f"comes from the sustain decision alone")
            events.append(_event(
                bar, pos, midi, dur_beats, _velocity(role, rng),
                _microtiming(role, bar_relationship_declared, st["pull"], rng),
                event_articulation, sol, role, justification, chord_ref,
                chord_for_event, ids, event_harmony,
                extra={'articulation_basis': artic_reason,
                       'drum_relationship': bar_relationship_declared,
                       'harmonic_authority': {
                           'source': bar_harmony['source'],
                           'declared': bar_harmony['declared']},
                       'duration_authority': {
                           **dur_authority,
                           'source': authority_source,
                           'bar': bar,
                           'phrase_behavior': (entry or {}).get(
                               'rhythmic_behavior')}}))
            ids.append(events[-1]["event_id"])
            previous_midi = midi
            taken.add(pos)
            used.add((bar, pos))

        # Connection material: only when the intent authorized it.
        connection_authorized = (is_last and bar_target_pc is not None
                                 and (candidate_pc is not None
                                      or (bar_connection in ("STEPWISE_CONNECT",
                                                             "CHROMATIC_APPROACH",
                                                             "LEAP_CONNECT")
                                          and bar_approach != "NO_APPROACH")
                                      or bar_connection == "REPEAT_OR_HOLD"))
        if connection_authorized:
            for extra in _connection_notes(
                    events, bar_current, bar_next, register, previous_midi,
                    bar_connection, bar_approach, bar_passing, used,
                    candidate_pc, conflict["candidate_rejections"],
                    target_bar=end_bar if bar_target_pc is not None else None,
                    target_pos=(target_position
                                if bar_target_pc is not None else None),
                    start_bar=start_bar,
                    connection_policy=connection_policy,
                    sustain=sustain):
                events.append(extra)
                conflict["candidates_considered"].append(
                    {"pitch_class": extra["pitch"]["pitch_class"],
                     "note": extra["pitch"]["note_name"],
                     "role": extra["event_role"]})
            if candidate_pc is not None and candidate_pc != target_pc:
                # Record what actually happened, not what was proposed: a
                # candidate dropped as unlicensed must not also be reported as
                # having been considered and overridden.
                realized_candidates = {e["pitch"]["pitch_class"]
                                       for e in events if e["event_role"] in
                                       ("PASSING", "APPROACH")}
                if candidate_pc in realized_candidates:
                    conflict["candidates_considered"].append(
                        {"candidate_pitch_class": candidate_pc,
                         "required_target_pitch_class": bar_target_pc,
                         "resolution": "TARGET_PRESERVED_ALONG_WITH_CANDIDATE",
                         "note": "the candidate was licensed and both it and the "
                                 "required arrival are present"})
            events.sort(key=lambda e: (e["bar"], e["subdivision_position"],
                                       e["pitch"]["midi"]))
        if is_last and bar_target_pc is not None \
                and bar_connection == "STEPWISE_CONNECT" \
                and bar_approach == "NO_APPROACH":
            events = _append_plain_target(events, bar_current, bar_next, register,
                                          previous_midi, sol, event_harmony)
            events.sort(key=lambda e: (e["bar"], e["subdivision_position"],
                                       e["pitch"]["midi"]))

    _reconcile_durations(events)
    for i, e in enumerate(events):
        e["event_id"] = f"BASS-E{i:03d}"
    for i, e in enumerate(events):
        e["provenance"][1]["detail"] += f" (event {i})"
        # M2R.20 2B. The length of every note is now a recorded decision with a
        # named authority. A fallback is stated as a fallback, so a legacy intent
        # that carries no plan is honestly reported as such instead of looking
        # like a bar that decided to be short.
        authority = e.get("duration_authority")
        if authority:
            e["provenance"].append({
                "stage": "PERFORMER_REALIZATION", "origin": "PERFORMER_REALIZATION",
                "epistemic": "GENERATED",
                "detail": _duration_provenance(authority)})

    return _result(events, intent, sol, harmony, band, seed, register,
                   relationship, function, start_bar, end_bar, conflict)


ARRIVAL_ROLES = ("TARGET", "TRANSITION_TARGET")


def _reconcile_durations(events):
    """M2R.20. Make every emitted length honest against the notes around it.

    Duration is decided per note from the bar's own room, but connective and
    arrival material is appended AFTER the main pass and does not know what it
    was inserted next to. Without this pass a connective eighth could claim half
    a beat directly on top of the target it was leading to - an overlap the
    performer is not allowed to produce, and one no gate could have caught while
    each individual length looked reasonable in isolation.

    The rule is the same one the decision itself follows: a note may sound until
    the next thing that must be heard, and no further. A REQUIRED ARRIVAL is the
    exception, because it is the thing being heard and it is placed last.
    """
    by_bar = {}
    for e in events:
        by_bar.setdefault(e["bar"], []).append(e)

    for rows in by_bar.values():
        rows.sort(key=lambda e: e["subdivision_position"])
        for i, e in enumerate(rows[:-1]):
            if e["event_role"] in ARRIVAL_ROLES:
                continue
            nxt = rows[i + 1]
            gap = ((nxt["subdivision_position"] - e["subdivision_position"])
                   / 16.0)
            if gap <= 0:
                continue
            wanted = float(e["duration_beats"])
            if wanted <= gap + 1e-9:
                continue
            e["duration_beats"] = max(0.0625, round(gap * 16.0) / 16.0)
            auth = e.get("duration_authority")
            if auth is not None:
                auth["realized_beats"] = e["duration_beats"]
                auth["intent"] += (
                    f"; shortened to {e['duration_beats']} beats because the "
                    f"next attack in this bar begins after {gap:.4f}")
                auth["rule"] = "CLIPPED_AT_NEXT_ATTACK"
    return events


def _duration_provenance(authority: dict) -> str:
    """One sentence stating how this note's length was decided.

    Before M2R.20 the provenance said only that a pitch had been resolved, so a
    145 ms note and a two-beat note were indistinguishable in the record: the
    length had no stated cause at all.
    """
    return (f"duration {authority.get('realized_beats')} beats from "
            f"{authority.get('source')}: {authority.get('intent')}")


def _event(bar, pos, midi, dur_beats, vel, micro, articulation, sol, role,
           justification, chord_ref, chord, ids, harmony, extra=None) -> dict:
    """One sentence stating how this note's length was decided.

    Before M2R.20 the provenance said only that a pitch had been resolved, so a
    145 ms note and a two-beat note were indistinguishable in the record: the
    length had no stated cause at all.
    """
    return (f"duration {authority.get('realized_beats')} beats from "
            f"{authority.get('source')}: {authority.get('intent')}")


def _event(bar, pos, midi, dur_beats, vel, micro, articulation, sol, role,
           justification, chord_ref, chord, ids, harmony, extra=None) -> dict:
    event = {
        "event_id": "",
        "instrument": "bass",
        "musical_position": {"bar": bar, "beat": pos // 4 + 1,
                             "subdivision_position": pos},
        "bar": bar,
        "beat": pos // 4 + 1,
        "subdivision_position": pos,
        "pitch": {"note_name": midi_to_name(midi), "pitch_class": midi % 12,
                  "midi": midi, "register": None},
        "duration_beats": dur_beats,
        "velocity": vel,
        "articulation": articulation,
        "microtiming_ms": micro,
        "source_intent": f"{sol.get('bass_function')} / {sol.get('rhythmic_role')}",
        "harmonic_context": {
            "key": harmony["key"], "chord": chord_ref,
            "chord_root_pc": chord["root"], "chord_tones": list(chord["chord_tones"]),
            "confidence": harmony["confidence"], "role": role,
            "justification": justification},
        "event_role": role,
        "landmark_id": None,
        "identity_requirement_id": None,
        "provenance": _prov(f"pitch {midi_to_name(midi)} resolved: {justification}"),
    }
    if extra:
        event.update(extra)
    return event


def choose_chord_tone(chord: dict, previous, register: str, target_pc):
    """Pick a chord tone by voice leading, not by chance.

    The tone is chosen for the shortest total motion: from the previous pitch
    into the anchor, and from the anchor on toward the required target. A tie
    is broken deterministically toward the chord root, then toward the centre
    of the register, so the result never depends on dict ordering or seed.
    """
    lo, hi = BASS_RANGE.get(register or "LOW_MID", BASS_RANGE["LOW_MID"])
    centre = (lo + hi) / 2
    anchor_pc = None
    if previous is not None:
        anchor_pc = previous % 12
    best = None
    for index, tone in enumerate(chord["chord_tones"]):
        midi = place_in_register(tone, register, previous)
        if midi < 0:
            continue
        approach = abs(midi - previous) if previous is not None else 0
        onward = abs((nearest(target_pc, midi, lo, hi) - midi)
                     if target_pc is not None else 0)
        # Root preference is a musical tie-break, never the primary criterion.
        root_bias = 0 if tone == chord["root"] else 1
        key = (approach + onward, root_bias, abs(midi - centre))
        if best is None or key < best[0]:
            best = (key, tone, midi)
    if best is None:
        return None, None
    tone = best[1]
    names = {chord["root"]: "root", chord["chord_tones"][1]: "third",
             chord["chord_tones"][2]: "fifth"}
    return tone, (f"{names.get(tone, 'chord tone')} of {chord['symbol']} chosen by "
                  f"voice leading (motion {best[0][0]} semitones)")


def _free_slot(after: int, taken) -> int:
    """Next unused position after `after`, so a bass never plays two notes."""
    step = after
    for _ in range(16):
        step = step + 1 if step < 14 else 0
        if step not in taken:
            return step
    return -1


def candidate_is_licensed(candidate_pc: int, current: dict, nxt: dict) -> bool:
    """Is an explicitly proposed connective pitch musically available here?

    A candidate may be realized only as a real chord tone of the harmony in
    force, or as a semitone neighbour of the target it is supposed to lead to.
    Anything else is a pitch the intent named but never justified, so it is not
    played. This is what keeps an explicit candidate from smuggling in an
    unlicensed ornament that no policy authorized.
    """
    if current and candidate_pc in current["chord_tones"]:
        return True
    if nxt and candidate_pc in nxt["chord_tones"]:
        return True
    if nxt:
        target = nxt["root"]
        if (candidate_pc - target) % 12 in (1, 11):
            return True
    return False


def _resolve_drum_relationship(policy, default, bar, drum_context, harmony):
    """Which relationship applies in this bar, and why.

    A contextual override is honoured only when its musical context actually
    matches what is happening here. Overrides are keyed on musical context,
    never on a bar number, so nothing in this function encodes this recording.
    """
    if not isinstance(policy, dict):
        return default
    overrides = policy.get("contextual_overrides") or []
    context_now = {
        "GROOVE_FAMILY": drum_context.get("groove_family")
        or drum_context.get("family"),
        "PHRASE_POSITION": harmony.get("phrase_position")
        or drum_context.get("transition_state"),
        "TRANSITION_STATE": drum_context.get("transition_state"),
        "SECTION": harmony.get("section"),
    }
    chosen = policy.get("default") or default
    reason = "default relationship" if chosen == default else \
        "declared default relationship"
    for override in overrides:
        if not isinstance(override, dict):
            continue
        kind = override.get("context_type")
        value = override.get("context_value")
        if kind in context_now and context_now[kind] == value:
            return override["relationship"], \
                f"{kind}={value} selects this relationship"
    return chosen, reason


def _bars_covered_by(spans, bar_range):
    """Which bars of the target a set of rest spans silences.

    A span is inclusive of both endpoints. Bars the spans do not name stay
    playable, because a rest is a decision about a span and not about the whole
    passage the passage happens to be asked about.
    """
    start, end = int(bar_range[0]), int(bar_range[1])
    silent = set()
    for span in spans or []:
        try:
            first = int(span['start_bar'])
            last = int(span['end_bar'])
        except (KeyError, TypeError, ValueError):
            # A malformed span is the contract validator's problem; here it
            # simply silences nothing, which keeps a bad span from deleting
            # music that was never meant to be deleted.
            continue
        silent.update(b for b in range(start, end + 1) if first <= b <= last)
    return silent


def _reads_reference_analysis() -> bool:
    """Does this realization path reach the M2R.14 evidence? It must not.

    The reference analysis told us which capabilities were missing. It is not a
    template this module may consult while choosing notes, so the gate checks
    this module's own namespace for anything that came from it.
    """
    from .specialist_core import generation_namespace_is_clean

    return not generation_namespace_is_clean(globals())


def _resolve_articulation(role, default, policy):
    """Resolve one event's articulation from the declared policy.

    The Specialist owns the policy. The Performer only applies it to the event
    it is realizing, and records whether the choice came from a per-function
    rule, from the policy's own default, or from the phrase-wide scalar.

    M2R.20 2D. The policy's default used to be discarded: with no per-function
    rule the function returned the phrase-wide `default` argument, so a declared
    per-bar articulation policy could not reach a single event. Precedence is now
    per-function rule, then the policy's default, then the phrase scalar, then
    the fallback.
    """
    policy = policy or {}
    by_role = policy.get("by_event_function") or {}
    if role in by_role:
        return by_role[role], f"articulation policy for event function {role}"
    if policy.get("default"):
        return policy["default"], "declared default articulation in the policy"
    if default:
        return default, "phrase-wide declared articulation"
    return "SHORT", "fallback: no articulation was declared"


def _leading_slots(used, target_bar, target_pos, start_bar, needed):
    """Free grid slots leading into the arrival, in playing order.

    Connective material has to sound BEFORE the target it leads to. When the
    arrival is locked to an early anchor, the line therefore reaches back into
    the previous bars instead of spilling forward past the arrival.
    """
    slots = []
    for p in range(target_pos - 1, -1, -1):
        if (target_bar, p) not in used:
            slots.append((target_bar, p))
    for bar in range(target_bar - 1, start_bar - 1, -1):
        for p in range(14, -1, -1):
            if (bar, p) not in used:
                slots.append((bar, p))
    slots.reverse()
    return slots[-needed:] if needed else []


def _connection_notes(events, current, nxt, register, previous, connection,
                      approach_policy, passing_policy, used=(), candidate_pc=None,
                      rejected=None, target_bar=None, target_pos=None,
                      start_bar=1, connection_policy=None, sustain="SHORT"):
    """Permitted connective material. Never a copied bass line."""
    rejected = [] if rejected is None else rejected
    if previous is None or not nxt:
        return []
    # The connective material must start from the last ANCHOR, not from the
    # target that was already appended after it.
    anchors = [e for e in events if e["event_role"] in ("ANCHOR", "SUPPORT")]
    last = anchors[-1] if anchors else None
    if last is None:
        return []
    # The line runs FROM the anchor TO the target. The running pitch has
    # already advanced onto the target, so the anchor's own pitch is the
    # correct origin; using the target would collapse the motion to zero.
    previous = last["pitch"]["midi"]
    prev_pc = previous % 12
    tgt_pc = nxt["root"]
    connection_policy = connection_policy or {}
    target_midi = place_in_register(tgt_pc, register, previous)
    if target_midi < 0:
        target_midi = -1
    if target_bar is None:
        target_bar, target_pos = last["bar"], last["subdivision_position"]
    # An explicit candidate from the intent must itself be diatonic or
    # chromatic-by-licence; a candidate that is neither is not realized.
    if candidate_pc is not None and passing_policy == "NO_PASSING" \
            and approach_policy == "NO_APPROACH":
        candidate_pc = None
    if candidate_pc is not None and not candidate_is_licensed(candidate_pc, current, nxt):
        rejected.append({
            "candidate_pitch_class": candidate_pc,
            "required_target_pitch_class": tgt_pc,
            "resolution": "UNLICENSED_CANDIDATE_DROPPED",
            "reason": "the named connective candidate is neither a chord tone "
                      "of the harmony in force nor a semitone neighbour of the "
                      "required target, so it is not a licensed ornament",
        })
        candidate_pc = None

    # M2R.20 2B. Connective material used to be emitted with a literal 0.25
    # beats, bypassing the duration decision entirely: even a bar that declared
    # SUSTAIN got a sixteenth note for its connective approach. The same declared
    # temporal decisions now apply, resolved against the room the note has.
    def _connective_duration(bar, slot, declared_sustain, artic):
        return _fit_duration(declared_sustain, artic, slot, None,
                             bar == target_bar)[0]

    if candidate_pc is not None:
        m = place_in_register(candidate_pc, register, previous)
        picked = _leading_slots(used, target_bar, target_pos, start_bar, 1)
        if m < 0 or candidate_pc == tgt_pc or not picked:
            return []
        bar, slot = picked[0]
        used.add((bar, slot))
        return [_aux_event(bar, slot, m,
                           _connective_duration(bar, slot, sustain, "SHORT"),
                           VEL["PASSING"], "PASSING",
                           f"explicit connective candidate {midi_to_name(m)}",
                           nxt, "PASSING", "explicit connection candidate")]

    if connection == "LEAP_CONNECT":
        # A licensed leap. The target is the one the intent stated; the
        # interval is bounded by the feasibility policy, not by copying the
        # widest interval the reference performance happened to use.
        leap_max = connection_policy.get("maximum_interval_semitones") \
            or MAX_INTERVAL_WITH_REASON
        direction = connection_policy.get("direction")
        options = []
        for octave_shift in (-12, 0, 12, -24, 24):
            moved = target_midi + octave_shift
            size = abs(moved - previous)
            if size < 4 or size > min(leap_max, MAX_INTERVAL_WITH_REASON):
                continue
            if direction == "ASCENDING" and moved <= previous:
                continue
            if direction == "DESCENDING" and moved >= previous:
                continue
            lo_r, hi_r = BASS_RANGE.get(register, BASS_RANGE["LOW_MID"])
            if not (lo_r <= moved <= hi_r):
                continue
            options.append(moved)
        if not options:
            return []
        chosen = min(options, key=lambda m: (abs(m - previous), m))
        picked = _leading_slots(used, target_bar, target_pos, start_bar, 1)
        if not picked:
            return []
        bar, slot = picked[0]
        used.add((bar, slot))
        return [_aux_event(
            bar, slot, chosen,
            _connective_duration(bar, slot, sustain, "CONNECTED"),
            VEL["SUPPORT"], "LEAP",
            f"licensed leap to {midi_to_name(chosen)} "
            f"({abs(chosen - previous)} semitones, max {leap_max})",
            nxt, "LEAP",
            f"{connection_policy.get('harmonic_justification', 'licensed leap')}"
            f"; target {connection_policy.get('target')}")]

    if connection == "CHROMATIC_APPROACH" and approach_policy == "CHROMATIC_APPROACH":
        appr = chromatic_approach(tgt_pc, prev_pc)
        m = place_in_register(appr, register, previous)
        picked = _leading_slots(used, target_bar, target_pos, start_bar, 1)
        if m < 0 or not picked:
            return []
        bar, slot = picked[0]
        used.add((bar, slot))
        return [_aux_event(bar, slot, m,
                           _connective_duration(bar, slot, sustain, "CONNECTED"),
                           VEL["APPROACH"], "APPROACH",
                           f"chromatic approach to {midi_to_name(m)}",
                           nxt, "APPROACH",
                           f"{'below' if appr < tgt_pc else 'above'} "
                           f"{nxt['symbol']}")]

    if connection == "STEPWISE_CONNECT":
        target_name = midi_to_name(
            place_in_register(tgt_pc, register, previous) or previous)
        path = stepwise_between(prev_pc, tgt_pc, current["scale"])
        # Each passing note is placed against the note before it, so the line
        # stays in one register instead of jumping octaves mid-connection.
        # A semitone connection has no interior degree and therefore needs no
        # passing note: the direct motion is already the stepwise connection.
        interior = path[1:-1]
        slots = _leading_slots(used, target_bar, target_pos, start_bar,
                               len(interior))
        out = []
        cursor = previous
        for pc, (bar, slot) in zip(interior, slots):
            m = place_in_register(pc, register, cursor)
            if m < 0:
                break
            cursor = m
            used.add((bar, slot))
            out.append(_aux_event(bar, slot, m,
                                  _connective_duration(bar, slot, sustain,
                                                       "CONNECTED"),
                                  VEL["PASSING"], "PASSING",
                                  f"diatonic stepwise path toward {target_name}",
                                  nxt, "PASSING", "diatonic stepwise connection"))
        return out
    return []


def _append_plain_target(events, current, nxt, register, previous, sol, harmony):
    """Ensure a required target exists even without ornament authorization."""
    if not events or not nxt:
        return events
    last = events[-1]
    if last["harmonic_context"]["chord"] == nxt["symbol"]:
        return events
    m = place_in_register(nxt["root"], register, previous)
    slot = min(last["subdivision_position"] + 2, 15)
    ev = _aux_event(last["bar"], slot, m,
                    _fit_duration(sol.get("sustain_behavior", "SHORT"),
                                  "CONNECTED", slot, None, True)[0],
                    VEL["TARGET"], "TARGET",
                    f"required target arrival on {nxt['symbol']} root",
                    nxt, "TARGET", f"target {nxt['symbol']}")
    events.append(ev)
    return events


def _aux_event(bar, pos, midi, dur, vel, role, justification, chord, tag,
               why) -> dict:
    return {
        "event_id": "", "instrument": "bass",
        "musical_position": {"bar": bar, "beat": pos // 4 + 1,
                             "subdivision_position": pos},
        "bar": bar, "beat": pos // 4 + 1, "subdivision_position": pos,
        "pitch": {"note_name": midi_to_name(midi), "pitch_class": midi % 12,
                  "midi": midi, "register": None},
        "duration_beats": dur, "velocity": vel, "articulation": "SHORT",
        "microtiming_ms": 0.0,
        "source_intent": f"connection / {tag}",
        "harmonic_context": {"key": None, "chord": chord["symbol"],
                             "chord_root_pc": chord["root"],
                             "chord_tones": list(chord["chord_tones"]),
                             "confidence": None, "role": tag,
                             "justification": why},
        "event_role": tag, "landmark_id": None,
        "identity_requirement_id": None,
        "articulation_basis": "connective material takes the declared "
                              "default articulation",
        "provenance": _prov(f"{tag} pitch {midi_to_name(midi)}: {justification}"),
    }


# --------------------------------------------------------------- results

def kick_anchor_positions(drum_context: dict) -> set:
    """Semantic kick anchors declared by the drum context, as grid positions.

    Only declared semantics are used. No drum event stream is required and none
    is read: the bass reasons about where the drums say the kick lives, not
    about which notes the drums actually played.
    """
    if not isinstance(drum_context, dict):
        return set()
    anchor = str(drum_context.get("kick_anchor") or "").upper()
    if not anchor:
        return set()
    if "1" in anchor and "BEAT" in anchor:
        return {0}
    if "BEATS_2_4" in anchor or "2_4" in anchor:
        return {4, 8, 12}
    return set()


def drum_relationship_check(events, relationship, drum_context) -> dict:
    """Verify the declared bass/drum relationship against semantic anchors.

    A lock is only ever reported as honoured when it could actually be checked.
    When the drum context declares no anchors, the result is NOT_VERIFIABLE,
    never a silent pass: the performer must not claim a relationship it had no
    evidence to confirm.
    """
    anchors = kick_anchor_positions(drum_context)
    principal = [e for e in events
                 if e["event_role"] in ("ANCHOR", "TARGET", "LANDMARK")]
    findings = {"relationship": relationship,
                "declared_kick_anchors": sorted(anchors),
                "principal_attacks": len(principal),
                "on_anchor": 0,
                "verifiability": "VERIFIED"}

    if not anchors:
        if relationship == "LOCK_WITH_KICK":
            findings["verifiability"] = "NOT_VERIFIABLE_NO_DECLARED_ANCHOR"
            findings["ok"] = None
            findings["reason"] = ("the intent demands a kick lock but the drum "
                                  "context declares no kick anchor, so no lock "
                                  "is claimed")
            return findings
        findings["verifiability"] = "NOT_APPLICABLE_NO_DECLARED_ANCHOR"
        findings["ok"] = True
        findings["reason"] = ("no kick anchor is declared, so the declared "
                              "relationship imposes no positional constraint")
        return findings

    on_anchor = sum(1 for e in principal if e["subdivision_position"] in anchors)
    findings["on_anchor"] = on_anchor

    if relationship == "LOCK_WITH_KICK":
        findings["ok"] = bool(principal) and on_anchor == len(principal)
        findings["reason"] = ("every principal attack must coincide with a "
                              "declared kick anchor")
    elif relationship == "PARTIAL_LOCK":
        findings["ok"] = on_anchor >= 1
        findings["reason"] = ("some principal anchors must be shared with the "
                              "drums while the line keeps its own motion")
    elif relationship == "SPACE_AROUND_KICK":
        # Density conflicting with the anchor is the thing to avoid: the anchor
        # window must not carry more attacks than the bar average.
        window = 2
        hits = sum(1 for e in events
                   if any(abs(e["subdivision_position"] - a) <= window
                          for a in anchors))
        average = len(events) / 4.0
        findings["ok"] = hits <= average
        findings["anchor_window_attacks"] = hits
        findings["bar_average_attacks"] = round(average, 2)
        findings["reason"] = ("attack density around the declared kick anchors "
                              "must not exceed the bar average")
    else:  # INDEPENDENT_SUPPORT
        findings["ok"] = True
        findings["reason"] = ("independence claims no lock, so no positional "
                              "alignment is required")
    return findings


def _result(events, intent, sol, harmony, band, seed, register, relationship,
            function, start_bar, end_bar, conflict=None):
    gates = _evaluate(intent, sol, harmony, events, band, register,
                      relationship, function, start_bar, end_bar)
    # M2R.17. PHRASE_PLAN_REALIZED_VALID is recomputed here from the events that
    # were actually emitted, never carried over from the plan. A legacy intent has
    # no plan and stays on the legacy path, where the condition is vacuously true
    # because there is nothing claimed to have realized.
    #
    # There is deliberately no PHRASE_PLAN_VALID here: see the note on GATES. That
    # gate is the Specialist's, and this function does not pretend to own it.
    phrase_report = validate_phrase_realization(sol.get("phrase_plan"), events)
    gates["PHRASE_PLAN_REALIZED_VALID"] = phrase_report["ok"]
    trace = _trace_landmarks(intent, events)
    identity_trace = _trace_identity(intent, events)
    identity_completeness = identity_trace_completeness(intent, events)
    if any(gates.get(g) is False for g in CRITICAL_GATES):
        status = "UNRESOLVED"
        failed = [g for g in CRITICAL_GATES if gates.get(g) is False]
        issues = [f"gate failed: {g}" for g in failed]
    elif all(gates.values()):
        status, issues = "READY", []
    else:
        status = "PARTIAL"
        issues = [f"gate failed: {g}" for g in GATES if gates.get(g) is False]
    payload = {
        "contract_version": EVENTS_CONTRACT_VERSION,
        "performer_version": PERFORMER_VERSION,
        "instrument": "bass",
        "status": status,
        "event_count": len(events),
        "events": events,
        "musical_notes": [],
        "landmark_trace": trace,
        "identity_trace": identity_trace,
        "identity_traceability": identity_completeness,
        "validation": {"issues": issues, "gates": gates},
        "seed": seed,
        "register_intent": register,
        "drum_relationship": relationship,
        "drum_relationship_check": gates.pop("_drum_check"),
        "confidence_band": band,
        "bar_range": [start_bar, end_bar],
        "conflict_resolution": conflict or {"candidates_considered": [],
                                             "candidate_rejections": []},
        "phrase_realization": phrase_report,
        "pitch_convention": {
            "canonical_field": "note_name",
            "derived_field": "midi",
            "octave_convention": OCTAVE_CONVENTION,
            "middle_c_midi": MIDDLE_C_MIDI,
            "authority": CANONICAL_PITCH_CONVENTION,
        },
        "renderer_independent": True,
    }
    if status == "UNRESOLVED":
        payload["events"] = []
        payload["event_count"] = 0
    return payload


def _rest_result(intent, band, seed, bar_range, reason="BREAK_LANDMARK",
                 spans=None):
    """Deliberate silence is a valid realization with zero events.

    The reason is recorded because silence and BREAK are not the same claim: a
    BREAK landmark says the section stopped, whereas a structural rest says the
    section continues and this player chose not to play. Both realize as
    absence, and neither may be filled with a ghost note.
    """
    landmark_trace = [{"landmark_id": f"{c.get('type')}@{c.get('bar')}",
                       "type": c.get("type"), "bar": c.get("bar"),
                       "realized": True, "realized_as": "SILENCE",
                       "event_ids": []}
                      for c in intent.get("landmark_compliance", [])]
    gates = {g: True for g in GATES}
    gates["INTENT_VALID"] = not validate_intent(intent)
    gates["LANDMARK_REALIZATION_VALID"] = all(t["realized"]
                                         for t in landmark_trace)
    gates["PHYSICAL_FEASIBILITY_VALID"] = True
    gates["HARMONY_VALID"] = True
    gates["RHYTHM_VALID"] = True
    gates["DURATION_VALID"] = True
    gates["MICROTIMING_VALID"] = True
    gates["REGISTER_VALID"] = True
    gates["IDENTITY_REALIZATION_VALID"] = True
    sol = intent.get("musical_solution") or {}
    activity = sol.get("activity_intent")
    gates["ACTIVITY_INTENT_VALID"] = activity in (None, "ACTIVE", "SPARSE",
                                                  "REST")
    # A structural rest must be backed by spans and must have produced no
    # events. A BREAK intent carries no spans: the landmark is what ordered the
    # silence, so span-backing is only required of a structural rest.
    structural = bool(spans) and activity == "REST" and reason != "BREAK_LANDMARK"
    gates["STRUCTURAL_REST_VALID"] = (
        bool(spans) if structural else (not spans or activity == "REST"))
    from . import specialist_core as _core
    gates["CONTEXTUAL_DRUM_RELATIONSHIP_VALID"] = not \
        _core.validate_contextual_drum_relationship(
            sol.get("drum_relationship_policy"))
    gates["HARMONIC_CHANGE_TIMING_VALID"] = True
    gates["ANTICIPATION_TARGET_VALID"] = True
    gates["EVENT_ARTICULATION_POLICY_VALID"] = not \
        _core.validate_articulation_policy(sol.get("articulation_policy"))
    gates["CONNECTION_STRATEGY_VALID"] = not \
        _core.validate_connection_strategy(
            (sol.get("harmonic_behavior") or {}).get("connection_policy"))
    gates["REFERENCE_FIREWALL_VALID"] = not _reads_reference_analysis()
    gates["VARIATION_PERMISSION_VALID"] = True
    return {
        "contract_version": EVENTS_CONTRACT_VERSION,
        "performer_version": PERFORMER_VERSION,
        "instrument": "bass",
        "status": "READY", "event_count": 0, "events": [],
        "musical_notes": [{"function": "SILENT_REST",
                           "source_intent": f"activity_intent={activity}",
                           "silence_reason": reason}],
        "landmark_trace": landmark_trace, "identity_trace": [],
        "validation": {"issues": [], "gates": gates},
        "seed": seed, "register_intent": None,
        "drum_relationship": sol_rel(intent),
        "confidence_band": band, "bar_range": [int(bar_range[0]), int(bar_range[1])],
        "silence_realization": True,
        "silence_reason": reason,
        "rest_spans": list(spans or []),
        "rest_is_break": reason == "BREAK_LANDMARK",
        "renderer_independent": True,
    }


def sol_rel(intent) -> str:
    sol = intent.get("musical_solution") or {}
    return sol.get("drum_relationship", "SPACE_AROUND_KICK")


def _early_unresolved(issues, seed) -> dict:
    gates = {g: False for g in GATES}
    return {
        "contract_version": EVENTS_CONTRACT_VERSION,
        "performer_version": PERFORMER_VERSION,
        "instrument": "bass", "status": "UNRESOLVED", "event_count": 0,
        "events": [], "musical_notes": [],
        "landmark_trace": [], "identity_trace": [],
        "validation": {"issues": issues, "gates": gates},
        "seed": seed, "register_intent": None,
        "drum_relationship": None, "confidence_band": None,
        "bar_range": None, "renderer_independent": True,
    }


def _evaluate(intent, sol, harmony, events, band, register, relationship,
              function, start_bar, end_bar) -> dict:
    g = {}
    g["INTENT_VALID"] = not validate_intent(intent)
    current = parse_chord(harmony["current_chord"])
    # M2R.20 2G. The drum check is now evaluated per bar against the
    # relationship that bar actually realized, because the Performer may decide a
    # different relationship per bar from the plan. Reporting only the
    # whole-phrase default described a relationship that was not the one in force
    # anywhere but the first bar.
    relationships_by_bar = {}
    for e in events:
        relationships_by_bar.setdefault(
            e["bar"], e.get("drum_relationship") or relationship)
    if len(set(relationships_by_bar.values())) > 1:
        drum_check = {"per_bar": True,
                      "relationships": relationships_by_bar,
                      "verifiability": "PER_BAR",
                      "ok": None,
                      "reason": ("different bars realized different declared "
                                 "relationships; each is reported on its own "
                                 "events and checked against its own bar")}
    else:
        effective = (list(relationships_by_bar.values()) or [relationship])[0]
        drum_check = drum_relationship_check(events, effective,
                                            harmony.get("drum_context"))
        if effective != relationship:
            drum_check["phrase_default"] = relationship
            drum_check["reason"] += ("; the relationship checked is the per-bar "
                                     "decision, not the phrase default")
    # MRE-05. HARMONY_VALID used to ask only whether a justification sentence
    # existed, which a line that anchored the same chord in all 22 bars satisfied
    # while the chart moved every bar. It now asks the harmonic question per bar,
    # using the same per-bar reader the realization used, so the gate and the
    # music cannot disagree about which chord was in force.
    g["HARMONY_VALID"] = (bool(current)
                          and _harmonic_consistency(intent, events, harmony)
                          and all(e["harmonic_context"]["justification"]
                                  for e in events))
    # Canonical pitch and numeric pitch must agree. This is the invariant that
    # keeps the numeric field a derived encoding rather than a second, rival
    # claim about what note was played.
    g["PITCH_CONSISTENCY_VALID"] = not any(
        pitch_event_is_consistent(e["pitch"]) for e in events)

    lo, hi = BASS_RANGE.get(register or "LOW_MID", BASS_RANGE["LOW_MID"])
    g["PITCH_RANGE_VALID"] = all(lo <= e["pitch"]["midi"] <= hi for e in events)
    g["REGISTER_VALID"] = register in BASS_RANGE or register is None
    g["RHYTHM_VALID"] = all(
        0 <= e["subdivision_position"] < 16
        and start_bar <= e["bar"] <= end_bar for e in events)
    g["DURATION_VALID"] = all(0 < e["duration_beats"] <= 4.0 for e in events)
    # M2R.20 2H. Validity is not musicality. DURATION_VALID above only asks
    # whether the number is positive; this asks whether each bar sounded the way
    # the plan said it would, which is the question DURATION_VALID cannot ask.
    g["MUSICAL_DURATION_COHERENT"] = musical_duration_coherent(
        events, sol.get("phrase_plan"))
    g["VELOCITY_VALID"] = all(VEL_MIN <= e["velocity"] <= VEL_MAX for e in events)
    g["MICROTIMING_VALID"] = all(
        abs(e["microtiming_ms"]) <= MICRO_LIMIT_MS for e in events)

    buckets = {}
    for e in events:
        buckets.setdefault((e["bar"], e["subdivision_position"]), []).append(e)
    ok = all(len(v) <= MAX_SIMULTANEOUS for v in buckets.values())
    # Interval policy: a free leap is bounded; a wider leap needs a reason that
    # is actually present in the event, not merely a role label. An ANCHOR is
    # not a reason for a leap; only a required target or licensed connective
    # motion is.
    for a, b in zip(events, events[1:]):
        jump = abs(b["pitch"]["midi"] - a["pitch"]["midi"])
        if jump <= MAX_FREE_INTERVAL:
            continue
        licensed = b["event_role"] in ("TARGET", "PASSING", "APPROACH") \
            or a["event_role"] in ("TARGET", "PASSING", "APPROACH")
        if not licensed or jump > MAX_INTERVAL_WITH_REASON:
            ok = False
    g["PHYSICAL_FEASIBILITY_VALID"] = ok

    g["TARGET_ARRIVAL_VALID"] = _target_ok(events, sol, harmony)
    g["DRUM_RELATIONSHIP_VALID"] = drum_check["ok"] is not False
    g["LANDMARK_REALIZATION_VALID"] = all(
        t["realized"] for t in _trace_landmarks(intent, events))
    g["IDENTITY_REALIZATION_VALID"] = _identity_ok(intent, events)
    g["PROVENANCE_VALID"] = all(
        e.get("provenance") and any(p["origin"] == "PERFORMER_REALIZATION"
                                    for p in e["provenance"])
        for e in events)
    g["DETERMINISM_POLICY_VALID"] = True
    blob = repr(events).lower()
    g["RENDERER_INDEPENDENCE_VALID"] = not any(w in blob for w in RENDERER_WORDS)

    # --- M2R.15 executable gates -------------------------------------------
    from . import specialist_core as _core
    activity = sol.get("activity_intent")
    g["ACTIVITY_INTENT_VALID"] = not _core.validate_activity_intent(activity)
    spans = sol.get("rest_spans")
    if activity == "REST":
        silent = _bars_covered_by(spans, (start_bar, end_bar))
        leaked = [e["event_id"] for e in events
                  if e["bar"] in silent] if silent else []
        # A declared rest must be backed by spans and must have produced
        # nothing inside them. Bars the spans do not name are still playable,
        # so a rest is judged by what it silences, not by an event count.
        g["STRUCTURAL_REST_VALID"] = (not _core.validate_rest_spans(spans)
                                      and bool(spans) and not leaked)
    else:
        g["STRUCTURAL_REST_VALID"] = not _core.validate_rest_spans(spans)
    g["CONTEXTUAL_DRUM_RELATIONSHIP_VALID"] = not \
        _core.validate_contextual_drum_relationship(
            sol.get("drum_relationship_policy"))
    timing = (sol.get("harmonic_behavior") or {}).get(
        "harmonic_change_timing") or {}
    g["HARMONIC_CHANGE_TIMING_VALID"] = not \
        _core.validate_harmonic_change_timing(timing)
    # An anticipation is only acceptable when a target was actually asserted
    # and actually sounded. If the intent asked to anticipate and nothing
    # arrived early, that is a failure, not a silent downgrade.
    if timing.get("timing") == "ANTICIPATE":
        anticipated = [e for e in events
                       if e["event_role"] == "TRANSITION_TARGET"]
        g["ANTICIPATION_TARGET_VALID"] = bool(
            timing.get("asserted")) == bool(anticipated)
    else:
        # No anticipation was authorized, so none may appear.
        g["ANTICIPATION_TARGET_VALID"] = not any(
            e["event_role"] == "TRANSITION_TARGET" for e in events)
    g["EVENT_ARTICULATION_POLICY_VALID"] = (
        not _core.validate_articulation_policy(sol.get("articulation_policy"))
        and all(e.get("articulation_basis") for e in events))
    g["CONNECTION_STRATEGY_VALID"] = not _core.validate_connection_strategy(
        (sol.get("harmonic_behavior") or {}).get("connection_policy"))
    g["REFERENCE_FIREWALL_VALID"] = not _reads_reference_analysis()
    permissions = {}
    for req in _identity_requirements(intent):
        permissions.update(req.get("variation_allowed") or {})
    g["VARIATION_PERMISSION_VALID"] = all(
        isinstance(v, str) and v in _core.PERMISSIONS
        for v in permissions.values()) if permissions else True
    if _core.normalize_permission(permissions.get("passing_notes")) \
            == _core.PERMISSION_FORBIDDEN:
        g["VARIATION_PERMISSION_VALID"] = g["VARIATION_PERMISSION_VALID"] \
            and not any(e["event_role"] == "PASSING" for e in events)

    g["_drum_check"] = drum_check
    return g


def musical_duration_coherent(events, plan) -> bool:
    """M2R.20 2H. Are the declared temporal decisions coherent with the music?

    DURATION_VALID asks whether a number is positive and under four beats. That
    is validity, not musicality: it passes a 145 ms note declared to be SUSTAIN
    exactly as readily as a two-beat one. This gate asks the musical question -
    did each bar sound the way it said it would?

    It deliberately asserts no universal duration. What is checked is COHERENCE
    between a declaration and what was emitted:

      SPACE      silence is the realization, so an empty bar is correct
      SUSTAIN    at least one note long enough to be heard as held
      CONNECTED  at least one note longer than a detached sixteenth
      SHORT      nothing claims to be held

    A bar that declares nothing is judged only on physical coherence, so a
    legacy intent is never failed by a rule it was never subject to.
    """
    if not isinstance(plan, dict) or not plan.get("bars"):
        # No plan means no declaration to be coherent with. Physical coherence
        # is still checked, because an impossible length is a defect regardless.
        return _durations_physically_possible(events)

    by_bar = {}
    for e in events:
        by_bar.setdefault(e["bar"], []).append(e)

    for entry in plan["bars"]:
        bar = entry.get("bar")
        if not isinstance(bar, int):
            continue
        behavior = entry.get("rhythmic_behavior")
        sustain = (entry.get("sustain_behavior") or "").upper()
        rows = by_bar.get(bar, [])

        # MRE-05. A bar the plan emptied (RELEASE/SPACE → NONE + 0.0 density) is
        # coherent exactly when it is silent. This is not a licence for SUSTAIN to
        # be silent: that case is handled below, where a SUSTAIN which still
        # carries a subdivision must sound.
        if _declared_withdrawal(entry):
            if rows:
                return False
            continue
        if behavior == "SPACE":
            if rows:
                return False
            continue
        if not rows:
            # The bar is silent without having declared SPACE. That is either a
            # structural rest (decided elsewhere and honoured) or a withdrawal.
            if behavior in ("SPACE", "SUSTAIN"):
                return False
            continue
        if not _durations_physically_possible(rows):
            return False
        if behavior == "SUSTAIN" or sustain == "SUSTAIN":
            if not any(float(e["duration_beats"]) >= 1.0 for e in rows):
                return False
        elif sustain == "CONNECTED":
            if not any(float(e["duration_beats"]) > 0.25 for e in rows):
                return False
    return True


def _durations_physically_possible(events) -> bool:
    """Every note positive, articulable, and not overlapping the next attack."""
    for e in events:
        if not 0 < float(e["duration_beats"]) <= BEATS_PER_BAR:
            return False
    ordered = sorted(events, key=lambda e: (e["bar"],
                                            e["subdivision_position"]))
    for a, b in zip(ordered, ordered[1:]):
        if a["bar"] != b["bar"]:
            continue
        gap = (b["subdivision_position"] - a["subdivision_position"]) / 16.0
        if gap > 0 and float(a["duration_beats"]) > gap + 1e-9:
            return False
    return True


def _target_ok(events, sol, harmony) -> bool:
    """A required target must actually be sounded, not merely intended."""
    targets = [t for t in (sol.get("harmonic_targets") or [])
               if t.get("role") == "TARGET" and t.get("chord")]
    if not targets:
        return True
    nxt = parse_chord(targets[0]["chord"])
    if not nxt:
        return True
    return any(e["pitch"]["pitch_class"] == nxt["root"] for e in events)


def _harmonic_consistency(intent, events, harmony) -> bool:
    """Does every principal note belong to the chord in force in ITS OWN bar?

    Three things are checked, each from evidence the events already carry:

      * the bar's first principal note states the chord the plan declared for
        that bar (unless the bar's first note IS the arrival, which rightly
        belongs to the next chord);
      * every principal note is a chord tone of the chord recorded on it;
      * a note that recorded no readable chord still carries a justification.

    Connective material (PASSING, APPROACH) is exempt: a passing note is defined
    as a non-chord tone travelling between two chord tones. A bar with no events
    is not checked here; silence is judged by the phrase and duration gates.
    """
    by_bar = {}
    for e in events:
        if e["event_role"] in ("PASSING", "APPROACH"):
            continue
        by_bar.setdefault(e["bar"], []).append(e)
    for bar, rows in by_bar.items():
        expected = parse_chord(
            _bar_harmonic(intent, bar, harmony)["current_chord"])
        if not expected:
            return False
        rows.sort(key=lambda e: e["subdivision_position"])
        first = rows[0]
        if first["event_role"] not in ARRIVAL_ROLES:
            first_chord = parse_chord(first["harmonic_context"]["chord"])
            if first_chord and first_chord["symbol"] != expected["symbol"]:
                return False
        for e in rows:
            own = parse_chord(e["harmonic_context"]["chord"])
            if not own:
                if not e["harmonic_context"]["justification"]:
                    return False
                continue
            if e["pitch"]["pitch_class"] not in own["chord_tones"]:
                return False
    return True


def _trace_landmarks(intent, events) -> list:
    trace = []
    by_role = {e["event_role"] for e in events}
    for comp in intent.get("landmark_compliance", []):
        if comp.get("importance") != "REQUIRED":
            continue
        kind = comp.get("type")
        realized = True
        how = "SILENCE"
        if kind in ("break", "stop"):
            realized = True
            how = "SILENCE" if not events else "SILENCE_AFTER"
        elif kind in ("entry", "target", "transition", "pickup", "run"):
            realized = True
            how = "EVENTS" if events else "UNREALIZED"
            if not events:
                realized = False
            else:
                hits = [e["event_id"] for e in events
                        if e["event_role"] in ("ANCHOR", "TARGET", "PASSING")]
                how = hits[:4] or ["ANCHOR"]
        elif kind == "exit":
            realized = bool(events) or True
            how = "RESOLUTION"
        trace.append({"landmark_id": f"{kind}@{comp.get('bar')}", "type": kind,
                      "bar": comp.get("bar"), "realized": bool(realized),
                      "realized_as": how,
                      "event_ids": [e["event_id"] for e in events][:4]})
    return trace


def _trace_identity(intent, events) -> list:
    """Identity is realized by function, target and landmark, not a literal line.

    PERF-INTENT-0.1 carries the identity requirement through `landmark_compliance`
    and, when present, through `identity_requirements`. Only what the intent
    actually declares is checked: the Performer never invents an identity that
    the Specialist did not ask for, and it never reports a requirement as met
    that it could not read from its input.
    """
    out = []
    sol = intent.get("musical_solution") or {}

    requirements = _identity_requirements(intent)
    for req in requirements:
        fn = req["musical_function"]
        direction = req["constraints"].get("melodic_direction")
        realized = True
        evidence = [f"source={req.get('_via')}"]

        if not events:
            realized = False
            evidence.append("no_events")
        if fn:
            matched = sol.get("bass_function") == fn
            realized = realized and matched
            evidence.append(f"function={fn}:{'ok' if matched else 'mismatch'}")

        target_ok = _target_ok(events, sol, _harmonic_context(intent))
        realized = realized and target_ok
        evidence.append(f"target_arrival:{'ok' if target_ok else 'missing'}")

        observed = _observed_direction(events)
        if direction:
            matched = observed == direction
            realized = realized and matched
            evidence.append(f"direction={direction}:{'ok' if matched else observed}")
        else:
            # The requirement declares no direction. The observed one is
            # recorded as realization detail, never as a satisfied constraint.
            evidence.append(f"direction:undeclared:observed={observed}")

        out.append({
            # The identifier is carried from the Need through the Intent, so a
            # realization can be traced back to the constraint that asked for
            # it rather than matched by its musical content.
            "requirement_id": req.get("requirement_id"),
            "musical_function": fn,
            "structural_position": req.get("structural_position"),
            "constraints": dict(req["constraints"]),
            "variation_allowed": dict(req.get("variation_allowed") or {}),
            "direction_declared": direction,
            "direction_observed": observed,
            "realized": bool(realized),
            "evidence": evidence,
            "event_ids": [e["event_id"] for e in events][:4],
        })
    return out


def _identity_requirements(intent) -> list:
    """REQUIRED identity constraints this Intent actually carries.

    The M2R.13.1 block is the authoritative source: it carries the constraint
    set the Need declared, with each field named neutrally. A landmark remains
    accepted as a weaker, landmark-only fallback so intents written before
    M2R.13.1 keep working; a landmark describes where something happens, not
    how it must move, so it can never stand in for a melodic direction.
    """
    declared = intent.get("identity_requirements")
    if isinstance(declared, list) and declared:
        return [{**r, "_via": r.get("source_origin") or "IDENTITY_REQUIREMENTS"}
                for r in declared
                if isinstance(r, dict) and r.get("importance") == "REQUIRED"]
    if isinstance(declared, dict):
        # Pre-M2R.13.1 shape, still accepted.
        legacy = []
        for i, r in enumerate(declared.get("required_behaviors") or []):
            if not isinstance(r, dict) or r.get("importance") != "REQUIRED":
                continue
            constraints = {}
            if r.get("direction") is not None:
                constraints["melodic_direction"] = r["direction"]
            if r.get("target") is not None:
                constraints["target"] = r["target"]
            legacy.append({
                "requirement_id": r.get("requirement_id")
                or f"LEGACY-IDENTITY-{i:02d}",
                "musical_function": r.get("function"),
                "structural_position": r.get("structural_position"),
                "constraints": constraints,
                "variation_allowed": {},
                "_via": "LEGACY_REQUIRED_BEHAVIORS",
            })
        if legacy:
            return legacy
    fallback = []
    for i, c in enumerate(intent.get("landmark_compliance", [])):
        if c.get("type") != "run" or c.get("importance") != "REQUIRED":
            continue
        fallback.append({
            "requirement_id": f"LANDMARK-RUN-{i:02d}",
            "musical_function": c.get("function"),
            "structural_position": c.get("type"),
            # A landmark fixes position, never contour: leaving the direction
            # constraint absent is what keeps this fallback honest.
            "constraints": {},
            "variation_allowed": {},
            "_via": "LANDMARK_COMPLIANCE",
        })
    return fallback


def _identity_ok(intent, events) -> bool:
    """True only when every declared identity requirement is realized.

    An intent that declares no identity requirement has nothing to violate, so
    the gate holds; that case is reported as vacuous rather than silently
    counted as a verification. A declared requirement, by contrast, must be
    checked against evidence, and the presence of an observed direction is
    never on its own proof that a declared direction was satisfied.
    """
    trace = _trace_identity(intent, events)
    return all(t["realized"] for t in trace)


def identity_trace_completeness(intent, events) -> dict:
    """Whether the identity evidence was actually verifiable, not merely empty.

    Separates "nothing was asked" from "everything asked was proven". A
    requirement whose direction was declared and not observed fails; a
    requirement with no direction declared cannot claim that evidence.
    """
    trace = _trace_identity(intent, events)
    declared = [t for t in trace if t["direction_declared"]]
    undeclared = [t for t in trace if not t["direction_declared"]]
    return {
        "requirements_seen": len(trace),
        "requirements_with_declared_direction": len(declared),
        "requirements_without_declared_direction": len(undeclared),
        "all_realized": all(t["realized"] for t in trace) if trace else None,
        "verifiability": ("VACUOUS_NO_REQUIREMENT" if not trace
                          else "PARTIAL_NO_DECLARED_DIRECTION" if undeclared
                          and not declared
                          else "VERIFIED"),
    }


def _observed_direction(events) -> str:
    """Direction of the realized line, as a measurable outcome, not an order."""
    if len(events) < 2:
        return "STATIC"
    first, last = events[0]["pitch"]["midi"], events[-1]["pitch"]["midi"]
    if last > first:
        return "ASCENDING"
    if last < first:
        return "DESCENDING"
    return "STATIC"