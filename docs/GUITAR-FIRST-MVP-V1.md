# Guitar-First MVP v1 — execução do roadmap REMUSIC v2

**Data:** 2026-11-15
**Escopo:** 45 s de “Eu só posso agradecer” (145–190 s), D maior, 116,06597 BPM.
**Base:** PDF `REMUSIC v2.0 — Guitar-First Orchestration`, adaptado ao que está instalado.

---

## 1. O que foi executado

```
timed_chord_events (22 compassos, D maior)
   │
   ├─ violão: voicings reais + strum sertanejo/dedilhado + humanização
   │           → sfizz + Emilyguitar (CC0)
   ├─ baixo: raiz/quinta derivadas do acorde
   │           → sfizz + Fashionbass (CC0)
   ├─ bateria: kick/snare/hats/fill por compasso
   │           → sfizz + AVL Black Pearl (CC0)
   └─ piano: tríades em 1 e 3
               → FluidSynth + FluidR3_GM
   │
   └─ mix: EQ, compressão, reverb, loudnorm -14 LUFS
```

- MIDI separado por instrumento em `outputs\real_music\guitar_first\midi\`.
- Stems de áudio em `outputs\real_music\guitar_first\*.wav`.
- Mix final: `guitar_first.wav` (-14 LUFS) e `guitar_first_headroom.wav` (pico -3 dBFS).

---

## 2. Resultados medidos

| Métrica | Valor |
|---|---|
| Duração | 45,0 s |
| Sample rate | 48 kHz estéreo |
| Chroma vs fonte | **0,878** (banda PoC anterior: 0,836) |
| BPM | 117,45 |
| Tom (cifra) | D maior |
| Loudness | -14 LUFS / TP -1 |
| Áudio original | nenhum |

**Leitura:** a aderência harmônica subiu em relação ao PoC de banda. O violão, com voicings reais e strum humanizado, carrega melhor a harmonia; baixo/bateria/piano completam.

---

## 3. O que o roadmap acertou

- **Guitar-first é viável** e dá um resultado mais “banda” do que o FluidSynth GM sozinho.
- **MIDI separado** permite editar cada instrumento em DAW.
- **Humanização** (timing/velocity/strum) evita o efeito “bloco robótico”.
- **MVP sem VST3** já permite avaliar a estrutura antes de investir em plugins.

---

## 4. O que ainda não fecha

1. **VST3:** só `MODO BASS 2` está instalado; Ample Guitar/Bass, SSD5 e Addictive Drums não estão. O MVP usou sfizz/FluidSynth.
2. **Bateria:** padrão derivado de BPM/estilo, não do groove original; pode soar genérica.
3. **Piano:** FluidR3_GM é provisório; o roadmap pedia VST3.
4. **Cifra:** 11 eventos UNCERTAIN; um acorde errado contamina tudo.
5. **Performance:** o MVP usa strum humanizado, mas não as técnicas de especialista do unplugged v2 (slides, vibrato, bends, palm mute).
6. **Música inteira:** só 45 s.

---

## 5. Próximo passo

1. **Escuta** do pacote `outputs\real_music\guitar_first\listening\`.
2. Se a estrutura estiver boa: refinar bateria (groove por seção) e violão (técnicas de especialista).
3. Se o timbre for o gargalo: instalar **Ample Guitar M Lite II** (grátis) e avaliar `pedalboard` + VST3; MODO BASS 2 já está disponível para teste.
4. Só depois: música inteira e mix/master.

**Ferramentas:** sfizz, Emilyguitar, Fashionbass, AVL Black Pearl, FluidSynth, FluidR3_GM, pedalboard.
