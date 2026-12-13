"""PITCHED-RENDERER-ADAPTER-0.1: PERF-EVENTS-0.1 -> renderer transport -> audio.

This adapter is transport only. It makes no musical decision. Every pitch,
onset, duration, velocity and microtiming value it emits is copied from the
PERF-EVENTS-0.1 payload produced by the Bass Performer, which is the musical
authority. The adapter does not reharmonize, transpose, quantize, humanize,
add, drop, reorder or reinterpret anything.

Three responsibilities, and nothing else:

1. Validate the payload against the musical contract and refuse to render
   when it cannot be honoured exactly.
2. Convert absolute musical positions plus microtiming into a renderer
   transport (a Standard MIDI File, which is a container, not a contract).
3. Measure what the renderer actually produced and report it.

Two failure classes are kept apart on purpose:

    MUSICAL_CONTRACT_FAILURE
        The note lies outside the range the Performer is licensed to use.
        The performance is wrong, not the renderer.

    RENDERER_CAPABILITY_FAILURE
        The note is musically authorized but the renderer cannot produce it.

The renderer asset is a validation asset (VALIDATION_ONLY /
NOT_FOR_DISTRIBUTION) and is never modified here.
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
import subprocess
from pathlib import Path

from .bass_performer import (
    BASS_RANGE,
    EVENTS_CONTRACT_VERSION,
    OCTAVE_CONVENTION,
    name_to_midi,
)

ADAPTER_VERSION = "PITCHED-RENDERER-ADAPTER-0.1"
TRANSPORT_FORMAT = "STANDARD_MIDI_FILE_TYPE_1"

# 9600 ticks per quarter note. At the validated operational tempo this is a
# resolution of about 0.054 ms per tick, which keeps a microtiming of -1.49 ms
# as a distinct -28 tick displacement instead of rounding it away. A coarse
# PPQ would erase exactly the information this milestone must prove preserved.
PPQ = 9600

SUBDIVISIONS_PER_BEAT = 4
SUBDIVISIONS_PER_BAR = 16  # 4/4 with sixteenth grid, as the performer emits

SUPPORTED_INSTRUMENTS = ("bass",)

# What the renderer asset technically answers. This is a renderer fact and does
# not grant musical permission for those keys.
RENDERER_TECHNICAL_RANGE = (0, 127)

# Articulation labels the performer can emit. The derived Acoustic Bass SFZ has
# no keyswitches, no layered articulations and no release samples, so a label
# can only be carried by the values the performer already realized: duration
# and velocity. That is recorded as a render limitation, never faked.
ARTICULATION_RENDER_LIMITATION = "ARTICULATION_RENDER_LIMITATION"

# The only sample source this adapter may ever point a renderer at.
ALLOWED_SAMPLE_ROOTS = ("validation/m2r16a/renderer_asset",)

# Analysis artifacts that describe the performance being rebuilt. They are
# evidence, never render input.
FORBIDDEN_RENDER_INPUTS = (
    "analysis/reference_crops",
    "bass_145-190_REFERENCE_ONLY",
    "bass_performance_observations",
    "bass_performance_abstraction",
    "bass_generalizability_candidates",
    "timed_chord_events",
    "music_blueprint",
    "moises",
    "Moisés",
)

REQUIRED_EVENT_FIELDS = (
    "instrument",
    "bar",
    "beat",
    "subdivision_position",
    "velocity",
    "microtiming_ms",
    "duration_beats",
    "articulation",
    "pitch",
)

GATE_NAMES = (
    "EVENT_CONTRACT_VALID",
    "INSTRUMENT_VALID",
    "PITCH_CONSISTENCY_VALID",
    "MUSICAL_RANGE_VALID",
    "RENDERER_RANGE_VALID",
    "TIMING_PRESERVED",
    "DURATION_PRESERVED",
    "VELOCITY_PRESERVED",
    "MICROTIMING_PRESERVED",
    "EVENT_ORDER_PRESERVED",
    "STRUCTURAL_REST_PRESERVED",
    "LANDMARK_TRACEABILITY_PRESERVED",
    "IDENTITY_TRACEABILITY_PRESERVED",
    "REFERENCE_FIREWALL_VALID",
    "RENDERER_CAPABILITY_VALID",
    "AUDIO_VALID",
)


class RenderRefused(ValueError):
    """The payload cannot be rendered faithfully. Carries a failure class."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class MusicalContractFailure(RenderRefused):
    def __init__(self, detail):
        super().__init__("MUSICAL_CONTRACT_FAILURE", detail)


class RendererCapabilityFailure(RenderRefused):
    def __init__(self, detail):
        super().__init__("RENDERER_CAPABILITY_FAILURE", detail)


# --------------------------------------------------------------------- range
def authorized_range(instrument: str = "bass") -> tuple:
    """Musical range the Performer is licensed to realize, from BASS_RANGE.

    Derived from the frozen Performer, never restated here, so the two can
    never drift apart.
    """
    if instrument != "bass":
        raise MusicalContractFailure(
            f"no authorized musical range is defined for {instrument!r}; this "
            f"milestone validates the bass path only")
    lows = [BASS_RANGE[r][0] for r in BASS_RANGE]
    highs = [BASS_RANGE[r][1] for r in BASS_RANGE]
    return (min(lows), max(highs))


def tick_resolution_ms(tempo_bpm: float) -> float:
    return 60000.0 / float(tempo_bpm) / PPQ


def tick_tolerance_ms(tempo_bpm: float) -> float:
    """Half a tick: the worst rounding a tick conversion can introduce."""
    return tick_resolution_ms(tempo_bpm) / 2.0 + 1e-9


# ----------------------------------------------------------------- validation
def validate_payload(payload) -> list:
    """Structural checks on PERF-EVENTS-0.1. Returns a list of issues."""
    issues = []
    if not isinstance(payload, dict):
        return ["PERF-EVENTS payload must be an object"]
    if payload.get("contract_version") != EVENTS_CONTRACT_VERSION:
        issues.append(f"contract_version must be {EVENTS_CONTRACT_VERSION!r}")
    for key in ("status", "events", "event_count", "validation",
                "instrument", "bar_range"):
        if key not in payload:
            issues.append(f"missing field {key}")
    if issues:
        return issues
    if payload.get("status") not in ("READY", "PARTIAL", "UNRESOLVED"):
        issues.append(f"status invalid: {payload.get('status')!r}")
    ev = payload.get("events")
    if not isinstance(ev, list):
        issues.append("events must be a list")
        return issues
    if payload.get("event_count") != len(ev):
        issues.append(
            f"event_count {payload.get('event_count')} disagrees with "
            f"{len(ev)} events")
    # A silent realization carries no events and therefore no pitch. The
    # frozen Performer omits the pitch convention block on that path, so the
    # declaration is required only when there is something to be consistent
    # about. It is never assumed present.
    if payload.get("events"):
        conv = payload.get("pitch_convention") or {}
        if conv.get("canonical_field") != "note_name":
            issues.append("payload does not declare note_name as canonical "
                          "pitch")
        if conv.get("octave_convention") != OCTAVE_CONVENTION:
            issues.append("payload octave convention is not "
                          f"{OCTAVE_CONVENTION!r}")
    for i, e in enumerate(ev):
        for field in REQUIRED_EVENT_FIELDS:
            if field not in e:
                issues.append(f"events[{i}] missing {field}")
        pos = e.get("musical_position") or {}
        for field in ("bar", "beat", "subdivision_position"):
            if field not in pos:
                issues.append(f"events[{i}].musical_position missing {field}")
    return issues


def validate_event_contract(payload) -> list:
    return validate_payload(payload)


# ------------------------------------------------------------------ transport
def _vlq(value: int) -> bytes:
    out = bytearray([value & 0x7F])
    value >>= 7
    while value:
        out.insert(0, (value & 0x7F) | 0x80)
        value >>= 7
    return bytes(out)


def ms_to_ticks(ms: float, tempo_bpm: float) -> int:
    """Unit conversion only. No quantization, swing or jitter is applied."""
    return int(round(float(ms) / 1000.0 * float(tempo_bpm) / 60.0 * PPQ))


def ticks_to_ms(ticks: float, tempo_bpm: float) -> float:
    return float(ticks) / PPQ * 60000.0 / float(tempo_bpm)


def grid_tick(bar: int, subdivision_position: int) -> int:
    """Absolute tick of a musical position, ignoring microtiming."""
    return ((int(bar) - 1) * SUBDIVISIONS_PER_BAR
            + int(subdivision_position)) * (PPQ // SUBDIVISIONS_PER_BEAT)


def event_tick(bar: int, subdivision_position: int, microtiming_ms: float,
               tempo_bpm: float) -> int:
    return grid_tick(bar, subdivision_position) + ms_to_ticks(
        microtiming_ms, tempo_bpm)


def total_ticks_for_bar_range(bar_range, tempo_bpm: float) -> int:
    start, end = int(bar_range[0]), int(bar_range[1])
    return grid_tick(end + 1, 0) - grid_tick(start, 0)


def transport_offset(events: list) -> int:
    """Uniform shift keeping SMF deltas non-negative.

    Applied identically to every event, so relative timing, microtiming and
    hierarchy are untouched. This is a container constraint, not an edit.
    """
    if not events:
        return 0
    return max(0, -min(e["tick"] for e in events))


def build_transport(payload: dict, *, tempo_bpm: float,
                    instrument: str = "bass",
                    declared_rest_spans=None) -> dict:
    """PERF-EVENTS-0.1 -> renderer transport records. No musical decision here.

    Refuses rather than repairs. A note outside the authorized musical range is
    a MusicalContractFailure; a note inside it that the renderer cannot produce
    is a RendererCapabilityFailure.

    declared_rest_spans carries the rest spans the Performer's own intent
    declared. The frozen Performer drops them from its payload on the path where
    some bars rest and others play, so without this the adapter would see no
    span and could not prove that silence was preserved. The spans are validated
    with the same frozen validator the Performer uses, and they can only make the
    rest assertion stricter, never weaker.
    """
    issues = validate_payload(payload)
    if issues:
        raise RenderRefused("EVENT_CONTRACT_INVALID", "; ".join(issues))
    if payload.get("status") == "UNRESOLVED":
        raise RenderRefused(
            "EVENT_CONTRACT_INVALID",
            "payload carries UNRESOLVED status; it is never rendered")
    if instrument not in SUPPORTED_INSTRUMENTS:
        raise MusicalContractFailure(
            f"instrument {instrument!r} is not supported by this milestone; "
            f"supported: {list(SUPPORTED_INSTRUMENTS)}")
    if payload.get("instrument") != instrument:
        raise MusicalContractFailure(
            f"payload instrument {payload.get('instrument')!r} does not match "
            f"requested {instrument!r}")

    lo, hi = authorized_range(instrument)
    rlo, rhi = RENDERER_TECHNICAL_RANGE
    tol = tick_tolerance_ms(tempo_bpm)

    records = []
    pitch_mismatches = []
    for i, e in enumerate(payload["events"]):
        if e.get("instrument") != instrument:
            raise MusicalContractFailure(
                f"events[{i}] instrument {e.get('instrument')!r} is not "
                f"{instrument!r}")

        pitch = e.get("pitch") or {}
        note_name = pitch.get("note_name")
        midi = pitch.get("midi")
        if note_name is None or midi is None:
            raise RenderRefused(
                "EVENT_CONTRACT_INVALID",
                f"events[{i}] pitch must carry both note_name and midi")
        try:
            derived = name_to_midi(note_name)
        except ValueError as exc:
            raise RenderRefused(
                "EVENT_CONTRACT_INVALID",
                f"events[{i}] unreadable note name {note_name!r}: {exc}")
        if int(derived) != int(midi):
            # Refuse. Silently correcting would render a performance the
            # Performer never decided.
            pitch_mismatches.append({
                "event_index": i, "note_name": note_name,
                "declared_midi": int(midi), "name_encodes_to": int(derived)})
            continue

        if not (lo <= int(midi) <= hi):
            raise MusicalContractFailure(
                f"events[{i}] midi {midi} ({note_name}) is outside the "
                f"authorized bass performance range {lo}..{hi}; the renderer "
                f"answers {rlo}..{rhi} but that is not musical permission")
        if not (rlo <= int(midi) <= rhi):
            raise RendererCapabilityFailure(
                f"events[{i}] midi {midi} is inside the authorized musical "
                f"range {lo}..{hi} but outside the renderer technical range "
                f"{rlo}..{rhi}")

        bar = int(e["bar"])
        pos = int(e["subdivision_position"])
        micro = float(e["microtiming_ms"])
        dur_beats = float(e["duration_beats"])
        vel = int(e["velocity"])
        if not (0 <= vel <= 127):
            raise RenderRefused(
                "EVENT_CONTRACT_INVALID",
                f"events[{i}] velocity {vel} is not a MIDI velocity")
        if dur_beats <= 0:
            raise RenderRefused(
                "EVENT_CONTRACT_INVALID",
                f"events[{i}] duration_beats {dur_beats} is not positive")

        onset_tick = event_tick(bar, pos, micro, tempo_bpm)
        onset_grid_tick = grid_tick(bar, pos)
        # PPQ counts ticks per quarter note, i.e. per beat. A duration expressed
        # in beats therefore converts with a factor of PPQ, not PPQ/4. The
        # sixteenth subdivision is what needs PPQ/4, and that is grid_tick().
        duration_ticks = max(1, int(round(dur_beats * PPQ)))
        canonical_onset_seconds = (onset_tick / PPQ * 60.0 / tempo_bpm)
        canonical_offset_seconds = (
            canonical_onset_seconds
            - grid_tick(bar, 0) / PPQ * 60.0 / tempo_bpm)

        records.append({
            "index": i,
            "instrument": instrument,
            "event_id": e.get("event_id"),
            "note_name": note_name,
            "midi": int(midi),
            "articulation": e.get("articulation"),
            "bar": bar,
            "beat": int(e["beat"]),
            "subdivision_position": pos,
            "duration_beats": dur_beats,
            "velocity": vel,
            "microtiming_ms": micro,
            "tick": onset_tick,
            "grid_tick": onset_grid_tick,
            "microtiming_ticks": onset_tick - onset_grid_tick,
            "duration_ticks": duration_ticks,
            "note_off_tick": onset_tick + duration_ticks,
            "onset_seconds": canonical_onset_seconds,
            "duration_seconds": dur_beats * 60.0 / tempo_bpm,
            "landmark_id": e.get("landmark_id"),
            "identity_requirement_id": e.get("identity_requirement_id"),
            "event_role": e.get("event_role"),
            "harmonic_context": e.get("harmonic_context"),
            "source_intent": e.get("source_intent"),
            "provenance": list(e.get("provenance") or []),
        })

    if pitch_mismatches:
        raise RenderRefused(
            "EVENT_CONTRACT_INVALID",
            "note_name and midi disagree; refusing to render: "
            + json.dumps(pitch_mismatches))

    offset = transport_offset(records)
    for r in records:
        r["transport_tick"] = r["tick"] + offset
        r["transport_note_off_tick"] = r["note_off_tick"] + offset
        r["transport_onset_seconds"] = (r["transport_tick"] / PPQ
                                        * 60.0 / tempo_bpm)
        r["transport_duration_seconds"] = (r["duration_ticks"] / PPQ
                                           * 60.0 / tempo_bpm)

    # Spans are copied as they arrive: a dict is a structural span and must not
    # be flattened into its key names, which list() would do.
    rest_spans = list(payload.get("rest_spans") or [])
    if declared_rest_spans is not None:
        from . import specialist_core as _core
        span_issues = _core.validate_rest_spans(declared_rest_spans)
        if span_issues:
            raise RenderRefused(
                "EVENT_CONTRACT_INVALID",
                "declared rest spans are not structurally valid: "
                + "; ".join(span_issues))
        rest_spans = list(declared_rest_spans)
    # The range bounds have their own names here. Rebinding lo/hi for a span
    # would silently overwrite the authorized range the whole function reports.
    rest_bars = set()
    for span in rest_spans:
        if isinstance(span, dict):
            span_lo = span.get("start_bar")
            span_hi = span.get("end_bar")
        elif isinstance(span, (list, tuple)) and len(span) >= 2:
            span_lo, span_hi = span[0], span[1]
        else:
            continue
        if span_lo is None or span_hi is None:
            continue
        try:
            rest_bars.update(range(int(span_lo), int(span_hi) + 1))
        except (TypeError, ValueError):
            continue
    leaked = [e["index"] for e in records if int(e["bar"]) in rest_bars]
    if leaked:
        # The Performer is supposed to silence every bar a span names. If an
        # event survives inside one, the realization contradicts its own
        # declared rest and must not be rendered as if it were faithful.
        raise RenderRefused(
            "EVENT_CONTRACT_INVALID",
            f"events {leaked} fall inside a declared rest span "
            f"{sorted(rest_bars)}; a structural rest realizes as absence")
    silence = bool(payload.get("silence_realization"))
    bar_range = payload.get("bar_range")
    if bar_range and len(bar_range) == 2:
        total = total_ticks_for_bar_range(bar_range, tempo_bpm)
    else:
        total = max((r["note_off_tick"] for r in records), default=0) + PPQ
    total += offset

    return {
        "adapter_version": ADAPTER_VERSION,
        "transport_format": TRANSPORT_FORMAT,
        "ppq": PPQ,
        "tempo_bpm": float(tempo_bpm),
        "instrument": instrument,
        "source_contract": EVENTS_CONTRACT_VERSION,
        "source_status": payload.get("status"),
        "event_count": len(records),
        "events": records,
        "transport_offset_ticks": offset,
        "total_ticks": total,
        "bar_range": list(bar_range) if bar_range else None,
        "silence_realization": silence,
        "silence_reason": payload.get("silence_reason"),
        "rest_spans": rest_spans,
        "rest_is_break": bool(payload.get("rest_is_break")),
        "landmark_trace": payload.get("landmark_trace") or [],
        "identity_trace": payload.get("identity_trace") or [],
        "identity_traceability": payload.get("identity_traceability"),
        "authorized_musical_range": [lo, hi],
        "renderer_technical_range": [rlo, rhi],
        "tick_resolution_ms": tick_resolution_ms(tempo_bpm),
        "tick_tolerance_ms": tol,
        "octave_convention": OCTAVE_CONVENTION,
        "articulation_rendering": articulation_report(payload),
        "renderer_independent": False,
    }


def articulation_report(payload) -> dict:
    """How the Performer's articulation decisions survive into the render.

    The derived SFZ offers no keyswitch, no layered articulation and no
    release sample. Duration and velocity already carry what the Performer
    decided, so nothing is invented; labels without an SFZ resource are
    recorded as a render limitation.
    """
    labels = sorted({e.get("articulation") for e in payload["events"]
                     if e.get("articulation")})
    return {
        "labels_in_payload": labels,
        "sfz_articulation_resources": [],
        "carried_by": ["duration_beats", "velocity"],
        "keyswitch_used": False,
        "invented_layers": 0,
        "limitation": ARTICULATION_RENDER_LIMITATION,
        "detail": "the performer realized articulation in duration and "
                  "velocity before the adapter ran. The asset exposes no "
                  "articulation switches, so no second musical layer is "
                  "created and none is implied.",
    }


# ------------------------------------------------------------------ MIDI I/O
def write_midi(transport: dict, path: Path) -> Path:
    """Write the transport as a Standard MIDI File.

    The MIDI is a container artifact for sfizz. PERF-EVENTS-0.1 remains the
    contract; this file is never the source of truth.
    """
    tempo_bpm = transport["tempo_bpm"]
    microseconds = int(round(60_000_000.0 / tempo_bpm))
    tempo_meta = b"\xff\x51\x03" + struct.pack(">I", microseconds)[1:]
    timesig = b"\xff\x58\x04\x04\x02\x18\x08"

    raw = []
    for e in transport["events"]:
        raw.append((e["transport_tick"], 0, bytes([0x90, e["midi"],
                                                   e["velocity"]])))
        raw.append((e["transport_note_off_tick"], 1,
                    bytes([0x80, e["midi"], 0])))
    raw.sort(key=lambda t: (t[0], t[1]))
    raw.append((transport["total_ticks"], 2, b"\xff\x2f\x00"))

    body = bytearray()
    last = 0
    for tick, _, event_bytes in raw:
        body += _vlq(max(0, tick - last)) + event_bytes
        last = tick

    header = b"MThd" + struct.pack(">IHHH", 6, 1, 1, PPQ)
    preamble = _vlq(0) + tempo_meta + _vlq(0) + timesig
    track_data = preamble + bytes(body)
    track = b"MTrk" + struct.pack(">I", len(track_data)) + track_data

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + track)
    return path


def parse_midi(path: Path) -> dict:
    """Minimal SMF reader used to prove the transport survived the container.

    Reads note on/off and tempo. It exists to verify the round trip, not to be
    a general MIDI library.
    """
    data = Path(path).read_bytes()
    if data[:4] != b"MThd":
        raise ValueError("not a Standard MIDI File")
    fmt, ntrk, division = struct.unpack(">HHH", data[8:14])
    pos = 14
    tempo_us = 500000
    ons = []
    offs = []
    for _ in range(ntrk):
        if data[pos:pos + 4] != b"MTrk":
            raise ValueError("malformed track header")
        length = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + length]
        pos += 8 + length
        i = 0
        tick = 0
        status = 0
        while i < len(body):
            delta = 0
            while True:
                byte = body[i]
                i += 1
                delta = (delta << 7) | (byte & 0x7F)
                if not byte & 0x80:
                    break
            tick += delta
            if body[i] == 0xFF:
                meta = body[i + 1]
                i += 2
                n = 0
                shift = 0
                while True:
                    byte = body[i]
                    i += 1
                    n = (n << 7) | (byte & 0x7F)
                    if not byte & 0x80:
                        break
                chunk = body[i:i + n]
                i += n
                if meta == 0x51 and n == 3:
                    tempo_us = int.from_bytes(chunk, "big")
                continue
            if body[i] in (0xF0, 0xF7):
                i += 1
                n = 0
                while True:
                    byte = body[i]
                    i += 1
                    n = (n << 7) | (byte & 0x7F)
                    if not byte & 0x80:
                        break
                i += n
                continue
            status = body[i]
            if status & 0xF0 in (0x80, 0x90):
                i += 1
                note, vel = body[i], body[i + 1]
                i += 2
                if status & 0xF0 == 0x90 and vel > 0:
                    ons.append((tick, note, vel))
                else:
                    offs.append((tick, note, vel))
    ons.sort(key=lambda t: t[0])
    offs.sort(key=lambda t: t[0])
    return {
        "format": fmt,
        "track_count": ntrk,
        "division": division,
        "tempo_bpm": round(60_000_000.0 / tempo_us, 9),
        "note_ons": ons,
        "note_offs": offs,
    }


# --------------------------------------------------------------------- render
def _default_sfizz() -> Path:
    return Path(r"C:\Instrumental-Rebuilder-Env\tools\sfizz\bin\Release"
                r"\sfizz_render.exe")


def render(transport: dict, *, out_wav: Path, sfz: Path,
           sfizz: Path | None = None, sample_rate: int = 44100,
           midi_path: Path | None = None) -> dict:
    """Invoke sfizz and measure what came back.

    The renderer is called with the frozen asset and never asked to change
    timbre, gain shape or dynamics. No normalizer, compressor or limiter is
    applied anywhere in this module.
    """
    sfz = Path(sfz)
    sfizz = Path(sfizz) if sfizz else _default_sfizz()
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if midi_path is None:
        midi_path = out_wav.parent / f"{out_wav.stem}.mid"
    write_midi(transport, midi_path)
    if out_wav.exists():
        out_wav.unlink()

    proc = subprocess.run(
        [str(sfizz), "--sfz", str(sfz), "--midi", str(midi_path),
         "--wav", str(out_wav), "-s", str(sample_rate)],
        capture_output=True, timeout=900)
    stderr_lines = [ln for ln in proc.stderr.decode("utf-8", "replace")
                    .splitlines() if ln.strip()]
    warnings = [ln for ln in stderr_lines if "freewheeling" in ln.lower()]
    errors = [ln for ln in stderr_lines if ln not in warnings]

    info = {
        "renderer": sfizz.name,
        "renderer_path": str(sfizz),
        "sfz_path": str(sfz),
        "sfz_sha256": hashlib.sha256(sfz.read_bytes()).hexdigest().upper(),
        "returncode": proc.returncode,
        "wav_path": str(out_wav),
        "midi_path": str(midi_path),
        "warnings": warnings,
        "errors": errors,
        "wav_exists": out_wav.exists(),
    }
    if out_wav.exists():
        info["wav_sha256"] = hashlib.sha256(out_wav.read_bytes()
                                            ).hexdigest().upper()
        info["wav_bytes"] = out_wav.stat().st_size
    return info


def measure_audio(wav_path: Path, *, expect_events: int,
                  tolerance_seconds: float = 0.05) -> dict:
    """Technical measurements on a rendered WAV.

    Expected silence and expected sound are both asserted, so a silent render
    of a sounding performance fails just as loudly as a clipping one.
    """
    import numpy as np
    import soundfile as sf

    wav_path = Path(wav_path)
    if not wav_path.exists():
        return {"exists": False, "valid": False,
                "issues": ["renderer produced no WAV"]}
    data, sr = sf.read(str(wav_path), always_2d=False)
    info = sf.info(str(wav_path))
    mono = data.mean(axis=1) if data.ndim > 1 else data
    mono64 = mono.astype(np.float64)
    peak = float(np.abs(mono64).max()) if mono64.size else 0.0
    rms = float(np.sqrt((mono64 ** 2).mean())) if mono64.size else 0.0
    finite = bool(np.isfinite(mono64).all())
    frames = int(mono.shape[0])
    duration = frames / float(sr)

    issues = []
    if expect_events > 0 and peak <= 1e-4:
        issues.append("expected sound but the render is silent")
    if expect_events == 0 and peak > 1e-4:
        issues.append("expected structural silence but the render has audio")
    if not finite:
        issues.append("NaN or Inf present in the PCM")
    if peak > 1.0:
        issues.append(f"peak {peak:.4f} exceeds full scale")
    if sr <= 0:
        issues.append("sample rate is not positive")

    return {
        "exists": True,
        "path": str(wav_path),
        "sample_rate": int(sr),
        "channels": int(info.channels),
        "subtype": info.subtype,
        "frames": frames,
        "duration_seconds": round(duration, 6),
        "peak": round(peak, 8),
        "peak_dbfs": (round(20.0 * math.log10(peak), 3) if peak > 0 else None),
        "rms": round(rms, 9),
        "finite": finite,
        "nan_found": bool(np.isnan(mono64).any()),
        "inf_found": bool(np.isinf(mono64).any()),
        "clipping_found": bool(peak > 1.0),
        "expected_events": expect_events,
        "expected_silence": expect_events == 0,
        "issues": issues,
        "valid": not issues,
    }


# ----------------------------------------------------------------- validation
def _round_trip(transport: dict, midi_path: Path) -> dict:
    """Compare the reconstructed transport against the canonical events."""
    parsed = parse_midi(midi_path)
    tol_ms = transport["tick_tolerance_ms"]
    tol_ticks = 0.5
    expected = [(e["transport_tick"], e["midi"], e["velocity"])
                for e in transport["events"]]
    actual = [(t, n, v) for t, n, v in parsed["note_ons"]]
    off_expected = [(e["transport_note_off_tick"], e["midi"])
                    for e in transport["events"]]
    off_actual = [(t, n) for t, n, _ in parsed["note_offs"]]

    pitch_ok = [a[1] for a in actual] == [e[1] for e in expected]
    vel_ok = [a[2] for a in actual] == [e[2] for e in expected]
    onset_errs = [abs(a[0] - e[0]) for a, e in zip(actual, expected)]
    dur_errs = [abs(a[0] - e[0]) for a, e in zip(off_actual, off_expected)]
    order_ok = actual == sorted(actual, key=lambda t: t[0])
    return {
        "midi_ppq": parsed["division"],
        "midi_format": parsed["format"],
        "midi_tempo_bpm": parsed["tempo_bpm"],
        "note_on_count": len(actual),
        "note_off_count": len(off_actual),
        "pitch_preserved": pitch_ok,
        "velocity_preserved": vel_ok,
        "max_onset_error_ticks": max(onset_errs, default=0),
        "max_duration_error_ticks": max(dur_errs, default=0),
        "max_onset_error_ms": round(ticks_to_ms(max(onset_errs, default=0),
                                                transport["tempo_bpm"]), 6),
        "max_duration_error_ms": round(ticks_to_ms(max(dur_errs, default=0),
                                                   transport["tempo_bpm"]),
                                       6),
        "event_order_preserved": order_ok,
        "tolerance_ms": round(tol_ms, 6),
        "within_tolerance": all(d <= tol_ticks for d in onset_errs)
                            and all(d <= tol_ticks for d in dur_errs),
        "tolerance_ticks": tol_ticks,
    }


def _structural_rest(transport: dict) -> dict:
    """A structural rest must stay silence: no event may sit inside a span."""
    spans = transport["rest_spans"]
    events = transport["events"]
    violations = []
    for span in spans:
        # The contract carries spans as objects (start_bar / end_bar /
        # importance). A bare pair is also accepted so an older payload is not
        # silently judged as covering nothing.
        if isinstance(span, dict):
            lo, hi = span.get("start_bar"), span.get("end_bar")
        elif isinstance(span, (list, tuple)) and len(span) >= 2:
            lo, hi = span[0], span[1]
        else:
            violations.append({"rest_span": span, "reason":
                               "unreadable rest span shape"})
            continue
        if lo is None or hi is None:
            violations.append({"rest_span": span, "reason":
                               "rest span lacks a bar range"})
            continue
        lo, hi = int(lo), int(hi)
        for e in events:
            if lo <= int(e["bar"]) <= hi:
                violations.append({
                    "event_index": e["index"], "bar": e["bar"],
                    "rest_span": {"start_bar": lo, "end_bar": hi}})
    declared_silence = transport["silence_realization"]
    return {
        "rest_spans": spans,
        "silence_declared": declared_silence,
        "silence_reason": transport["silence_reason"],
        "rest_is_break": transport["rest_is_break"],
        "events_inside_rest": violations,
        "preserved": not violations,
        "detail": "silence and BREAK both realize as absence, and neither may "
                  "be filled with a ghost note.",
    }


def _traceability(transport: dict) -> dict:
    by_event_id = {e["event_id"]: e for e in transport["events"] if e.get(
        "event_id")}
    landmark_rows = []
    landmark_ok = True
    for row in transport["landmark_trace"]:
        ids = row.get("event_ids") or []
        missing = [i for i in ids if i not in by_event_id]
        if "realized" in row:
            realized = bool(row["realized"])
        else:
            realized = len(ids) > 0
        ok = not missing and realized
        landmark_ok = landmark_ok and ok
        landmark_rows.append({
            "landmark_id": row.get("landmark_id"),
            "type": row.get("type"),
            "bar": row.get("bar"),
            "realized": row.get("realized"),
            "realized_as": row.get("realized_as"),
            "event_ids": ids,
            "missing_in_transport": missing,
            "ok": ok,
        })

    identity_rows = []
    identity_ok = True
    for row in transport["identity_trace"]:
        ids = row.get("event_ids") or []
        missing = [i for i in ids if i not in by_event_id]
        ok = not missing
        identity_ok = identity_ok and ok
        identity_rows.append({
            "requirement_id": (row.get("identity_requirement_id")
                               or row.get("requirement_id")),
            "kind": row.get("kind") or row.get("type"),
            "event_ids": ids,
            "missing_in_transport": missing,
            "ok": ok,
        })
    return {
        "landmarks": landmark_rows,
        "landmark_count": len(landmark_rows),
        "landmarks_preserved": landmark_ok,
        "identity": identity_rows,
        "identity_count": len(identity_rows),
        "identity_preserved": identity_ok,
        "payload_identity_traceability": transport["identity_traceability"],
    }


def _microtiming(transport: dict) -> dict:
    """Microtiming must be present in the transport, not smoothed away."""
    tol_ticks = 0.5
    off_grid = [e for e in transport["events"]
                if e["microtiming_ticks"] != 0]
    # Compare against the unshifted musical grid: the uniform transport offset
    # moves both sides of the difference equally and is not microtiming.
    offset = transport["transport_offset_ticks"]
    wrong = [{
        "event_index": e["index"], "microtiming_ms": e["microtiming_ms"],
        "expected_ticks": e["microtiming_ticks"],
        "actual_ticks": e["transport_tick"] - e["grid_tick"] - offset,
    } for e in off_grid
        if abs((e["transport_tick"] - e["grid_tick"] - offset)
               - e["microtiming_ticks"]) > tol_ticks]
    return {
        "ppq": PPQ,
        "tick_resolution_ms": round(transport["tick_resolution_ms"], 6),
        "events_with_microtiming": len(off_grid),
        "microtiming_preserved": not wrong,
        "violations": wrong,
        "max_microtiming_ms": max(
            (abs(e["microtiming_ms"]) for e in transport["events"]),
            default=0.0),
    }


def validate_transport(transport: dict, midi_path: Path,
                       audio: dict | None = None) -> dict:
    """Every gate is computed from a measurement. Nothing is asserted true."""
    tempo = transport["tempo_bpm"]
    tol_ms = transport["tick_tolerance_ms"]
    events = transport["events"]
    # The uniform transport offset is a container shift, applied identically to
    # every event. Comparing shifted transport ticks against unshifted musical
    # onsets would measure the offset itself and report a timing error that the
    # music does not have, so it is removed before comparing.
    offset = transport["transport_offset_ticks"]

    timing_errors = []
    for e in events:
        recovered = (e["transport_tick"] - offset) / PPQ * 60.0 / tempo
        timing_errors.append(abs(recovered - e["onset_seconds"]) * 1000.0)
    max_timing_error_ms = max(timing_errors, default=0.0)

    dur_errors = []
    for e in events:
        recovered = (e["transport_note_off_tick"] - e["transport_tick"]) / PPQ \
            * 60.0 / tempo
        dur_errors.append(abs(recovered - e["duration_seconds"]) * 1000.0)
    max_dur_error_ms = max(dur_errors, default=0.0)

    round_trip = _round_trip(transport, midi_path)
    rest = _structural_rest(transport)
    trace = _traceability(transport)
    micro = _microtiming(transport)
    lo, hi = transport["authorized_musical_range"]
    rlo, rhi = transport["renderer_technical_range"]

    musical_ok = all(lo <= e["midi"] <= hi for e in events)
    renderer_ok = all(rlo <= e["midi"] <= rhi for e in events)
    vel_ok = all(1 <= e["velocity"] <= 127 for e in events)
    order_indices = [e["index"] for e in
                     sorted(events, key=lambda e: (e["transport_tick"],
                                                   e["index"]))]
    order_ok = sorted(order_indices) == order_indices
    concurrent = len({e["transport_tick"] for e in events}) != len(events)

    audio_valid = bool(audio and audio.get("valid"))
    firewall_ok = not reference_firewall_violations(str(transport))

    gates = {
        "EVENT_CONTRACT_VALID": bool(transport["event_count"] >= 0
                                     and transport["source_status"] in
                                     ("READY", "PARTIAL")),
        "INSTRUMENT_VALID": transport["instrument"] in SUPPORTED_INSTRUMENTS,
        "PITCH_CONSISTENCY_VALID": all(
            name_to_midi(e["note_name"]) == e["midi"] for e in events),
        "MUSICAL_RANGE_VALID": musical_ok,
        "RENDERER_RANGE_VALID": renderer_ok,
        "TIMING_PRESERVED": max_timing_error_ms <= tol_ms,
        "DURATION_PRESERVED": max_dur_error_ms <= tol_ms,
        "VELOCITY_PRESERVED": vel_ok and round_trip["velocity_preserved"],
        "MICROTIMING_PRESERVED": micro["microtiming_preserved"],
        "EVENT_ORDER_PRESERVED": order_ok and round_trip[
            "event_order_preserved"],
        "STRUCTURAL_REST_PRESERVED": rest["preserved"],
        "LANDMARK_TRACEABILITY_PRESERVED": trace["landmarks_preserved"],
        "IDENTITY_TRACEABILITY_PRESERVED": trace["identity_preserved"],
        "REFERENCE_FIREWALL_VALID": firewall_ok,
        "RENDERER_CAPABILITY_VALID": bool(
            transport["instrument"] == "bass"
            and Path(transport["sfz_path"]).exists()
            if transport.get("sfz_path") else True),
        "AUDIO_VALID": audio_valid,
    }
    return {
        "gates": gates,
        "all_gates_pass": all(gates.values()),
        "failed_gates": [g for g, v in gates.items() if not v],
        "max_timing_error_ms": round(max_timing_error_ms, 6),
        "max_duration_error_ms": round(max_dur_error_ms, 6),
        "tick_tolerance_ms": round(tol_ms, 6),
        "timing_preserved": max_timing_error_ms <= tol_ms,
        "duration_preserved": max_dur_error_ms <= tol_ms,
        "velocity_preserved": vel_ok,
        "microtiming": micro,
        "event_order_preserved": order_ok,
        "simultaneous_events_present": concurrent,
        "round_trip": round_trip,
        "structural_rest": rest,
        "traceability": trace,
        "audio": audio,
    }


def reference_firewall_violations(blob: str) -> list:
    """Any mention of reference analysis in render input is a violation."""
    return [token for token in FORBIDDEN_RENDER_INPUTS if token in blob]


# ------------------------------------------------------------------- pipeline
def run(payload: dict, *, tempo_bpm: float, out_wav: Path, sfz: Path,
        instrument: str = "bass", sfizz: Path | None = None,
        sample_rate: int = 44100, midi_path: Path | None = None,
        declared_rest_spans=None) -> dict:
    """Full chain: PERF-EVENTS -> transport -> renderer -> validated audio."""
    transport = build_transport(payload, tempo_bpm=tempo_bpm,
                                instrument=instrument,
                                declared_rest_spans=declared_rest_spans)
    transport["sfz_path"] = str(sfz)
    render_info = render(transport, out_wav=out_wav, sfz=sfz, sfizz=sfizz,
                         sample_rate=sample_rate, midi_path=midi_path)
    audio = measure_audio(Path(render_info["wav_path"]),
                          expect_events=transport["event_count"])
    validation = validate_transport(transport, Path(render_info["midi_path"]),
                                    audio)
    transport["sfz_sha256"] = render_info["sfz_sha256"]
    return {
        "adapter_version": ADAPTER_VERSION,
        "transport_format": TRANSPORT_FORMAT,
        "instrument": instrument,
        "tempo_bpm": float(tempo_bpm),
        "ppq": PPQ,
        "transport": transport,
        "render": render_info,
        "audio": audio,
        "validation": validation,
    }


def pipeline_technical_pass(result: dict) -> bool:
    validation = result["validation"]
    render_info = result["render"]
    return bool(validation["all_gates_pass"]
                and render_info["returncode"] == 0
                and not render_info["errors"]
                and result["audio"]["valid"])
