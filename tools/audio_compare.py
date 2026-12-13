"""audio_compare.py — comparação objetiva entre duas faixas (fonte x saída).

Uso:
  python audio_compare.py <source.wav> <output.wav> [--json out.json]

Métricas (diagnóstico, NÃO aprovação musical):
- duração, sample rate, canais, pico, RMS
- similaridade de chroma (CENS) com DTW (0-1)
- correlação de envelope RMS (0-1)
- BPM estimado de cada faixa
- tonalidade estimada por perfil de Krumhansl (aproximada)
"""
import argparse
import json
import sys

import librosa
import numpy as np


def load(path):
    y, sr = librosa.load(path, sr=22050, mono=True)
    return y, sr


def chroma(y, sr):
    return librosa.feature.chroma_cens(y=y, sr=sr, hop_length=512)


def chroma_similarity(a, b):
    ca, cb = chroma(*a), chroma(*b)
    # DTW sobre chroma (custo cosseno); similaridade média no caminho
    D, wp = librosa.sequence.dtw(X=ca, Y=cb, metric="cosine")
    path = wp[::-1]
    sims = []
    for i, j in path:
        va, vb = ca[:, i], cb[:, j]
        denom = (np.linalg.norm(va) * np.linalg.norm(vb)) or 1.0
        sims.append(float(np.dot(va, vb) / denom))
    return float(np.mean(sims)) if sims else 0.0


def envelope_similarity(a, b):
    ya, sr = a
    yb, _ = b
    # envelope RMS em janelas de 100 ms
    def env(y):
        hop = max(1, int(sr * 0.1))
        n = len(y) // hop
        return np.array([np.sqrt(np.mean(y[i * hop:(i + 1) * hop] ** 2) + 1e-12)
                         for i in range(n)])
    ea, eb = env(ya), env(yb)
    n = min(len(ea), len(eb))
    ea, eb = ea[:n], eb[:n]
    if n < 2 or ea.std() == 0 or eb.std() == 0:
        return 0.0
    return float(np.corrcoef(ea, eb)[0, 1])


def estimate_bpm(y, sr):
    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    return float(np.atleast_1d(tempo)[0])


def estimate_key(y, sr):
    # Perfis de Krumhansl-Schmuckler simplificados (24 tons)
    major = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
    minor = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
    chroma_mean = librosa.feature.chroma_cqt(y=y, sr=sr).mean(axis=1)
    chroma_mean = chroma_mean / (np.linalg.norm(chroma_mean) or 1)
    best = (None, -1.0)
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    for i in range(12):
        for mode, prof in (("major", major), ("minor", minor)):
            p = np.roll(prof, i)
            p = p / np.linalg.norm(p)
            score = float(np.dot(chroma_mean, p))
            if score > best[1]:
                best = (f"{names[i]} {mode}", score)
    return best[0], best[1]


def key_pitch_classes(key):
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    root_name, mode = key.split()
    root = names.index(root_name)
    major = [0, 2, 4, 5, 7, 9, 11]
    minor = [0, 2, 3, 5, 7, 8, 10]
    return {(root + i) % 12 for i in (major if mode == "major" else minor)}


def keys_compatible(a, b):
    """A maior e F# menor têm a mesma armadura; tratamos como compatíveis."""
    return key_pitch_classes(a) == key_pitch_classes(b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("output")
    ap.add_argument("--json")
    args = ap.parse_args()

    a = load(args.source)
    b = load(args.output)
    if len(a[0]) < 22050 or len(b[0]) < 22050:
        print("Áudio muito curto", file=sys.stderr)
        return 2

    key_a, key_a_score = estimate_key(*a)
    key_b, key_b_score = estimate_key(*b)
    report = {
        "source": args.source,
        "output": args.output,
        "duration_s": round(len(b[0]) / b[1], 3),
        "chroma_dtw_similarity": round(chroma_similarity(a, b), 4),
        "rms_envelope_correlation": round(envelope_similarity(a, b), 4),
        "bpm_source": round(estimate_bpm(*a), 2),
        "bpm_output": round(estimate_bpm(*b), 2),
        "key_source": key_a,
        "key_output": key_b,
        "key_match": keys_compatible(key_a, key_b),
        "note": "Diagnóstico objetivo; não substitui escuta humana.",
    }
    text = json.dumps(report, indent=2, ensure_ascii=False)
    print(text)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
