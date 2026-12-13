# Stack de Áudio Open-Source — Avaliação e Decisão

**Data:** 2026-11-14
**Contexto:** REMUSIC / Instrumental-Rebuilder, CPU-only (i5-3470S, 4 threads, 32 GB), sem GPU.
**Objetivo:** escolher modelos e ferramentas free/open-source que realmente sirvam para transformar músicas reais em playbacks instrumentais utilizáveis.

---

## 1. Critérios

1. **Licença utilizável** (MIT/Apache/CC0; evitar pesos non-commercial se houver uso comercial).
2. **Roda em CPU** em tempo aceitável (minutos, não horas).
3. **Cobre a função**: geração, cover, separação, transcrição ou render de instrumento.
4. **Instalável sem admin**, com pesos em D:.

---

## 2. Geradores musicais

| Modelo | Licença | Tamanho | CPU? | Papel no projeto | Decisão |
|---|---|---|---|---|---|
| **ACE-Step 1.5 Turbo** | **MIT** ([repo](https://github.com/ace-step/ACE-Step-1.5)) | ~4,5 GB (Turbo) | Sim, ~10–15 min/45 s | geração texto→música e **Cover** com `src_audio` | **Adotado** (já instalado) |
| MusicGen (audiocraft) | código MIT; **pesos CC-BY-NC 4.0** ([repo](https://github.com/facebookresearch/audiocraft)) | 300M–3,3B | Sim, mas lento no 3,3B | texto/melodia, trechos ≤30 s | Reserva; **não comercial** |
| Stable Audio Open | código MIT; **pesos Stability Community License** ([repo](https://github.com/Stability-AI/stable-audio-tools)) | ~1,1B | Sim, lento | loops, SFX, texturas | Não é prioridade: fraco em música estruturada |
| YuE | verificar licença | ~7B | Muito pesado | música completa | **Rejeitado** para esta máquina |

**Decisão:** ACE-Step 1.5 é o único gerador full-song com licença MIT e CPU viável. É a espinha dorsal.

---

## 3. Separação de fontes

| Modelo | Licença | SDR vocais (benchmark) | CPU? | Papel | Decisão |
|---|---|---|---|---|---|
| **Demucs htdemucs_ft** | **MIT** ([repo](https://github.com/facebookresearch/demucs)) | **9,19** | Sim | separar vocal/instrumental de música real; **detectar vazamento vocal** no Cover | **Adotado** |
| Demucs htdemucs | MIT | 8,53 | Sim, mais rápido | versão rápida para triagem | adotado como fallback |
| MDX-Net (mdx_extra_q) | varia por checkpoint | 9,04 vocais / 11,49 drums | Sim | alternativa | avaliar só se Demucs falhar |

Fonte dos SDR: [benchmark StemSplit 2026](https://huggingface.co/datasets/StemSplitio/stem-separation-benchmark-2026).

**Uso duplo:** (a) gerar o instrumental de referência a partir da música real; (b) medir energia do stem vocal do Cover para estimar vazamento de voz.

---

## 4. Transcrição e instrumentos (rota MIDI, secundária)

| Ferramenta | Licença | Papel | Decisão |
|---|---|---|---|
| Basic Pitch | Apache-2.0 ([repo](https://github.com/spotify/basic-pitch)) | áudio→MIDI, pitch bend | opcional; polifonia é lossy |
| sfizz | BSD-2 | render SFZ | instalar se a rota MIDI voltar |
| FluidSynth | LGPL | render SoundFont | já usado em validações antigas |
| sfzinstruments | CC0/CC-BY (76 repos) | pianos, cordas, bateria, órgãos | biblioteca gratuita para a rota MIDI |
| Rubber Band | GPL | time/pitch | utilitário |

**Decisão:** a rota MIDI não é o caminho principal; fica como apoio se precisarmos regenerar um instrumento específico.

---

## 5. O achado que muda a validação do Cover

O paper do ACE-Step 1.5 indica que `audio_cover_strength`:

- **≥ 0,4** → o modelo tende a **copiar** a música original;
- **≤ 0,2** → perde conteúdo tonal e deixa de ser reconhecível como cover;
- **~0,3** → ponto de equilíbrio usado como baseline justo.

Fonte: [arXiv 2610.26684](https://arxiv.org/abs/2610.26684).

**Consequência prática:** nosso teste em 0,85 não é o cenário de playback; o teste decisivo é **0,3**. Em 0,85 o Cover preservou tom/BPM, mas a correlação de envelope com a fonte foi baixa (0,14) — não é cópia, mas também não é o alvo.

---

## 6. Stack escolhida para esta máquina

```
música real (WAV/MP3/M4A)
   ├─ Demucs htdemucs_ft ──► instrumental de referência (fidelidade)
   └─ ACE-Step Cover 0.3 ──► performance nova preservando tom/BPM
                              │
                              └─ Demucs no resultado ──► mede vazamento vocal
```

- **Fidelidade:** Demucs (instrumental original sem voz).
- **Musicalidade/naturalidade:** ACE-Step Cover 0.3.
- **Validação:** chroma/DTW, tom, BPM, correlação de envelope + escuta humana.
- **Custo:** cada Cover ~10–15 min; Demucs ~5–15 min por trecho de 45 s em CPU.

---

## 7. O que falta instalar/decidir

1. ~~Demucs~~ — instalado em `D:\FERRAMENTAS\venvs\demucs` (torch 2.15 CPU).
2. Pesos do Demucs — baixar no primeiro uso para `D:\FERRAMENTAS\torch-cache`.
3. Basic Pitch — só se a rota MIDI for retomada (TensorFlow é pesado).
4. sfizz + SFZ — só se precisarmos renderizar instrumento isolado.

**Regra:** nada em C:; pesos e caches em D:.
