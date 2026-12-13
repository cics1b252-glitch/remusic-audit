"""SCORE-PLAYBACK-0.1: intermediate contract for deterministic playback.

Converts a SCORE-0.1 document into a SCORE-PLAYBACK-0.1 representation that
preserves every bit of musical information and uncertainty from the source,
without inventing interpretation parameters.

This module makes NO musical decisions. It does not:
  - infer velocity, articulation or microtiming (absent from SCORE)
  - convert confidence into velocity
  - invent offsets for percussive attacks
  - resolve octave ambiguities
  - detect rearticulations
  - add or drop any event

PERF-EVENTS-0.1 (performer output) requires velocity/articulation/microtiming
and uses a 16-subdivision grid. SCORE-0.1 is a notation document with exact
480-division positions and no performance expression. SCORE-PLAYBACK-0.1 sits
between them: it is the faithful, lossless projection of SCORE into a form a
playback engine can schedule, deferring all performer decisions to later.
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from .score_time import ScoreClock, DIVISIONS_PER_QUARTER

PLAYBACK_CONTRACT_VERSION = "SCORE-PLAYBACK-0.1"
SOURCE_CONTRACT_VERSION = "SCORE-0.1"


# --------------------------------------------------------------------------- #
# Contract documentation (single source of truth)
# --------------------------------------------------------------------------- #
CONTRACT_SPEC = """
SCORE-PLAYBACK-0.1
====================

An intermediate, lossless projection of SCORE-0.1 for deterministic playback.

Top-level fields
----------------
contract_version      "SCORE-PLAYBACK-0.1"
source_schema_version "SCORE-0.1"
score_sha256          SHA-256 of the source SCORE file (hex, lowercase)
divisions_per_quarter 480
event_count           integer, equals the number of source events
tracks[]              one per (part_id, voice_id) pair present in SCORE

Track fields
------------
part_id               SCORE part identifier
voice_id              SCORE voice identifier
instrument            SCORE part.instrument
family                SCORE part.family
role                  SCORE voice.role
events[]              every SCORE event for this (part, voice), source order

Event fields
------------
event_id              SCORE event_id
part_id               source part
voice_id              source voice
kind                  "NOTE" | "PERCUSSION" | "REST"
absolute_divisions    integer, position from bar 1 beat 1 in divisions
position              { bar, divisions } — original SCORE position, preserved
duration:
  known               boolean
  basis               SCORE duration.basis
  notated_divisions   integer, present when known
  unknown_reason      string, present when unknown
pitch                 { step, octave, alter, midi } — NOTE events only
percussion_role       SCORE percussion_role — PERCUSSION events only
tie_start             boolean (SCORE field, preserved when present)
tie_stop              boolean (SCORE field, preserved when present)
source_evidence       the complete SCORE evidence object, verbatim

Absence policy
--------------
velocity, articulation and microtiming are NOT present. They do not exist in
SCORE and must not be invented here.

source_evidence is carried verbatim so confidence, alternatives, provenance and
all other epistemic information remain available to the playback engine and to
any future performer adapter.
"""


# --------------------------------------------------------------------------- #
# Conversion
# --------------------------------------------------------------------------- #
def _identity(part: dict, voice: dict, event: dict) -> list:
    return [part["part_id"], voice["voice_id"], event["event_id"]]


def _position(event: dict) -> dict:
    pos = event["position"]
    return {"bar": int(pos["bar"]), "divisions": int(pos["divisions"])}


def _duration(event: dict) -> dict:
    dur = event.get("duration") or {}
    basis = dur.get("basis")
    notated = dur.get("notated_divisions")
    known = (notated is not None
             and basis not in ("OBSERVED_UNKNOWN", "EXPORT_FILL"))
    out = {"known": known, "basis": basis}
    if known:
        out["notated_divisions"] = int(notated)
    elif dur.get("unknown_reason"):
        out["unknown_reason"] = dur["unknown_reason"]
    return out


def _pitch(event: dict) -> dict | None:
    pitch = event.get("pitch")
    if pitch is None:
        return None
    return {
        "step": pitch["step"],
        "octave": int(pitch["octave"]),
        "alter": int(pitch.get("alter", 0)),
        "midi": int(pitch["midi"]),
    }


def _source_fields(event: dict) -> dict:
    """Carry the remaining source fields verbatim so the projection is
    genuinely lossless: reference_time, rest_reason, intensities,
    export_fill_divisions, duration_proxy, display_*, and the exact
    rational duration.observed_divisions texts.

    A field whose source value is None is treated as absent and is not
    carried, so an absent field never appears as an explicit null in the
    playback event.
    """
    out = {}
    if "reference_time" in event:
        out["reference_time"] = copy.deepcopy(event["reference_time"])
    if "rest_reason" in event:
        out["rest_reason"] = event["rest_reason"]
    if "observed_intensity" in event:
        out["observed_intensity"] = event["observed_intensity"]
    if "intensity_note" in event:
        out["intensity_note"] = event["intensity_note"]
    if "export_fill_divisions" in event:
        out["export_fill_divisions"] = event["export_fill_divisions"]
    if "duration_proxy" in event:
        out["duration_proxy"] = copy.deepcopy(event["duration_proxy"])
    if "display_step" in event:
        out["display_step"] = event["display_step"]
    if "display_octave" in event:
        out["display_octave"] = event["display_octave"]
    if "is_grace" in event:
        out["is_grace"] = event["is_grace"]
    if event.get("technique") is not None:
        out["technique"] = event["technique"]
    dur = event.get("duration") or {}
    if "observed_divisions" in dur:
        out["observed_divisions"] = dur["observed_divisions"]
    if "observed_seconds" in dur:
        out["observed_seconds"] = dur["observed_seconds"]
    if "quantization_deviation_divisions" in dur:
        out["quantization_deviation_divisions"] = dur["quantization_deviation_divisions"]
    return out


def _track(part: dict, voice: dict, events: list, clock: ScoreClock) -> dict:
    out_events = []
    for event in events:
        pos = event["position"]
        absolute = clock.absolute_divisions(
            _to_position(pos))
        out_events.append({
            "event_id": event["event_id"],
            "part_id": part["part_id"],
            "voice_id": voice["voice_id"],
            "kind": event["kind"],
            "absolute_divisions": int(absolute),
            "position": _position(event),
            "duration": _duration(event),
            "pitch": _pitch(event),
            "percussion_role": event.get("percussion_role"),
            "tie_start": bool(event.get("tie_start", False)),
            "tie_stop": bool(event.get("tie_stop", False)),
            "source_evidence": copy.deepcopy(event.get("evidence") or {}),
            **_source_fields(event),
        })
    return {
        "part_id": part["part_id"],
        "voice_id": voice["voice_id"],
        "instrument": part.get("instrument"),
        "family": part.get("family"),
        "role": voice.get("role"),
        "events": out_events,
    }


def _to_position(pos: dict):
    from .score_time import MusicalPosition
    return MusicalPosition(int(pos["bar"]), int(pos["divisions"]))


def build_clock(score: dict) -> ScoreClock:
    """Build the SCORE's own musical clock — no new clock is introduced."""
    mt = score["musical_time"]
    dpq = mt["divisions_per_quarter"]
    if dpq != DIVISIONS_PER_QUARTER:
        raise ValueError(f"unsupported divisions_per_quarter: {dpq}")
    bars = int(score["score_metadata"]["excerpt"]["bars"])
    pickup = int(score.get("pickup", {}).get("pickup_divisions", 0))
    final = score["score_metadata"]["excerpt"].get("declared_final_measure_divisions")
    final = int(final) if final else None
    tempos = [
        type("T", (), {
            "position": _to_position(t["start"]),
            "bpm": float(t["bpm"]),
            "source": t.get("source", ""),
        })()
        for t in score["tempo_map"]
    ]
    meters = [
        type("M", (), {
            "position": _to_position(m["start"]),
            "numerator": int(m["numerator"]),
            "denominator": int(m["denominator"]),
            "source": m.get("source", ""),
        })()
        for m in score["meter_map"]
    ]
    return ScoreClock(tempos, meters, measures=bars,
                      pickup_divisions=pickup, final_measure_divisions=final)


def convert_score_to_playback(score: dict, *, score_sha256: str = "") -> dict:
    """Convert a SCORE-0.1 document into a SCORE-PLAYBACK-0.1 document.

    Lossless: every source event becomes exactly one playback event, with
    identity preserved and all epistemic fields carried through verbatim.
    """
    if score.get("schema_version") != SOURCE_CONTRACT_VERSION:
        raise ValueError(f"expected {SOURCE_CONTRACT_VERSION}, "
                         f"got {score.get('schema_version')!r}")
    clock = build_clock(score)

    tracks = []
    total = 0
    seen = set()
    for part in score["parts"]:
        for voice in part["voices"]:
            events = voice["events"]
            for event in events:
                key = tuple(_identity(part, voice, event))
                if key in seen:
                    raise ValueError(f"duplicate composite identity: {key}")
                if event["voice_id"] != voice["voice_id"]:
                    raise ValueError(
                        f"voice mismatch for {key}: "
                        f"{event['voice_id']} != {voice['voice_id']}")
                seen.add(key)
            tracks.append(_track(part, voice, events, clock))
            total += len(events)

    order = {}
    canonical = (
        ("P_BASS", "V_BASS"), ("P_DRUMS", "V_KICK"),
        ("P_DRUMS", "V_SNARE"), ("P_DRUMS", "V_HAT"),
    )
    for i, pair in enumerate(canonical):
        order[pair] = i
    tracks.sort(key=lambda t: order.get((t["part_id"], t["voice_id"]),
                                        len(order)))

    return {
        "contract_version": PLAYBACK_CONTRACT_VERSION,
        "source_schema_version": SOURCE_CONTRACT_VERSION,
        "score_sha256": score_sha256,
        "divisions_per_quarter": DIVISIONS_PER_QUARTER,
        "event_count": total,
        "tracks": tracks,
    }


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_and_convert(source: Path) -> dict:
    """Load a SCORE file and convert it, computing the source hash."""
    source = Path(source)
    score = json.loads(source.read_text(encoding="utf-8-sig"))
    return convert_score_to_playback(score, score_sha256=sha256_of(source))


def contract_text() -> str:
    return CONTRACT_SPEC


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=CONTRACT_SPEC.splitlines()[0])
    parser.add_argument("source", type=Path, help="SCORE-0.1 JSON file")
    parser.add_argument("--check", action="store_true",
                        help="validate without printing")
    args = parser.parse_args()
    doc = load_and_convert(args.source)
    if args.check:
        print(f"OK: {doc['event_count']} events across "
              f"{len(doc['tracks'])} tracks")
    else:
        print(json.dumps(doc, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
