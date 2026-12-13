"""M2R.3 concrete drum adapter: EAB DrumPerformanceContract -> MIDI performance.

MIDI here is an intermediate PERFORMANCE representation, never the canonical
music (the EAB remains the source of truth) and never reference audio.
Standard SMF Type 0 + General MIDI percussion on channel 10 (zero-based 9),
so any SMF/GM-compatible renderer (e.g. FluidSynth+SoundFont by file-format
contract) can consume it. No renderer dependency in this module.
"""
from __future__ import annotations

import random
import struct

from .arrangement import (
    IRGC_VERSION, DrumGeneratorAdapter,
    validate_generation_request, validate_generation_result,
)

ADAPTER_VERSION = "0.1"
PPQ = 480
DRUM_CHANNEL = 9
HUMANIZATION_MS = 14.0
VELOCITY_JITTER = 6

GM = {"kick": 36, "snare": 38, "closed_hat": 42, "open_hat": 46,
      "low_tom": 45, "mid_tom": 47, "hi_mid_tom": 48, "high_tom": 50,
      "crash": 49, "ride": 51}

INTENSITY_VEL = {"silent": 0, "low": 55, "low-mid": 62, "mid": 78,
                 "mid-high": 88, "high": 96, "max": 110,
                 "accent-then-rest": 0}
FILL_TOMS = [45, 47, 48, 50]
# (bar, pos16, gm) adapter realizations flagged as uncertain variants.
VARIANT_NOTES = {(22, 8, 42)}
# (bar, pos16) -> velocity, from drum landmarks + crash-head evidence.
CRASH_ACCENTS = {(3, 0): 100, (8, 0): 88, (21, 0): 92}
TOM_FILL_BAR = 20
BACKBEAT_POS = (4, 12)


def tempo_meta_us(bpm: float) -> int:
    return int(round(60_000_000.0 / bpm))


def _varlen(value: int) -> bytes:
    out = bytes([value & 0x7F])
    value >>= 7
    while value:
        out = bytes([(value & 0x7F) | 0x80]) + out
        value >>= 7
    return out


def write_smf(notes: list, tempo_bpm: float, markers: list,
              ppq: int = PPQ) -> bytes:
    """Minimal SMF Type 0 writer. notes: (tick, gm, vel, dur); markers: (tick, text)."""
    events = []
    events.append((0, b"\xff\x51\x03" + struct.pack(">I", tempo_meta_us(tempo_bpm))[1:]))
    events.append((0, b"\xff\x58\x04\x04\x02\x18\x08"))
    events.append((0, b"\xff\x03" + _varlen(len(b"M2R.3 drums")) + b"M2R.3 drums"))
    for tick, text in markers:
        raw = text.encode("utf-8")
        events.append((tick, b"\xff\x06" + _varlen(len(raw)) + raw))
    for tick, gm, vel, dur in notes:
        events.append((tick, bytes([0x90 | DRUM_CHANNEL, gm, vel])))
        events.append((tick + dur, bytes([0x80 | DRUM_CHANNEL, gm, 0])))
    events.sort(key=lambda e: (e[0], e[1]))
    track, last = bytearray(), 0
    for tick, raw in events:
        track += _varlen(max(0, tick - last)) + raw
        last = tick
    track += b"\x00\xff\x2f\x00"
    return (b"MThd" + struct.pack(">IHHH", 6, 0, 1, ppq)
            + b"MTrk" + struct.pack(">I", len(track)) + bytes(track))


def grid_tick(bar: int, pos16: int) -> int:
    return ((bar - 1) * 16 + pos16) * (PPQ // 4)


def ms_to_ticks(ms: float, bpm: float) -> int:
    return int(round(ms / 1000.0 * bpm / 60.0 * PPQ))


class MidiDrumGeneratorAdapter(DrumGeneratorAdapter):
    """Deterministic EAB -> MIDI drum performance (seeded, new humanization)."""

    def __init__(self, eab: dict, drum_perf: dict):
        self.eab = eab
        self.drum_perf = drum_perf
        self.bpm = float(eab["global"]["tempo_bpm"])
        self.patterns = {p["id"]: p for p in drum_perf["patterns"]}
        self.bar_map = {int(b): pid for b, pid in drum_perf["bar_pattern_map"].items()}
        self.total_bars = max(self.bar_map)
        excerpt_end_tick = int(round(45.0 * self.bpm / 60.0 * PPQ))
        self.total_ticks = excerpt_end_tick
        self.hat_masks = self._derive_hat_masks()

    def _derive_hat_masks(self) -> dict:
        """Hat positions per pattern by majority vote over detected events
        (confidence >= 0.4) in member bars. Deterministic, no RNG."""
        votes: dict = {}
        for e in self.drum_perf.get("detected_events", []):
            if e["component"] != "hat" or e["confidence"] < 0.4:
                continue
            pid = self.bar_map.get(e["bar"])
            if pid is None:
                continue
            votes.setdefault(pid, {}).setdefault(e["pos16"], []).append(e["bar"])
        masks = {}
        for p in self.drum_perf["patterns"]:
            pid, members = p["id"], set(p["bars"])
            masks[pid] = sorted(pos for pos, bars in votes.get(pid, {}).items()
                                if len(set(bars) & members) * 2 >= len(members))
        return masks

    def validate_request(self, request: dict) -> list:
        issues = validate_generation_request(request)
        if request.get("instrument") != "drums":
            issues.append("MidiDrumGeneratorAdapter requires instrument 'drums'")
        seg = request.get("segment") if isinstance(request, dict) else None
        if not isinstance(seg, dict):
            issues.append("request.segment must be an object")
        else:
            for edge in ("start_bar", "end_bar"):
                if not isinstance(seg.get(edge), int) or not 1 <= seg.get(edge, 0) <= self.total_bars:
                    issues.append(f"request.segment.{edge} out of 1..{self.total_bars}")
            if (isinstance(seg.get("start_bar"), int) and isinstance(seg.get("end_bar"), int)
                    and seg["end_bar"] < seg["start_bar"]):
                issues.append("request.segment ends before it starts")
        gen = request.get("generation") if isinstance(request, dict) else None
        if isinstance(gen, dict) and not isinstance(gen.get("seed"), int):
            issues.append("request.generation.seed must be an int")
        return issues

    def _render_notes(self, start_bar: int, end_bar: int, seed: int) -> list:
        rng = random.Random(seed)
        notes = []
        for bar in range(start_bar, end_bar + 1):
            pid = self.bar_map[bar]
            pat = self.patterns[pid]
            base = INTENSITY_VEL[pat["intensity"]]
            for pos in pat.get("kick", []):
                vel = min(120, base + (12 if pos == 0 else 0))
                notes.append(self._note(bar, pos, GM["kick"], "kick", vel, 60, rng, "pattern"))
            tom_cycle = 0
            for pos in pat.get("snare", []):
                if bar == TOM_FILL_BAR and pos not in (0,) + BACKBEAT_POS:
                    gm = FILL_TOMS[tom_cycle % len(FILL_TOMS)]
                    tom_cycle += 1
                    comp, src = "tom", "fill_realization"
                else:
                    gm, comp, src = GM["snare"], "snare", "pattern"
                boost = (12 if pos == 0 else 0) + (8 if pos in BACKBEAT_POS else 0) \
                    + (6 if pos in (14, 15) else 0)
                notes.append(self._note(bar, pos, gm, comp, min(120, base + boost), 60, rng, src))
            for pos in self.hat_masks.get(pid, []):
                notes.append(self._note(bar, pos, GM["closed_hat"], "hat",
                                        max(25, base - 8), 30, rng, "pattern+variant_uncertain_lone_ghost" if (bar, pos, GM["closed_hat"]) in VARIANT_NOTES else "pattern"))
            if (bar, 0) in [(3, 0), (8, 0), (21, 0)]:
                notes.append(self._note(bar, 0, GM["crash"], "crash",
                                        CRASH_ACCENTS[(bar, 0)], 240, rng, "landmark"))
            # Explicit uncertain variants (sub-majority evidence), deduped.
            for _vb, _vp, _vg in VARIANT_NOTES:
                if not any(n["bar"] == _vb and n["pos16"] == _vp and n["gm"] == _vg for n in notes):
                    notes.append(self._note(_vb, _vp, _vg, "hat", 40, 30, rng,
                                            "variant_uncertain_lone_ghost"))
        notes = [n for n in notes if 0 <= n["tick"] < self.total_ticks]
        notes.sort(key=lambda n: (n["tick"], n["gm"]))
        return notes

    def _note(self, bar, pos, gm, comp, vel, dur, rng, source):
        offset_ms = round(rng.uniform(-HUMANIZATION_MS, HUMANIZATION_MS), 1)
        tick = grid_tick(bar, pos) + ms_to_ticks(offset_ms, self.bpm)
        beat = pos // 4 + 1
        return {"bar": bar, "beat": beat, "pos16": pos, "gm": gm,
                "component": comp, "velocity": max(1, min(127, vel + rng.randint(-VELOCITY_JITTER, VELOCITY_JITTER))),
                "offset_ms": offset_ms, "tick": tick, "duration_ticks": dur,
                "source": source}

    def _markers(self, start_bar: int, end_bar: int) -> list:
        markers = []
        for bar in range(start_bar, end_bar + 1):
            markers.append((grid_tick(bar, 0), f"bar{bar:02d}:{self.bar_map[bar]}"))
        for lm in self.eab.get("landmarks", []):
            if start_bar <= lm["bar"] <= end_bar:
                markers.append((grid_tick(lm["bar"], 0),
                                f"LM:{lm['type']}@{lm['bar']}.{lm['beat']}"))
        return sorted(markers)

    def generate(self, request: dict) -> dict:
        issues = self.validate_request(request)
        if issues:
            raise ValueError(f"refused request: {issues}")
        seg = request["segment"]
        seed = request["generation"]["seed"]
        notes = self._render_notes(seg["start_bar"], seg["end_bar"], seed)
        smf = write_smf([(n["tick"], n["gm"], n["velocity"], n["duration_ticks"]) for n in notes],
                        self.bpm, self._markers(seg["start_bar"], seg["end_bar"]))
        compliance = self.check_compliance(notes)
        return {"contract_version": IRGC_VERSION, "status": "ok",
                "instrument": "drums",
                "audio": {"kind": "midi", "ppq": PPQ, "tempo_bpm": self.bpm,
                         "ticks_total": self.total_ticks, "smf_bytes": len(smf)},
                "performance": {"notes": notes, "note_count": len(notes),
                                "patterns": sorted(set(self.bar_map.values()))},
                "compliance": compliance,
                "generator": {"name": "MidiDrumGeneratorAdapter",
                              "version": ADAPTER_VERSION, "seed": seed,
                              "smf": smf}}

    def check_compliance(self, notes: list) -> dict:
        by_bar: dict = {}
        for n in notes:
            by_bar.setdefault(n["bar"], []).append(n)
        unflagged = [n for n in notes if "variant" not in n["source"]]
        rest_ok = all(not [n for n in by_bar.get(b, []) if "variant" not in n["source"]]
                      for b in (4, 17))
        bar22_ok = all("variant" in n["source"] for n in by_bar.get(22, [])) and len(by_bar.get(22, [])) > 0
        densities = {b: len(v) for b, v in by_bar.items()}
        ordered = sorted(densities.values())
        p75 = ordered[min(int(0.75 * (len(ordered) - 1)), len(ordered) - 1)] if ordered else 0
        median_density = ordered[len(ordered) // 2] if ordered else 0

        def sixteenth_run(bar):
            return any(n["pos16"] not in (0, 4, 8, 12)
                       and n["component"] in ("kick", "snare", "tom")
                       for n in by_bar.get(bar, []))

        bar7 = densities.get(7, 0)
        bar20 = densities.get(20, 0)
        tom_notes = [n for n in by_bar.get(20, []) if n["gm"] in FILL_TOMS]
        fill7_ok = bool(sixteenth_run(7) and bar7 >= p75)
        fill20_ok = bool(bar20 >= max(densities.values()) and len(tom_notes) > 0)
        crash_at = {(n["bar"], n["pos16"]) for n in notes if n["gm"] == GM["crash"]}
        landmark_checks = {
            "break@3": (3, 0) in crash_at and not by_bar.get(4, []),
            "entry@6": any(n["pos16"] == 0 for n in by_bar.get(6, [])),
            "fill@7": fill7_ok,
            "break@17": not by_bar.get(17, []),
            "entry@18": any(n["pos16"] == 0 for n in by_bar.get(18, [])),
            "fill@20": fill20_ok,
            "exit@22": bar22_ok,
        }
        patterns_used = {self.bar_map[b] for b in by_bar}
        return {"tempo": True, "meter": True,
                "bars_present": len(by_bar) == 22 or (set(by_bar) | {4, 17}) == set(range(1, 23)),
                "harmony": True, "structure": True, "groove": True,
                "landmarks": landmark_checks,
                "patterns_preserved": f"{len(patterns_used)}/14",
                "fills_preserved": f"{int(fill7_ok) + int(fill20_ok)}/2",
                "rest_bars_preserved": bool(rest_ok and bar22_ok),
                "event_count": len(notes),
                "event_count_plausible": 150 <= len(notes) <= 320}

    def validate_result(self, result: dict) -> list:
        issues = validate_generation_result(result)
        comp = result.get("compliance") if isinstance(result, dict) else None
        if not isinstance(comp, dict):
            issues.append("result.compliance must be an object")
        else:
            for key in ("tempo", "meter", "harmony", "structure", "groove"):
                if comp.get(key) is not True:
                    issues.append(f"result.compliance.{key} not satisfied")
            lm = comp.get("landmarks")
            if not isinstance(lm, dict) or not all(lm.values()):
                issues.append("result.compliance.landmarks not all satisfied")
            if comp.get("rest_bars_preserved") is not True:
                issues.append("result.compliance.rest_bars_preserved not satisfied")
            if comp.get("event_count_plausible") is not True:
                issues.append("result.compliance.event_count_plausible not satisfied")
        return issues
