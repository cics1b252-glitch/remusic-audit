"""vocal_leakage.py — mede energia vocal relativa em um stem separado pelo Demucs.

Uso:
  python vocal_leakage.py <pasta_que_contem_vocals_e_no_vocals>

Saída: JSON com RMS e razão vocal/(vocal+instrumental).
Interpretação: razão alta = presença vocal; razão baixa = provável instrumental.
É um proxy objetivo, não um detector definitivo.
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf


def rms(path):
    y, sr = sf.read(path, always_2d=True)
    return float(np.sqrt(np.mean(y ** 2) + 1e-12)), float(sr)


def main():
    root = Path(sys.argv[1])
    vocals = next(root.rglob("vocals.wav"), None)
    no_vocals = next(root.rglob("no_vocals.wav"), None)
    if not vocals or not no_vocals:
        print(json.dumps({"error": "vocals.wav/no_vocals.wav não encontrados", "root": str(root)}))
        return 2
    rv, srv = rms(vocals)
    rn, srn = rms(no_vocals)
    total = (rv ** 2 + rn ** 2) ** 0.5
    report = {
        "root": str(root),
        "sample_rate": srv,
        "rms_vocals": round(rv, 6),
        "rms_no_vocals": round(rn, 6),
        "vocal_energy_ratio": round(rv / (total or 1e-12), 6),
        "vocal_to_instrumental_db": round(20 * np.log10((rv or 1e-12) / (rn or 1e-12)), 2),
        "note": "Proxy; requer escuta. Razão alta sugere canto.",
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
