"""hybrid_full.py — híbrido de estúdio na música inteira (stems Moises completas)."""
import subprocess
from pathlib import Path

import numpy as np
import pedalboard as pb
import soundfile as sf
from scipy.signal import resample_poly

ROOT = Path(r"D:\PROJETOS\Aplicativos\Instrumental-Rebuilder")
STEMS = ROOT / "input" / "real_songs" / "stems_full"
OUT = ROOT / "outputs" / "real_music" / "hybrid_full"
FFMPEG = r"C:\ffmpeg\bin\ffmpeg.exe"
OUT.mkdir(parents=True, exist_ok=True)


def load(name):
    y, sr = sf.read(STEMS / f"{name}.wav", always_2d=True)
    return y.T.astype(np.float32), sr


def proc(x, sr, board):
    return board(x, sr).astype(np.float32)


def drums(x, sr):
    main = pb.Pedalboard([
        pb.HighpassFilter(30),
        pb.LowShelfFilter(60, 1.5),
        pb.PeakFilter(350, -2.0, 1.0),
        pb.HighShelfFilter(8000, 1.5),
        pb.Compressor(-18, 3, 5, 120),
    ])
    par = pb.Pedalboard([pb.Compressor(-30, 6, 1, 150)])
    return 0.75 * proc(x, sr, main) + 0.25 * proc(x, sr, par)


def bass(x, sr):
    clean = pb.Pedalboard([
        pb.HighpassFilter(30),
        pb.LowShelfFilter(80, 2.0),
        pb.PeakFilter(300, -2.0, 1.0),
        pb.Compressor(-20, 3, 10, 150),
    ])
    dirty = pb.Pedalboard([pb.Distortion(3.0), pb.LowpassFilter(4000)])
    return 0.8 * proc(x, sr, clean) + 0.2 * proc(x, sr, dirty)


def guitars(x, sr):
    board = pb.Pedalboard([
        pb.HighpassFilter(90), pb.Gain(4.0), pb.PeakFilter(2500, 1.5, 1.0),
        pb.Compressor(-22, 2, 20, 150),
        pb.Reverb(room_size=0.25, damping=0.5, wet_level=0.08, dry_level=1.0, width=1.0),
    ])
    return proc(x, sr, board)


def piano(x, sr):
    board = pb.Pedalboard([
        pb.HighpassFilter(80), pb.Gain(4.0), pb.Compressor(-24, 2, 20, 150),
        pb.Reverb(room_size=0.3, damping=0.5, wet_level=0.10, dry_level=1.0, width=1.0),
    ])
    return proc(x, sr, board)


def other(x, sr):
    return proc(x, sr, pb.Pedalboard([pb.HighpassFilter(100)]))


def save48(path, y, sr):
    y = y.T
    y = resample_poly(y, 48000, sr, axis=0)
    peak = float(np.abs(y).max())
    if peak > 0.98:
        y = y * (0.98 / peak)
    sf.write(path, y.astype(np.float32), 48000, subtype="PCM_16")
    print(f"{path.name}: {len(y)/48000:.2f}s peak={20*np.log10(np.abs(y).max()+1e-12):+.2f} dBFS")


def loudnorm(src, dst):
    subprocess.run([
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
        "-af", "loudnorm=I=-14:TP=-1:LRA=11", "-ar", "48000", "-c:a", "pcm_s16le", str(dst),
    ], check=True)
    print(f"loudnorm -> {dst.name}")


def main():
    d, sr = load("drums")
    b, _ = load("bass")
    g, _ = load("guitars")
    p, _ = load("piano")
    o, _ = load("other")
    n = min(d.shape[1], b.shape[1], g.shape[1], p.shape[1], o.shape[1])
    d, b, g, p, o = d[:, :n], b[:, :n], g[:, :n], p[:, :n], o[:, :n]

    mix = drums(d, sr) + bass(b, sr) + guitars(g, sr) + piano(p, sr) + other(o, sr)
    mix = mix / max(1.0, float(np.abs(mix).max()) / 0.98)
    save48(OUT / "01_hybrid_full_bus.wav", mix, sr)
    loudnorm(OUT / "01_hybrid_full_bus.wav", OUT / "02_hybrid_full.wav")

    ref, _ = load("mixed")
    save48(OUT / "00_moises_full_bus.wav", ref, sr)
    loudnorm(OUT / "00_moises_full_bus.wav", OUT / "00_moises_full.wav")


if __name__ == "__main__":
    main()
