# SCORE-PLAYBACK-0.1 — Contrato Intermediário de Reprodução

## Propósito

Representação intermediária **sem perda** do SCORE-0.1 para agendamento
determinístico de reprodução. Preserva toda a informação musical e incerteza
da fonte, sem inventar parâmetros de interpretação.

## Por que existe

- **SCORE-0.1** é um documento de notação: posições exatas em 480 divisões/quarter,
  sem expressão de performance (velocity, articulation, microtiming).
- **PERF-EVENTS-0.1** é o contrato de saída do performer: exige velocity,
  articulation, microtiming e usa grade de 16 subdivisões/compasso.
- A conversão direta é impossível **sem inventar dados** — exatamente o que o
  R1 proíbe.

`SCORE-PLAYBACK-0.1` fecha a lacuna: é a projeção fiel do SCORE para uma
forma que um motor de reprodução pode agendarc deferindo todas as decisões
de performer para uma etapa futura.

## Campos de topo

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `contract_version` | string | `"SCORE-PLAYBACK-0.1"` |
| `source_schema_version` | string | `"SCORE-0.1"` |
| `score_sha256` | string | SHA-26 do arquivo SCORE fonte (hex, minúsculo) |
| `divisions_per_quarter` | int | 480 |
| `event_count` | int | igual ao número de eventos fonte |
| `tracks` | array | um par `(part_id, voice_id)` por entrada no SCORE |

## Campos de trilha

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `part_id` | string | identificador de parte do SCORE |
| `voice_id` | string | identificador de voz do SCORE |
| `instrument` | string | `part.instrument` do SCORE |
| `family` | string | `part.family` do SCORE |
| `role` | string | `voice.role` do SCORE |
| `events` | array | todos os eventos desta `(part, voice)`, ordem original |

## Campos de evento

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `event_id` | string | identificador do evento no SCORE |
| `part_id` | string | parte de origem |
| `voice_id` | string | voz de origem |
| `kind` | string | `"NOTE"` \| `"PERCUSSION"` \| `"REST"` |
| `absolute_divisions` | int | posição absoluta a partir do compasso 1, batida 1, em divisões |
| `position` | objeto | `{bar, divisions}` — posição original do SCORE, preservada |
| `duration` | objeto | ver abaixo |
| `pitch` | objeto `{step, octave, alter, midi}` | apenas eventos `NOTE` |
| `percussion_role` | string | apenas eventos `PERCUSSION` |
| `tie_start` | bool | campo `tie_start` do SCORE, quando presente |
| `tie_stop` | bool | campo `tie_stop` do SCORE, quando presente |
| `source_evidence` | objeto | o `evidence` original do SCORE, **verbatim** |
| `reference_time` | objeto | `reference_time` do SCORE (âncora tempo-áudio), **verbatim** |
| `rest_reason` | string | `rest_reason` do SCORE, quando presente |
| `observed_intensity` | float | `observed_intensity` do SCORE, quando presente |
| `intensity_note` | string | `intensity_note` do SCORE, quando presente |
| `export_fill_divisions` | int | `export_fill_divisions` do SCORE, quando presente |
| `duration_proxy` | objeto | `duration_proxy` do SCORE, quando presente |
| `display_step` / `display_octave` | string/int | exibição de percussão, quando presente |
| `is_grace` / `technique` | bool/string | quando presentes e não-nulos |
| `observed_divisions` | string | fração racional exata (ex: `"228280440/237929"`), nunca float |
| `observed_seconds` / `quantization_deviation_divisions` | | quando presentes |

Campos com valor `null` no SCORE são tratados como ausentes e **não** aparecem
no evento de reprodução (nunca como `null` explícito).

## Duração

```json
{
  "known": true,
  "basis": "NOTATED_FROM_OBSERVED",
  "notated_divisions": 960
}
```

ou

```json
{
  "known": false,
  "basis": "OBSERVED_UNKNOWN",
  "unknown_reason": "drum_performance.json:method records band-limited ONSET detection only; ..."
}
```

- `known = true`: `notated_divisions` presente e `basis ∉ {OBSERVED_UNKNOWN, EXPORT_FILL}`.
- `known = false`: sem `notated_divisions`. **Nunca inventar um offset.**

## Política de ausência

`velocity`, `articulation` e `microtiming_ms` **não existem** neste contrato.
Não existem no SCORE e não devem ser inventados aqui. Um motor de reprodução
agendável precisa apenas de posição + duração + tipo; todos os outros
parâmetros pertencem a uma camada de performer futura.

## Invariantes

1. **Identidade composta**: `(part_id, voice_id, event_id)` é único e
   preservado. O mesmo `event_id` em vozes distintas permanece dois eventos
   distintos.
2. **Sem mutação**: o conversor não modifica o SCORE de entrada.
3. **Sem preenchimento artificial**: 227 eventos com duração desconhecida
   permanecem desconhecidos; 227 ataques percussivos permanecem sem fim
   inventado.
4. **Sem confiança convertida**: `evidence.confidence` nunca vira `velocity`.
5. **Sem rearticulação inferida**: é um concern do detector, não do SCORE.
6. **Frações exatas**: 480/quarter preserva tercinas exatamente (`480/3 = 160`);
   uma grade de 16 subdivisões não pode.

## Contagem efetiva do SCORE atual

| kind | count |
|------|-------|
| `NOTE` | 34 |
| `PERCUSSION` | 227 |
| `REST` | 114 |
| **Total** | **375** |

| duration basis | count | nota |
|----------------|-------|------|
| `OBSERVED_UNKNOWN` | 227 | `duration_beats` impossível sem inferência |
| `NOTATED_FROM_OBSERVED` | 129 | conversão aritmética possível (`/ 480`) |
| `STRUCTURAL` | 19 | autoridade questionável |

## Uso

```python
from rebuilder.score_playback import load_and_convert

doc = load_and_convert(Path("validation/m3_1/score.json"))
# doc["event_count"] == 375
# doc["tracks"][0]["events"][0]["absolute_divisions"] == 0
```

## Compatibilidade estrutural futura (análise, sem alterar interfaces)

- **Performers** (`bass_performer`, `drum_performer`): o adaptador
  (`pitched_renderer_adapter.py`) exige `musical_position{bar, beat,
  subdivision_position}`, `velocity`, `articulation`, `pitch{note_name,
  pitch_class, midi}`. SCORE-PLAYBACK-0.1 **não** os fornece.
- **Renderers**: `irgc_binding.py` exige `instrument`, `voice`, `bar`, `beat`,
  `subdivision_position`, `velocity`, `microtiming_ms`, `limb` — também **não**
  fornecidos.
- **Conclusão**: uma camada de performer futura lerá SCORE-PLAYBACK-0.1 e
  decidirá dinâmica, articulação e microtiming de forma explícita e
  documentada. O contrato intermediário garante que **nenhuma decisão de
  performer seja inventada silenciosamente** pelo conversor.