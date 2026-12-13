# PERFORMANCE LIBRARY v0.1 — SPECIFICATION

Document-only specification. No files created, no population, no entries.
Frozen principles PL-01..PL-12 are re-stated here as the library contract.

## Frozen principles (PL-01..PL-12)

- **PL-01** stores reusable musical behaviour, not song-specific performances.
- **PL-02** contains no reference audio.
- **PL-03** is renderer-independent.
- **PL-04** does not decide the global arrangement.
- **PL-05** does not generate audio directly.
- **PL-06** patterns express intent/rules/constraints, not rigid note sequences.
- **PL-07** semantics are instrument-specific.
- **PL-08** EAB landmarks take precedence over generic patterns.
- **PL-09** every entry carries provenance.
- **PL-10** observed performance may enter only after abstraction.
- **PL-11** v0.1 selection must be able to be deterministic and symbolic.
- **PL-12** vector databases, embeddings, neural retrieval and external
  services are **not** architectural dependencies.

## Future physical structure (documented, NOT created in this milestone)

```text
library/
  schema/
    performance_pattern.schema.json
    groove_family.schema.json
    variation.schema.json
    transition.schema.json
    fill.schema.json

  drums/
    families/
    variations/
    transitions/
    fills/

  bass/
  guitar/
  keys/

  registry.json
```

No directory, schema file, registry or entry is created now. This section is a
specification of the future shape only.

## Entry semantics

An entry is behaviour, not audio and not a note sequence:

```text
id
instrument
semantics            (instrument-specific, PL-07)
constraints          (meter, density range, energy range, limb feasibility)
adaptability         (tempo, density, energy, phrase, transition)
landmark_interaction (PL-08: may not override required landmarks)
provenance           (PL-09)
library_version
```

Selection must be deterministic and symbolic (PL-11): the same need and
library version yield the same candidate set, without embeddings or nearest
neighbour search (PL-12).

## Eligibility flow

```text
VALIDATED PERFORMANCE
→ ABSTRACTION
→ GENERALIZABILITY ASSESSMENT
→ PROVENANCE REVIEW
→ CURATION
→ LIBRARY ELIGIBILITY
```

**Prohibited**: `GENERATED PERFORMANCE → AUTOMATIC LIBRARY INGESTION`.

Generalizability is an explicit human/engineering judgement step, never an
automatic side effect of producing a performance.

## Current drum abstraction: candidate only

`CANDIDATE_FOR_GENERALIZATION = YES` for the frozen M2R.2B drum abstraction.

Not copied directly: MIDI events, timestamps, exact velocities, exact
microtiming, the complete performance, or the song-specific sequence.

Behaviours that may later be generalized, always with provenance: backbeat
skeleton; kick anchor behaviour; groove-family characteristics; variation
roles; transition functions; fill functions; phrase-position behaviour;
density envelopes; accent behaviour.

## Current status

Empty by design. Populating it requires: an implemented Drum Specialist v0.1,
the eligibility flow above, and provenance review. None of that has started.
