"""guitar_first_mvp.py — REMUSIC v2 Guitar-First MVP.

Cifra (timed_chord_events) -> violão base (Emilyguitar/sfizz)
  -> baixo derivado (Fashionbass/sfizz)
  -> bateria derivada (AVL Black Pearl/sfizz)
  -> piano de apoio (FluidSynth/FluidR3_GM)
  -> mix/master.
"""
import json
import random
import re
import subprocess
from pathlib import Path

import numpy as np
import pedalboard as pb
import soundfile as sf
from mido import Message, MetaMessage, MidiFile, MidiTrack, bpm2tempo

ROOT = Path(r"D:\PROJETOS\Aplicativos\Instrumental-Rebuilder")
EVENTS = ROOT / "analysis" / "timed_chord_events.json"
OUT = ROOT / "outputs" / "real_music" / "guitar_first"
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "midi").mkdir(exist_ok=True)

SFIZZ = Path(r"D:\Instrumental-Rebuilder-Env\tools\sfizz\bin\Release\sfizz_render.exe")
GUITAR = Path(r"D:\Instrumental-Rebuilder-Env\instruments\Karoryfer\Emilyguitar\Emilyguitar\emily_basic.sfz")
BASS = Path(r"D:\Instrumental-Rebuilder-Env\instruments\Karoryfer\Fashionbass_v1.001\Fashionbass\fashionbass.sfz")
DRUMS = Path(r"D:\Instrumental-Rebuilder-Env\instruments\AVL\BlackPearl\BLACK_PEARL_2023_repack\Black_Pearl_2023_repack.sfz")
FS = Path(r"D:\Instrumental-Rebuilder-Env\tools\fluidsynth\fluidsynth-v2.6.1-win10-x64-cpp11\bin\fluidsynth.exe")
SF2 = Path(r"D:\Instrumental-Rebuilder-Env\tools\soundfonts\FluidR3_GM.sf2")
FFMPEG = r"C:\ffmpeg\bin\ffmpeg.exe"

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
PC = {n: i for i, n in enumerate(NAMES)}
PC.update({"Db": 1, "Eb": 3, "Gb": 6, "Ab": 8, "Bb": 10})

VOICINGS = {
    "G": [43, 47, 50, 55, 59, 67],
    "D": [50, 57, 62, 66],
    "D/F#": [42, 50, 57, 62, 66],
    "Em": [40, 47, 52, 55, 59, 64],
    "Em7": [40, 47, 50, 55, 59, 64],
    "C": [48, 52, 55, 60, 64],
    "Cadd9": [48, 52, 55, 62, 64],
    "Am": [45, 52, 57, 60, 64],
    "Am7": [45, 52, 55, 60, 64],
    "Bm": [47, 54, 59, 62, 66],
    "F": [41, 53, 57, 60, 65],
}

PATTERNS = {
    "sertanejo": [
        (0.0, "bass", 102, 1.1),
        (1.0, "down", 86, 0.7),
        (2.0, "down", 78, 0.45),
        (2.5, "up", 62, 0.4),
        (3.0, "down", 92, 0.45),
        (3.5, "up", 66, 0.4),
    ],
    "dedilhado": [
        (0.0, "bass", 96, 1.6),
        (1.0, "arp3", 74, 0.8),
        (2.0, "arp4", 80, 0.8),
        (2.5, "arp5", 68, 0.8),
        (3.0, "arp4", 76, 0.8),
        (3.5, "arp3", 64, 0.5),
    ],
}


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
    return root, intervals, (PC.get(bass) if bass else None)


def guitar_voicing(chord):
    if chord in VOICINGS:
        return VOICINGS[chord]
    root, intervals, bass_pc = parse_chord(chord)
    notes = []
    if bass_pc is not None:
        n = bass_pc
        while n < 40:
            n += 12
        notes.append(n)
    for i in intervals:
        n = (root + i) % 12
        while n < 52:
            n += 12
        notes.append(n)
    return sorted(set(notes))[:6]


def bass_note(chord):
    root, _, bass_pc = parse_chord(chord)
    n = bass_pc if bass_pc is not None else root
    while n < 28:
        n += 12
    while n > 43:
        n -= 12
    return n


def write_midi(path, notes, bpm, length_beats):
    mid = MidiFile(type=0, ticks_per_beat=480)
    tr = MidiTrack()
    mid.tracks.append(tr)
    tr.append(MetaMessage("set_tempo", tempo=bpm2tempo(bpm), time=0))
    tr.append(MetaMessage("time_signature", numerator=4, denominator=4, time=0))
    evs = []
    for beat, note, vel, dur in notes:
        on = int(round(beat * 480))
        off = int(round((beat + max(0.03, dur)) * 480))
        evs.append((on, 1, Message("note_on", note=note, velocity=max(1, min(127, vel)), time=0)))
        evs.append((off, 0, Message("note_off", note=note, velocity=0, time=0)))
    evs.sort(key=lambda x: (x[0], x[1]))
    last = 0
    for tick, _, msg in evs:
        msg.time = max(0, tick - last)
        tr.append(msg)
        last = tick
    end = int(round(length_beats * 480))
    if end > last:
        tr.append(MetaMessage("end_of_track", time=end - last))
    mid.save(path)


def render_sfizz(sfz, mid, wav):
    subprocess.run([str(SFIZZ), "--sfz", str(sfz), "--midi", str(mid), "--wav", str(wav),
                    "--samplerate", "48000", "--use-eot"], check=True)


def render_piano(mid, wav):
    subprocess.run([str(FS), "-ni", "-F", str(wav), "-r", "48000", "-g", "0.55",
                    "-o", "synth.reverb.active=0", "-o", "synth.chorus.active=0",
                    str(SF2), str(mid)], check=True)


def load48(path):
    y, sr = sf.read(path, always_2d=True)
    y = y.T.astype(np.float32)
    if y.shape[0] == 1:
        y = np.vstack([y, y])
    return y, sr


def proc(x, sr, board):
    return board(x, sr).astype(np.float32)


def main():
    data = json.loads(EVENTS.read_text(encoding="utf-8"))
    events = data["events"]
    bpm = float(data["musical_grid"]["bpm"])
    spb = 60.0 / bpm
    start0 = events[0]["start_sec"]
    length_beats = (events[-1]["end_sec"] - start0) / spb
    rng = random.Random(20261115)

    guitar, bass, drums, piano = [], [], [], []
    for idx, e in enumerate(events):
        chord = e["chord"]
        t0 = (e["start_sec"] - start0) / spb
        voic = guitar_voicing(chord)
        pattern = PATTERNS["sertanejo"] if (idx // 4) % 2 == 0 else PATTERNS["dedilhado"]
        for beat, kind, vel, dur in pattern:
            b = t0 + beat + rng.uniform(-0.012, 0.012)
            v = max(35, min(120, vel + rng.randint(-5, 5)))
            if kind == "bass":
                notes = [voic[0]]
            elif kind == "down":
                notes = voic
            elif kind == "up":
                notes = list(reversed(voic[-4:]))
            else:
                i = int(kind.split("arp")[1]) - 1
                notes = [voic[min(i, len(voic) - 1)]]
            for j, n in enumerate(notes):
                delay = (0.018 + 0.003 * j) if kind in ("down", "up") else 0.0
                guitar.append((b + delay * bpm / 60.0, n, v - j * 2, dur))

        # baixo: raiz 1, quinta 2.5, raiz 3
        root = bass_note(chord)
        bass.append((t0 + rng.uniform(-0.008, 0.008), root, 104, 1.4))
        bass.append((t0 + 2.5 + rng.uniform(-0.008, 0.008), root + 7, 82, 0.45))
        bass.append((t0 + 3.0 + rng.uniform(-0.008, 0.008), root, 96, 0.9))

        # bateria: 36 kick, 38 snare, 42 hat, 46 open, 49 crash
        chorus = (idx // 4) % 2 == 1
        drums.append((t0 + 0.0 + rng.uniform(-0.008, 0.008), 36, 112, 0.1))
        drums.append((t0 + 2.0 + rng.uniform(-0.008, 0.008), 36, 104, 0.1))
        drums.append((t0 + 1.0 + rng.uniform(-0.008, 0.008), 38, 96, 0.1))
        drums.append((t0 + 3.0 + rng.uniform(-0.008, 0.008), 38, 92, 0.1))
        for k in range(8):
            key = 46 if (chorus and k == 7) else 42
            vel = (78 if k % 2 == 0 else 58) + (8 if chorus else 0) + rng.randint(-4, 4)
            drums.append((t0 + k * 0.5 + rng.uniform(-0.006, 0.006), key, vel, 0.06))
        if idx % 4 == 0 and idx > 0:
            drums.append((t0, 49, 88, 0.1))
        if idx % 4 == 3:
            for k in range(4):
                drums.append((t0 + 3.0 + k * 0.25 + rng.uniform(-0.006, 0.006),
                              38 if k % 2 == 0 else 40, 70 + k * 6, 0.06))

        # piano: tríades em 1 e 3, leve
        rootp, intervals, _ = parse_chord(chord)
        triad = []
        for i in intervals:
            n = (rootp + i) % 12
            while n < 48:
                n += 12
            triad.append(n)
        for p in (0.0, 2.0):
            for n in triad:
                piano.append((t0 + p, n, 52, 1.8))

    length_s = (events[-1]["end_sec"] - start0)
    gmid, bmid, dmid, pmid = OUT / "midi/guitar.mid", OUT / "midi/bass.mid", OUT / "midi/drums.mid", OUT / "midi/piano.mid"
    write_midi(gmid, guitar, bpm, length_beats)
    write_midi(bmid, bass, bpm, length_beats)
    write_midi(dmid, drums, bpm, length_beats)
    write_midi(pmid, piano, bpm, length_beats)

    render_sfizz(GUITAR, gmid, OUT / "guitar.wav")
    render_sfizz(BASS, bmid, OUT / "bass.wav")
    render_sfizz(DRUMS, dmid, OUT / "drums.wav")
    render_piano(pmid, OUT / "piano.wav")

    g, sr = load48(OUT / "guitar.wav")
    b, _ = load48(OUT / "bass.wav")
    d, _ = load48(OUT / "drums.wav")
    p, _ = load48(OUT / "piano.wav")
    n = max(g.shape[1], b.shape[1], d.shape[1], p.shape[1])
    pad = lambda x: np.pad(x, ((0, 0), (0, n - x.shape[1])))
    g, b, d, p = pad(g), pad(b), pad(d), pad(p)
    n = min(n, int(round(length_s * sr)))
    g, b, d, p = g[:, :n], b[:, :n], d[:, :n], p[:, :n]

    g = proc(g, sr, pb.Pedalboard([
        pb.HighpassFilter(80), pb.Compressor(-18, 2, 20, 150),
        pb.Reverb(room_size=0.22, damping=0.5, wet_level=0.10, dry_level=1.0, width=1.0),
    ]))
    b = proc(b, sr, pb.Pedalboard([
        pb.HighpassFilter(30), pb.LowShelfFilter(80, 2.0), pb.Compressor(-20, 3, 10, 150),
    ]))
    d = proc(d, sr, pb.Pedalboard([
        pb.HighpassFilter(30), pb.Compressor(-16, 2, 10, 120),
        pb.Reverb(room_size=0.12, damping=0.6, wet_level=0.05, dry_level=1.0, width=1.0),
    ]))
    p = proc(p, sr, pb.Pedalboard([
        pb.HighpassFilter(100), pb.Compressor(-22, 2, 20, 150),
        pb.Reverb(room_size=0.25, damping=0.5, wet_level=0.12, dry_level=1.0, width=1.0),
    ]))

    def norm(x, target):
        r = float(np.sqrt(np.mean(x ** 2)) + 1e-9)
        return x * (target / r)

    def pan(x, left, right):
        y = x.copy()
        y[0] *= left
        y[1] *= right
        return y

    mix = (norm(pan(g, 1.0, 0.86), 0.085)
           + norm(b, 0.050)
           + norm(d, 0.048)
           + norm(pan(p, 0.80, 1.0), 0.020))
    peak = float(np.abs(mix).max())
    if peak > 0.98:
        mix = mix * (0.98 / peak)
    bus = OUT / "guitar_first_bus.wav"
    sf.write(bus, mix.T, sr, subtype="PCM_16")

    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(bus),
                    "-af", "loudnorm=I=-14:TP=-1:LRA=11", "-ar", "48000", "-c:a", "pcm_s16le",
                    str(OUT / "guitar_first.wav")], check=True)

    # versão com headroom para gravação de voz (-3 dBFS peak)
    head = mix * (10 ** (-3.0 / 20.0) / max(1e-9, float(np.abs(mix).max())))
    sf.write(OUT / "guitar_first_headroom.wav", head.T, sr, subtype="PCM_16")
    print(f"OK {length_s:.2f}s")


if __name__ == "__main__":
    main()
