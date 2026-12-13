"""detect.py — BPM e tom aproximados de um áudio (librosa).

Uso: python detect.py <arquivo.wav>
Saída: JSON {"bpm": 116.0, "key": "D major"}
"""
import json
import sys

import librosa
import numpy as np

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def main():
    path = sys.argv[1]
    y, sr = librosa.load(path, sr=22050, mono=True, duration=90)
    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    bpm = float(np.atleast_1d(tempo)[0])
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr).mean(axis=1)
    chroma = chroma / (np.linalg.norm(chroma) or 1)
    best = (-1.0, "D major")
    for i in range(12):
        for mode, prof in (("major", MAJOR), ("minor", MINOR)):
            p = np.roll(prof, i)
            p = p / np.linalg.norm(p)
            score = float(np.dot(chroma, p))
            if score > best[0]:
                best = (score, f"{NAMES[i]} {mode}")
    print(json.dumps({"bpm": round(bpm, 2), "key": best[1]}))


if __name__ == "__main__":
    main()
