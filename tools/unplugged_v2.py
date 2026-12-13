"""unplugged_v2.py — violão + cajón com performance de especialista.

- Violão: Emilyguitar (sfizz), arpejo/strum, slides e vibrato via pitch bend,
  hammer-on por sobreposição, palm mute por nota curta/fraca.
- Cajón: Gogodze Phu (sfizz), 5 regiões, ghost notes, fills e humanização.
- Tempos: 100%, 85%, 75% do BPM original (o comprimento escala junto).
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
OUT = ROOT / "outputs" / "real_music" / "unplugged_v2"
OUT.mkdir(parents=True, exist_ok=True)

SFIZZ = Path(r"D:\Instrumental-Rebuilder-Env\tools\sfizz\bin\Release\sfizz_render.exe")
GUITAR = Path(r"D:\Instrumental-Rebuilder-Env\instruments\Karoryfer\Emilyguitar\Emilyguitar\emily_basic.sfz")
CAJON = Path(r"D:\Instrumental-Rebuilder-Env\instruments\Karoryfer\GogodzePhu\Gogodze_Phu_vol_I\Programs\Cajon.sfz")
FFMPEG = r"C:\ffmpeg\bin\ffmpeg.exe"

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
PC = {n: i for i, n in enumerate(NAMES)}
PC.update({"Db": 1, "Eb": 3, "Gb": 6, "Ab": 8, "Bb": 10})
BEND_SEMI = 8192.0 / 12.0  # SFZ bend range = 1200 cents = 1 oitava


def parse_chord(text):
    s = text.strip()
    bass = None
    if "/" in s:
        s, bass = s.split("/", 1)
    m = re.match(r"([A-G][#b]?)", s)
    root = PC[m.group(1)]
    rest = s[len(m.group(1)):]
    minor = rest.startswith("m") and not rest.startswith("maj")
    return root, ([0, 3, 7] if minor else [0, 4, 7]), (PC.get(bass) if bass else None)


def chord_tones(root, intervals, base=55):
    out = []
    for i in intervals:
        n = (root + i) % 12
        while n < base:
            n += 12
        out.append(n)
    return sorted(set(out))


def bass_pitch(root, bass_pc, base=40):
    n = bass_pc if bass_pc is not None else root
    while n < base:
        n += 12
    return n


def write_midi(path, events, bpm, length_beats):
    mid = MidiFile(type=0, ticks_per_beat=480)
    tr = MidiTrack()
    mid.tracks.append(tr)
    tr.append(MetaMessage("set_tempo", tempo=bpm2tempo(bpm), time=0))
    tr.append(MetaMessage("time_signature", numerator=4, denominator=4, time=0))
    evs = []
    for e in events:
        if e[0] == "note":
            _, beat, note, vel, dur = e
            on = int(round(beat * 480))
            off = int(round((beat + dur) * 480))
            evs.append((on, 2, Message("note_on", note=note, velocity=vel, time=0)))
            evs.append((off, 0, Message("note_off", note=note, velocity=0, time=0)))
        else:
            _, beat, value = e
            evs.append((int(round(beat * 480)), 1,
                        Message("pitchwheel", pitch=int(max(-8192, min(8191, value))), time=0)))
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


def render(sfz, mid, wav):
    subprocess.run([str(SFIZZ), "--sfz", str(sfz), "--midi", str(mid), "--wav", str(wav),
                    "--samplerate", "48000", "--use-eot"], check=True)


def vibrato(t0, depth_cents, rate_hz, dur_beats, spb):
    out = []
    steps = int(dur_beats * 8)
    for i in range(steps + 1):
        t = t0 + i * (dur_beats / max(1, steps))
        val = depth_cents * np.sin(2 * np.pi * rate_hz * (i / max(1, steps)) * (dur_beats * spb))
        out.append(("bend", t, val * BEND_SEMI / 100.0))
    out.append(("bend", t0 + dur_beats, 0))
    return out


def main():
    data = json.loads(EVENTS.read_text(encoding="utf-8"))
    events = data["events"]
    bpm = float(data["musical_grid"]["bpm"])
    spb = 60.0 / bpm
    start0 = events[0]["start_sec"]
    length_beats = (events[-1]["end_sec"] - start0) / spb

    for scale in (1.0, 0.85, 0.75):
        rng = random.Random(20261114 + int(scale * 100))
        g = []
        c = []
        prev_chord = None
        for idx, e in enumerate(events):
            changed = prev_chord is None or e["chord"] != prev_chord
            prev_chord = e["chord"]
            root, intervals, bass_pc = parse_chord(e["chord"])
            t0 = (e["start_sec"] - start0) / spb
            dur = max(0.5, (e["end_sec"] - e["start_sec"]) / spb)
            low = bass_pitch(root, bass_pc)
            ch = chord_tones(root, intervals)
            j = lambda: rng.uniform(-0.008, 0.008)

            # slide de entrada no baixo só quando o acorde muda
            if changed:
                g.append(("bend", t0 + j(), -BEND_SEMI))
                g.append(("bend", t0 + 0.12, 0))
            g.append(("note", t0 + j(), low, 102, 1.15))
            g.append(("note", t0 + 0.5 + j(), ch[0], 58, 0.35))
            # hammer-on: ch[0] -> ch[1] sem re-ataque forte
            g.append(("note", t0 + 1.0 + j(), ch[0], 76, 0.30))
            g.append(("note", t0 + 1.08 + j(), ch[1], 62, 0.30))
            g.append(("note", t0 + 2.0 + j(), low + 7, 92, 0.95))
            g.append(("note", t0 + 2.5 + j(), ch[2], 58, 0.30))
            g.append(("note", t0 + 3.0 + j(), ch[1], 74, 0.40))
            # palm mute aproximado: nota curta e fraca
            g.append(("note", t0 + 3.5 + j(), ch[2], 40, 0.10))

            # refrão a cada 4 compassos: strum
            if idx % 4 == 3:
                for k, n in enumerate(ch + [ch[0] + 12]):
                    g.append(("note", t0 + 1.0 + 0.015 * k, n, 82, 0.65))
                    g.append(("note", t0 + 3.0 + 0.015 * k, n, 72, 0.65))

            # vibrato curto no baixo, antes das outras vozes entrarem
            if idx % 4 == 3:
                g.extend(vibrato(t0 + 0.15, 12, 5.5, 0.28, spb))

            # bend expressivo no fim de frases de 8 compassos
            if idx % 8 == 7:
                lead = ch[2] + 12
                g.append(("note", t0 + 3.6, lead, 88, 0.35))
                g.append(("bend", t0 + 3.6, 0))
                g.append(("bend", t0 + 3.75, 2 * BEND_SEMI))
                g.append(("bend", t0 + 3.9, 0))

            # cajón: grave 1/3, slap 2/4, ghosts; fill a cada 4
            c.append(("note", t0 + 0.0 + j(), 48, 112, 0.10))
            c.append(("note", t0 + 1.0 + j(), 52, 95, 0.10))
            c.append(("note", t0 + 2.0 + j(), 49, 102, 0.10))
            c.append(("note", t0 + 3.0 + j(), 52, 90, 0.10))
            for off, key, vel in ((0.5, 50, 30), (1.5, 51, 34), (2.5, 50, 32), (3.5, 51, 36)):
                c.append(("note", t0 + off + j(), key, vel + rng.randint(-4, 4), 0.06))
            if idx % 4 == 3:
                for k in range(8):
                    c.append(("note", t0 + 2.0 + k * 0.25 + j(), 50 + (k % 2), 45 + k * 5, 0.05))
                c.append(("note", t0 + 3.9 + j(), 53, 60, 0.08))

        suffix = str(int(scale * 100))
        gmid = OUT / f"guitar_{suffix}.mid"
        cmid = OUT / f"cajon_{suffix}.mid"
        write_midi(gmid, g, bpm * scale, length_beats)
        write_midi(cmid, c, bpm * scale, length_beats)
        render(GUITAR, gmid, OUT / f"guitar_{suffix}.wav")
        render(CAJON, cmid, OUT / f"cajon_{suffix}.wav")

        gw, sr = sf.read(OUT / f"guitar_{suffix}.wav", always_2d=True)
        cw, _ = sf.read(OUT / f"cajon_{suffix}.wav", always_2d=True)
        gw = gw.T.astype(np.float32)
        cw = cw.T.astype(np.float32)
        if gw.shape[0] == 1:
            gw = np.vstack([gw, gw])
        if cw.shape[0] == 1:
            cw = np.vstack([cw, cw])
        n = max(gw.shape[1], cw.shape[1])
        gw = np.pad(gw, ((0, 0), (0, n - gw.shape[1])))
        cw = np.pad(cw, ((0, 0), (0, n - cw.shape[1])))

        gw = pb.Pedalboard([
            pb.HighpassFilter(70), pb.PeakFilter(180, -1.5, 1.0),
            pb.Compressor(-20, 2, 15, 150),
            pb.Reverb(room_size=0.25, damping=0.5, wet_level=0.10, dry_level=1.0, width=1.0),
        ])(gw, sr)
        cw = pb.Pedalboard([
            pb.HighpassFilter(45), pb.PeakFilter(120, 1.0, 1.0),
            pb.Compressor(-18, 2, 8, 120),
            pb.Reverb(room_size=0.18, damping=0.6, wet_level=0.07, dry_level=1.0, width=1.0),
        ])(cw, sr)
        gw = gw * (0.075 / (float(np.sqrt(np.mean(gw ** 2))) + 1e-9))
        cw = cw * (0.040 / (float(np.sqrt(np.mean(cw ** 2))) + 1e-9))
        mix = 0.9 * gw + 0.9 * cw
        peak = float(np.abs(mix).max())
        if peak > 0.98:
            mix = mix * (0.98 / peak)
        bus = OUT / f"unplugged_{suffix}_bus.wav"
        sf.write(bus, mix.T, sr, subtype="PCM_16")
        subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(bus),
                        "-af", "loudnorm=I=-14:TP=-1:LRA=11", "-ar", "48000", "-c:a", "pcm_s16le",
                        str(OUT / f"unplugged_{suffix}.wav")], check=True)
        print(f"OK {suffix}% ({len(mix.T)/sr:.1f}s)")


if __name__ == "__main__":
    main()
