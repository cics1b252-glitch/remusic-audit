# BASS MODEL GAPS v0.1 - Especificacao

**Milestone:** M2R.15
**Escopo:**-extensoes aditivas de `PERF-NEED-0.1` / `PERF-INTENT-0.1`
**Implementacao:** `rebuilder/specialist_core.py`, `rebuilder/bass_specialist.py`,
`rebuilder/bass_performer.py`
**Versoes:** `BASS-SPECIALIST-0.1`, `BASS-PERFORMER-0.1` (nao alteradas)

---

## 1. O QUE ESTE MARCO FAZ, E O QUE NAO FAZ

O M2R.14 analisou a performance de baixo observada e registrou cinco lacunas
de modelo. Este marco **adiciona as capacidades que faltavam**. Nao reconstrói a
linha observada, nao otimiza para reproduzir os 14 eventos observados e nao
cria a Bass Library.

A distincao que atravessa este documento:

> A analise de referencia justifica **por que** a capacidade existe.
> Ela nao e **o que** a capacidade produz.

Nenhum evento, pitch, onset ou sequencia de duracao observada aparece em
qualquer contrato, default ou gate. Verificacao em
`validation/m2r15/model_gap_traceability.json`
(`observed_reference_not_copied`) e checagem executavel em
`tests/test_bass_model_gaps.py::TestReferenceFirewall`.

**Contratos inalterados:** `PERF-NEED-0.1`, `PERF-INTENT-0.1`,
`PERF-EVENTS-0.1`. Nenhuma versao subiu. Todo campo novo e opcional e, quando
ausente, o comportamento anterior e preservado.

---

## 2. GAP-01 - SILENCIO ESTRUTURAL

### 2.1 O que faltava

O M2R.14 mediu 41.8% de silencio e 8 compassos em que a bateria continua
tocando enquanto o baixo esta ausente. O modelo so tinha densidade: uma
quantidade. Densidade zero nao distingue "decidi calar" de "nao tenho dado",
e nao distingue uma decisao de uma falha.

### 2.2 O que foi implementado

`activity_intent` no `musical_solution`, com `rest_spans`:

```text
activity_intent   ACTIVE | SPARSE | REST
rest_spans        [{ start_bar, end_bar, importance, reason? }, ...]
```

- `ACTIVE` - toca.
- `SPARSE` - toca, mas com espaco. Atribuido quando a densidade declarada e
  baixa (<= 0.35) e nenhuma decisao de silencio foi tomada.
- `REST` - **decisao** de nao tocar, sempre acompanhada de `rest_spans`.

O Specialist declara `REST` quando `arrangement_intent.rest_spans` existe, ou
quando o papel e `SILENT`/`REST`, ou quando ha um landmark BREAK.

### 2.3 Silencio intencional != BREAK != UNRESOLVED

Sao tres coisas distintas e o resultado as distingue:

| Estado | Significado | Como se realiza |
|---|---|---|
| `STRUCTURAL_REST` | a secao continua, a bateria toca, este jogador escolheu nao tocar | 0 eventos no span |
| `BREAK_LANDMARK` | a secao parou; um landmark ordenou o silencio | 0 eventos |
| `UNRESOLVED` | a intencao nao pode ser satisfeita como declarada | payload sem `musical_solution` |

Um `REST` parcial **nao** produz `silence_realization`: ele produz os eventos
das barras que o span nao cobre. Um rest que engolisse o intervalo inteiro
satisfaria um `ENTRY` obrigatorio por ausencia, o que nao e uma entrada.

### 2.4 Escopo do span

O span silencia **os compassos que nomeia**, nao o intervalo alvo:

- span cobrindo todo o intervalo -> `0 eventos`, `silence_realization = true`;
- span parcial -> barras do span silenciadas, demais barras realizadas;
- um landmark exigido continua sendo realizado pelos eventos de verdade.

Um span malformado (barras ilegiveis, `end_bar < start_bar`, campos faltando)
**falha o contrato**: o Specialist fica `UNRESOLVED`, `STRUCTURAL_REST_VALID`
vai a `false` e nenhuma solucao e emitida. `_bars_covered_by` tambem ignora
spans malformados como segunda linha de defesa, para que um span ruim nunca
apague musica que nao se pediu para apagar.

---

## 3. GAP-02 - RELACAO CONTEXTUAL COM A BATERIA

### 3.1 O que faltava

O M2R.14 mediu alinhamento com o kick de 0.80 na familia de groove `GF_A` e
0.25 na `GF_B`. Uma relacao unica por intencao nao consegue representar isso.

### 3.2 O que foi implementado

```text
drum_relationship_policy
  default               LOCK_WITH_KICK | PARTIAL_LOCK
                        INDEPENDENT_SUPPORT | SPACE_AROUND_KICK
  contextual_overrides  [{ context_type, context_value, relationship }, ...]
```

Contextos sao **musicais**, nunca posicionais:

```text
context_type  PHRASE_POSITION | GROOVE_FAMILY | TRANSITION_STATE | SECTION
```

Um override com `bar_from`/`bar_to` e **rejeitado** pelo validador: numero de
compasso codificaria esta musica e nao sobreviveria a outro excerto.

### 3.3 Precedencia e resolucao

Precedencia documentada:
**landmark obrigatorio > identity requirement > relacao contextual > default.**

O Performer resolve a relacao **por compasso** em
`_resolve_drum_relationship`, devolvendo tambem a razao. O `default` declarado
prevalece quando nenhum contexto casa; sem default declarado, prevalece o
`drum_relationship` pre-M2R.15. Cada evento carrega `drum_relationship`, e o
resultado mantem `drum_relationship` para compatibilidade.

---

## 4. GAP-03 - ANTECIPACAO HARMONICA

### 4.1 O que foi implementado

```text
harmonic_change_timing
  timing          ON_CHANGE | ANTICIPATE | DELAY | CONTEXTUAL
  unit            SUBDIVISION | BEAT
  window_beats    float > 0
  target_chord    simbolo do acorde alvo
  asserted        booleano
  justification   texto
```

### 4.2 ON_CHANGE e o default

`ON_CHANGE` e o default e preserva todo comportamento historico. `ANTICIPATE`
nunca e default.

O tempo e expresso em **tempo musical** (`window_beats`), nao em milissegundos.
Nao existe regra de 300 ms no contrato. A evidencia do M2R.14 mediu antecipações
de 0.095-0.107 s a 116.06597 BPM - cerca de 0.2 beat. Essa medicao motivou a
unidade; ela **nao** foi gravada como regra universal.

### 4.3 Incerteza nunca vira assertividade

`ANTICIPATE` so e `asserted: true` quando o proximo acorde e legivel
(`chord_symbol_is_readable`) e a confianca harmonica e `HIGH` ou `MEDIUM`.
Caso contrario o Specialist registra `asserted: false` com justificativa e cai
para `ON_CHANGE`. Um acorde incerto nao recebe alvo antecipado assertivo.

### 4.4 Realizacao

A chegada antecipada usa a **mesma** fundamental do alvo normal - so o
tempo muda. O slot antecipado precisa ser um slot de ataque real: se a janela
cair numa posicao que o compasso nao ataca, usa-se o slot anterior mais proximo
em vez de inventar um ataque. O evento recebe `event_role = TRANSITION_TARGET`.

Gate `ANTICIPATION_TARGET_VALID`: se `ANTICIPATE` foi pedido, o alvo precisa ter
sido realmente soado; se nao foi pedido, nenhum `TRANSITION_TARGET` pode
aparecer. Um downgrade silencioso nao passa.

---

## 5. GAP-04 - ARTICULACAO POR EVENTO

### 5.1 O que foi implementado

```text
articulation_policy
  default                SHORT | SUSTAINED | CONNECTED | ACCENTED | MUTED
  by_event_function      { ANCHOR | SUPPORT | TARGET | PASSING | APPROACH
                           | TRANSITION_TARGET : articulacao }
```

O Specialist possui a **politica**. O Performer **aplica** a politica ao evento
que esta realizando e registra o motivo em `articulation_basis`. O Performer
nao decide articulacao globalmente; `_resolve_articulation` escolhe entre a
regra por funcao e o default, sempre com procedencia.

Chavear por um papel que o Performer nao emite e erro de contrato
(`validate_articulation_policy`). Nenhuma tecnica e afirmada: `SUSTAINED` e um
proxy de duracao, nao uma articulacao fisica identificada.

---

## 6. GAP-05 - CONEXAO NAO DEGRAU

### 6.1 O que foi implementado

```text
connection_policy
  strategy                     STEPWISE_CONNECT | REPEAT_OR_HOLD
                               | LEAP_CONNECT | NONE
  target                       simbolo do acorde alvo
  harmonic_justification       texto obrigatorio para LEAP_CONNECT
  direction                    ASCENDING | DESCENDING (opcional)
  maximum_interval_semitones   inteiro > 0 (opcional)
```

### 6.2 LEAP_CONNECT nunca e default

`STEPWISE_CONNECT` e o default e permanece como esta. `LEAP_CONNECT` exige
`target` **e** `harmonic_justification`: um salto sem alvo declarado e um salto
arbitrario, e o validador rejeita. So o Need concede a licenca
(`arrangement_intent.leap_connect.enabled`).

O salto so e realizado se `strategy == LEAP_CONNECT` **e** houver alvo **e**
justificativa. Ele respeita `direction`, `maximum_interval_semitones` e o
registro, e exige intervalo de pelo menos 4 semitons para ser um salto.

### 6.3 Politica de intervalo maximo

O limite de feasibilidade do Performer (`MAX_INTERVAL_WITH_REASON = 19`)
**nao** foi adotado do valor observado (14 semitons). Sao coisas diferentes:

- o intervalo observado de 14 semitones e **evidencia** de que tal salto e
  executavel;
- o limite do Performer e **politica de executabilidade**.

Um salto licenciado e limitado pelo intent **e** pela politica de
executabilidade. `connection_strategy_validation.json` registra
`observed_value_adopted_as_policy: false`.

---

## 7. PERMISSAO DE VARIACAO - TRI-ESTADO

### 7.1 A divida

O M2R.13.1 padronizava cada dimensao de `variation_allowed` para um booleano.
`False` afirmava "proibido" para algo que o Need nunca declarou. Ausencia de
restricao nao e proibicao.

### 7.2 O modelo

```text
PERMISSION_UNSPECIFIED | PERMISSION_ALLOWED | PERMISSION_FORBIDDEN
```

Dimensoes: `passing_notes`, `ornamentation`, `articulation`, `microtiming`,
`voicing`.

Origem explicita em `variation_allowed_origin`:

- `DEFAULT_POLICY_NOT_DECLARED_BY_NEED` - o Need nao falou; a politica
  conservadora do modulo se aplica e a procedencia diz isso;
- `ARRANGER_REQUIREMENT` - o Need declarou; e uma exigencia do arranjador.

`UNSPECIFIED` **nao** proibe. Significa que ninguem declarou preferencia.

---

## 8. FIREWALL DA ANALISE DE REFERENCIA

`analysis/bass_performance_*.json` e `analysis/bass_generalizability_candidates.json`
sao evidencia de engenharia. Nenhum modulo de geracao pode os ler em runtime.

`REFERENCE_FIREWALL_VALID` existe nos dois modulos e e **executavel**: verifica
se o namespace do proprio modulo contem algo vindo da analise
(`generation_namespace_is_clean`). Deliberadamente **nao** verifica `sys.modules`,
porque importar a analise num modulo alheio nao e propriedade deste modulo e
faria uma geracao correta falhar por motivo de terceiro.

A varredura exaustiva por AST vive nos testes, onde ler arquivos e gratis. O
scanner e verificado contra violacoes injetadas (import, `read_text`, `open`,
`load`), de modo que um scanner que nunca falha nao prova nada.

O Specialist tambem **nao importa o Performer**: a fronteira Specialist ->
Performer seria invertida.

---

## 9. PROVENANCE

- `articulation_basis` em **todo** evento, dizendo se veio de regra por funcao
  ou do default.
- `drum_relationship` por evento, com a razao da escolha contextual.
- `silence_reason` e `rest_is_break` quando a realizacao e silencio.
- `variation_allowed_origin` por identity requirement.
- `justification` por evento, herdada do M2R.13.

---

## 10. GATES

Specialist: **22** (13 anteriores + 9 novos).
Performer: **26** (17 anteriores + 9 novos). Nenhum gate e `True` fixo.

| Gate novo | Specialist | Performer |
|---|---|---|
| `ACTIVITY_INTENT_VALID` | sim | sim |
| `STRUCTURAL_REST_VALID` | sim | sim |
| `CONTEXTUAL_DRUM_RELATIONSHIP_VALID` | sim | sim |
| `HARMONIC_CHANGE_TIMING_VALID` | sim | sim |
| `ANTICIPATION_TARGET_VALID` | sim | sim |
| `EVENT_ARTICULATION_POLICY_VALID` | sim | sim |
| `CONNECTION_STRATEGY_VALID` | sim | sim |
| `REFERENCE_FIREWALL_VALID` | sim | sim |
| `VARIATION_PERMISSION_VALID` | sim | sim |

`STRUCTURAL_REST_VALID` e `ACTIVITY_INTENT_VALID` entraram em `CRITICAL_GATES`
do Specialist: silencio mal declarado nao pode ser uma escolha opcional.

---

## 11. COMPATIBILIDADE

- Contratos nao mudaram de versao.
- Booleanos historicos de `variation_allowed` continuam executando como a
  decisao que executavam, com origem rotulada para nao falsificar procedencia.
- Intents pre-M2R.15 sem os campos novos produzem exatamente os mesmos eventos:
  regressao A 8, B 8, C 29, D 0, E 4, F 8, G 17, H 0, I 65, J 8.
- O renderer adapter (`irgc_binding.py`) permanece **congelado**. Ele exige
  `voice` e nao tem conceito de pitch, portanto
  `PITCHED_RENDERER_SUPPORT = NOT_IMPLEMENTED` continua valendo.

---

## 12. FORA DE ESCOPO

Bass Library (0 entradas, PL-0.1 intacta), render de baixo, guitarra, piano,
GUI, database, qualquer promocao de kit. Nenhuma escolha de kit vencedor foi
feita.

---

## 13. INCONSISTENCIA OBSERVADA NA DOC

`docs/BASS_SPECIALIST_V0_1_SPEC.md` esta em ingles, enquanto
`docs/BASS_PERFORMER_V0_1_SPEC.md` e este documento estao em PT-BR. A regra do
projeto e documentacao em PT-BR com identificadores em ingles. Nao alterei a
spec do Specialist porque ela esta congelada no M2R.12; registro aqui para
decisao posterior.
