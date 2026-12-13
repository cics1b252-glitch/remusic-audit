"""unplugged_poc.py — versão unplugged: violão acústico + cajón (45 s).

- Cifra: analysis/timed_chord_events.json (D maior, 116.06597 BPM).
- Violão: Emilyguitar (Karoryfer, CC0) via sfizz.
- Cajón: Gogodze Phu Vol I (Karoryfer, CC0) via sfizz.
- Sem áudio original.
"""
import json
import re
import subprocess
from pathlib import Path

import numpy as np
import pedalboard as pb
import soundfile as sf
from mido import Message, MetaMessage, MidiFile, MidiTrack, bpm2tempo

ROOT = Path(r"D:\PROJETOS\Aplicativos\Instrumental-Rebuilder")
EVENTS = ROOT / "analysis" / "timed_chord_events.json"
OUT = ROOT / "outputs" / "real_music" / "unplugged"
OUT.mkdir(parents=True, exist_ok=True)

SFIZZ = Path(r"D:\Instrumental-Rebuilder-Env\tools\sfizz\bin\Release\sfizz_render.exe")
GUITAR_SFZ = Path(r"D:\Instrumental-Rebuilder-Env\instruments\Karoryfer\Emilyguitar\Emilyguitar\emily_basic.sfz")
CAJON_SFZ = Path(r"D:\Instrumental-Rebuilder-Env\instruments\Karoryfer\GogodzePhu\Gogodze_Phu_vol_I\Programs\Cajon.sfz")
FFMPEG = r"C:\ffmpeg\bin\ffmpeg.exe"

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
    return root, intervals, PC.get(bass) if bass else None


def chord_notes(root, intervals, base=55):
    out = []
    for i in intervals:
        n = (root + i) % 12
        while n < base:
            n += 12
        out.append(n)
    return sorted(set(out))


def bass_note(root, bass_pc, base=40):
    n = bass_pc if bass_pc is not None else root
    while n < base:
        n += 12
    return n


def write_midi(path, notes, bpm, length_s):
    mid = MidiFile(type=0, ticks_per_beat=480)
    tr = MidiTrack()
    mid.tracks.append(tr)
    tr.append(MetaMessage("set_tempo", tempo=bpm2tempo(bpm), time=0))
    tr.append(MetaMessage("time_signature", numerator=4, denominator=4, time=0))
    evs = []
    for beat, note, vel, dur in notes:
        on = int(round(beat * 480))
        off = int(round((beat + dur) * 480))
        evs.append((on, 1, Message("note_on", note=note, velocity=vel, time=0)))
        evs.append((off, 0, Message("note_off", note=note, velocity=0, time=0)))
    evs.sort(key=lambda x: (x[0], x[1]))
    last = 0
    for tick, _, msg in evs:
        msg.time = max(0, tick - last)
        tr.append(msg)
        last = tick
    end_tick = int(round(length_s / (60.0 / bpm) * 480))
    if end_tick > last:
        tr.append(MetaMessage("end_of_track", time=end_tick - last))
    mid.save(path)


def render(sfz, mid, wav):
    subprocess.run([
        str(SFIZZ), "--sfz", str(sfz), "--midi", str(mid), "--wav", str(wav),
        "--samplerate", "48000", "--use-eot",
    ], check=True)
    print(f"rendered {wav.name}")


def main():
    data = json.loads(EVENTS.read_text(encoding="utf-8"))
    events = data["events"]
    bpm = float(data["musical_grid"]["bpm"])
    spb = 60.0 / bpm
    start0 = events[0]["start_sec"]
    length = events[-1]["end_sec"] - start0

    guitar = []
    cajon = []
    for idx, e in enumerate(events):
        root, intervals, bass_pc = parse_chord(e["chord"])
        t0 = (e["start_sec"] - start0) / spb
        dur = max(0.5, (e["end_sec"] - e["start_sec"]) / spb)
        low = bass_note(root, bass_pc)
        ch = chord_notes(root, intervals) + [chord_notes(root, intervals)[0] + 12]

        # violão boom-chick: baixo em 1 e 3, acorde em 2 e 4
        guitar.append((t0 + 0.0, low, 98, 0.95))
        guitar.append((t0 + 0.02, ch[1], 70, 0.9))
        for n in ch:
            guitar.append((t0 + 1.0 + 0.01 * ch.index(n), n, 78, 0.75))
        guitar.append((t0 + 2.0, low + (7 if idx % 4 == 3 else 0), 92, 0.95))
        for n in ch:
            guitar.append((t0 + 3.0 + 0.01 * ch.index(n), n, 72, 0.75))
        # passagem no contratempo
        guitar.append((t0 + 2.5, ch[2], 52, 0.35))

        # cajón: grave 1/3, slap 2/4, ghosts
        cajon.append((t0 + 0.0, 48, 110, 0.1))
        cajon.append((t0 + 1.0, 52, 92, 0.1))
        cajon.append((t0 + 2.0, 48, 100, 0.1))
        cajon.append((t0 + 3.0, 52, 88, 0.1))
        for off in (0.5, 1.5, 2.5, 3.5):
            cajon.append((t0 + off, 50, 30, 0.05))
        if idx % 4 == 3:
            cajon.append((t0 + 3.75, 51, 45, 0.05))

    gmid = OUT / "guitar.mid"
    cmid = OUT / "cajon.mid"
    write_midi(gmid, guitar, bpm, length)
    write_midi(cmid, cajon, bpm, length)
    render(GUITAR_SFZ, gmid, OUT / "guitar_raw.wav")
    render(CAJON_SFZ, cmid, OUT / "cajon_raw.wav")

    g, sr = sf.read(OUT / "guitar_raw.wav", always_2d=True)
    c, _ = sf.read(OUT / "cajon_raw.wav", always_2d=True)
    g = g.T.astype(np.float32)
    c = c.T.astype(np.float32)
    n = max(g.shape[1], c.shape[1])
    g = np.pad(g, ((0, 0), (0, n - g.shape[1])))
    c = np.pad(c, ((0, 0), (0, n - c.shape[1])))
    if g.shape[0] == 1:
        g = np.vstack([g, g])
    if c.shape[0] == 1:
        c = np.vstack([c, c])

    g = proc(g, sr, pb.Pedalboard([
        pb.HighpassFilter(70),
        pb.PeakFilter(180, -1.5, 1.0),
        pb.Compressor(-20, 2, 15, 150),
        pb.Reverb(room_size=0.25, damping=0.5, wet_level=0.10, dry_level=1.0, width=1.0),
    ]))
    c = proc(c, sr, pb.Pedalboard([
        pb.HighpassFilter(45),
        pb.PeakFilter(120, 1.0, 1.0),
        pb.Compressor(-18, 2, 8, 120),
        pb.Reverb(room_size=0.18, damping=0.6, wet_level=0.07, dry_level=1.0, width=1.0),
    ]))
    rg = float(np.sqrt(np.mean(g ** 2)) + 1e-9)
    rc = float(np.sqrt(np.mean(c ** 2)) + 1e-9)
    g = g * (0.075 / rg)
    c = c * (0.040 / rc)
    mix = 0.9 * g + 0.9 * c
    peak = float(np.abs(mix).max())
    if peak > 0.98:
        mix = mix * (0.98 / peak)
    bus = OUT / "unplugged_bus.wav"
    sf.write(bus, mix.T, sr, subtype="PCM_16")
    subprocess.run([
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(bus),
        "-af", "loudnorm=I=-14:TP=-1:LRA=11", "-ar", "48000", "-c:a", "pcm_s16le",
        str(OUT / "unplugged.wav"),
    ], check=True)
    print("OK unplugged.wav")


def proc(x, sr, board):
    return board(x, sr).astype(np.float32)


if __name__ == "__main__":
    main()
