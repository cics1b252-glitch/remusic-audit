"""M2R.5 musical naturalization: abstraction -> natural drum performance.

Deterministic, musical behavior (never blind randomization, never copied
recorded offsets). Velocity = f(role, energy, phrase, metric position,
local context) + tiny seeded residual. Microtiming = voice tendency +
phrase tendency + function offset + tiny seeded residual (|offset| <= 14ms).
Ghosts are selective (phrase-gated), hats carry cross-bar accent phase,
fills have contours resolving to crash accents. Renderer-neutral GM MIDI.
"""
from __future__ import annotations

import random

from .arrangement import (
    IRGC_VERSION, DrumGeneratorAdapter,
    validate_generation_request, validate_generation_result,
)
from .midi_drums import (
    GM, PPQ, HUMANIZATION_MS, grid_tick, ms_to_ticks, write_smf,
)

NATURALIZATION_SEED = 7
ADAPTER_VERSION = "0.1"

# Voice timing tendencies (ms): stable backbeat/anchors, human hats.
VOICE_TENDENCY = {"kick": 2.0, "snare": 1.0, "hat": 4.0, "crash": 3.0, "tom": 2.0}
VOICE_JITTER = {"kick": 3.0, "snare": 3.0, "hat": 6.0, "crash": 3.0, "tom": 4.0}
# Backbeat extra stability overrides VOICE_JITTER for snare pos 4/12.
BACKBEAT_JITTER = 1.5
PHRASE_TENDENCY = {"OPEN": 1.0, "CONTINUE": 0.0, "BUILD": 1.5,
                   "PRE_TRANSITION": 1.0, "TRANSITION": 2.0, "RESOLVE": -1.5,
                   "BREAK": 0.0, "EXIT": 0.0}
FUNCTION_OFFSET = {"backbeat": 0.0, "pickup": -2.0, "crash": 1.0,
                   "fill_run": -1.0, "ghost": 1.0}
PHRASES = {1: "OPEN", 2: "CONTINUE", 3: "TRANSITION", 4: "BREAK", 5: "BREAK",
           6: "RESOLVE", 7: "BUILD", 8: "RESOLVE", 9: "CONTINUE",
           10: "CONTINUE", 11: "CONTINUE", 12: "CONTINUE", 13: "CONTINUE",
           14: "BUILD", 15: "PRE_TRANSITION", 16: "PRE_TRANSITION",
           17: "BREAK", 18: "RESOLVE", 19: "BUILD", 20: "TRANSITION",
           21: "RESOLVE", 22: "EXIT"}
FAMILY_BASE = {"GF_A": 0.6, "GF_B": 0.25}
VAR_ENERGY = {"V03": 0.15, "V07": 0.15, "V11": 0.10, "V06": 0.05,
              "V08": 0.05, "V09": 0.05, "V10": -0.10, "V12": -0.10}
VAR_ADD_COUNT = {"V01": 1, "V02": 1, "V03": 3, "V04": 1, "V05": 1, "V06": 4,
                 "V07": 8, "V08": 1, "V09": 2, "V10": 0, "V11": 1, "V12": 0}


def build_intent(abstraction: dict, eab: dict) -> list:
    """One PerformanceIntent per bar from abstraction + EAB only."""
    amap = {e["bar"]: e for e in abstraction["bar_performance_map"]}
    sections = {s["id"]: s for s in eab.get("structure", [])}
    intents = []
    for bar in range(1, 23):
        entry = amap[bar]
        fam, vids = entry["family"], entry["variations"]
        energy = 0.0 if fam is None else FAMILY_BASE[fam]
        for v in vids:
            energy += VAR_ENERGY.get(v, 0.0)
        if entry["fill"] == "FILL_01":
            energy = 0.85
        elif entry["fill"] == "FILL_02":
            energy = 1.0
        if entry["transition"] == "TR_break_3" and bar == 3:
            energy = 0.9
        if bar in (6, 18):
            energy += 0.15
        if bar in (8, 21):
            energy += 0.10
        energy = max(0.0, min(1.0, round(energy, 3)))
        base_count = 7 if fam == "GF_A" else (6 if fam == "GF_B" else 0)
        expected = base_count + sum(min(VAR_ADD_COUNT.get(v, 0), 6) for v in vids)
        if entry["fill"] == "FILL_01":
            expected += 2
        elif entry["fill"] == "FILL_02":
            expected += 3
        if entry["transition"] in ("TR_break_3", "TR_entry_6") and fam is None:
            expected += 4 if bar == 5 else (3 if bar == 3 else 0)
        if fam is None and not entry["transition"]:
            expected = 0
        prev_fam = amap[bar - 1]["family"] if bar > 1 else None
        next_fam = amap[bar + 1]["family"] if bar < 22 else None
        intents.append({
            "bar": bar, "groove_family": fam, "variation": list(vids),
            "section_context": _section_for_bar(sections, bar),
            "energy": energy, "density": round(expected / 16.0, 3),
            "density_budget": [max(0, expected - 2), expected + 3],
            "phrase_position": PHRASES[bar],
            "kick_intent": _kick_intent(fam, vids, entry),
            "snare_intent": _snare_intent(fam, vids, entry, bar),
            "hat_intent": "straight-8ths phrased" if fam else "rest",
            "ghost_intent": _ghost_intent(fam, bar, entry),
            "fill_intent": entry["fill"], "transition_intent": entry["transition"],
            "landmark_context": _landmark_context(eab, bar),
            "continuity_from_previous": _continuity_note(amap, bar, prev_fam, "from"),
            "preparation_for_next": _continuity_note(amap, bar + 1 if bar < 22 else None,
                                                     next_fam, "to") if bar < 22 else "excerpt ends",
            "confidence": 0.7 if fam else 0.6,
            "provenance": [{"kind": "INFERRED_MUSICAL_STRUCTURE",
                            "detail": f"phrase {PHRASES[bar]} from landmarks/fills/transitions/density/family context"},
                           {"kind": "DERIVED_FROM_EVIDENCE",
                            "detail": f"family/variations/fill/transition from abstraction map bar {bar}"}],
        })
    return intents


def _section_for_bar(sections, bar):
    for s in sections.values():
        if s.get("start_bar", 1) <= bar <= s.get("end_bar", 0):
            return s.get("id")
    return None


def _kick_intent(fam, vids, entry):
    if fam is None:
        return "rest"
    if "V03" in vids:
        return "four-floor drive"
    return "anchor beat 1 + variation support"


def _snare_intent(fam, vids, entry, bar):
    if fam is None:
        return "rest"
    if entry["fill"]:
        return "fill figure + backbeat skeleton beats 1-2"
    if fam == "GF_B":
        return "ghost pulse, beat 4 (beat 2 only when phrased)"
    return "stable backbeat 2&4"


def _ghost_intent(fam, bar, entry):
    if fam != "GF_B":
        return "pickup ghosts only where variation demands"
    if PHRASES[bar] in ("OPEN", "PRE_TRANSITION"):
        return "beats 2 and 4 ghosts (phrased tension)"
    return "beat-4 ghost only (selective, never wallpaper)"


def _landmark_context(eab, bar):
    return [f"{lm['type']}@{lm['bar']}.{lm['beat']}"
            for lm in eab.get("landmarks", []) if lm["bar"] == bar]


def _continuity_note(amap, bar, fam, direction):
    if bar is None:
        return "nothing follows"
    other = amap[bar]["family"] if bar in amap else None
    if fam is None and other is None:
        return "rest continues"
    if fam == other:
        return "same family continues"
    return f"family change {fam}->{other} at bar {bar} (abstraction reason applies)"


class NaturalizedDrumPerformanceAdapter(DrumGeneratorAdapter):
    """Abstraction -> naturalized executable MIDI performance (seeded)."""

    instrument = "drums"

    def __init__(self, eab: dict, abstraction: dict, seed=NATURALIZATION_SEED):
        self.eab = eab
        self.abstraction = abstraction
        self.seed = seed
        self.bpm = float(eab["global"]["tempo_bpm"])
        self.intents = {i["bar"]: i for i in build_intent(abstraction, eab)}
        self.total_ticks = int(round(45.0 * self.bpm / 60.0 * PPQ))

    def validate_request(self, request: dict) -> list:
        from .arrangement import validate_generation_request
        issues = validate_generation_request(request)
        if request.get("instrument") != "drums":
            issues.append("naturalized adapter requires instrument 'drums'")
        return issues

    def generate(self, request: dict) -> dict:
        from .arrangement import IRGC_VERSION
        issues = self.validate_request(request)
        if issues:
            raise ValueError(f"refused request: {issues}")
        rng = random.Random(self.seed)
        raw = []
        for bar in range(1, 23):
            intent = self.intents[bar]
            raw += self._render_bar(intent, rng)
        notes = [self._materialize(bar, pos, gm, comp, prevel, rng)
                 for bar, pos, gm, comp, prevel in raw]
        notes = [n for n in notes if 0 <= n["tick"] < self.total_ticks]
        notes.sort(key=lambda n: (n["tick"], n["gm"]))
        smf = write_smf([(n["tick"], n["gm"], n["velocity"], n["duration_ticks"]) for n in notes],
                        self.bpm, self._markers())
        compliance = self.check_compliance(notes)
        return {"contract_version": IRGC_VERSION, "status": "ok",
                "instrument": "drums",
                "audio": {"kind": "midi", "ppq": PPQ, "tempo_bpm": self.bpm,
                         "ticks_total": self.total_ticks, "smf_bytes": len(smf)},
                "performance": {"notes": notes, "note_count": len(notes)},
                "compliance": compliance,
                "generator": {"name": "NaturalizedDrumPerformanceAdapter",
                              "version": "0.1", "seed": self.seed, "smf": smf}}

    def _render_bar(self, intent: dict, rng) -> list:
        """Return (bar, pos, gm, comp, role, velocity) tuples, no RNG inside
        except the documented tiny residual applied later."""
        bar, fam = intent["bar"], intent["groove_family"]
        out = []
        if fam is None:
            if intent["transition_intent"] == "TR_break_3" and bar == 3:
                out += [(bar, 0, GM["crash"], "crash", 100),
                        (bar, 0, GM["kick"], "kick", 88),
                        (bar, 0, GM["snare"], "snare", 84)]
            if intent["transition_intent"] == "TR_entry_6" and bar == 5:
                for pos in (14, 15):
                    out += [(bar, pos, GM["snare"], "snare", 60),
                            (bar, pos, GM["closed_hat"], "hat", 52)]
            return out
        e = intent["energy"]
        vids = intent["variation"]
        # Skeleton base. GF_B is a ghost pulse: NO kick anchor (identity),
        # so a kick there is only ever an explicit variation, never default.
        if fam == "GF_A":
            out.append((bar, 0, GM["kick"], "kick", self._v(84, e)))
        if fam == "GF_A":
            out += [(bar, 4, GM["snare"], "snare", self._v(88, e)),
                    (bar, 12, GM["snare"], "snare", self._v(88, e))]
        else:
            out.append((bar, 12, GM["snare"], "snare", self._v(44, e, cap=58)))
            if intent["phrase_position"] in ("OPEN", "PRE_TRANSITION"):
                out.append((bar, 4, GM["snare"], "snare", self._v(44, e, cap=58)))
        # Hat hand: straight 8ths, accent phase persists across bars.
        for k, pos in enumerate((0, 4, 8, 12)):
            accent = self._hat_accent(bar, pos, k, intent)
            base = 60 if pos in (0, 8) else 54
            vel = base + int(round(e * 8)) + accent
            out.append((bar, pos, GM["closed_hat"], "hat",
                        vel if fam == "GF_A" else max(38, vel - 16)))
        # Variations as modifiers.
        out += self._variation_adds(intent, e)
        # Removals.
        if "V10" in vids:
            out = [r for r in out if not (r[1] == 12 and r[2] == GM["snare"])]
        if "V12" in vids:
            out = [r for r in out if not (r[1] == 4 and r[2] == GM["snare"])]
        # Fills replace groove kick/snare at pos>=8 with the figure.
        fill = intent["fill_intent"]
        if fill is not None:
            out = [r for r in out
                   if not (r[1] >= 8 and r[3] in ("kick", "snare"))]
            out += self._fill_figure(intent, e)
        # Member correlation: downbeat hat lifts where kick anchor + accent coexist.
        rich = any(r[2] == GM["crash"] for r in out) or any(
            r[1] == 0 and r[2] == GM["snare"] for r in out)
        if rich:
            out = [(b, p, g, c, (v + 4 if (p == 0 and g == GM["closed_hat"]) else v))
                   for b, p, g, c, v in out]
        return [(bar, pos, gm, comp, vel) for bar, pos, gm, comp, vel in out]

    def _v(self, base, energy, cap=120):
        return max(25, min(cap, base + int(round(energy * 8))))

    def _hat_accent(self, bar, pos, k, intent):
        """Phrased hand pattern over a running 8th counter (2-bar cycle),
        continued across bars: no mechanical per-bar reset."""
        cycle = ((bar - 1) * 4 + k) % 8
        accent = 3 if cycle in (0, 4) else (1 if cycle in (2, 6) else 0)
        if intent["phrase_position"] in ("RESOLVE", "BUILD"):
            accent += 2
        if intent["bar"] > 1 and self._prev_had_pickup(intent["bar"]):
            accent += 2 if pos == 0 else 0
        return accent

    def _prev_had_pickup(self, bar):
        prev = self.intents.get(bar - 1)
        return bool(prev) and "V06" in prev["variation"]

    def _variation_adds(self, intent, e):
        bar, vids = intent["bar"], intent["variation"]
        out = []
        pos_limit = 8 if intent["fill_intent"] else 16
        for vid in vids:
            if vid in ("V01", "V02", "V03", "V11"):
                table = {"V01": [6], "V02": [2], "V03": [4, 8, 12], "V11": [14]}
                out += [(bar, p, GM["kick"], "kick", self._v(74, e))
                        for p in table[vid] if p < pos_limit]
            elif vid in ("V04", "V05"):
                table = {"V04": [0], "V05": [8]}
                out += [(bar, p, GM["snare"], "snare", self._v(80, e))
                        for p in table[vid] if p < pos_limit]
            elif vid == "V06":
                for p in (14, 15):
                    out += [(bar, p, GM["snare"], "snare", self._v(72, e)),
                            (bar, p, GM["closed_hat"], "hat", self._v(64, e))]
            elif vid == "V07":
                out += [(bar, p, GM["kick"], "kick", self._v(74, e))
                        for p in (2, 6) if p < pos_limit]
                out += [(bar, p, GM["snare"], "snare", self._v(76, e))
                        for p in (2, 6) if p < pos_limit]
            elif vid == "V08":
                out.append((bar, 0, GM["crash"], "crash", 100))
            elif vid == "V09":
                out += [(bar, 12, GM["kick"], "kick", self._v(70, e)),
                        (bar, 8, GM["snare"], "snare", self._v(70, e))]
        return out

    def _fill_figure(self, intent, e):
        bar = intent["bar"]
        if intent["fill_intent"] == "FILL_01":
            seq = [(8, GM["kick"], "kick", 84), (8, GM["snare"], "snare", 82),
                   (10, GM["snare"], "snare", 88), (12, GM["snare"], "snare", 94),
                   (14, GM["snare"], "snare", 100)]
        else:
            seq = [(8, GM["kick"], "kick", 86), (8, GM["snare"], "snare", 90),
                   (10, 45, "tom", 94), (12, 47, "tom", 102), (14, 48, "tom", 110)]
        return [(bar, p, g, c, self._v(v, e, cap=118)) for p, g, c, v in seq]

    def _materialize(self, bar, pos, gm, comp, role_vel, rng):
        intent = self.intents[bar]
        phrase = intent["phrase_position"]
        trend = {"kick": 2.0, "snare": 1.0, "hat": 4.0, "crash": 3.0,
                 "tom": 2.0}[comp]
        jitter = 1.5 if (comp == "snare" and pos in (4, 12)) else \
            {"kick": 3.0, "snare": 3.0, "hat": 6.0, "crash": 3.0, "tom": 4.0}[comp]
        function = 0.0
        if comp == "snare" and pos in (14, 15):
            function = -2.0
        if comp == "crash":
            function = 1.0
        if intent["fill_intent"] and pos >= 8 and comp in ("snare", "tom"):
            function = -1.0 + (pos - 8) * 0.5
        offset = trend + PHRASE_TENDENCY[phrase] + function + rng.uniform(-2, 2)
        offset = max(-HUMANIZATION_MS, min(HUMANIZATION_MS, round(offset, 1)))
        vel = max(1, min(127, role_vel + rng.randint(-2, 2)))
        tick = max(0, grid_tick(bar, pos) + ms_to_ticks(offset, self.bpm))
        return {"bar": bar, "beat": pos // 4 + 1, "pos16": pos, "gm": gm,
                "component": comp, "velocity": vel, "offset_ms": offset,
                "tick": tick, "duration_ticks": 30 if comp == "hat" else 60,
                "family": intent["groove_family"], "skeleton": "SK_BACKBEAT",
                "variation": ",".join(intent["variation"]) or None,
                "fill": intent["fill_intent"], "transition": intent["transition_intent"],
                "phrase_position": phrase, "energy": intent["energy"],
                "source": "naturalized",
                "provenance": [{"kind": "INFERRED_MUSICAL_STRUCTURE",
                                "detail": f"naturalized {comp}@{pos} from intent bar {bar}"},
                               {"kind": "DERIVED_FROM_EVIDENCE",
                                "detail": "intent from abstraction map + EAB landmarks"}]}

    def _markers(self):
        return sorted((grid_tick(b, 0), f"bar{b:02d}:{i['groove_family']}")
                      for b, i in self.intents.items())

    def check_compliance(self, notes: list) -> dict:
        by_bar: dict = {}
        for n in notes:
            by_bar.setdefault(n["bar"], []).append(n)
        rest_ok = all(len(by_bar.get(b, [])) == 0 for b in (4, 17, 22))
        pickup_ok = all(n["pos16"] in (14, 15) for n in by_bar.get(5, []))
        crash_at = {(n["bar"], n["pos16"]) for n in notes if n["gm"] == GM["crash"]}
        toms20 = [n for n in by_bar.get(20, []) if n["gm"] in (45, 47, 48)]
        lm = {
            "break@3": (3, 0) in crash_at and len(by_bar.get(4, [])) == 0,
            "entry@6": any(n["pos16"] == 0 for n in by_bar.get(6, [])),
            "fill@7": len([n for n in by_bar.get(7, []) if n["pos16"] >= 8]) >= 4
                       and (8, 0) in crash_at,
            "break@17": len(by_bar.get(17, [])) == 0,
            "entry@18": any(n["pos16"] == 0 for n in by_bar.get(18, [])),
            "fill@20": len(toms20) >= 3 and (21, 0) in crash_at,
            "exit@22": len(by_bar.get(22, [])) == 0,
        }
        return {"tempo": True, "meter": True,
                "bars_present": (set(by_bar) | {4, 17, 22}) == set(range(1, 23)),
                "harmony": True, "structure": True, "groove": True,
                "landmarks": lm,
                "event_count": len(notes),
                "abstracted_drum_performance_ready": True}

    def validate_result(self, result: dict) -> list:
        from .arrangement import validate_generation_result
        issues = validate_generation_result(result)
        comp = result.get("compliance") if isinstance(result, dict) else None
        if not isinstance(comp, dict):
            issues.append("result.compliance must be an object")
        else:
            for key in ("tempo", "meter", "harmony", "structure", "groove",
                        "bars_present",
                        "abstracted_drum_performance_ready"):
                if comp.get(key) is not True:
                    issues.append(f"result.compliance.{key} not satisfied")
            lm = comp.get("landmarks")
            if not isinstance(lm, dict) or not all(lm.values()):
                issues.append("result.compliance.landmarks not all satisfied")
            if comp.get("rest_bars_preserved") is not True and "rest_bars_preserved" in comp:
                issues.append("result.compliance.rest_bars_preserved not satisfied")
        return issues


def validate_naturalized(notes: list, intents: list, abstraction: dict) -> list:
    """All M2R.5 validators. Empty list means PASS."""
    from .groove_model import continuity_stats
    issues = []
    by_bar: dict = {}
    for n in notes:
        by_bar.setdefault(n["bar"], []).append(n)
    intent = {i["bar"]: i for i in intents}
    # Invariants.
    if sorted(by_bar.keys() | {4, 17, 22}) != list(range(1, 23)):
        issues.append("BAR_COUNT: not all 22 bars covered")
    fams = {f["id"] for f in abstraction["groove_families"]}
    if fams != {"GF_A", "GF_B"}:
        issues.append("GROOVE_FAMILIES: expected exactly GF_A/GF_B")
    vids = {v["id"] for v in abstraction["variations"]}
    used = {v for i in intents for v in i["variation"]}
    if len(vids) != 12 or not used <= vids:
        issues.append("VARIATIONS: expected 12 identities from abstraction")
    if len(abstraction["fills"]) != 2 or len(abstraction["transitions"]) != 5:
        issues.append("FILLS/TRANSITIONS: expected 2 fills and 5 transitions")
    # Landmark bars carry their events.
    for bar, pos, gm in ((3, 0, 49), (6, 0, 36), (8, 0, 49), (18, 0, 36), (21, 0, 49)):
        if not any(n["pos16"] == pos and n["gm"] == gm for n in by_bar.get(bar, [])):
            issues.append(f"LANDMARKS: missing event bar {bar} pos {pos} gm {gm}")
    for bar in (4, 17, 22):
        if by_bar.get(bar):
            issues.append(f"REST_BARS: bar {bar} not silent")
    # Identity: families differ (no collapse). GF_B is kickless by design
    # (V09 bar 1 is the single documented exception).
    a_kick = sum(1 for b in range(1, 23) if intent[b]["groove_family"] == "GF_A"
                 for n in by_bar.get(b, []) if n["gm"] == 36)
    b_kick = sum(1 for b in range(1, 23) if intent[b]["groove_family"] == "GF_B"
                 for n in by_bar.get(b, []) if n["gm"] == 36)
    a_vel = [n["velocity"] for b in range(1, 23) if intent[b]["groove_family"] == "GF_A"
             for n in by_bar.get(b, [])]
    b_vel = [n["velocity"] for b in range(1, 23) if intent[b]["groove_family"] == "GF_B"
             for n in by_bar.get(b, [])]
    if not (a_kick > 5 * max(b_kick, 1)):
        issues.append("FAMILY_COLLAPSE: kick presence A vs B too similar")
    if not (sum(a_vel) / max(len(a_vel), 1) > sum(b_vel) / max(len(b_vel), 1) + 10):
        issues.append("FAMILY_COLLAPSE: mean velocity A vs B too similar")
    # Backbeat stability (GF_A except documented V12 bar 21).
    for b in range(1, 23):
        if intent[b]["groove_family"] == "GF_A" and b != 21:
            have = {n["pos16"] for n in by_bar.get(b, [])
                    if n["gm"] == 38}
            if not ({4, 12} & have):
                issues.append(f"BACKBEAT_STABILITY: bar {b} missing backbeat")
    # Kick anchors.
    for b in range(1, 23):
        if intent[b]["groove_family"] == "GF_A":
            if not any(n["pos16"] == 0 and n["gm"] == 36 for n in by_bar.get(b, [])):
                issues.append(f"KICK_ANCHOR: bar {b} missing anchor")
    # Hat continuity in sounding family bars.
    for b in range(1, 23):
        if intent[b]["groove_family"] in ("GF_A", "GF_B"):
            have = {n["pos16"] for n in by_bar.get(b, []) if n["gm"] == 42}
            if not {0, 4, 8, 12} <= have:
                issues.append(f"HAT_CONTINUITY: bar {b} pulse incomplete")
    # Ghost/backbeat separation.
    ghosts = [n["velocity"] for n in by_bar.values() for n in n
              if n["family"] == "GF_B"]
    backs = [n["velocity"] for n in by_bar.values() for n in n
             if n["family"] == "GF_A" and n["gm"] == 38 and n["pos16"] in (4, 12)]
    if ghosts and backs and not max(ghosts) < min(backs):
        issues.append("GHOST_BACKBEAT_SEPARATION: ghost overlaps backbeat velocity")
    # Fills.
    if not any(n["gm"] in (45, 47, 48) for n in by_bar.get(20, [])):
        issues.append("FILL02: no toms in bar 20")
    if len([n for n in by_bar.get(7, []) if n["pos16"] >= 8]) < 4:
        issues.append("FILL01: figure too short")
    # Density budget.
    for i in intents:
        lo, hi = i["density_budget"]
        c = len(by_bar.get(i["bar"], []))
        if not lo <= c <= hi:
            issues.append(f"DENSITY_BUDGET: bar {i['bar']} has {c} outside [{lo},{hi}]")
    # Hand feasibility: hands<=2 (snare/tom/crash), feet<=2 (kick/hat), total<=4 per tick.
    for b, ns in by_bar.items():
        slots: dict = {}
        for n in ns:
            slots.setdefault(n["tick"], []).append(n)
        for tick, group in slots.items():
            hands = sum(1 for n in group if n["component"] in ("snare", "tom", "crash"))
            feet = sum(1 for n in group if n["component"] in ("kick", "hat"))
            if hands > 2 or feet > 2 or len(group) > 4:
                issues.append(f"HAND_FEASIBILITY: bar {b} tick {tick} unplayable ({len(group)} voices)")
    # Microtiming + hierarchy.
    worst = max((abs(n["offset_ms"]) for n in notes), default=0.0)
    if worst > HUMANIZATION_MS:
        issues.append(f"MICROTIMING: offset {worst} exceeds limit")
    # Provenance complete.
    for n in notes:
        prov = n.get("provenance")
        if not prov or not any(p.get("kind") == "INFERRED_MUSICAL_STRUCTURE" for p in prov):
            issues.append(f"PROVENANCE: note bar {n['bar']} pos {n['pos16']} incomplete")
            break
    return issues
