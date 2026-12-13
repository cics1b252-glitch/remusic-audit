# DRUM SPECIALIST v0.1 — SPECIFICATION

Document-only specification. No implementation. Baseline evidence: M2R.2B,
M2R.3B, M2R.5, M2R.6.

Frozen perceptual evidence: `M2R6_PERCEPTUAL_EVIDENCE =
CONTEXT_DEPENDENT_PREFERENCE`; `M2R5_PERCEPTUAL_RESULT =
CONTEXT_DEPENDENT_NO_CONCLUSIVE_ADVANTAGE`; `M2R5_DEGRADATION_DETECTED =
NOT_DEMONSTRATED`. SESSION_1 (HEADPHONES, 1 listener) EQUIVALENT in both kits.
SESSION_2 (SPEAKER / SOUND SYSTEM, 2 listeners) overall preference =
M2R.3B + Red Zeppelin. SESSION_2 is a **set comparison** and does NOT isolate
performance from renderer/kit.

## 1. INPUT CONTRACT — PerformanceNeed

```text
contract_version
song_id
instrument              = "drums"          (required, fixed in v0.1)

target:
  section_id
  start_bar
  end_bar
  role

musical_context:
  tempo
  meter
  groove
  subdivision
  feel
  energy
  density
  phrase_position
  previous_context
  current_context
  next_context

arrangement_intent:
  role
  function
  energy
  density
  interaction_requirements
  transition_requirements

identity_requirements:
  landmarks
  structural_requirements
  rhythmic_requirements
  required_behaviors

library_policy
similarity_policy
generation_policy
```

**Prohibition**: no SFZ path, VST identifier, sample name, MIDI note number or
renderer reference may appear anywhere in PerformanceNeed. The need is
instrument- and renderer-agnostic.

## 2. OUTPUT CONTRACT — PerformanceIntent

```text
contract_version
instrument              = "drums"
resolution_mode         = MATCH | HYBRID | GENERATE

musical_solution:
  role
  groove_family
  variation_character
  kick_behavior
  snare_behavior
  hat_behavior
  ghost_behavior
  fill_behavior
  transition_behavior
  phrase_behavior
  density
  energy
  articulation_intent

constraints
landmark_compliance
provenance
confidence
status                 = READY | PARTIAL | UNRESOLVED
```

**PerformanceIntent is NOT MIDI, NOT WAV, and is renderer-unaware.** It
describes musical behaviour, never executable realization.

## 3. STATES

`RECEIVED → VALIDATING_NEED → CONTEXT_READY → SEARCHING_LIBRARY →
EVALUATING_CANDIDATES → MODE_SELECTED → RESOLVING → VALIDATING_SOLUTION → READY`

Terminal alternatives: `PARTIAL`, `UNRESOLVED`.

## 4. TRANSITIONS

| From | Event | To |
|---|---|---|
| RECEIVED | need accepted | VALIDATING_NEED |
| VALIDATING_NEED | contract valid | CONTEXT_READY |
| VALIDATING_NEED | contract malformed | UNRESOLVED |
| CONTEXT_READY | library reachable | SEARCHING_LIBRARY |
| SEARCHING_LIBRARY | candidates enumerated (may be empty) | EVALUATING_CANDIDATES |
| EVALUATING_CANDIDATES | mode chosen + evidence | MODE_SELECTED |
| MODE_SELECTED | solution drafted | RESOLVING |
| RESOLVING | gates evaluated | VALIDATING_SOLUTION |
| VALIDATING_SOLUTION | all gates pass | READY |
| VALIDATING_SOLUTION | some gates pass | PARTIAL |
| VALIDATING_SOLUTION | critical gate fails | UNRESOLVED |

**Invalid transitions** (must be rejected, not silently repaired):
`UNRESOLVED → READY`; `UNRESOLVED → PARTIAL`; `READY → RESOLVING`;
`PARTIAL → READY`; `RECEIVED → RESOLVING`; any `→ READY` skipping
`VALIDATING_SOLUTION`.

`UNRESOLVED → READY` requires a **new resolution pass** carrying new evidence
(a changed PerformanceNeed, a changed Library version, or an explicit retry
token). Never a silent reclassification.

## 5. INVARIANTS

- I-01 Meter, tempo and target bar range are preserved exactly.
- I-02 Required landmarks are always represented in `landmark_compliance`.
- I-03 Density never exceeds the declared density budget for the target.
- I-04 Limb feasibility: at most 2 hands, at most 2 feet, at most 4 simultaneous
  voices; no unplayable collisions.
- I-05 Ghost-level behaviour never exceeds backbeat-level in stated intent.
- I-06 Family identity is preserved: a reduced-intensity family must not
  silently become a full-kit family.
- I-07 No path in the contract references a renderer, sample or MIDI note.
- I-08 Every behavioural claim carries provenance.
- I-09 The same inputs always yield the same PerformanceIntent (see §12).

## 6. MATCH

PerformanceNeed → compatible Library behaviour → contextual adaptation →
PerformanceIntent.

Admissible only when a Library candidate satisfies COMPATIBILITY and IDENTITY
with no structural compromise. Adaptation is contextual (energy/density/
phrase), never structural.

**Implemented in M2R.10 (PL-0.1).** A candidate is admissible only when it
is `APPROVED` by curation and structurally valid; an uncurated entry is
invisible to MATCH. Compatibility is evaluated as separate categorical or
ordered dimensions — meter, subdivision, feel, role, section, energy range,
density range, phrase position — plus `LANDMARK_COMPATIBILITY` and
`IDENTITY_COMPATIBILITY`. These dimensions are **never** collapsed into a
single similarity score, and no numeric threshold is invented before
experimental calibration exists. A candidate failing any dimension is
rejected, never adapted into compliance; the intent then falls back to
GENERATE. Adaptation may touch only properties the entry declares
adaptable, and every adaptation is recorded. A MATCH declares
`LIBRARY:<entry_id>@<version>` and never claims `GENERATED` for behaviour it
did not compose. Selection is deterministic: registry order is irrelevant and
ties break on an explicit rank key.

## 7. HYBRID

PerformanceNeed + partially compatible Library behaviour + Drum Specialist
knowledge + EAB → transformed musical solution → PerformanceIntent.

The Library supplies the recognizable behaviour; the Specialist transforms it
to satisfy identity requirements that the candidate does not natively meet.

**Implemented in M2R.11.** Compatibility is classified explicitly as
`FULL_MATCH`, `PARTIAL_MATCH` or `INCOMPATIBLE`, never as a similarity score.
Meter, subdivision, feel and role are structural: a mismatch there cannot be
adapted and makes the candidate `INCOMPATIBLE`. Section, energy, density and
phrase position are contextual: a mismatch there leaves the candidate
`PARTIAL_MATCH`, which the Specialist may complete. `HYBRID` is considered only
when `MATCH` found nothing, so it never steals a case the Library already
resolves. Before an intent is emitted a `HybridResolutionPlan` records the
candidate entry, the Library contributions, the Specialist contributions, the
landmark and identity requirements, the adaptations, the rejected
contributions and the entry count (at most two). A `HYBRID` is declared only
when the plan shows **both** a material Library contribution (a property whose
source is `LIBRARY:<id>@<version>`) **and** a material Specialist contribution;
otherwise the result is `MATCH` or `GENERATE`. Ownership is recorded per
property, never as a bare mode label. A deliberate rest is never a Library
contribution: no behaviour entry may anchor a `HYBRID` when a required break
or stop is present. Required landmarks outrank the Library in all cases.

## 8. GENERATE

PerformanceNeed + Drum Specialist knowledge + EAB + arrangement constraints +
identity requirements → new musical solution → PerformanceIntent.

**GENERATE never means random generation.** A generated solution must still be
deterministic under a seed, carry provenance, respect all invariants, and be
justified by arrangement and identity requirements.

## 9. LIBRARY INTERACTION

The Specialist reads Library entries; it never writes to the Library during
resolution. All Library reads are version-pinned for reproducibility.

## 10. LANDMARK PRECEDENCE

```text
HIGH/REQUIRED EAB LANDMARK  >  GENERIC LIBRARY BEHAVIOR
```

No MATCH, HYBRID or GENERATE may:
delete a required break; move a structural landmark without authorization;
silently replace an essential fill; remove an entry or exit; eliminate a stop;
ignore a transition requirement.

If a required landmark cannot be satisfied → `status = UNRESOLVED`.
Never a fictitious success.

## 11. PROVENANCE

Every decision declares an origin:

```text
EAB_GROOVE | EAB_STRUCTURE | EAB_LANDMARK | ARRANGEMENT_INTENT
LIBRARY:<pattern_id> | SPECIALIST_INFERENCE | GENERATED
```

And an epistemic class:

```text
OBSERVED | DERIVED | INFERRED | GENERATED
```

**GENERATED must never be classified as OBSERVED.** Inferred decisions must
name their evidence chain.

## 12. DETERMINISM

Same PerformanceNeed + Library version + Specialist version + seed + policy →
byte-identical PerformanceIntent.

If the seed changes, only permitted variation may change (density within
budget, ghost realization, accent realization, microtiming tendency). The seed
must NOT alter: required landmarks, structure, musical function, identity rules.

## 13. PHYSICAL FEASIBILITY

Recognized drum knowledge: kick anchors; backbeat; ghost notes; hats/cymbals;
accent cycles; fills; transitions; phrase development; limb feasibility;
simultaneous limb limits; density budgets; velocity hierarchy intent;
microtiming behaviour; section-entry and section-exit behaviour; break
behaviour.

Any PerformanceIntent violating limb or density limits is rejected as
`UNRESOLVED`; the Specialist must never emit an unplayable intent and let the
performer repair it silently.

`INSTRUMENT_FEASIBLE` asks whether a drummer could execute the stated
behaviour. It is not a density or ornamentation quota: a deliberate rest is
executable, and any solution declaring at least one active voice source is
executable. Optional detail — ghost notes among it — is never a feasibility
requirement, so its absence alone cannot make a solution `UNRESOLVED`.
`EXIT` legitimately declares no ghost notes while remaining executable; that
is distinct from `BREAK`, which is a deliberate rest with no active voice.

## 14. FAILURE / UNRESOLVED BEHAVIOUR

UNRESOLVED is a legitimate, expected outcome. It must record: the unmet
requirement, the gate that failed, and what evidence would be required.
The Specialist must not degrade into random output when unresolved.

## 15. ACCEPTANCE CRITERIA

A PerformanceIntent may be `READY` only when all hold:
`CONTRACT_VALID`, `INSTRUMENT_FEASIBLE`, `GROOVE_COMPATIBLE`,
`STRUCTURE_COMPATIBLE`, `LANDMARKS_PRESERVED`,
`IDENTITY_CONSTRAINTS_SATISFIED`, `DENSITY_WITHIN_BUDGET`,
`ENSEMBLE_ROLE_COMPATIBLE`, `PROVENANCE_VALID`,
`DETERMINISM_POLICY_SATISFIED`.

Any critical failure → `UNRESOLVED`. No silent correction.

## Candidate evaluation (no single similarity score)

Evaluated separately, never collapsed into one number:

- **COMPATIBILITY**: meter, groove, subdivision, role, section role, energy,
  density, phrase position.
- **IDENTITY**: landmark compatibility, structural function, rhythmic contour,
  transition requirements.
- **ADAPTABILITY**: tempo, density, energy, phrase, transition adaptability.

Numeric thresholds are deliberately **not** invented here; they must be
calibrated experimentally later.

## Drum knowledge is not yet a groove catalogue

The knowledge in §13 must not be converted into an artificial catalogue of
named grooves. It constrains and shapes solutions; it is not a library of
pre-baked patterns.

## Boundary with the Instrument Performer

```text
DRUM SPECIALIST        decides musical behaviour
DRUM INSTRUMENT PERFORMER decides executable realization
                         (notes, ticks, velocities, microtiming,
                          articulations, limb assignment)
RENDERER               produces audio
```

The Drum Specialist must not depend on GM note numbers. Renderer-neutral output
is a hard invariant (I-07).

## Current drum abstraction is candidate material only

The frozen M2R.2B drum abstraction is marked as
`CANDIDATE_FOR_GENERALIZATION = YES`. Nothing is copied directly: no MIDI events, timestamps, exact
velocities, exact microtiming, complete performance, or song-specific
sequence. Only behaviours may later be generalized (backbeat skeleton, kick
anchor behaviour, groove-family characteristics, variation roles, transition
functions, fill functions, phrase-position behaviour, density envelopes,
accent behaviour), always with provenance.
