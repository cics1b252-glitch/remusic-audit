"""M3.2 Phase 1 — transcribe the two mandated fixtures and validate them.

    python -m rebuilder.transcription.m3_2_phase1

Writes validation/m3_2_phase1/. No score object, no MusicXML, no
notation is produced: this phase stops at NoteObservation evidence.

The fixture expectations below live ONLY here, in validation. No
expected pitch, count or timestamp is written into `transcription/`
production logic.

The bass reference crop is the audited evidence for the fixtures.
Because the supplied crops are NOT isolated (the bass crop still
correlates +0.646 with the mix), both fixtures are ALSO transcribed
from the mixed crop as a supplementary diagnostic. That diagnostic
proves nothing about accuracy; it is reported so the mix-alone
behaviour of this engine is known before any later phase relies on
it.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

from . import transcribe_monophonic
from .gates import run_technical_gates
from .profiles.bass import BASS

BPM = 116.06597
BAR_SECONDS = (60.0 / BPM) * 4

# Fixture windows in ABSOLUTE reference seconds, derived from the
# validated M1.1 grid. These select audio; they encode no musical
# answer.
FIXTURES = {
    "FIXTURE_A": {
        "label": "bars 20-21",
        "purpose": "same-pitch rearticulation",
        "start_seconds": 145.0 + 19 * BAR_SECONDS,
        "end_seconds": 145.0 + 21 * BAR_SECONDS,
    },
    "FIXTURE_B": {
        "label": "bars 1-2",
        "purpose": "pitch change, rests/silence, sustain, "
                   "bar crossing, chord change",
        "start_seconds": 145.0,
        "end_seconds": 145.0 + 2 * BAR_SECONDS,
    },
}


def _load(path: Path):
    y, sr = sf.read(str(path))
    y = y.mean(axis=1) if y.ndim > 1 else y
    return y.astype(np.float32), sr


def _grid_positions(start: float, end: float):
    """The validated M1.1 grid at sixteenth resolution.

    Used ONLY as a confidence prior. It never proposes an attack.
    """
    step = (60.0 / BPM) / 4.0
    positions = []
    k = 0
    while start + k * step <= end:
        positions.append(start + k * step)
        k += 1
    return positions


def _scrambled_grid(start: float, end: float):
    """A deliberately WRONG grid: every slot shifted by 0.37 of a
    sixteenth, which is not a multiple of the step, so no true
    attack can remain aligned with a slot."""
    step = (60.0 / BPM) / 4.0
    shift = 0.37 * step
    return [p + shift for p in _grid_positions(start, end)
            if start <= p + shift <= end]


def _summary(result) -> dict:
    return {
        "profile_id": result.profile_id,
        "note_count": len(result.notes),
        "onset_count": len(result.onsets),
        "pitch_sequence": [n.pitch.midi for n in result.notes],
        "note_names": [_midi_name(n.pitch.midi) for n in result.notes],
        "onsets_seconds": [round(n.onset.onset_seconds, 4)
                             for n in result.notes],
        "sounding_seconds": [round(n.sounding_seconds, 4)
                               for n in result.notes],
        "offsets_seconds": [round(n.offset.offset_seconds, 4)
                              for n in result.notes],
        "reattacks": [{"note_id": n.note_id,
                       "seconds": round(n.onset.onset_seconds, 4),
                       "confidence": (None if n.onset.rearticulation_confidence
                                      is None else
                                      round(n.onset.rearticulation_confidence,
                                            4))}
                      for n in result.notes
                      if n.onset.rearticulation_detected],
        "reattack_candidates_rejected": [
            {"seconds": round(o.onset_seconds, 4),
             "confidence": round(o.onset_confidence, 4),
             "channels": list(o.channels),
             "evidence": {k: round(float(v), 3)
                          for k, v in sorted(o.evidence.items())}}
            for o in result.reattack_candidates],
        "confidence_components": {
            "pitch": [n.confidence.pitch for n in result.notes],
            "onset": [n.confidence.onset for n in result.notes],
            "offset": [n.confidence.offset for n in result.notes],
            "rearticulation": [n.confidence.rearticulation
                                 for n in result.notes],
            "overall": [n.confidence.overall for n in result.notes],
        },
        "articulation_claimed": any(n.articulation
                                      for n in result.notes),
        "technique_claimed": any(n.technique for n in result.notes),
        "grid_confidence_adjustments": result.grid_confidence_adjustments,
        "pitch_method": result.pitch_method,
        "onset_method": result.onset_method,
        "offset_method": result.offset_method,
        "decoder": result.decoder,
    }


def _midi_name(midi):
    if midi is None:
        return None
    names = ("C", "C#", "D", "D#", "E", "F", "F#",
             "G", "G#", "A", "A#", "B")
    return f"{names[midi % 12]}{midi // 12 - 1}"


def _measured_signature(result):
    """Everything that MUST NOT depend on the musical grid."""
    return [(round(n.onset.onset_seconds, 6), n.pitch.midi,
             n.pitch.f0_hz, round(n.offset.offset_seconds, 6))
            for n in result.notes]


def run_fixture(y, sr, spec) -> dict:
    start, end = spec["start_seconds"], spec["end_seconds"]
    a = max(0, int(round((start - 145.0) * sr)))
    b = min(len(y), int(round((end - 145.0) * sr)))
    segment = y[a:b]
    result = transcribe_monophonic(
        segment, sr, BASS, start_seconds=start,
        grid_positions=_grid_positions(start, end))
    scrambled = transcribe_monophonic(
        segment, sr, BASS, start_seconds=start,
        grid_positions=_scrambled_grid(start, end))
    no_grid = transcribe_monophonic(segment, sr, BASS,
                                        start_seconds=start,
                                        grid_positions=())
    return {
        "spec": spec,
        "window_seconds": [round(start, 4), round(end, 4)],
        "result": result,
        "scrambled": scrambled,
        "no_grid": no_grid,
        "signature": _measured_signature(result),
        "scrambled_signature": _measured_signature(scrambled),
        "no_grid_signature": _measured_signature(no_grid),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="M3.2 Phase 1 fixtures")
    parser.add_argument("--out", default="validation/m3_2_phase1")
    args = parser.parse_args(argv)

    repo = Path(__file__).resolve().parent.parent.parent
    bass_crop = (repo / "analysis" / "reference_crops"
                 / "bass_145-190_REFERENCE_ONLY.wav")
    mix_crop = (repo / "analysis" / "reference_crops"
                / "mixed_145-190_REFERENCE_ONLY.wav")
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = repo / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    y, sr = _load(bass_crop)
    runs = {name: run_fixture(y, sr, spec)
            for name, spec in FIXTURES.items()}

    gates = run_technical_gates(runs, profile=BASS)

    # Supplementary mix-alone diagnostic (not a gate).
    mix_diagnostic = {}
    if mix_crop.exists():
        ym, srm = _load(mix_crop)
        for name, spec in FIXTURES.items():
            start, end = spec["start_seconds"], spec["end_seconds"]
            a = max(0, int(round((start - 145.0) * srm)))
            b = min(len(ym), int(round((end - 145.0) * srm)))
            mix_result = transcribe_monophonic(
                ym[a:b], srm, BASS, start_seconds=start,
                grid_positions=())
            mix_diagnostic[name] = {
                "note_count": len(mix_result.notes),
                "pitch_sequence": [n.pitch.midi
                                     for n in mix_result.notes],
                "note_names": [_midi_name(n.pitch.midi)
                                 for n in mix_result.notes],
                "onsets_seconds": [round(n.onset.onset_seconds, 4)
                                     for n in mix_result.notes],
            }

    report = {"fixtures": {}, "gates": gates,
              "mix_alone_diagnostic": {
                  "crops_are_isolated": False,
                  "note": ("supplementary diagnostic only; the bass "
                           "crop correlates +0.646 with the mix, so "
                           "every stem-based result is optimistic by "
                           "an unknown margin"),
                  "results": mix_diagnostic}}
    for name, run in runs.items():
        report["fixtures"][name] = {
            "window_seconds": run["window_seconds"],
            "purpose": run["spec"]["purpose"],
            "summary": _summary(run["result"]),
            "grid_scrambled_summary": _summary(run["scrambled"]),
            "gridless_summary": _summary(run["no_grid"]),
        }

    (out_dir / "phase1_results.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, default=float)
        + "\n", encoding="utf-8")

    print(f"M3.2 Phase 1 artifacts written to {out_dir}")
    print()
    for gate in gates["gates"]:
        print("  %-34s %s" % (gate["gate"], gate["status"]))
    for name, run in runs.items():
        s = _summary(run["result"])
        print()
        print(f"{name} ({run['spec']['label']}, "
              f"{run['spec']['purpose']})")
        print(f"  notes={s['note_count']} onsets={s['onset_count']} "
              f"reattacks={len(s['reattacks'])}")
        print(f"  pitches={s['note_names']}")
        print(f"  onsets={s['onsets_seconds']}")
        print(f"  offsets={s['offsets_seconds']}")
    if mix_diagnostic:
        print()
        print("MIX-ALONE DIAGNOSTIC (supplementary, not a gate)")
        for name, diag in mix_diagnostic.items():
            print(f"  {name}: notes={diag['note_count']} "
                  f"pitches={diag['note_names']}")
    return 0 if gates["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
