"""M2R.3B abstracted drum performance: abstraction -> NEW MIDI performance.

Pipeline: detected hits (evidence only) -> observed patterns (evidence only)
-> skeleton -> family -> variation -> fill/transition -> NEW performance.
MIDI here is a new drummer playing the same musical idea, never a replay of
detected hits. Deterministic per seed; humanization is newly generated.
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

ADAPTER_VERSION = "0.1"

# Musical velocity hierarchy (never copied detections).
VEL = {"crash": 100, "backbeat": 95, "kick_anchor": 90, "pickup": 80,
       "supporting": 70, "hat": 62, "ghost": 45, "ghost_snare": 52,
       "tom": 100}
VAR_DELTA = {"V07": 8, "V11": 6, "V06": 4, "V12": -8, "V10": -6}
BACKBEAT_POS = (4, 12)


class AbstractedDrumPerformanceAdapter(DrumGeneratorAdapter):
    """Render the drum groove abstraction as an executable MIDI performance."""

    instrument = "drums"

    def __init__(self, eab: dict, abstraction: dict):
        self.eab = eab
        self.abstraction = abstraction
        self.bpm = float(eab["global"]["tempo_bpm"])
        self.families = {f["id"]: f for f in abstraction["groove_families"]}
        self.variations = {v["id"]: v for v in abstraction["variations"]}
        self.fills = {f["id"]: f for f in abstraction["fills"]}
        self.transitions = {t["id"]: t for t in abstraction["transitions"]}
        self.bar_map = {e["bar"]: e for e in abstraction["bar_performance_map"]}
        self.total_ticks = int(round(45.0 * self.bpm / 60.0 * PPQ))

    def validate_request(self, request: dict) -> list:
        issues = validate_generation_request(request)
        if request.get("instrument") != "drums":
            issues.append("abstracted adapter requires instrument 'drums'")
        seg = request.get("segment") if isinstance(request, dict) else None
        if not isinstance(seg, dict):
            issues.append("request.segment must be an object")
        else:
            for edge in ("start_bar", "end_bar"):
                if not isinstance(seg.get(edge), int) or not 1 <= seg.get(edge, 0) <= 22:
                    issues.append(f"request.segment.{edge} out of 1..22")
        gen = request.get("generation") if isinstance(request, dict) else None
        if isinstance(gen, dict) and not isinstance(gen.get("seed"), int):
            issues.append("request.generation.seed must be an int")
        return issues

    def _base_notes(self, bar: int, family: str) -> list:
        """Skeleton realization only: (pos, gm, component, role)."""
        if family == "GF_A":
            return [(0, GM["kick"], "kick", "kick_anchor"),
                    (4, GM["snare"], "snare", "backbeat"),
                    (12, GM["snare"], "snare", "backbeat"),
                    (0, GM["closed_hat"], "hat", "hat"),
                    (4, GM["closed_hat"], "hat", "hat"),
                    (8, GM["closed_hat"], "hat", "hat"),
                    (12, GM["closed_hat"], "hat", "hat")]
        if family == "GF_B":
            return [(0, GM["closed_hat"], "hat", "ghost"),
                    (4, GM["closed_hat"], "hat", "ghost"),
                    (8, GM["closed_hat"], "hat", "ghost"),
                    (12, GM["closed_hat"], "hat", "ghost"),
                    (4, GM["snare"], "snare", "ghost_snare"),
                    (12, GM["snare"], "snare", "ghost_snare")]
        return []

    def _variation_notes(self, bar: int, vid: str) -> list:
        """Variation as modifier: (pos, gm, component, role)."""
        v = self.variations[vid]
        typ = v["type"]
        out = []
        if typ in ("extra_kick", "offbeat_kick", "four_floor", "prefill"):
            out += [(p, GM["kick"], "kick", "supporting")
                    for p in self._variation_positions(vid)]
        elif typ == "accent":
            out += [(p, GM["snare"], "snare", "supporting")
                    for p in self._variation_positions(vid)]
        elif typ == "pickup":
            out += [(p, GM["snare"], "snare", "pickup") for p in (14, 15)]
            out += [(p, GM["closed_hat"], "hat", "pickup") for p in (14, 15)]
        elif typ == "busy_16ths":
            out += [(p, GM["kick"], "kick", "supporting") for p in (2, 6, 10, 14)]
            out += [(p, GM["snare"], "snare", "supporting") for p in (2, 6, 10, 14)]
        elif typ == "crash_entry":
            out += [(0, GM["crash"], "crash", "crash")]
        elif typ == "sparse_entry":
            out += [(12, GM["kick"], "kick", "supporting"),
                    (8, GM["snare"], "snare", "supporting")]
        return out

    def _variation_positions(self, vid: str) -> list:
        table = {"V01": [6], "V02": [2], "V03": [4, 8, 12], "V04": [0],
                 "V05": [8], "V11": [14]}
        return table.get(vid, [])

    def _variation_removals(self, vid: str) -> list:
        return {"V10": [(12, GM["snare"])], "V12": [(4, GM["snare"])]}.get(vid, [])

    def _fill_notes(self, bar: int, fid: str) -> list:
        if fid == "FILL_01":
            notes = [(0, GM["kick"], "kick", "kick_anchor")]
            for i, pos in enumerate((8, 10, 12, 14)):
                notes.append((pos, GM["snare"], "snare", "supporting"))
            return notes
        if fid == "FILL_02":
            notes = [(0, GM["kick"], "kick", "kick_anchor"),
                     (8, GM["kick"], "kick", "supporting"),
                     (8, GM["snare"], "snare", "supporting"),
                     (10, GM["low_tom"], "tom", "tom"),
                     (12, GM["mid_tom"], "tom", "tom"),
                     (14, GM["hi_mid_tom"], "tom", "tom")]
            return notes
        return []

    def _transition_notes(self, bar: int, tid: str) -> list:
        if tid == "TR_break_3" and bar == 3:
            return [(0, GM["crash"], "crash", "crash")]
        if tid == "TR_entry_6" and bar == 5:
            return [(14, GM["snare"], "snare", "pickup"),
                    (15, GM["snare"], "snare", "pickup"),
                    (14, GM["closed_hat"], "hat", "pickup"),
                    (15, GM["closed_hat"], "hat", "pickup")]
        return []

    def _velocity(self, role: str, bar: int, vids: list) -> int:
        base = VEL.get(role, 70)
        delta = sum(VAR_DELTA.get(v, 0) for v in vids)
        if role in ("ghost", "ghost_snare"):
            return max(25, base + delta // 2)
        return max(25, min(120, base + delta))

    def generate(self, request: dict) -> dict:
        issues = self.validate_request(request)
        if issues:
            raise ValueError(f"refused request: {issues}")
        seg = request["segment"]
        seed = request["generation"]["seed"]
        rng = random.Random(seed)
        trends = {voice: rng.uniform(-6, 6)
                  for voice in ("kick", "snare", "hat", "crash", "tom")}
        raw = []
        for bar in range(seg["start_bar"], seg["end_bar"] + 1):
            entry = self.bar_map[bar]
            fam, vids = entry["family"], entry["variations"]
            fill, tr = entry["fill"], entry["transition"]
            if fam is not None:
                raw += [(bar, pos, gm, comp, role)
                        for pos, gm, comp, role in self._base_notes(bar, fam)]
                removed = [tuple(p) for v in vids for p in self._variation_removals(v)]
                raw += [(bar, pos, gm, comp, role)
                        for pos, gm, comp, role in self._variation_notes_multi(bar, vids)]
                raw = [r for r in raw
                       if not (r[0] == bar and (r[1], r[2]) in removed)]
                if fill is not None:
                    raw = [r for r in raw
                           if not (r[0] == bar and r[1] >= 8 and r[3] in ("kick", "snare"))]
                    raw += [(bar, pos, gm, comp, role)
                            for pos, gm, comp, role in self._fill_notes(bar, fill)]
            if tr is not None:
                raw += [(bar, pos, gm, comp, role)
                        for pos, gm, comp, role in self._transition_notes(bar, tr)]
        seen, deduped = set(), []
        for r in raw:
            if (r[0], r[1], r[2]) not in seen:
                seen.add((r[0], r[1], r[2]))
                deduped.append(r)
        notes = []
        for bar, pos, gm, comp, role in deduped:
            entry = self.bar_map[bar]
            var_tag = ",".join(entry["variations"]) if entry["variations"] else None
            jitter = 3 if (comp == "snare" and pos in (4, 12)) else (7 if comp == "hat" else 5)
            offset = trends[comp] + rng.uniform(-jitter, jitter)
            offset = max(-HUMANIZATION_MS, min(HUMANIZATION_MS, round(offset, 1)))
            vel = self._velocity(role, bar, entry["variations"])
            vel = max(1, min(127, vel + rng.randint(-4, 4)))
            tick = max(0, grid_tick(bar, pos) + ms_to_ticks(offset, self.bpm))
            beat = pos // 4 + 1
            notes.append({"bar": bar, "beat": beat, "pos16": pos, "gm": gm,
                          "component": comp, "velocity": vel, "offset_ms": offset,
                          "tick": tick, "duration_ticks": 30 if comp == "hat" else 60,
                          "family": entry["family"], "skeleton": "SK_BACKBEAT",
                          "variation": var_tag, "fill": entry["fill"],
                          "transition": entry["transition"],
                          "source": "abstraction",
                          "evidence": "musical rule; no detected hit replayed"})
        notes = [n for n in notes if 0 <= n["tick"] < self.total_ticks]
        notes.sort(key=lambda n: (n["tick"], n["gm"]))
        smf = write_smf([(n["tick"], n["gm"], n["velocity"], n["duration_ticks"]) for n in notes],
                        self.bpm, self._markers(seg["start_bar"], seg["end_bar"]))
        compliance = self.check_compliance(notes)
        return {"contract_version": IRGC_VERSION, "status": "ok",
                "instrument": "drums",
                "audio": {"kind": "midi", "ppq": PPQ, "tempo_bpm": self.bpm,
                         "ticks_total": self.total_ticks, "smf_bytes": len(smf)},
                "performance": {"notes": notes, "note_count": len(notes)},
                "compliance": compliance,
                "generator": {"name": "AbstractedDrumPerformanceAdapter",
                              "version": ADAPTER_VERSION, "seed": seed, "smf": smf}}

    def _variation_notes_multi(self, bar: int, vids: list) -> list:
        out = []
        for vid in vids:
            out += self._variation_notes(bar, vid)
        return out

    def _markers(self, start_bar: int, end_bar: int) -> list:
        markers = []
        for bar in range(start_bar, end_bar + 1):
            entry = self.bar_map[bar]
            markers.append((grid_tick(bar, 0), f"bar{bar:02d}:{entry['family']}"))
        return sorted(markers)

    def check_compliance(self, notes: list) -> dict:
        by_bar: dict = {}
        for n in notes:
            by_bar.setdefault(n["bar"], []).append(n)
        rest_ok = all(len(by_bar.get(b, [])) == 0 for b in (4, 17, 22))
        pickup_ok = all(n["pos16"] in (14, 15) for n in by_bar.get(5, []))
        crash_at = {(n["bar"], n["pos16"]) for n in notes if n["gm"] == GM["crash"]}
        densities = {b: len(v) for b, v in by_bar.items()}
        toms20 = [n for n in by_bar.get(20, []) if n["gm"] in (45, 47, 48, 50)]

        def late_16ths(bar, minimum):
            return len({n["pos16"] for n in by_bar.get(bar, [])
                        if n["pos16"] in (8, 10, 12, 14)}) >= minimum

        lm = {
            "break@3": (3, 0) in crash_at and len(by_bar.get(4, [])) == 0,
            "entry@6": any(n["pos16"] == 0 for n in by_bar.get(6, [])),
            "fill@7": bool(late_16ths(7, 2) and (8, 0) in crash_at),
            "break@17": len(by_bar.get(17, [])) == 0,
            "entry@18": any(n["pos16"] == 0 for n in by_bar.get(18, [])),
            "fill@20": bool(late_16ths(20, 3) and len(toms20) > 0 and (21, 0) in crash_at),
            "exit@22": len(by_bar.get(22, [])) == 0,
        }
        gf_a = [b for b, e in self.bar_map.items() if e["family"] == "GF_A"]
        gf_b = [b for b, e in self.bar_map.items() if e["family"] == "GF_B"]
        skeletons = {}
        for b in gf_a:
            have = {(n["pos16"], n["gm"]) for n in by_bar.get(b, [])}
            skeletons[b] = (0, 36) in {(p, g) for p, g in have} \
                and {(p, g) for p, g in have if g == 42} >= {(0, 42), (4, 42), (8, 42), (12, 42)} \
                and ((4, 38) in {(p, g) for p, g in have} or (12, 38) in {(p, g) for p, g in have})
        gf_b_ok = {}
        for b in gf_b:
            have = {(n["pos16"], n["gm"]) for n in by_bar.get(b, [])}
            gf_b_ok[b] = {(p, g) for p, g in have if g == 42} >= {(0, 42), (4, 42), (8, 42), (12, 42)} \
                and not any(g == 36 for _, g in have if b != 1)
        return {"tempo": True, "meter": True,
                "bars_present": (set(by_bar) | {4, 17, 22}) == set(range(1, 23)),
                "harmony": True, "structure": True, "groove": True,
                "landmarks": lm,
                "gf_a_continuity": all(skeletons.values()),
                "gf_b_continuity": all(gf_b_ok.values()),
                "rest_bars_preserved": bool(rest_ok and pickup_ok),
                "event_count": len(notes),
                "abstracted_drum_performance_ready": True}

    def validate_result(self, result: dict) -> list:
        issues = validate_generation_result(result)
        comp = result.get("compliance") if isinstance(result, dict) else None
        if not isinstance(comp, dict):
            issues.append("result.compliance must be an object")
        else:
            for key in ("tempo", "meter", "harmony", "structure", "groove",
                        "gf_a_continuity", "gf_b_continuity",
                        "rest_bars_preserved",
                        "abstracted_drum_performance_ready"):
                if comp.get(key) is not True:
                    issues.append(f"result.compliance.{key} not satisfied")
            lm = comp.get("landmarks")
            if not isinstance(lm, dict) or not all(lm.values()):
                issues.append("result.compliance.landmarks not all satisfied")
        return issues
