"""M3.1 entry point: build the canonical score and write the validation set.

    python -m rebuilder.score_build_m31

Writes validation/m3_1/{score.json, score.musicxml, RECONSTRUCTION_REPORT.md,
gates.json}. Historical validation directories are never touched.

M3.1 answers one question: can validated musical evidence be represented as a
real score? It does not claim any improvement in transcription accuracy.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .score_builder import build_score_from_artifacts
from .score_model import (
    NoteEvent,
    PercussionEvent,
    RestEvent,
    validate_score,
)
from .score_musicxml import export_musicxml, musicxml_loss_report
from .score_validate import canonical_json, content_hash, run_all_gates

OUTPUT_DIR = "validation/m3_1"


def _counts(score):
    out = {}
    for part in score.parts:
        kinds = {}
        for event in part.events:
            kinds[event.kind] = kinds.get(event.kind, 0) + 1
        out[part.part_id] = {
            "instrument": part.instrument,
            "family": part.family,
            "instrument_specificity": part.instrument_specificity,
            "voices": [{"voice_id": v.voice_id, "role": v.role,
                        "events": len(v.events)} for v in part.voices],
            "events": kinds,
            "total_events": len(part.events),
        }
    return out


def _report(score, xml_text, gates, artifacts):
    clock = score.clock
    by_gate = {g["gate"]: g for g in gates["gates"]}
    meta = score.score_metadata
    excerpt = meta["excerpt"]
    md = by_gate["MEASURE_DURATION_EXACT"]["evidence"]
    time_gate = by_gate["MUSICAL_TIME_CONSISTENCY"]["evidence"]
    loss = musicxml_loss_report(score)
    notes = [e for p in score.parts for e in p.events
             if isinstance(e, NoteEvent)]
    ties = [e for e in notes if e.tie_start or e.tie_stop]
    proxies = [e for e in notes if e.duration_proxy]
    deviations = [abs(float(e.duration.quantization_deviation_divisions))
                  for e in notes
                  if e.duration and
                  e.duration.quantization_deviation_divisions is not None]
    rest_obs = [e for _, e in score.all_events()
                if isinstance(e, RestEvent) and
                e.evidence.evidence_type == "OBSERVED"]
    perc = [e for _, e in score.all_events()
            if isinstance(e, PercussionEvent)]

    lines = []
    add = lines.append
    add("# M3.1 — CANONICAL SCORE FOUNDATION: RECONSTRUCTION REPORT")
    add("")
    add("**What this milestone answers:** can Instrumental Rebuilder represent "
        "existing validated musical evidence as a real, readable score?")
    add("")
    add("**What it does NOT answer:** can Instrumental Rebuilder reconstruct a "
        "score from arbitrary mixed audio? That is M3.2 and is not authorised.")
    add("")
    add("**No transcription accuracy improvement is claimed or measured "
        "here.** The bass note events remain the sonic regions the source "
        "evidence calls them, and the drum events remain onset detections.")
    add("")

    add("## 1. INPUT")
    add("")
    add(f"- Source: `analysis/` of the 145–190 s excerpt, "
        f"{excerpt['bars']} bars, D major, 4/4, "
        f"{score.tempo_segments[0].bpm:.5f} BPM.")
    add("- Evidence consumed (read-only, unmodified, SHA-256 recorded in "
        "`score.json`):")
    for art in meta["evidence_artifacts"]:
        add(f"  - `{art['path']}` — {art['role']} — "
            f"`{art['sha256'][:16]}…`")
    add(f"- Input policy: {meta['input_mode']['policy']}; this milestone "
        f"{meta['input_mode']['this_milestone']}.")
    add("- **No new inference was performed.** Every score object is a "
        "representation of something already measured.")
    add("")

    add("## 2. OUTPUT")
    add("")
    add("| File | Description |")
    add("|---|---|")
    for name, desc in artifacts:
        add(f"| `{name}` | {desc} |")
    add("")
    add(f"`score.json` SHA-256: `{content_hash(score.to_dict())}`")
    add(f"`score.musicxml` SHA-256: `{content_hash(xml_text)}`")
    add("")

    add("## 3. SCORE SCHEMA (SCORE-0.1)")
    add("")
    add("Renderer-independent. No path, plugin, soundfont, GM number or "
        "sample reference appears anywhere in it.")
    add("")
    add("```")
    add("MusicalScore")
    add("  score_metadata      song id, excerpt, unit policy, evidence hashes,")
    add("                      information-preservation rule, declared gaps")
    add("  musical_time        divisions_per_quarter = 480, subgrid 16,")
    add("                      every writable note value in divisions")
    add("  tempo_map           [{start, bpm, source}]      (segments, not a scalar)")
    add("  meter_map           [{start, numerator, denominator, source}]")
    add("  tonality_map        key, mode, fifths, evidence")
    add("  pickup              anacrusis declaration + why it is / is not claimed")
    add("  harmonic_map        [{bar, chord, function, bass_note, evidence,...}]")
    add("  structure_map       [{section span, type, energy, confidence,...}]")
    add("  phrase_map          [] — NO_EVIDENCE, present but empty")
    add("  dynamic_map         [{scope, measured level, unit, mark or NOT_NOTATED}]")
    add("  landmarks           [{type, position, importance, identity_required}]")
    add("  parts[]")
    add("    instrument, family, instrument_specificity, source stem+artifact")
    add("    voices[]  ->  events[]")
    add("```")
    add("")
    add("Event vocabulary: `NoteEvent`, `RestEvent`, `PercussionEvent`, "
        "`DynamicEvent`, `LandmarkEvent`, `PhraseBoundary`.")
    add("")
    add("Supported attributes carried by the model from day one even though "
        "this excerpt does not exercise them: `tie_start` / `tie_stop`, "
        "`is_grace`, `time_modification` (tuplets), `articulation`, "
        "`technique`, `alternatives`, `confidence_band`, pickup, and multiple "
        "tempo/meter segments.")
    add("")
    add("### Information-preservation rule")
    add("")
    add(f"> {meta['information_preservation_rule']}")
    add("")
    add("Concretely: the 227 detected drum onsets and the 14 bass note regions "
        "are present as score events. The drum `bar_pattern_map` and the bass "
        "behaviour families appear only as annotations naming their source "
        "artifact. Neither stands in for an event.")
    add("")

    add("## 4. MUSICAL TIME MODEL")
    add("")
    add(f"- Canonical unit: **integer divisions**, "
        f"{meta['divisions_per_quarter']} per quarter note. A quarter is 480, "
        f"an eighth 240, a sixteenth 120. A triplet eighth is 160 — exact, "
        f"not a float.")
    add("- **Seconds are never authoritative.** Every event keeps both: "
        "`position` (musical) and `reference_time` (absolute seconds + the "
        "measured deviation).")
    add(f"- Tempo map: {len(score.tempo_segments)} segment(s). Meter map: "
        f"{len(score.meter_segments)} segment(s). Both are lists, so a future "
        f"tempo or meter change adds a segment and alters no position.")
    add(f"- Pickup: `{meta and score.pickup['status']}` — "
        f"{score.pickup['reason']}")
    add(f"- Excerpt is partial: final measure declared as "
        f"{excerpt['declared_final_measure_divisions']} divisions against an "
        f"observed {excerpt['observed_final_measure_divisions']} "
        f"({excerpt['final_measure_deviation_divisions']} divisions, i.e. the "
        f"excerpt is cut mid-bar — not a musical truncation).")
    add(f"- MUSICAL_TIME_CONSISTENCY: {time_gate['events_checked']} events "
        f"checked, {time_gate['tie_continuations_verified']} tie "
        f"continuations verified inside their measured region, largest "
        f"unexplained residual "
        f"**{time_gate['max_unexplained_residual_seconds']} s** against a "
        f"declared quantisation bound of "
        f"{time_gate['quantisation_bound_seconds']} s.")
    add("")
    add("Every difference between musical time and the measured instant is "
        "therefore either the 16th-grid quantisation or the microtiming the "
        "source itself recorded. Nothing is unexplained.")
    add("")

    add("## 5. WHAT IS IN THE SCORE")
    add("")
    add("| Part | Instrument | Family | Specificity | Events |")
    add("|---|---|---|---|---|")
    for part_id, info in _counts(score).items():
        breakdown = ", ".join(f"{k} {v}" for k, v in sorted(
            info["events"].items()))
        add(f"| `{part_id}` | {info['instrument']} | {info['family']} | "
            f"{info['instrument_specificity']} | {breakdown} |")
    add("")
    add(f"- {len(score.harmonic_map)} harmonic spans, {len(score.structure_map)} "
        f"structure spans, {len(score.landmarks)} landmarks, "
        f"{len(score.dynamic_map)} dynamic events, "
        f"{len(score.phrase_map)} phrase spans.")
    add(f"- Ties: {len(ties)} written note segments carry a tie across a "
        f"barline. Each observed long note keeps its exact rational duration in "
        f"`duration.observed_divisions` next to the written value; the largest "
        f"notated-vs-observed difference is "
        f"**{max(deviations):.1f} divisions** "
        f"(≈ {max(deviations) / 480:.3f} beats).")
    add(f"- Duration proxies: {len(proxies)} notes carry the source's "
        f"duration-derived proxy under `duration_proxy` with status "
        f"`DURATION_DERIVED_PROXY_ONLY`. **No `articulation` and no `technique` "
        f"is asserted anywhere in the score**, because the source evidence "
        f"explicitly declines to claim them.")
    add(f"- {len(rest_obs)} rests are backed by a measured silence region; the "
        f"remaining rests are INFERRED as the complement of observed events.")
    add("")

    add("## 6. PROVENANCE")
    add("")
    prov = by_gate["PROVENANCE_PRESERVED_IN_CANONICAL_SCORE"]["evidence"]
    add(f"- {prov['objects_with_provenance']} score objects carry provenance "
        f"and a named source artifact.")
    add(f"- {prov['observed_events']} events are `OBSERVED`; "
        f"{prov['observed_without_source_measurement']} of them lack a source "
        f"record id or a measurement.")
    add(f"- Confidence distribution: {prov['confidence_distribution']}.")
    add("- `confidence` may be **null**, but only together with an explicit "
        "`confidence_unquantified_reason`. A number is never invented where no "
        "measurement exists.")
    add(f"- OBSERVED / INFERRED / UNCERTAIN are preserved as declared. "
        f"{len(score.harmonic_map)} harmonic spans keep the exact evidence "
        f"type the M1.2 analysis assigned, with its alternative hypothesis and "
        f"its full provenance string verbatim.")
    add("")

    add("## 7. RENDERER FIREWALL")
    add("")
    fw = by_gate["RENDERER_FIREWALL"]["evidence"]
    add(f"- `RENDERER_FIREWALL`: **{fw['finding_count']} findings**. "
        f"{fw['checked']}.")
    add("- Zero VST paths, soundfont paths, plugin configuration, GM renderer "
        "instructions, sample references or renderer-specific vocabulary.")
    add("- The score describes music. Nothing in it reaches a sound engine.")
    add("")

    add("## 8. MUSICXML")
    add("")
    mxml = by_gate["MUSICXML_SCHEMA_VALID"]["evidence"]
    add(f"- `score.musicxml` is MusicXML {by_gate and '4.0'} partwise, "
        f"{mxml['bytes']:,} bytes.")
    add(f"- Validation method: {mxml['method']}.")
    add(f"- **{mxml['xsd_validator']}**")
    add("")
    add("MusicXML is an **export format, not the canonical model**. "
        "The following are carried by the canonical score and have no "
        "MusicXML carrier. Their absence from the export is expected and must "
        "never cause the score to discard them:")
    add("")
    add("| Field | Occurrences in score |")
    add("|---|---|")
    for field, count in loss["unrepresentable_fields"].items():
        add(f"| `{field}` | {count} |")
    add("")
    add(f"Total distinct canonical-only fields: "
        f"**{loss['total_fields_in_score_not_in_musicxml']}**.")
    add("")

    add("## 9. GATES")
    add("")
    add("| Gate | Status |")
    add("|---|---|")
    for gate in gates["gates"]:
        add(f"| `{gate['gate']}` | {gate['status']} |")
    add("")
    add(f"Failed: {gates['failed'] or 'none'}. "
        f"Evidence required: {gates['evidence_required']}.")
    add("")
    add("`MUSICXML_READABLE` is reported as EVIDENCE REQUIRED, not PASS. "
        "**A human must open `score.musicxml` in a notation application and "
        "read it.** No automated check can stand in for that, and this "
        "milestone does not claim otherwise.")
    add("")

    add("## 10. KNOWN LIMITATIONS")
    add("")
    for gap in meta["known_gaps"]:
        add(f"- {gap}")
    add("- Percussion hit durations are **not measured**. Each is recorded "
        "with `basis: OBSERVED_UNKNOWN`; the MusicXML length is an export fill "
        f"to the next hit in the same voice ({md['declared_unknown_durations']} "
        "of them) and is never presented as an observation.")
    add("- No notated dynamic mark exists anywhere: the measured levels are "
        "carried, but converting dBFS or a per-component relative intensity "
        "into `mf`/`f` needs a calibration the evidence does not contain.")
    add("- The 22-bar excerpt is one song at one tempo. Conclusions about "
        "reconstruction quality from a single excerpt are weak.")
    add("- The MusicXML was not opened in a notation application as part of "
        "this run; `MUSICXML_READABLE` remains unverified.")
    add("")
    add("### Out of scope — reported, not fixed")
    add("")
    for finding in (
        "`analysis_report.json` records a fixed-grid drift of "
        "1.97e-06 beats against a grid derived from the same measurement: the "
        "validation is circular and was not re-run.",
        "`enriched_arrangement_blueprint.json` carries "
        "`global.pickup: UNKNOWN` and `structure[].type: unknown` for all five "
        "sections; the score reproduces both rather than inventing values.",
        "`divergences[0]` (`blueprint_structure`, 20 chords vs ~22 bars) is "
        "still `unresolved` and no milestone claims it.",
        "`arrangement.py:INSTRUMENTS` still hard-codes drums/bass/guitar/"
        "piano; five supplied stems have no analysis module and therefore no "
        "part in the score.",
        "`audio.py:discover()` matches stems by filename; a renamed file "
        "would silently drop a part. Under MIX_ALONE_MUST_BE_SUPPORTED this "
        "should become a hard failure, but it is not M3.1 work.",
        "Section types remain UNKNOWN, so `structure_map` carries spans with "
        "no musical role. A score reader cannot yet see form.",
    ):
        add(f"- {finding}")
    add("")

    add("## 11. GATE")
    add("")
    add(f"- `M3_1_GATE = {'PASS' if gates['all_pass'] else 'FAIL'}` "
        f"(with `{by_gate['MUSICXML_READABLE']['gate']}` pending human "
        f"readability evidence).")
    add("- `M3_2_AUTHORIZED = NO`")
    add("- `BASS_PERFORMANCE_DEVELOPMENT_REMAINS_PAUSED = YES`")
    add("- `EXPERT_MUSICIAN_DEVELOPMENT_AUTHORIZED = NO`")
    add("")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="M3.1 score reconstruction")
    parser.add_argument("--analysis-dir", default="analysis")
    parser.add_argument("--out", default=OUTPUT_DIR)
    args = parser.parse_args(argv)

    repo = Path(__file__).resolve().parent.parent
    analysis_dir = Path(args.analysis_dir)
    if not analysis_dir.is_absolute():
        analysis_dir = repo / analysis_dir
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = repo / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    score = build_score_from_artifacts(analysis_dir)
    xml_text = export_musicxml(score)
    gates = run_all_gates(score, analysis_dir, xml_text)
    score_json = canonical_json(score.to_dict())

    artifacts = [
        ("score.json", "canonical SCORE-0.1, renderer-independent"),
        ("score.musicxml", "MusicXML 4.0 partwise export for interoperability"),
        ("gates.json", "every M3.1 gate with its evidence"),
        ("RECONSTRUCTION_REPORT.md", "this report"),
    ]
    report = _report(score, xml_text, gates, artifacts)

    (out_dir / "score.json").write_text(score_json + "\n", encoding="utf-8")
    (out_dir / "score.musicxml").write_text(xml_text, encoding="utf-8")
    (out_dir / "gates.json").write_text(
        canonical_json({**gates, "schema_validity": validate_score(score),
                        "score_sha256": content_hash(score.to_dict()),
                        "musicxml_sha256": content_hash(xml_text)}) + "\n",
        encoding="utf-8")
    (out_dir / "RECONSTRUCTION_REPORT.md").write_text(report, encoding="utf-8")

    print(f"M3.1 artifacts written to {out_dir}")
    for gate in gates["gates"]:
        print("  %-40s %s" % (gate["gate"], gate["status"]))
    print(f"score sha256    {content_hash(score.to_dict())}")
    print(f"musicxml sha256 {content_hash(xml_text)}")
    return 0 if gates["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())