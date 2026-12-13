# Unplugged v2 — performance de especialista

**Data:** 2026-11-14
**Escopo:** 45 s de “Eu só posso agradecer”, violão acústico + cajón, sem áudio original.
**Objetivo confirmado:** a meta final é a **banda completa**; esta é a lapidação do unplugged.

---

## 1. O que mudou em relação ao v1

| Item | v1 | v2 |
|---|---|---|
| Violão | strum fixo, notas limpas | arpejo/strum, **slides**, **vibrato**, **hammer-on**, **palm mute aproximado**, **bend** |
| Dinâmica | velocity fixa | 4 camadas de velocity + round robins + variação |
| Cajón | padrão fixo | 5 regiões, ghosts, fills, rolls, humanização |
| Andamento | 100% | 100%, 85%, 75% |

### Técnicas de violão

- **Slide:** pitch bend de -1 semitom até a nota, nas trocas de acorde.
- **Vibrato:** LFO de 5,5 Hz / ±12 cents no baixo, no fim de frases.
- **Hammer-on:** segunda nota sobreposta, sem re-ataque forte.
- **Palm mute:** nota curta e fraca (aproximação — a biblioteca não tem samples de palm mute).
- **Bend:** nota final de frase com bend de +2 semitons.

### Cajón

- Teclas 48–52 (graves/slap), 53–54 (laterais).
- Ghost notes em 8ths, fills em 16ths a cada 4 compassos, rolls no fim.
- Timing e velocity humanizados (jitter ±8 ms / ±4).

---

## 2. Resultados medidos

| Versão | Duração | BPM | LUFS |
|---|---|---|---|
| 100% | 45,3 s | 117,45 | -14,0 |
| 85% | 53,3 s | 99,38 | -14,0 |
| 75% | 60,4 s | 86,13 | -14,0 |

- Chroma vs fonte: **0,847** (100%), 0,838 (85%), 0,837 (75%).
- Tom: D maior/B menor (relativa) — compatível.
- Violão: 218 notas, 58 eventos de pitch bend.
- Cajón: 221 notas.

---

## 3. O que ouvir

`outputs\real_music\unplugged_v2\listening\`

| # | Arquivo | O que é |
|---|---|---|
| 01 | fonte com voz | referência |
| 02 | unplugged 100% | andamento original |
| 03 | unplugged 85% | um pouco mais lento |
| 04 | unplugged 75% | bem mais lento |
| 05 | violão 75% | só violão (técnicas) |
| 06 | cajón 75% | só cajón (groove) |
| 07 | v1 mecânico 100% | comparação com a versão anterior |

---

## 4. Limites honestos

- **Palm mute** é aproximado por nota curta/fraca; não há sample de palm mute.
- **Hammer-on** é sobreposição de notas; não há sample legato real.
- **Pitch bend é global** no instrumento; a programação evita notas simultâneas nos momentos de bend/vibrato, mas é uma aproximação.
- **Cajón programado**, humanizado por regras, não tocado por humano.
- 45–60 s, não a música inteira.
- Cifra com 11 eventos UNCERTAIN.

---

## 5. Próximo passo

1. Escolher o andamento (100/85/75).
2. Se as técnicas soarem “de músico”: estender para a música inteira e, depois, banda completa.
3. Se ainda soar mecânico: o gargalo é a programação de performance; posso investir em mais articulações/variações ou migrar para uma biblioteca com legato/palm mute reais.
