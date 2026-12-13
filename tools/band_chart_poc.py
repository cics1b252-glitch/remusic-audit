"""band_chart_poc.py — arranjo de banda a partir da cifra (45 s).

- Lê analysis/timed_chord_events.json (22 compassos, D maior, 116.06597 BPM).
- Gera guitarra (strum) e piano (comping) em MIDI.
- Renderiza com FluidSynth + FluidR3_GM.
- Mistura com bateria+baixo já renderizados do M4 (sfizz).
- Masteriza com loudnorm.
"""
import json
import re
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf
from mido import Message, MetaMessage, MidiFile, MidiTrack, bpm2tempo
from scipy.signal import resample_poly

ROOT = Path(r"D:\PROJETOS\Aplicativos\Instrumental-Rebuilder")
EVENTS = ROOT / "analysis" / "timed_chord_events.json"
R5A = ROOT / "outputs" / "reconstruction" / "m4" / "caminhoA" / "r5a_combined.wav"
OUT = ROOT / "outputs" / "real_music" / "band_poc"
FS = Path(r"D:\Instrumental-Rebuilder-Env\tools\fluidsynth\fluidsynth-v2.6.1-win10-x64-cpp11\bin\fluidsynth.exe")
SF2 = Path(r"D:\Instrumental-Rebuilder-Env\tools\soundfonts\FluidR3_GM.sf2")
FFMPEG = r"C:\ffmpeg\bin\ffmpeg.exe"
OUT.mkdir(parents=True, exist_ok=True)

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
PC = {n: i for i, n in enumerate(NAMES)}
PC.update({"Db": 1, "Eb": 3, "Gb": 6, "Ab": 8, "Bb": 10})


def parse_chord(text):
    s = text.strip()
    bass = None
    if "/" in s:
        s, bass = s.split("/", 1)
    m = re.match(r"([A-G][#b]?)", s)
    root = PC[m.group(1)]
    rest = s[len(m.group(1)):]
    minor = rest.startswith("m") and not rest.startswith("maj")
    intervals = [0, 3, 7] if minor else [0, 4, 7]
    bass_pc = PC.get(bass) if bass else None
    return root, intervals, bass_pc


def chord_notes(root, intervals, bass_pc, base=52):
    notes = []
    if bass_pc is not None:
        n = bass_pc
        while n < base - 12:
            n += 12
        notes.append(n)
    for i in intervals:
        n = (root + i) % 12
        while n < base:
            n += 12
        notes.append(n)
    # dedup e ordena
    return sorted(set(notes))


def write_midi(path, events, bpm):
    mid = MidiFile(type=1, ticks_per_beat=480)
    tempo = bpm2tempo(bpm)
    spb = 60.0 / bpm

    meta = MidiTrack()
    meta.append(MetaMessage("set_tempo", tempo=tempo, time=0))
    meta.append(MetaMessage("time_signature", numerator=4, denominator=4, time=0))
    mid.tracks.append(meta)

    guitar = []
    piano = []
    start0 = events[0]["start_sec"]

    for e in events:
        root, intervals, bass_pc = parse_chord(e["chord"])
        t0 = (e["start_sec"] - start0) / spb
        t1 = (e["end_sec"] - start0) / spb
        dur = max(0.5, t1 - t0)
        gnotes = chord_notes(root, intervals, bass_pc, base=52)
        pnotes = chord_notes(root, intervals, bass_pc, base=48)

        # guitarra: 8th notes, down/up
        p = 0.0
        while p < dur - 0.05:
            beat = t0 + p
            if int(round(p * 2)) % 2 == 0:
                notes, vel = gnotes, 82
            else:
                notes, vel = gnotes[1:], 62
            for n in notes:
                guitar.append((beat, n, vel, 0.40))
            p += 0.5

        # piano: acordes em 1 e 3
        for p in (0.0, 2.0):
            if p < dur - 0.1:
                for n in pnotes:
                    piano.append((t0 + p, n, 72, 1.6))
        # arpejo suave no contratempo do compasso 4
        if dur >= 3.5:
            for k, n in enumerate(pnotes[::-1]):
                piano.append((t0 + 3.0 + k * 0.25, n, 58, 0.5))

    def add_track(channel, program, notes, name):
        tr = MidiTrack()
        mid.tracks.append(tr)
        tr.append(MetaMessage("track_name", name=name, time=0))
        tr.append(Message("program_change", channel=channel, program=program, time=0))
        evs = []
        for beat, note, vel, length in notes:
            on = int(round(beat * 480))
            off = int(round((beat + length) * 480))
            evs.append((on, 1, Message("note_on", channel=channel, note=note, velocity=vel, time=0)))
            evs.append((off, 0, Message("note_off", channel=channel, note=note, velocity=0, time=0)))
        evs.sort(key=lambda x: (x[0], x[1]))
        last = 0
        for tick, _, msg in evs:
            msg.time = max(0, tick - last)
            tr.append(msg)
            last = tick

    add_track(0, 25, guitar, "acoustic guitar")
    add_track(1, 0, piano, "piano")
    mid.save(path)
    print(f"MIDI: {path} ({len(guitar)} guitar notes, {len(piano)} piano notes)")


def render(mid, wav):
    subprocess.run([
        str(FS), "-ni", "-F", str(wav), "-r", "44100", "-g", "0.7",
        "-o", "synth.reverb.active=0", "-o", "synth.chorus.active=0",
        str(SF2), str(mid),
    ], check=True)
    print(f"FluidSynth: {wav}")


def main():
    data = json.loads(EVENTS.read_text(encoding="utf-8"))
    events = data["events"]
    bpm = float(data["musical_grid"]["bpm"])
    mid = OUT / "band.mid"
    wav = OUT / "band.wav"
    write_midi(mid, events, bpm)
    render(mid, wav)

    band, sr = sf.read(wav, always_2d=True)
    band = band.T.astype(np.float32)
    r5a, sr2 = sf.read(R5A, always_2d=True)
    r5a = r5a.T.astype(np.float32)
    if sr2 != sr:
        r5a = resample_poly(r5a, sr, sr2, axis=1)
    n = min(band.shape[1], r5a.shape[1])
    band, r5a = band[:, :n], r5a[:, :n]
    # alinha ganhos: bateria/baixo dominam, guitarra/piano por cima
    rms_band = float(np.sqrt(np.mean(band ** 2)) + 1e-9)
    band = band * (0.045 / rms_band)
    mix = 0.85 * r5a + 0.9 * band
    peak = float(np.abs(mix).max())
    if peak > 0.98:
        mix = mix * (0.98 / peak)

    raw = OUT / "band_poc_bus.wav"
    sf.write(raw, mix.T, sr, subtype="PCM_16")
    subprocess.run([
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw),
        "-af", "loudnorm=I=-14:TP=-1:LRA=11", "-ar", "48000", "-c:a", "pcm_s16le",
        str(OUT / "band_poc.wav"),
    ], check=True)
    print("OK: band_poc.wav")


if __name__ == "__main__":
    main()
