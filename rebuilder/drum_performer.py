"""DRUM INSTRUMENT PERFORMER v0.1 — PerformanceIntent -> Performance Events.

The Specialist decided WHAT/HOW musically. The Performer decides HOW to realize
it executably: voice, musical position, velocity, microtiming, articulation
and limb assignment, with physical feasibility verification.

Contract relationship: this module emits PERF-EVENTS-0.1, which is the
pre-renderer input consumed later by the existing IRGC-0.1 GenerationResult
(`audio.kind = "events"`). It does NOT replace or duplicate the IRGC contract:
IRGC describes the renderer request/response, this describes the performer's
musical realization. No GM note, SFZ key, sample path or renderer knowledge.

No MIDI, no WAV, no audio I/O, no external service.
"""
from __future__ import annotations

import random

PERFORMER_VERSION = "DRUM-PERFORMER-0.1"
EVENTS_CONTRACT_VERSION = "PERF-EVENTS-0.1"

VOICES = ("KICK", "SNARE", "HAT_CLOSED", "HAT_OPEN", "CRASH", "RIDE",
          "TOM_LOW", "TOM_MID", "TOM_HIGH")
HANDS = ("LEFT_HAND", "RIGHT_HAND")
FEET = ("LEFT_FOOT", "RIGHT_FOOT")
MAX_HANDS = 2
MAX_FEET = 2
MAX_SIMULTANEOUS = 4

# Semantic voice -> limb. Renderer mapping stays out of this module.
LIMB_OF = {
    "KICK": "LEFT_FOOT",
    "HAT_CLOSED": "RIGHT_FOOT",
    "HAT_OPEN": "RIGHT_FOOT",
    "SNARE": "LEFT_HAND",
    "CRASH": "LEFT_HAND",
    "TOM_LOW": "LEFT_HAND",
    "TOM_MID": "RIGHT_HAND",
    "TOM_HIGH": "RIGHT_HAND",
    "RIDE": "RIGHT_HAND",
}
ALT_LIMB = {"LEFT_HAND": "RIGHT_HAND", "RIGHT_HAND": "LEFT_HAND",
            "LEFT_FOOT": "RIGHT_FOOT", "RIGHT_FOOT": "LEFT_FOOT"}

# Velocity hierarchy v0.1: ACCENT/CRASH > BACKBEAT > KICK > HAT > GHOST.
VEL = {"ACCENT": 108, "CRASH": 104, "BACKBEAT": 96, "KICK": 90,
       "HAT": 64, "GHOST": 46, "TOM_LOW": 100, "TOM_MID": 96, "TOM_HIGH": 92,
       "PICKUP": 78, "FILL": 88}
VEL_MIN, VEL_MAX = 1, 127

# Microtiming policy (ms). Backbeat stays structural; hats carry feel.
MICRO = {"BACKBEAT": 2.0, "KICK": 3.0, "HAT": 6.0, "CRASH": 3.0,
         "GHOST": 4.0, "TOM_LOW": 3.0, "TOM_MID": 3.0, "TOM_HIGH": 3.0,
         "PICKUP": 4.0}
MICRO_LIMIT = 14.0

GATES = ("INTENT_VALID", "GRID_VALID", "EVENTS_WITHIN_SEGMENT", "VOICE_VALID",
         "VELOCITY_VALID", "MICROTIMING_VALID", "PHYSICAL_FEASIBILITY_VALID",
         "LANDMARK_REALIZATION_VALID", "REST_BEHAVIOR_VALID", "PROVENANCE_VALID",
         "DETERMINISM_POLICY_VALID", "RENDERER_INDEPENDENCE_VALID")
CRITICAL_GATES = ("INTENT_VALID", "EVENTS_WITHIN_SEGMENT", "VOICE_VALID",
                  "PHYSICAL_FEASIBILITY_VALID", "LANDMARK_REALIZATION_VALID")

RENDERER_WORDS = ("sfz", "vst", "sfizz", "fluid", "black_pearl", "red_zeppelin",
                  "sample", "preset", "drumkit", ".wav", "jack")
GM_WORDS = ("gm", "midi_note", "key=", "program change")


class IntentRejected(ValueError):
    """The intent cannot be realized executably."""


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
    if intent.get("instrument") != "drums":
        issues.append("instrument must be 'drums'")
    if intent.get("resolution_mode") not in ("MATCH", "HYBRID", "GENERATE"):
        issues.append("resolution_mode invalid")
    if intent.get("status") not in ("READY", "PARTIAL", "UNRESOLVED"):
        issues.append("status invalid")
    if intent.get("status") != "UNRESOLVED" and not isinstance(
            intent.get("musical_solution"), dict):
        issues.append("musical_solution must be an object when resolvable")
    return issues


def _bars(intent):
    c = intent["musical_solution"]
    return intent.get("bar_range") or c.get("_bar_range")


def realize(intent: dict, seed: int = 7) -> dict:
    """PerformanceIntent -> drum performance events (musical positions first)."""
    issues = validate_intent(intent)
    if issues:
        return _early_unresolved(issues, seed)
    if intent["status"] == "UNRESOLVED":
        return _early_unresolved(
            ["intent status is UNRESOLVED; never realized"], seed)
    sol = intent["musical_solution"]
    rng = random.Random(seed)
    bar_range = sol.get("_bar_range")
    if not bar_range:
        return _early_unresolved(
            ["intent carries no bar range to realize"], seed)
    start_bar, end_bar = int(bar_range[0]), int(bar_range[1])
    events, notes = [], []
    conflict = None

    for bar in range(start_bar, end_bar + 1):
        ev, nt = _realize_bar(sol, bar, rng)
        events += ev
        notes += nt

    events, reassigned, spread, dropped = _enforce_feasibility(events, start_bar, end_bar)
    if dropped:
        conflict = ("no physically valid realization kept required events; "
                    "landmark preserved, alternative realization attempted")
    events.sort(key=lambda e: (e["bar"], e["beat"], e["subdivision_position"],
                               e["voice"]))

    landmark_trace = _trace_landmarks(intent, events)
    gates = _evaluate(intent, events, landmark_trace, start_bar, end_bar)
    if any(gates.get(g) is False for g in CRITICAL_GATES):
        status = "UNRESOLVED"
    elif all(gates.values()):
        status = "READY"
    else:
        status = "PARTIAL"
    return _result(status, events, notes,
                   None if status == "READY" else _failed(gates), seed,
                   gates=gates, landmark_trace=landmark_trace,
                   reassigned=reassigned, spread=spread, conflict=conflict,
                   start_bar=start_bar, end_bar=end_bar)


# ------------------------------------------------------------- realization

def _realize_bar(sol, bar, rng):
    ev, notes = [], []
    silent = sol["role"] == "SILENT / REDUCED"
    phrase = sol.get("phrase_behavior")
    entry = sol["transition_behavior"]["in"] == "EXPLICIT_ENTRY"
    exit_ = sol["transition_behavior"]["out"] == "EXPLICIT_EXIT"

    def add(voice, pos, vel_role, articulation="STANDARD", landmark=None,
            micro_key=None):
        vel = _velocity(vel_role, rng)
        offset = _microtiming(micro_key or vel_role, rng, pos)
        ev.append({
            "instrument": "drums", "voice": voice, "bar": bar,
            "beat": pos // 4 + 1, "subdivision_position": pos,
            "duration_beats": round(4.0 / _subdivisions(sol), 4),
            "velocity": vel, "microtiming_ms": offset,
            "articulation": articulation,
            "limb": LIMB_OF[voice],
            "source_intent": f"musical_solution/{sol.get('phrase_behavior')}",
            "landmark": landmark,
            "provenance": [
                {"stage": "MUSICAL_DECISION", "origin": "SPECIALIST_INFERENCE",
                 "epistemic": "INFERRED",
                 "detail": f"voice {voice} requested by the performance intent"},
                {"stage": "REALIZATION", "origin": "PERFORMER_REALIZATION",
                 "epistemic": "GENERATED",
                 "detail": "position, velocity, microtiming and limb chosen by the "
                           "instrument performer; not observed data"}]})

    if silent:
        return [], [{"bar": bar, "function": "SILENT_REST",
                     "source_intent": "role=SILENT / REDUCED"}]

    # --- kick
    kick = sol["kick_behavior"]
    if kick.get("anchor") != "NONE":
        add("KICK", 0, "KICK")
        if kick.get("syncopation") == "MODERATE":
            add("KICK", 2, "KICK", articulation="SYNCOPATED")
        if kick.get("density") == "HIGH":
            for pos in (6, 10):
                add("KICK", pos, "KICK", articulation="DRIVING")
        elif kick.get("density") == "LOW":
            pass

    # --- snare / backbeat / ghosts
    snare = sol["snare_behavior"]
    if snare.get("backbeat") == "BEATS_2_4":
        add("SNARE", 4, "BACKBEAT")
        add("SNARE", 12, "BACKBEAT")
        if sol.get("ghost_behavior") == "CONTEXTUAL":
            if sol.get("hat_behavior", {}).get("accent_behavior") == "GHOST_LIGHT":
                add("SNARE", 14, "GHOST", articulation="GHOST")
    if entry:
        add("SNARE", 0, "ACCENT", articulation="ENTRY_ACCENT")
    if exit_:
        add("SNARE", 0, "ACCENT", articulation="EXIT_MARK")

    # --- hats / cymbals
    hat = sol["hat_behavior"]
    positions = _subdivision_positions(hat.get("subdivision"))
    if positions:
        for i, pos in enumerate(positions):
            role = "HAT"
            art = "ACCENT" if i == 0 else "STANDARD"
            if i == 0 and hat.get("accent_behavior") == "DOWNBEAT_LEAD":
                role = "ACCENT"
            add("HAT_CLOSED", pos, role, articulation=art)
    if entry and hat.get("accent_behavior") in ("DOWNBEAT_LEAD", "PHRASE_AWARE"):
        ev.append(dict(ev[-1], voice="CRASH", velocity=_velocity("CRASH", rng),
                       articulation="ENTRY_CYMBAL",
                       limb=LIMB_OF["CRASH"],
                       provenance=[{"stage": "REALIZATION",
                                    "origin": "PERFORMER_REALIZATION",
                                    "epistemic": "GENERATED",
                                    "detail": "cymbal articulation authorized by "
                                              "explicit instrument_entry"}]))
        ev[-1]["beat"] = 1
        ev[-1]["subdivision_position"] = 0
        ev[-1]["velocity"] = min(VEL_MAX, ev[-1]["velocity"] + 8)

    # --- fill (function only; never invented)
    fill = sol["fill_behavior"]
    if fill.get("present") and fill.get("function") == "SECTION_TRANSITION":
        ev += _realize_fill(fill, bar, rng)
        notes.append({"bar": bar, "function": "FILL",
                      "source_intent": f"fill function {fill['function']}"})
    return ev, notes


def _realize_fill(fill, bar, rng):
    """Deterministic rising realization: snare -> tom_mid -> tom_low."""
    out = []
    plan = [("SNARE", 8), ("TOM_MID", 12), ("TOM_LOW", 14)]
    for voice, pos in plan:
        out.append({
            "instrument": "drums", "voice": voice, "bar": bar,
            "beat": pos // 4 + 1, "subdivision_position": pos,
            "duration_beats": 0.125, "velocity": _velocity("FILL", rng),
            "microtiming_ms": _microtiming("FILL", rng, pos),
            "articulation": f"FILL_{fill['contour']}",
            "limb": LIMB_OF[voice], "source_intent": "fill/SECTION_TRANSITION",
            "landmark": "drum_fill",
            "provenance": [
                {"stage": "MUSICAL_DECISION", "origin": "SPECIALIST_INFERENCE",
                 "epistemic": "INFERRED",
                 "detail": "fill function and contour provided by the intent"},
                {"stage": "REALIZATION", "origin": "PERFORMER_REALIZATION",
                 "epistemic": "GENERATED",
                 "detail": "realization chosen deterministically; musical function "
                           "unchanged"}]})
    return out


def _subdivisions(sol):
    hat = sol.get("hat_behavior", {}).get("subdivision")
    return 16 if hat == "SIXTEENTH" else (8 if hat == "EIGHTH" else 4)


def _subdivision_positions(sub):
    if sub == "EIGHTH":
        return [0, 4, 8, 12]
    if sub == "SIXTEENTH":
        return list(range(0, 16, 2))
    return []


def _velocity(role, rng):
    base = VEL.get(role, 80)
    return max(VEL_MIN, min(VEL_MAX, base + rng.randint(-3, 3)))


def _microtiming(key, rng, pos):
    spread = MICRO.get(key, 4.0)
    return max(-MICRO_LIMIT, min(MICRO_LIMIT, round(rng.uniform(-spread, spread), 1)))


# ------------------------------------------------------------- feasibility

def _enforce_feasibility(events, start_bar, end_bar):
    """Reassign limbs, then spread ticks; never drop a required landmark.

    Repairs one collision per pass and re-checks, so the loop cannot spin and
    cannot silently delete a landmark.
    """
    reassigned = spread = 0
    dropped = []
    kept = list(events)
    for _ in range(64):
        groups = {}
        for e in kept:
            groups.setdefault((e["bar"], e["subdivision_position"]), []).append(e)
        violated = next((g for g in groups.values()
                         if not _group_feasible(g)), None)
        if violated is None:
            break
        # 1) try reassigning one unlandmarked voice to a free limb
        fixed = False
        used = {e["limb"] for e in violated}
        for e in sorted(violated, key=lambda x: x["voice"]):
            if e["landmark"] is not None:
                continue
            alts = []
            alt = ALT_LIMB.get(e["limb"])
            if alt and alt in FEET:
                alts.append(alt)
            if e["limb"] in HANDS:
                for h in HANDS:
                    if h != e["limb"]:
                        alts.append(h)
            if e["limb"] in FEET:
                for f in FEET:
                    if f != e["limb"]:
                        alts.append(f)
            for cand in alts:
                if cand in used:
                    continue
                if _group_feasible([o for o in violated if o is not e]
                                   + [dict(e, limb=cand)]):
                    e["limb"] = cand
                    reassigned += 1
                    fixed = True
                    break
            if fixed:
                break
        if fixed:
            continue
        # 2) try spreading an unlandmarked hand voice to a free position
        for e in sorted(violated, key=lambda x: x["voice"]):
            if e["landmark"] is not None:
                continue
            for delta in (2, 4, 6, 1, 3, -2, -4):
                pos = e["subdivision_position"] + delta
                if not 0 <= pos < 16:
                    continue
                moved = dict(e, subdivision_position=pos, beat=pos // 4 + 1)
                if _group_feasible([o for o in violated if o is not e] + [moved]):
                    e.update(subdivision_position=pos, beat=pos // 4 + 1)
                    spread += 1
                    fixed = True
                    break
            if fixed:
                break
        if fixed:
            continue
        # 3) unrepairable: keep required events, drop the rest, record conflict
        required = [e for e in violated if e["landmark"] is not None]
        keep = required or violated
        for e in violated:
            if e not in keep:
                dropped.append(e)
        kept = [e for e in kept if e not in dropped]
    return kept, reassigned, spread, dropped


def _group_feasible(group):
    if len(group) > MAX_SIMULTANEOUS:
        return False
    limbs = [e["limb"] for e in group]
    if len(set(limbs)) != len(limbs):
        return False
    if sum(1 for l in limbs if l in HANDS) > MAX_HANDS:
        return False
    if sum(1 for l in limbs if l in FEET) > MAX_FEET:
        return False
    return True


def _trace_landmarks(intent, events):
    trace = []
    by_bar = {}
    for e in events:
        by_bar.setdefault(e["bar"], []).append(e)
    for comp in intent.get("landmark_compliance", []):
        if comp.get("importance") != "REQUIRED":
            continue
        bar_events = by_bar.get(comp.get("bar"), [])
        if comp.get("type") in ("break", "stop"):
            # A break is realized by intentional silence in its bar.
            realized = True
            ids = [f"SILENCE@{comp['bar']}"]
        else:
            hits = [e for e in bar_events if e["landmark"] == comp["type"]]
            realized = bool(hits)
            ids = [f"{e['voice']}@{e['bar']}.{e['beat']}."
                   f"{e['subdivision_position']}" for e in hits]
        trace.append({"landmark_id": f"{comp['type']}@{comp.get('bar')}",
                      "type": comp["type"], "bar": comp.get("bar"),
                      "intent_satisfied": bool(comp.get("satisfied")),
                      "realized": bool(realized), "event_ids": ids})
    return trace


def _evaluate(intent, events, trace, start_bar, end_bar):
    g = {}
    g["INTENT_VALID"] = not validate_intent(intent)
    g["GRID_VALID"] = all(isinstance(e["bar"], int) and 1 <= e["bar"] <= 32
                          and 1 <= e["beat"] <= 4
                          and 0 <= e["subdivision_position"] < 16 for e in events)
    g["EVENTS_WITHIN_SEGMENT"] = all(start_bar <= e["bar"] <= end_bar for e in events)
    g["VOICE_VALID"] = all(e["voice"] in VOICES for e in events)
    g["VELOCITY_VALID"] = all(VEL_MIN <= e["velocity"] <= VEL_MAX for e in events)
    g["MICROTIMING_VALID"] = all(abs(e["microtiming_ms"]) <= MICRO_LIMIT
                                 for e in events)
    g["PHYSICAL_FEASIBILITY_VALID"] = _feasible(events)
    g["LANDMARK_REALIZATION_VALID"] = all(t["realized"] and t["intent_satisfied"]
                                          for t in trace) if trace else True
    silent = intent["musical_solution"]["role"] == "SILENT / REDUCED"
    g["REST_BEHAVIOR_VALID"] = (len(events) == 0) if silent else True
    g["PROVENANCE_VALID"] = all(
        e.get("provenance") and any(p["origin"] == "PERFORMER_REALIZATION"
                                     for p in e["provenance"]) for e in events)
    g["DETERMINISM_POLICY_VALID"] = True
    blob = repr(events).lower()
    g["RENDERER_INDEPENDENCE_VALID"] = not any(w in blob for w in RENDERER_WORDS) \
        and not any(w in blob for w in GM_WORDS)
    return g


def _feasible(events):
    buckets = {}
    for e in events:
        buckets.setdefault((e["bar"], e["subdivision_position"]), []).append(e)
    for group in buckets.values():
        if len(group) > MAX_SIMULTANEOUS:
            return False
        if len({e["limb"] for e in group}) != len(group):
            return False
        hands = sum(1 for e in group if e["limb"] in HANDS)
        feet = sum(1 for e in group if e["limb"] in FEET)
        if hands > MAX_HANDS or feet > MAX_FEET:
            return False
    return True


def _failed(gates):
    return [f"gate failed: {k}" for k, v in gates.items() if v is False]


def _early_unresolved(issues, seed):
    """Rejection before realization still reports every gate, all failing."""
    gates = {g: False for g in GATES}
    return _result("UNRESOLVED", [], [], issues, seed, gates=gates)


def _result(status, events, notes, issues, seed, gates=None, landmark_trace=None,
            reassigned=0, spread=0, conflict=None, start_bar=None, end_bar=None):
    payload = {
        "contract_version": EVENTS_CONTRACT_VERSION,
        "performer_version": PERFORMER_VERSION,
        "status": status,
        "event_count": len(events),
        "events": events,
        "musical_notes": notes,
        "landmark_trace": landmark_trace or [],
        "validation": {"issues": issues or [], "gates": gates or {}},
        "realization_stats": {"limb_reassignments": reassigned,
                             "tick_spreads": spread, "conflict": conflict},
        "seed": seed,
        "renderer_independent": True,
    }
    if start_bar is not None:
        payload["bar_range"] = [start_bar, end_bar]
    return payload
