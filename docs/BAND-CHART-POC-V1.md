# Banda PoC v1 — Arranjo a partir da cifra

**Data:** 2026-11-14
**Escopo:** 45 s de “Eu só posso agradecer” (145–190 s), D maior, 116,06597 BPM.
**Pergunta:** dá para uma “nossa banda” tocar a música sem usar o áudio original, preservando tom, harmonia, ritmo e estilo?

---

## 1. O que foi construído

```
timed_chord_events.json (22 acordes, D maior, 116 BPM)
        │
        ├─ guitarra: strum 8th notes (435 notas)
        ├─ piano: comping em 1 e 3 (195 notas)
        │
        └─ MIDI → FluidSynth + FluidR3_GM (timbre provisório)
                    │
M4 r5a_combined.wav ─┤  (bateria + baixo, sfizz/AVL/Karoryfer)
                    ▼
             mix + loudnorm -14 LUFS
```

- **Bateria/baixo:** `outputs/reconstruction/m4/caminhoA/r5a_combined.wav` (render M4 com sfizz, 44,977 s).
- **Guitarra/piano:** gerados da cifra, FluidSynth GM (provisório).
- **Nenhum áudio original** na mistura.
- Saída: `outputs/real_music/band_poc/band_poc.wav` (48 kHz, 44,98 s, -14 LUFS).

---

## 2. Resultados medidos

| Métrica | Valor |
|---|---|
| Duração | 44,977 s |
| Sample rate | 48 kHz estéreo |
| Notas de guitarra | 435 |
| Notas de piano | 195 |
| BPM | 117,45 (estimado), grade 116,06597 |
| Tom (cifra) | D maior |
| Chroma vs fonte | 0,836 (M4 sozinho: 0,837) |
| Loudness | -14 LUFS / TP -1 |

**Leitura:** a aderência harmônica é a mesma do M4; guitarra/piano **não pioraram** a harmonia. O ganho está em ter a banda completa com a cifra correta.

---

## 3. O que isso prova

- É possível montar uma versão de banda **determinística**, com tom/harmonia/ritmo vindos da análise, sem depender de o modelo “inventar” a música.
- O gargalo agora é **timbre e performance**, não a estrutura.
- O Cover ACE-Step não serve para “mesma música”: ele recompe a progressão (as sequências de acordes divergem).

---

## 4. Limitações

1. **Timbre GM** de guitarra/piano é provisório; precisa trocar por SFZ (Salamander piano, violão acústico).
2. **M4 bateria/baixo** são tecnicamente válidos, mas nunca aprovados musicalmente; podem precisar de refino.
3. **Cifra:** 11 eventos UNCERTAIN; correção humana necessária.
4. **Só 45 s**; a música inteira exige cifra completa e mais render.
5. Não é transcrição nota-a-nota; é arranjo de banda a partir da cifra.

---

## 5. Próximo passo

1. **Escuta** do pacote `outputs\real_music\band_poc\listening\`.
2. Se a estrutura for reconhecível: trocar guitarra/piano por **SFZ reais** e refinar bateria/baixo.
3. Se não for: o problema é a cifra/performance, não a ideia; corrigir a cifra com os stems.
4. Depois: música inteira e mix/master.

**Ferramentas localizadas:** ver `docs\AUDIO-TOOLCHAIN-LOCATIONS.md`.
