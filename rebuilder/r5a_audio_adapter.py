"""R5-A: isolated audio proof adapter.

Converts SCORE-PLAYBACK-0.1 events into MIDI transport and renders WAV via
sfizz. No audio from reference stems. No modification of performers or
irgc_binding. Execution parameters (velocity, articulation, duration for
unknown-duration events) are declared as execution policy, never attributed
to the SCORE.

All rendering is additive: this module imports existing frozen components
(read-only) and writes new files only.
"""
from __future__ import annotations

import json
import struct
import subprocess
from pathlib import Path

# Allowed sample roots (virtual instruments only, no reference audio)
ALLOWED_SAMPLE_ROOTS = (
    "C:/Instrumental-Rebuilder-Env/instruments/",
)
FORBIDDEN_RENDER_INPUTS = (
    "analysis/reference_crops",
    "bass_145-190_REFERENCE_ONLY",
    "bass_performance_observations",
    "timed_chord_events",
    "music_blueprint",
)

# Execution policy (declared, not SCORE attributes)
EXEC_VELOCITY_BASS = 80       # mezzo-forte default
EXEC_VELOCITY_DRUM = 95       # strong attack default
EXEC_DURATION_UNKNOWN_DIV = 480  # one quarter note (operational, not observed)
EXEC_DURATION_KNOWN_MIN_DIV = 1
EXEC_MIX_GAIN_PEAK = 0.89     # peak normalization for combined mix

# GM drum note mapping for percussion roles
GM_DRUM = {
    "KICK": 36,
    "SNARE": 38,
    "HAT": 42,
    "HAT_OPEN": 46,
}

# Channels
BASS_CHANNEL = 0
DRUM_CHANNEL = 9

PPQ = 480


def _varlen(value):
    out = bytes([value & 0x7F])
    value >>= 7
    while value:
        out = bytes([(value & 0x7F) | 0x80]) + out
        value >>= 7
    return out


def load_playback_doc(score_path):
    from .score_playback import load_and_convert
    return load_and_convert(score_path)


def convert_events_to_midi_notes(doc, max_bar=None):
    """Convert SCORE-PLAYBACK-0.1 events to MIDI note tuples.

    Returns list of (tick, channel, note, velocity, duration_ticks, event_key, kind).
    Only NOTE and PERCUSSION events produce notes. REST produces nothing.
    """
    notes = []
    for track in doc["tracks"]:
        for ev in track["events"]:
            kind = ev["kind"]
            if kind == "REST":
                continue
            abs_div = ev["absolute_divisions"]
            # Bar filter
            if max_bar is not None:
                bar = ev["position"]["bar"]
                if bar > max_bar:
                    continue
            if kind == "NOTE":
                pitch = (ev.get("pitch") or {}).get("midi")
                if pitch is None:
                    continue
                if ev["duration"]["known"]:
                    dur = ev["duration"]["notated_divisions"]
                else:
                    dur = EXEC_DURATION_UNKNOWN_DIV  # operational, not observed
                dur = max(EXEC_DURATION_KNOWN_MIN_DIV, dur)
                notes.append((abs_div, BASS_CHANNEL, pitch, EXEC_VELOCITY_BASS,
                             dur, ev["event_id"], kind))
            elif kind == "PERCUSSION":
                role = ev.get("percussion_role", "KICK")
                gm = GM_DRUM.get(role, 36)
                dur = EXEC_DURATION_UNKNOWN_DIV  # one-shot percussion
                notes.append((abs_div, DRUM_CHANNEL, gm, EXEC_VELOCITY_DRUM,
                             dur, ev["event_id"], kind))
    return notes


def write_smf_multi(notes, tempo_bpm, ppq=PPQ):
    """Write SMF Type 0 with multiple channels. notes: (tick, ch, note, vel, dur)."""
    events = []
    # Tempo meta (priority 0 at tick 0)
    us_per_beat = int(round(60_000_000.0 / tempo_bpm))
    events.append((0, 0, bytes([0xFF, 0x51, 0x03]) + struct.pack(">I", us_per_beat)[1:]))
    events.append((0, 0, bytes([0xFF, 0x58, 0x04, 0x04, 0x02, 0x18, 0x08])))
    name = b"R5-A reconstruction"
    events.append((0, 0, bytes([0xFF, 0x03]) + _varlen(len(name)) + name))

    for tick, ch, note, vel, dur in notes:
        events.append((tick, 1, bytes([0x90 | ch, note, vel])))
        events.append((tick + dur, 1, bytes([0x80 | ch, note, 0])))

    events.sort(key=lambda e: (e[0], e[1]))

    track = bytearray()
    last = 0
    for tick, priority, raw in events:
        track += _varlen(max(0, tick - last)) + raw
        last = tick
    track += b"\x00\xff\x2f\x00"

    return (b"MThd" + struct.pack(">IHHH", 6, 0, 1, ppq)
            + b"MTrk" + struct.pack(">I", len(track)) + bytes(track))


def render_wav(sfz_path, midi_path, out_wav, sfizz_bin, sample_rate=44100):
    """Invoke sfizz_render to produce WAV from MIDI + SFZ."""
    cmd = [str(sfizz_bin), "--sfz", str(sfz_path), "--midi", str(midi_path),
           "--wav", str(out_wav), "-s", str(sample_rate)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if proc.returncode != 0:
        raise RuntimeError("sfizz failed: %s" % proc.stderr[:500])
    return {"command": cmd, "returncode": proc.returncode, "stderr": proc.stderr[:200]}


def _check_firewall(sfz_path):
    """Verify SFZ path is under an allowed root and not a forbidden input."""
    p = str(sfz_path).replace("\\", "/")
    for root in ALLOWED_SAMPLE_ROOTS:
        if p.startswith(root.replace("\\", "/")):
            break
    else:
        raise RuntimeError("SFZ not under allowed root: " + str(sfz_path))
    for forbidden in FORBIDDEN_RENDER_INPUTS:
        if forbidden.lower() in p.lower():
            raise RuntimeError("Forbidden render input: " + str(sfz_path))


def generate_r5a(score_path, out_dir, max_bar=4):
    """Generate bass isolated, drums isolated, and combined WAVs."""
    score_path = Path(score_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    sfizz_bin = Path("C:/Instrumental-Rebuilder-Env/tools/sfizz/bin/Release/sfizz_render.exe")
    bass_sfz = Path("C:/Instrumental-Rebuilder-Env/instruments/Karoryfer/Fashionbass_v1.001/Fashionbass/fashionbass.sfz")

    # Deterministic drum SFZ selection
    drum_candidates = sorted(
        Path("C:/Instrumental-Rebuilder-Env/instruments/AVL/BlackPearl").rglob("*.sfz"))
    drum_sfz = None
    for c in drum_candidates:
        if "repack" in c.name.lower():
            drum_sfz = c
            break
    if drum_sfz is None and drum_candidates:
        drum_sfz = drum_candidates[0]
    if drum_sfz is None:
        raise RuntimeError("No drum SFZ found")

    _check_firewall(bass_sfz)
    _check_firewall(drum_sfz)

    score = json.loads(score_path.read_text(encoding="utf-8"))
    from .score_playback import load_and_convert
    doc = load_and_convert(score_path)

    tempo_bpm = 116.06597
    if score.get("tempo_map"):
        try:
            tempo_bpm = float(score["tempo_map"][0].get("bpm", tempo_bpm))
        except (TypeError, ValueError):
            pass

    all_notes = convert_events_to_midi_notes(doc, max_bar=max_bar)

    bass_notes = [n for n in all_notes if n[1] == BASS_CHANNEL]
    drum_notes = [n for n in all_notes if n[1] == DRUM_CHANNEL]

    results = {}

    # Bass isolated
    bass_midi = out_dir / "r5a_bass.mid"
    bass_wav = out_dir / "r5a_bass.wav"
    smf = write_smf_multi([(n[0], n[1], n[2], n[3], n[4]) for n in bass_notes],
                          tempo_bpm)
    bass_midi.write_bytes(smf)
    render_wav(bass_sfz, bass_midi, bass_wav, sfizz_bin)
    bass_midi.unlink(missing_ok=True)
    results["bass"] = {"wav": str(bass_wav), "note_count": len(bass_notes)}

    # Drums isolated
    drum_midi = out_dir / "r5a_drums.mid"
    drum_wav = out_dir / "r5a_drums.wav"
    smf = write_smf_multi([(n[0], n[1], n[2], n[3], n[4]) for n in drum_notes],
                          tempo_bpm)
    drum_midi.write_bytes(smf)
    render_wav(drum_sfz, drum_midi, drum_wav, sfizz_bin)
    drum_midi.unlink(missing_ok=True)
    results["drums"] = {"wav": str(drum_wav), "note_count": len(drum_notes)}

    # Combined: render bass and drums separately, then mix
    combined_wav = out_dir / "r5a_combined.wav"
    import numpy as np
    import soundfile as sf
    bass_data, bass_sr = sf.read(str(bass_wav))
    drum_data, drum_sr = sf.read(str(drum_wav))
    max_len = max(len(bass_data), len(drum_data))
    if bass_data.ndim == 1:
        bass_data = bass_data.reshape(-1, 1)
    if drum_data.ndim == 1:
        drum_data = drum_data.reshape(-1, 1)
    bass_padded = np.zeros((max_len, bass_data.shape[1]))
    drum_padded = np.zeros((max_len, drum_data.shape[1]))
    bass_padded[:len(bass_data)] = bass_data
    drum_padded[:len(drum_data)] = drum_data
    mixed = bass_padded + drum_padded
    peak = np.max(np.abs(mixed))
    if peak > 0:
        mixed = mixed * (EXEC_MIX_GAIN_PEAK / peak)
    sf.write(str(combined_wav), mixed, bass_sr)
    results["combined"] = {"wav": str(combined_wav),
                           "note_count": len(all_notes)}

    # Write report
    report = {
        "max_bar": max_bar,
        "tempo_bpm": tempo_bpm,
        "execution_policy": {
            "velocity_bass": EXEC_VELOCITY_BASS,
            "velocity_drum": EXEC_VELOCITY_DRUM,
            "duration_unknown_div": EXEC_DURATION_UNKNOWN_DIV,
            "mix_gain_peak": EXEC_MIX_GAIN_PEAK,
            "note": "Execution parameters are policy decisions, not SCORE attributes.",
        },
        "bass_sfz": str(bass_sfz),
        "drum_sfz": str(drum_sfz),
        "allowed_sample_roots": list(ALLOWED_SAMPLE_ROOTS),
        "results": results,
        "events": {
            "total": len(all_notes),
            "bass": len(bass_notes),
            "drums": len(drum_notes),
            "note": sum(1 for n in all_notes if n[6] == "NOTE"),
            "percussion": sum(1 for n in all_notes if n[6] == "PERCUSSION"),
        },
    }
    report_path = out_dir / "r5a_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False),
                          encoding="utf-8")
    return report
