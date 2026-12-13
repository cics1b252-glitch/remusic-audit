# BASS SPECIALIST v0.1 — PerformanceNeed → PerformanceIntent

Frozen alongside `docs/DRUM_SPECIALIST_V0_1_SPEC.md` at M2R.12. The drum
pipeline is a validated baseline and is not modified by this document.

## 1. SCOPE

Decides **how a bassist should answer a musical need**: harmonic function,
anchor and target strategies, connection between chords, approach and passing
policy, harmonic rhythm, register intent, rhythmic role and articulation
intent.

Emits **no** concrete notes, MIDI numbers, ticks, timestamps, samples or
renderer knowledge. Pitch resolution and physical fingering belong to a future
Bass Performer, exactly as the Drum Performer owns drum realization.

## 2. REUSED, NOT DUPLICATED

| Component | Owner |
|---|---|
| `PerformanceNeed` / `PerformanceIntent` envelope | `rebuilder/specialist_core.py` |
| `validate_common_need` | `rebuilder/specialist_core.py` |
| `StateMachine` + transition table | `rebuilder/specialist_core.py` |
| `SpecialistLibrary` container | `rebuilder/specialist_core.py` |
| `ORIGINS` / `EPISTEMIC` vocabulary | `rebuilder/specialist_core.py` |
| `MATCH` / `HYBRID` / `GENERATE` semantics | `rebuilder/performance_library.py` |

**Input contract**: `PERF-NEED-0.1`
**Output contract**: `PERF-INTENT-0.1`, `instrument = "bass"`

Both are the existing contracts, unchanged. No `BassPerformanceNeed` contract
exists; the class is only a validation specialization of the shared envelope.

## 3. BASS-SPECIFIC KNOWLEDGE

Musical function vocabulary (functions, never notes):

```text
ROOT_SUPPORT | GROOVE_SUPPORT | CONNECTIVE | BUILD
TRANSITION | PICKUP | BREAK | ENTRY | EXIT
```

Harmonic behaviour, expressed semantically:

```text
anchor_strategy        ANCHOR_ROOT | ANCHOR_CHORD_TONE | ANCHOR_OCTAVE_ROOT
target_strategy        TARGET_NEXT_ROOT | TARGET_CHORD_TONE | TARGET_PREPARES_TRANSITION
connection_strategy    SUSTAIN_THROUGH_CHANGE | REPEAT_ROOT_RHYTHMIC
                       STEPWISE_CONNECT | CHROMATIC_APPROACH | DIRECT_CHANGE
approach_policy        NO_APPROACH | DIATONIC_APPROACH | CHROMATIC_APPROACH
passing_note_policy    NO_PASSING | DIATONIC_PASSING | CHROMATIC_PASSING
harmonic_rhythm_policy SUSTAIN_ACROSS_CHANGE | CHANGE_ON_BEAT
                       EARLY_CHANGE_BEFORE_DOWNBEAT | REPEAT_ACROSS_CHANGE
register_intent        LOW | LOW_MID | MID
```

Rhythmic intent: `rhythmic_role`, `subdivision`, `attack_density`,
`sustain_behavior`, `syncopation_policy`, `pickup_behavior`.
Articulation intent: `SUSTAINED | CONNECTED | SHORT | ACCENTED | MUTED`.

**Root is not enough.** The Specialist may sustain a root, repeat it
rhythmically, use a chord tone, connect two chords, anticipate a change, use an
approach or passing motion, rest, or prepare a transition — decided from
context, never by defaulting to "root of each chord".

## 4. HARMONIC CONTEXT AND CONFIDENCE

The need supplies `key`, `previous_chord`, `current_chord`, `next_chord`,
`chord_function`, `harmonic_rhythm` and `harmony_confidence`.

Confidence scales harmonic freedom:

| Band | Allowed behaviour |
|---|---|
| HIGH | root / chord-tone anchors, controlled approach and passing options |
| MEDIUM | root anchor, direct change, no approach notes |
| LOW | root anchor, repeat-root, **no approach or passing notes** |

`UNCERTAIN` harmony stays `UNCERTAIN` in the evidence chain. A Specialist may
never record its own inference as `OBSERVED`.

## 5. CHORD CHANGE TARGETING

A declared harmonic change must carry an explicit target, expressed as
`FROM → MOTION → TARGET` with strategies attached. Concrete notes are never
mandated; the future Bass Performer resolves them.

## 6. DRUM RELATIONSHIP

The need may carry a **semantic** drum summary (`drum_context`: kick anchor,
kick density, backbeat, subdivision, groove feel, transition state). The bass
decides one of:

```text
LOCK_WITH_KICK | PARTIAL_LOCK | INDEPENDENT_SUPPORT | SPACE_AROUND_KICK
```

`LOCK_WITH_KICK` means the bass reinforces important rhythmic points; it does
**not** copy drum hits. Drum density and function remain the bass's own. No
MIDI, note, tick or velocity from the drums may appear in a need or intent.

With no drum evidence the bass must declare `INDEPENDENT_SUPPORT` — it may not
claim a lock it cannot justify. The single exception is a deliberate rest, which
yields the floor via `SPACE_AROUND_KICK`.

## 7. REST AND BREAK

`BREAK` or `STOP` may legitimately produce `SILENT`. Silence is **not**
infeasible. Following the M2R.9.1 lesson, the absence of optional detail —
ornament, approach or passing notes — never decides feasibility.

## 8. IDENTITY

An identity requirement may preserve structural position, musical function,
rhythmic contour, melodic direction, target function and harmonic
relationship. It may vary passing notes, ornamentation, articulation,
microtiming and exact voicing.

A required identity whose declared function or position contradicts the
resolved behaviour yields `UNRESOLVED` — the Specialist never picks an
arbitrary ordering between contradictory requirements.

## 9. LANDMARKS

Supported semantic landmark kinds: `break`, `stop`, `entry`, `exit`, `pickup`,
`run`, `transition`, `target`. Required landmarks outrank generic behaviour and
always appear in `landmark_compliance`.

## 10. VALIDATION GATES

```text
CONTRACT_VALID              INSTRUMENT_FEASIBLE        HARMONY_COMPATIBLE
GROOVE_COMPATIBLE           STRUCTURE_COMPATIBLE       LANDMARKS_PRESERVED
IDENTITY_CONSTRAINTS_SATISFIED  DENSITY_WITHIN_BUDGET
ENSEMBLE_ROLE_COMPATIBLE    PROVENANCE_VALID
DETERMINISM_POLICY_SATISFIED
HARMONIC_TARGETS_VALID      DRUM_RELATIONSHIP_VALID
```

Critical: `CONTRACT_VALID`, `INSTRUMENT_FEASIBLE`, `LANDMARKS_PRESERVED`,
`IDENTITY_CONSTRAINTS_SATISFIED`. A critical failure yields `UNRESOLVED`; any
other failure yields `PARTIAL`. No gate is hardcoded true.

`HARMONIC_TARGETS_VALID` and `DRUM_RELATIONSHIP_VALID` are new in v0.1: the drum
contract had no notion of a harmonic target or an inter-instrument lock.

## 11. DETERMINISM

Same need + version + seed + policy → same intent. The seed may move only
register intent, articulation intent and attack bias. It must never move a
required landmark, a harmonic target, the section function, a break or stop,
the role, or an identity requirement.

## 12. LIBRARY

`PL-0.1` contains drums only, so `BASS_LIBRARY_ENTRY_COUNT = 0` and every
resolution runs `GENERATE`. `MATCH` and `HYBRID` are architecturally available
but unavailable without real bass content. Drum entries can never be borrowed:
entries are instrument-pinned and filtered before resolution.

## 13. ACCEPTANCE

`READY` requires all gates. `UNRESOLVED` is legitimate and must record the unmet
requirement and the failed gate. `GENERATE` never means random: it stays
deterministic under a seed, carries provenance, and respects every invariant.