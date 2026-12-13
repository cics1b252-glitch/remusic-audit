# BASS INSTRUMENT PERFORMER v0.1 — Contrato

**Milestone:** M2R.13
**Entrada:** `PERF-INTENT-0.1` (instrument = `bass`)
**Saída:** `PERF-EVENTS-0.1`
**Implementação:** `rebuilder/bass_performer.py`
**Versão:** `BASS-PERFORMER-0.1`

---

## 1. FRONTEIRA DE RESPONSABILIDADE

O Bass Specialist já decidiu *o que* musicalmente: função, estratégia de
âncora, alvo, conexão, política de aproximação, densidade, registro
desejado, relação com a bateria, landmarks e identidade.

O Bass Performer decide apenas *como* executar isso de forma tocável:
pitch concreto, oitava, onset, duração, velocity, articulação, microtiming e
plocidade rítmica concreta.

O Performer **não** decide função musical. Onde a intenção é omissa ou
contraditória, o resultado é `UNRESOLVED` — nunca uma escolha musical
inventada.

---

## 2. CONTRATO DE EVENTO

Reaproveitado: `PERF-EVENTS-0.1`. Não existe `BASS-EVENTS-0.1`.

Cada evento:

```
event_id, instrument = "bass"
musical_position { bar, beat, subdivision_position }
bar, beat, subdivision_position
pitch { note_name, pitch_class, midi, register }
duration_beats, velocity, articulation, microtiming_ms
source_intent
harmonic_context { key, chord, chord_root_pc, chord_tones, confidence,
                   role, justification }
event_role, landmark_id, identity_requirement_id
provenance [ { stage, origin, epistemic, detail } ]
```

Proibido: chave SFZ, caminho de sample, patch, preset, kit, keyswitch.

`pitch.midi` é **o** campo de transporte. Não há campo `midi_key`.

---

## 3. RESOLUÇÃO DE PITCH

O pitch é derivado de: acorde atual, acorde anterior, próximo acorde,
função harmônica, `anchor_strategy`, `target_strategy`,
`connection_strategy`, `approach_policy`, `passing_note_policy` e
`register_intent`. Cada nota carrega uma `justification` textual em
`harmonic_context`.

### ANCHOR_ROOT
Resolve para a fundamental do acorde. A oitava é escolhida pelo Performer
(`place_in_register`), nunca fixa.

### ANCHOR_CHORD_TONE
`choose_chord_tone()` escolhe por **voice leading**, não ao acaso: minimiza
o movimento total (entrada pela nota anterior + saída em direção ao alvo
obrigatório). Empates resolvem deterministicamente para a fundamental e
depois para o centro do registro. O resultado é independente de seed e de
ordem de dicionário.

### TARGET_NEXT_ROOT
Quando `TARGET` está declarado, o evento de chegada resolve para
`root(next_chord)` no ponto harmônico correto. Gate: `TARGET_ARRIVAL_VALID`
verifica que o pitch **foi soado**, não apenas intencionado.

### Conexão
- `STEPWISE_CONNECT`: caminho diatônico **mais curto** até o alvo. Um
  intervalo de semitom não tem grau interno e portanto não gera nota de
  passagem — o movimento direto já é a conexão.
- `CHROMATIC_APPROACH`: vizinho de semitom do alvo, no lado de onde a linha
  vem. Registrados `approach_note`, `target_note` e a relação.
- `DIATONIC_APPROACH` / `NO_APPROACH`: quando `NO_APPROACH`, nenhuma nota de
  abordagem pode aparecer, mesmo que a estratégia de conexão peça uma.

### Passing notes
Só existem com `passing_note_policy` autorizado. Cada uma carrega
`source`, `destination`, direção e justificativa harmônica.

### Candidato explícito
Se a intenção nomear `candidate_pitch_class`, ele só é tocado se
`candidate_is_licensed()` confirmar que é tone da harmonia em vigor ou
vizinho de semitom do alvo. Caso contrário é descartado **e a descarte é
registrado** em `conflict_resolution.candidate_rejections`.

---

## 4. CONFIANÇA HARMÔNICA

`LOW` / `UNSPECIFIED` força `ANCHOR_ROOT`, `NO_APPROACH` e `NO_PASSING`.
O Performer **não** recupera certeza: um intent nunca sobe de banda de
confiança. `LOW` permanece `LOW` em cada evento.

---

## 5. RELAÇÃO COM A BATERIA

Interpretada semanticamente, **sem** stream de eventos de bateria. Só o
`drum_context` declarado.

`kick_anchor_positions()` converte a semântica declarada em posições de
grade: `BEAT_1 → {0}`, `BEATS_2_4 → {4, 8, 12}`.

| Relação | Realização | Verificação |
|---|---|---|
| `LOCK_WITH_KICK` | âncoras principais forçadas nas posições do kick; chegada também no anchor | todas as principais no anchor |
| `PARTIAL_LOCK` | âncoras do kick incluídas; restante vira `SUPPORT` | ≥1 principal no anchor |
| `INDEPENDENT_SUPPORT` | linha própria, sem alegar lock | nenhuma restrição posicional |
| `SPACE_AROUND_KICK` | conjunto de ataques adelgaçado na janela do kick | densidade da janela ≤ média do compasso |

`LOCK_WITH_KICK` não significa copiar todos os kicks.

**Honestidade epistêmica:** se a relação declara um lock mas o contexto não
declara anchor, `verifiability = NOT_VERIFIABLE_NO_DECLARED_ANCHOR` e
`ok = None`. O Performer nunca afirma um lock que não pôde verificar.

---

## 6. REGISTRO

Faixas do instrumento, independentes de renderer:

| Register | Faixa (MIDI) |
|---|---|
| `LOW` | 28–48 |
| `LOW_MID` | 33–57 |
| `MID` | 40–64 |

Cada faixa cobre ~2 oitavas. Um registro estreito o bastante para conter
uma única instância de uma classe de altura forçaria todo intervalo a
doblar para baixo — o registro largo é requisito musical, não conveniência.

---

## 7. FEASIBILIDADE FÍSICA

`MAX_SIMULTANEOUS = 1`. Sem sobreposição contraditória.

Política de intervalo: salto ≤ 12 semitonos é livre. Acima disso exige
**razão presente no evento** — `TARGET`, `PASSING` ou `APPROACH` em uma das
duas pontas. `ANCHOR` **não** é razão: um salto de oitava entre duas
âncoras comuns não tem justificativa musical e reprova o gate.

Não implementa fingering detalhado. Se a solução violar a intenção,
o resultado é `UNRESOLVED` — jamais relaxar a restrição.

---

## 8. SILÊNCIO

Intent `SILENT` / `BREAK` → `EVENT_COUNT = 0`, com
`silence_realization = true` e landmark realizado como `SILENCE`. Nenhum
ghost bass, pickup, sustain ou release é inventado para preencher vazio.

---

## 9. PROVENANCE

Todo evento carrega:

1. `SPECIALIST_INFERENCE` / `INFERRED` — a decisão musical do Specialist.
2. `PERFORMER_REALIZATION` / `GENERATED` — o pitch concreto.

Pitch concreto é **sempre** `PERFORMER_REALIZATION`, nunca `OBSERVED`.

---

## 10. DETERMINISMO

Mesmo intent + mesma seed → representação byte-idêntica.

Seed diferente pode variar **apenas**: velocity dentro da faixa, microtiming
dentro do limite, escolha de oitava quando várias são igualmente válidas.

**Não pode** variar: target obrigatório, função harmônica, landmark,
silêncio, direção do identity run, section role.

---

## 11. GATES

`INTENT_VALID`, `HARMONY_VALID`, `PITCH_CONSISTENCY_VALID`,
`PITCH_RANGE_VALID`, `REGISTER_VALID`,
`RHYTHM_VALID`, `DURATION_VALID`, `VELOCITY_VALID`, `MICROTIMING_VALID`,
`PHYSICAL_FEASIBILITY_VALID`, `TARGET_ARRIVAL_VALID`,
`DRUM_RELATIONSHIP_VALID`, `LANDMARK_REALIZATION_VALID`,
`IDENTITY_REALIZATION_VALID`, `PROVENANCE_VALID`,
`DETERMINISM_POLICY_VALID`, `RENDERER_INDEPENDENCE_VALID`.

Nenhum é hardcoded `TRUE`. Um intent malformado move gates para `False`.

---

## 12. IDENTITY REQUIREMENTS — resolvido no M2R.13.1

> **SUPERADO pelo M2R.13.1.** O texto original desta seção registrava um
> vazamento de contrato. Ele está corrigido; o histórico é preservado abaixo.

O `need` do M2R.12 declarava, para o CASE G:

```json
"required_behaviors": [{"direction": "ASCENDING", "function": "TRANSITION",
                        "structural_position": "PRE_TRANSITION",
                        "target": "NEXT_CHORD", "importance": "REQUIRED"}]
```

O `PerformanceIntent` produced pelo Specialist **não transportava** esse
bloco: apenas `landmark_compliance`, que preserva `function` e
`structural_position` mas **perde `direction`**.

### Correção

`specialist_core.intent_identity_requirements()` carrega cada comportamento
REQUIRED do Need para o Intent sob nomes neutros de instrumento:

| Need | Intent |
|---|---|
| `direction` | `constraints.melodic_direction` |
| `target` | `constraints.target` |
| `harmonic_relationship` | `constraints.harmonic_relationship` |
| `rhythmic_contour` | `constraints.rhythmic_contour` |
| `function` | `musical_function` |
| `structural_position` | `structural_position` |
| — | `requirement_id` gerado (`BASS-IDENTITY-00`) |

Um campo ausente no Need **permanece ausente** no Intent. Um `None` explícito
seria lido como valor declarado.

`variation_allowed` tem default explícito
(`passing_notes`/`ornamentation` = False; `articulation`/`microtiming`/`voicing`
= True), representing o limite conservador de variação, não um valor musical
inventado.

**`PERF-INTENT-0.1` não mudou de versão.** `PerformanceIntent` é um wrapper
transparente sem allowlist de campos, então a extensão é aditiva e
retrocompatível: intents anteriores, sem o campo, continuam válidos.

### Resultado

CASE G: `direction_declared = ASCENDING`, `direction_observed = ASCENDING`,
`IDENTITY_TRACEABILITY = VERIFIED`, `IDENTITY_REALIZATION_VALID = PASS`.

O teste negativo (ASCENDING declarado, DESCENDING realizado) reprova o gate:
a existência de uma direção observada nunca é prova de que uma direção
declarada foi satisfeita.

### Limitação remanescente

O `drum_specialist.py` (congelado) tem a mesma omissão. O helper compartilhado
está disponível para ele; aplicar é decisão de um marco futuro.

---

## 13. PITCH — semântica esclarecida no M2R.13.1

`pitch.midi` foi classificado como **MUSICAL_PITCH**: uma codificação numérica
derivada de um pitch musical canônico, não autoridade de renderer.

- Campo canônico: `note_name` (nota + oitava).
- Campo derivado: `midi`, inverso exato via `name_to_midi()`.
- Convenção de oitava: `SCIENTIFIC_PITCH_NOTATION_MIDDLE_C_EQUALS_C4`
  (`midi 60 = C4`), declarada em `OCTAVE_CONVENTION`.
- Gate novo: `PITCH_CONSISTENCY_VALID` reprova um evento em que `note_name` e
  `midi`-cartão não coincidem.

Round-trip exato verificado para os 128 valores de 0 a 127, incluindo oitavas
negativas (`C-1`).

**Não renomeado.** O nome `midi` descreve precisamente a codificação; a
ambiguidade estava na ausência de um invariante, não no nome.

### Fronteira com o renderer

| | Semântico | Numérico | Quem decide |
|---|---|---|---|
| Bateria | `voice` (nome) | `renderer_key` | Renderer Adapter |
| Pitched | `note_name` | `pitch.midi` | Performer (12-TET) |

`38` significa SNARE apenas sob o kit que mapeia; `38` significa D2 sob
qualquer renderer. Não são a mesma coisa.

O `irgc_binding.py` congelado **não tem conceito de pitch**: exige `voice` e
mapeia apenas vozes de bateria. `PITCHED_RENDERER_SUPPORT = NOT_IMPLEMENTED` —
isto **não** é defeito do M2R.13.

### Limitação: enharmônicos

`note_name` usa afinação sustenhida derivada do valor numérico. `C#` e `Db`
compartilham um único spelling, então a função harmônica de um spelling não é
representável ainda. Documentado como limitação futura; não tratado aqui.

---

## 14. NÃO INCLUÍDO

Sem leitura de stem, sem análise de performance original, sem Bass Library,
sem MATCH/HYBRID de baixo, sem render, sem GUI, sem database, sem
embeddings, sem serviço externo.