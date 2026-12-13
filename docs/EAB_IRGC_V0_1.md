# EAB / IRGC v0.1 — Enriched Arrangement Blueprint & Instrument Reconstruction Generator Contract

M2R.1: architecture/schema/initial migration. No audio, no generators, no M3.

## Architectural correction

The M2 PoC proved we can render new audio independent of the references, but BPM + timed_chord_events + simple synthesis do not sufficiently represent a musical arrangement. The product must not chase waveform identity or note-for-note reproduction at identical instants.

Goal: hear a song and build a NEW instrumental performance resembling the original arrangement, as a good cover band would. Preserve tempo, meter, key/field, progressions, structure, groove, dynamics, each instrument's function, entries/exits, riffs/fills/hooks/characteristic events. Microtiming, waveform, samples, exact timbre, secondary notes and sample-accurate vocal sync need not be preserved.

**"Similarity is musical/arrangement similarity, not waveform identity."**

## Pipeline

```text
REFERENCE AUDIO
→ MUSICAL UNDERSTANDING (M1.1 analysis, M1.2 blueprint)
→ EAB (analysis/enriched_arrangement_blueprint.json, version EAB-0.1)
→ IRGC GenerationRequest (contract IRGC-0.1, per instrument + segment)
→ INSTRUMENT ADAPTER (rebuilder/arrangement.py GeneratorAdapter ABC)
→ SPECIALIZED GENERATOR (future, external, swappable)
→ NEW PERFORMANCE (WAV and/or events JSON, optional MIDI)
→ MIX (only new performances; reference audio never enters a render)
```

## Design rules

- REBUILDER specifies music; GENERATOR performs it. No specific generator is the canonical representation.
- `UNKNOWN`/`UNSPECIFIED` are first-class: absence of analysis is explicit and never blocks structural validity; it marks the Blueprint as still to be enriched.
- Harmony migrated to musical time (`bar`/`beat`/`duration_beats`, keeping `start_sec`/`end_sec`), with `function`, `bass_note`, `confidence`, `evidence` (OBSERVED/INFERRED/UNCERTAIN), `alternatives`, `provenance` — every event traceable to M1.2 evidence.
- Sections use `unknown` unless the musical role is proven; energy may cite measured levels.
- Landmarks mean resemblance (`must_resemble_reference`), never audio copying.
- `generation_ready` is True only when harmony, structure, groove, all four instruments and landmarks are ready. Harmony readiness alone never implies generation readiness (the M2 conceptual fix).
- Compliance dimensions: tempo, meter, harmony, structure, groove, landmarks.

## Current migration (45 s excerpt 145–190 s)

Proven and migrated: BPM 116.06597 (fixed grid), 4/4 as unconfirmed hypothesis, D major, 22 timed_chord_events with original confidence/evidence/provenance, 5 `unknown` sections bounded by measured energy reductions. Not yet analyzed: groove, per-instrument performance, landmarks. Readiness: harmony YES, all else NO, generation NO.

## Files

- `rebuilder/arrangement.py` — EAB/IRGC schemas, validation, `compute_readiness`, adapter ABCs.
- `analysis/enriched_arrangement_blueprint.json` — EAB instance for the current excerpt.
- `tests/test_arrangement.py` — contract and migration tests.

## M2R.2B — abstraction layer (drums)

```text
EVIDENCE LAYER (detected hits, observed patterns)
    ↓
ABSTRACTION LAYER (skeleton, families, variations, fills, transitions)
    ↓
PERFORMANCE LAYER (per-instrument executable performance, e.g. MIDI)
    ↓
RENDERING LAYER (renderer + SoundFont/kit -> WAV)
```

**"Detected drum hits are evidence, not performance instructions."**

**"Groove identity is represented by stable musical behavior plus controlled variation."**

Module `rebuilder/groove_model.py` validates the abstraction; instance
`analysis/drum_groove_abstraction.json` (version M2R.2B-0.1) holds one
skeleton, groove families demoting 14 observed patterns to variations,
fills/transitions with entry/resolution, and a 22-bar performance map with
continuity rules (family change requires musical evidence, never timing
trivia). `drum_abstraction_ready` gates drum generation readiness; the old
M2R.3 MIDI stays as history of the previous model.
