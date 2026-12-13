# DRUM SPECIALIST v0.1 — FUTURE TEST PLAN

Test plan only. The Drum Specialist is NOT implemented; no test below exists
as code yet. This document defines what must be covered before v0.1 can be
considered verified.

## Contract and state machine

- valid PerformanceNeed is accepted and routed
- malformed PerformanceNeed → UNRESOLVED (never a fabricated solution)
- full happy path reaches READY through every state in order
- invalid transitions are rejected: UNRESOLVED→READY, UNRESOLVED→PARTIAL,
  READY→RESOLVING, PARTIAL→READY, RECEIVED→RESOLVING, any →READY skipping
  VALIDATING_SOLUTION
- UNRESOLVED→READY requires a new resolution pass with new evidence

## Resolution modes

- MATCH selects an adequate library candidate
- HYBRID transforms a partially compatible candidate
- GENERATE produces a new solution without a library candidate
- GENERATE remains deterministic and provenance-bearing (never random)
- no compatible library candidate → GENERATE or UNRESOLVED, as policy dictates

## Musical situations

- rest bar produces silence and is not filled with ornamentation
- break is preserved with its function
- transition in and out are both satisfied
- fill is realized with its function and resolution target
- section entry is intentional, not a restart
- section exit is intentional
- ghost notes stay below backbeat level
- groove-family identity is not collapsed between families

## Constraints and feasibility

- density limit violations are rejected
- limb feasibility violations are rejected (2 hands / 2 feet / 4 voices)
- required landmark conflict → UNRESOLVED, never silent success

## Determinism and seed

- deterministic replay: identical inputs replay byte-identical PerformanceIntent
- determinism policy is satisfied for READY intents
- seed variation changes only permitted detail
- seed cannot change landmarks, structure, musical function or identity rules

## Provenance and isolation

- renderer independence: PerformanceIntent and resolution never depend on any
  concrete renderer, sample set or plugin
- every behavioural claim carries provenance and epistemic class
- GENERATED is never classified as OBSERVED
- PerformanceIntent contains no renderer, sample or MIDI note reference
- output is independent of any renderer and of library contents being reordered
- library independence: selection is symbolic, not embedding-based

## Context handling

- UNKNOWN context degrades gracefully to PARTIAL
- PARTIAL is distinguishable from READY and from UNRESOLVED
- insufficient context produces UNRESOLVED with the unmet requirement recorded

## Acceptance gates

Each gate is independently verifiable; a critical failure yields UNRESOLVED:
CONTRACT_VALID, INSTRUMENT_FEASIBLE, GROOVE_COMPATIBLE,
STRUCTURE_COMPATIBLE, LANDMARKS_PRESERVED, IDENTITY_CONSTRAINTS_SATISFIED,
DENSITY_WITHIN_BUDGET, ENSEMBLE_ROLE_COMPATIBLE, PROVENANCE_VALID,
DETERMINISM_POLICY_SATISFIED.

## Out of scope for these tests

Renderer output, audio quality, kit selection, and perceptual preference.
Those belong to rendering and A/B evaluation stages, not to the Specialist.
