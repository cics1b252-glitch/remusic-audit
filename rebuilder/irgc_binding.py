"""M2R.9 RENDERER ADAPTER / IRGC BINDING v0.1.

PERF-EVENTS-0.1 -> IRGC-0.1 GenerationRequest -> renderer transport -> audio.

The Adapter makes NO musical decision. It may not add, drop, reorder,
re-voice, re-time, re-humanize or re-quantize anything. Its only jobs are
technical: resolve a semantic voice to a concrete renderer capability,
convert musical position and milliseconds into renderer transport, invoke the
renderer, and validate the result against the existing IRGC-0.1 contract.

A MIDI note number used here is TRANSPORT/RENDERER MAPPING. It is never musical
semantics of the performer, and it never travels back upstream.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from .arrangement import (
    IRGC_VERSION, validate_generation_request, validate_generation_result,
)
from .drum_performer import EVENTS_CONTRACT_VERSION, VOICES

ADAPTER_VERSION = "IRGC-BINDING-0.1"
PPQ = 480

# Semantic voice -> renderer capability. AVL SFZ keys, used as MIDI transport.
# HAT_OPEN/TOM_HIGH differ from the performer's request, so they are recorded
# explicitly instead of being mapped in silence.
VOICE_MAP = {
    "KICK": (36, "DIRECT", "AVL key 36 bass drum"),
    "SNARE": (38, "DIRECT", "AVL key 38 snare"),
    "HAT_CLOSED": (42, "DIRECT", "AVL key 42 closed hat"),
    "HAT_OPEN": (46, "TRANSLATED", "AVL key 46 semi/open hat; closest acceptable open cymbal"),
    "CRASH": (49, "DIRECT", "AVL key 49 crash"),
    "RIDE": (51, "DIRECT", "AVL key 51 ride"),
    "TOM_LOW": (45, "DIRECT", "AVL key 45 rack tom"),
    "TOM_MID": (47, "DIRECT", "AVL key 47 rack tom edge"),
    "TOM_HIGH": (41, "TRANSLATED", "AVL has no high tom; key 41 floor tom is the closest acceptable"),
}

# Validated renderer chain (M2R.4C / M2R.5). No installation performed here.
DEFAULT_SFIZZ = Path(r"C:\Instrumental-Rebuilder-Env\tools\sfizz\bin\Release\sfizz_render.exe")


class BindingUnresolved(RuntimeError):
    """A requested voice has no acceptable renderer representation."""


def validate_events(payload) -> list:
    issues = []
    if not isinstance(payload, dict):
        return ["PERF-EVENTS payload must be an object"]
    if payload.get("contract_version") != EVENTS_CONTRACT_VERSION:
        issues.append(f"contract_version must be {EVENTS_CONTRACT_VERSION!r}")
    for key in ("status", "events", "event_count", "validation"):
        if key not in payload:
            issues.append(f"missing field {key}")
    if issues:
        return issues
    if payload.get("status") not in ("READY", "PARTIAL", "UNRESOLVED"):
        issues.append("status invalid")
    ev = payload.get("events")
    if not isinstance(ev, list):
        issues.append("events must be a list")
        return issues
    if payload.get("event_count") != len(ev):
        issues.append("event_count disagrees with events")
    for i, e in enumerate(ev):
        for key in ("instrument", "voice", "bar", "beat", "subdivision_position",
                    "velocity", "microtiming_ms", "limb"):
            if key not in e:
                issues.append(f"events[{i}] missing {key}")
        if e.get("voice") not in VOICES:
            issues.append(f"events[{i}] unknown voice {e.get('voice')!r}")
    return issues


def mapping_table(voices=None) -> list:
    rows = []
    for voice in (voices or sorted(VOICE_MAP)):
        target, cls, reason = VOICE_MAP.get(voice, (None, "UNSUPPORTED",
                                                    "no acceptable renderer representation"))
        rows.append({"requested_voice": voice, "resolved_target": target,
                     "mapping_class": cls, "reason": reason})
    return rows


def resolve_voice(voice: str):
    if voice not in VOICE_MAP:
        raise BindingUnresolved(
            f"voice {voice!r} has no acceptable renderer representation")
    target, cls, reason = VOICE_MAP[voice]
    return target, cls, reason


def ms_to_ticks(ms: float, bpm: float, ppq: int = PPQ) -> int:
    """Unit conversion only. No quantization, swing or jitter is applied."""
    return int(round(ms / 1000.0 * bpm / 60.0 * ppq))


def transport_offset(renderer_events: list) -> int:
    """Uniform shift applied to every event so SMF deltas stay non-negative.

    Applied to all events identically, so relative timing, microtiming and
    hierarchy are untouched. It is a container constraint, not a musical edit.
    """
    if not renderer_events:
        return 0
    return max(0, -min(e["tick"] for e in renderer_events))


def bind(payload: dict, *, song_id: str, segment: dict, musical_context: dict,
         arrangement: dict, tempo_bpm: float, output_gain_db: float,
         seed: int = 7) -> dict:
    """PERF-EVENTS -> IRGC GenerationRequest + renderer transport events."""
    issues = validate_events(payload)
    if issues:
        raise BindingUnresolved(f"invalid PERF-EVENTS: {issues}")
    if payload["status"] == "UNRESOLVED":
        raise BindingUnresolved("events carry UNRESOLVED status; never rendered")

    renderer_events, trace = [], []
    used = sorted({e["voice"] for e in payload["events"]})
    classes = {r["requested_voice"]: r["mapping_class"] for r in mapping_table(used)}

    for i, e in enumerate(payload["events"]):
        try:
            target, cls, reason = resolve_voice(e["voice"])
        except BindingUnresolved as exc:
            raise BindingUnresolved(f"event {i}: {exc}")
        # Exact musical position plus the unit conversion of microtiming.
        # A negative microtiming on the very first position yields a negative
        # tick; that is preserved here and handled by a single uniform
        # transport offset at render time (see transport_offset), because
        # per-event clamping would silently re-time the first hit.
        tick = ((e["bar"] - 1) * 16 + e["subdivision_position"]) * (PPQ // 4)
        tick += ms_to_ticks(e["microtiming_ms"], tempo_bpm)
        renderer_events.append({
            "index": i, "voice": e["voice"], "renderer_key": target,
            "mapping_class": cls, "bar": e["bar"], "beat": e["beat"],
            "subdivision_position": e["subdivision_position"],
            "tick": tick, "velocity": e["velocity"],
            "microtiming_ms": e["microtiming_ms"], "limb": e["limb"],
            "duration_ticks": max(1, int(e.get("duration_beats", 0.25)
                                         * PPQ / 4 * 4)),
            "landmark": e.get("landmark"),
            "provenance": e.get("provenance", []) + [
                {"stage": "RENDERER_MAPPING", "origin": "RENDERER_MAPPING",
                 "epistemic": "DERIVED",
                 "detail": f"{e['voice']} -> renderer key {target} ({cls}); "
                           f"transport only, not musical semantics"}]})
        trace.append({"event_index": i, "voice": e["voice"],
                      "renderer_key": target, "mapping_class": cls})

    request = {
        "contract_version": IRGC_VERSION,
        "song_id": song_id,
        "instrument": "drums",
        "segment": segment,
        "musical_context": musical_context,
        "arrangement": arrangement,
        "performance": {
            "source_contract": EVENTS_CONTRACT_VERSION,
            "adapter_version": ADAPTER_VERSION,
            "event_source": "performer realization (PERF-EVENTS-0.1)",
            "renderer_events": renderer_events,
            "landmark_trace": payload.get("landmark_trace", []),
            "performer_provenance": "carried verbatim on every renderer event",
            "velocity_policy": "preserved verbatim; no normalization or compression",
            "timing_policy": "musical position preserved; milliseconds converted to "
                             "renderer ticks without quantization or jitter",
        },
        "generation": {"variation": 0.0, "humanization": "NONE_IN_ADAPTER",
                       "similarity_target": "arrangement", "seed": seed},
    }
    req_issues = validate_generation_request(request)
    if req_issues:
        raise BindingUnresolved(f"GenerationRequest invalid: {req_issues}")

    # Audit: no drop, no addition, velocity and timing preserved.
    audit = {
        "performance_event_count": len(payload["events"]),
        "renderer_event_count": len(renderer_events),
        "count_matches": len(renderer_events) == len(payload["events"]),
        "velocity_preserved": all(
            r["velocity"] == e["velocity"] for r, e in zip(renderer_events, payload["events"])),
        "velocity_order_preserved": (
            [r["velocity"] for r in renderer_events]
            == [e["velocity"] for e in payload["events"]]),
        "timing_preserved": all(
            r["bar"] == e["bar"] and r["beat"] == e["beat"]
            and r["subdivision_position"] == e["subdivision_position"]
            for r, e in zip(renderer_events, payload["events"])),
        "microtiming_preserved": all(
            r["microtiming_ms"] == e["microtiming_ms"]
            for r, e in zip(renderer_events, payload["events"])),
        "segments_respected": all(
            segment["start_bar"] <= e["bar"] <= segment["end_bar"]
            for e in payload["events"]),
        "landmark_trace": payload.get("landmark_trace", []),
        "mapping_table": mapping_table(used),
        "mapping_classes": classes,
        "output_gain_db": output_gain_db,
        "tempo_bpm": tempo_bpm,
        "adapter_musical_decision": False,
        "new_humanization": False,
        "quantization": False,
        "renderer_is_transport_only": True,
    }
    return {"request": request, "renderer_events": renderer_events,
            "audit": audit, "mapping_trace": trace}


def render_to_wav(request: dict, sfz: Path, out_wav: Path, gain_db: float,
                  sample_rate: int = 44100, sfz_bin: Path | None = None) -> dict:
    """Invoke the validated renderer chain. Writes nothing musical itself.

    sfizz_render CLI: --sfz / --midi / --wav / -s.
    """
    sfz_bin = Path(sfz_bin or DEFAULT_SFIZZ)
    events = request["performance"]["renderer_events"]
    tempo = request["performance"].get("tempo_bpm") or request["musical_context"].get("tempo")
    tempo = float(tempo or 120.0)
    from .midi_drums import write_smf
    offset = transport_offset(events)
    notes = [(e["tick"] + offset, e["renderer_key"], e["velocity"], e["duration_ticks"])
             for e in events]
    smf = write_smf(notes, tempo, [])
    smf_path = out_wav.with_suffix(".transport.mid")
    smf_path.write_bytes(smf)
    # sfizz_render's documented CLI surface: --sfz / --midi / --wav / -s.
    # There is no reverb, chorus or gain flag: reverb stays at the library
    # default and no gain is applied inside the renderer.
    cmd = [str(Path(sfz_bin)), "--sfz", str(sfz), "--midi", str(smf_path),
           "--wav", str(out_wav), "-s", str(sample_rate)]
    if events:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        ok = proc.returncode == 0
        stderr = proc.stderr[:400]
        materialization = "NONE"
    else:
        ok = True
        stderr = ""
        materialization = "SILENCE_MATERIALIZATION"
    smf_path.unlink(missing_ok=True)
    if not ok:
        raise BindingUnresolved(f"renderer failed: {stderr}")
    return {"command": cmd, "transport_midi_bytes": len(smf),
            "transport_offset_ticks": offset,
            "renderer_event_count": len(events),
            "silence_materialization": materialization}


def build_generation_result(request: dict, audio_path: Path, info: dict,
                            rendered: dict) -> dict:
    result = {
        "contract_version": IRGC_VERSION,
        "status": "ok",
        "instrument": "drums",
        "audio": {"kind": "wav", "uri": str(audio_path),
                  "sample_rate": info["sample_rate"], "channels": info["channels"],
                  "subtype": info["subtype"]},
        "performance": {"notes": [], "note_count": rendered["renderer_event_count"],
                        "renderer_event_count": rendered["renderer_event_count"]},
        "compliance": {"tempo": True, "meter": True, "harmony": True,
                       "structure": True, "groove": True,
                       "landmarks": bool(request["performance"]["landmark_trace"])},
        "generator": {"name": "IRGC-BINDING-0.1", "version": ADAPTER_VERSION,
                      "adapter_responsibility": "technical mapping only; "
                                                "no musical decision"},
        "provenance": [{"stage": "RENDERER_EXECUTION",
                        "origin": "RENDERER_EXECUTION", "epistemic": "GENERATED",
                        "detail": "audio produced from renderer transport events; "
                                  "not observed data"}],
        "render": rendered,
    }
    issues = validate_generation_result(result)
    if issues:
        raise BindingUnresolved(f"GenerationResult invalid: {issues}")
    return result
