# Unplugged PoC v1 — violão + cajón

**Data:** 2026-11-14
**Escopo:** 45 s de “Eu só posso agradecer” (145–190 s), D maior, 116,06597 BPM.
**Pergunta:** dá para recriar a música só com violão acústico e cajón?

---

## 1. Resposta

**Sim.** O PoC existe, é reconhecível na estrutura (cifra/tempo) e não usa nenhum áudio original. O que falta é **performance humana** (dinâmica, variação de levada, humanização do cajón), não a ideia.

---

## 2. Como foi feito

```
timed_chord_events (22 acordes, D maior, 116 BPM)
   ├─ violão: boom-chick (baixo em 1/3, acorde em 2/4, passagem em 2.5)
   └─ cajón: grave em 1/3, slap em 2/4, ghosts em 8ths, fill a cada 4 compassos
        │
        ▼
   sfizz + Emilyguitar (violão, CC0) + Gogodze Phu (cajón, CC0)
        │
        ▼
   mix: EQ, compressão, reverb curto, loudnorm -14 LUFS
```

- **Violão:** Karoryfer Emilyguitar v1.001 (CC0), 323 amostras, via sfizz.
- **Cajón:** Karoryfer Gogodze Phu Vol I (CC0), teclas 48–52 (graves/slap), 53–54 (laterais).
- **Sem áudio original.**
- Saída: `outputs/real_music/unplugged/unplugged_45.wav` (48 kHz, 45,0 s, -14 LUFS).

---

## 3. Resultados medidos

| Métrica | Valor |
|---|---|
| Duração | 45,0 s |
| Sample rate | 48 kHz estéreo |
| Chroma vs fonte | **0,850** (banda PoC: 0,836) |
| BPM | 117,45 (grade 116,06597) |
| Tom (cifra) | D maior |
| Loudness | -14 LUFS / TP -1 |
| Áudio original | nenhum |

**Leitura:** a aderência harmônica é a maior dos PoCs até agora; a estrutura (cifra) está correta. O que separa do “profissional” é a performance programada.

---

## 4. Limites

1. **Cajón programado:** sem humanização, pode soar rígido.
2. **Violão em strum fixo:** sem variação de mão direita, dinâmica ou dedilhado.
3. **45 s**, não a música inteira.
4. **Cifra:** 11 eventos UNCERTAIN; correção humana pode ser necessária.
5. **Timbre:** amostras reais, mas a mistura é simples.

---

## 5. Próximo passo (se aprovado)

1. Humanizar: variação de velocity/timing no cajón, levadas diferentes por seção.
2. Violão: dedilhado/strum variado, dinâmica, talvez segunda faixa.
3. Corrigir a cifra com os stems.
4. Música inteira.
5. Mix/master.

Se **não** for reconhecível, o gargalo é a performance/arrangement — não a falta de amostras.

---

## 6. Ferramentas e licenças

| Item | Licença | Caminho |
|---|---|---|
| Emilyguitar | CC0 | `D:\Instrumental-Rebuilder-Env\instruments\Karoryfer\Emilyguitar` |
| Gogodze Phu (cajón) | CC0 | `...\Karoryfer\GogodzePhu` |
| sfizz 1.2.3 | BSD-2 | `...\tools\sfizz\bin\Release\sfizz_render.exe` |
| FluidSynth/FluidR3 | LGPL / MIT-like | `...\tools\fluidsynth`, `...\tools\soundfonts` |
