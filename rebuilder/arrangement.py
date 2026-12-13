"""M2R.1 architecture: EnrichedArrangementBlueprint (EAB v0.1) and
Instrument Reconstruction Generator Contract (IRGC v0.1).

REBUILDER = understands and specifies the music (this module's schemas).
GENERATOR = performs the music (future adapters; none implemented here).

Similarity is musical/arrangement similarity, not waveform identity.
No audio I/O. UNKNOWN/UNSPECIFIED are first-class values: absence of
analysis must be explicit, never silently filled with invented parameters.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

EAB_VERSION = "EAB-0.1"
IRGC_VERSION = "IRGC-0.1"

UNKNOWN = "UNKNOWN"
UNSPECIFIED = "UNSPECIFIED"

EVIDENCE_TYPES = ("OBSERVED", "INFERRED", "UNCERTAIN")
SECTION_TYPES = ("intro", "verse", "pre_chorus", "chorus", "bridge",
                 "solo", "break", "outro", "unknown")
LANDMARK_TYPES = ("drum_fill", "bass_run", "guitar_riff", "piano_hook",
                  "break", "stop", "crescendo", "instrument_entry",
                  "instrument_exit", "transition_riff", "other")
INSTRUMENTS = ("drums", "bass", "guitar", "piano")

GLOBAL_REQUIRED = ("tempo_bpm", "tempo_behavior", "time_signature", "key",
                   "pickup", "style", "energy")
GROOVE_REQUIRED = ("feel", "subdivision", "swing", "push_pull",
                   "accent_pattern", "syncopation", "humanization",
                   "confidence", "provenance")
SECTION_REQUIRED = ("id", "type", "start_bar", "end_bar", "energy",
                    "density", "transition_in", "transition_out",
                    "confidence", "provenance")
HARMONY_REQUIRED = ("bar", "beat", "duration_beats", "chord", "function",
                    "bass_note", "confidence", "evidence", "alternatives",
                    "provenance")
LANDMARK_REQUIRED = ("type", "bar", "beat", "instrument", "function",
                     "importance", "confidence", "provenance",
                     "must_resemble_reference")
PERFORMANCE_REQUIRED = {
    "drums": ("role", "kit_family", "pattern", "kick_pattern",
              "snare_pattern", "hat", "ghost_notes", "fill_probability",
              "section_end_fill", "intensity", "confidence", "provenance"),
    "bass": ("role", "style", "register", "rhythmic_density",
             "root_emphasis", "fifth_usage", "passing_notes",
             "approach_notes", "syncopation", "lock_with_kick",
             "movement", "confidence", "provenance"),
    "guitar": ("role", "function", "tone_family", "technique",
               "rhythmic_pattern", "voicing", "inversion_strategy",
               "muting", "sustain", "fills", "signature_riffs",
               "confidence", "provenance"),
    "piano": ("role", "function", "pattern", "register", "left_hand",
              "right_hand", "voicing_strategy", "density", "sustain",
              "fills", "confidence", "provenance"),
}
REQUEST_REQUIRED = ("contract_version", "song_id", "instrument", "segment",
                    "musical_context", "arrangement", "performance",
                    "generation")
GENERATION_REQUIRED = ("variation", "humanization", "similarity_target",
                       "seed")
RESULT_REQUIRED = ("status", "instrument", "audio", "performance",
                   "compliance", "generator")
COMPLIANCE_REQUIRED = ("tempo", "meter", "harmony", "structure",
                       "groove", "landmarks")
READINESS_DOMAINS = ("harmony_ready", "structure_ready", "groove_ready",
                     "drums_ready", "bass_ready", "guitar_ready",
                     "piano_ready", "landmarks_ready")


def _missing(mapping, required, where):
    return [f"{where}: missing field {k}" for k in required if k not in mapping]


def validate_eab(doc) -> list:
    """Structural validation of an EAB document. Empty list means valid."""
    issues = []
    if not isinstance(doc, dict):
        return ["EAB must be an object"]
    if doc.get("blueprint_version") != EAB_VERSION:
        issues.append(f"blueprint_version must be {EAB_VERSION!r}")
    for key in ("global", "structure", "harmony", "groove",
                "instruments", "landmarks", "readiness"):
        if key not in doc:
            issues.append(f"EAB: missing top-level key {key}")
    if issues:
        return issues
    issues += _missing(doc["global"], GLOBAL_REQUIRED, "global")
    issues += _missing(doc["groove"], GROOVE_REQUIRED, "groove")
    if not isinstance(doc["structure"], list):
        issues.append("structure must be a list")
    else:
        for i, sec in enumerate(doc["structure"]):
            issues += _missing(sec, SECTION_REQUIRED, f"structure[{i}]")
            if sec.get("type") not in SECTION_TYPES:
                issues.append(f"structure[{i}]: invalid type {sec.get('type')!r}")
            for edge in ("start_bar", "end_bar"):
                if not isinstance(sec.get(edge), int) or sec.get(edge, 0) < 1:
                    issues.append(f"structure[{i}]: {edge} must be a 1-based int")
            if (isinstance(sec.get("start_bar"), int)
                    and isinstance(sec.get("end_bar"), int)
                    and sec["end_bar"] < sec["start_bar"]):
                issues.append(f"structure[{i}]: end_bar before start_bar")
        ordered = [(s.get("start_bar"), s.get("end_bar"))
                   for s in doc["structure"]
                   if isinstance(s.get("start_bar"), int)
                   and isinstance(s.get("end_bar"), int)]
        for (s1, e1), (s2, e2) in zip(ordered, ordered[1:]):
            if s2 <= e1:
                issues.append(f"sections overlap or touch out of order: "
                              f"[{s1},{e1}] vs [{s2},{e2}]")
    if not isinstance(doc["harmony"], list) or not doc["harmony"]:
        issues.append("harmony must be a non-empty list")
    else:
        for i, ev in enumerate(doc["harmony"]):
            issues += _missing(ev, HARMONY_REQUIRED, f"harmony[{i}]")
            if ev.get("evidence") not in EVIDENCE_TYPES:
                issues.append(f"harmony[{i}]: invalid evidence {ev.get('evidence')!r}")
            for edge in ("bar", "beat", "duration_beats"):
                if not isinstance(ev.get(edge), (int, float)) or ev.get(edge, 0) <= 0:
                    issues.append(f"harmony[{i}]: {edge} must be positive")
            if not isinstance(ev.get("alternatives"), list):
                issues.append(f"harmony[{i}]: alternatives must be a list")
            if ev.get("evidence") in ("INFERRED", "UNCERTAIN") and not ev.get("alternatives"):
                issues.append(f"harmony[{i}]: non-OBSERVED event lacks alternatives")
            if not isinstance(ev.get("provenance"), str) or not ev.get("provenance", "").strip():
                issues.append(f"harmony[{i}]: empty provenance")
    if not isinstance(doc["instruments"], dict):
        issues.append("instruments must be an object")
    else:
        for inst in INSTRUMENTS:
            if inst not in doc["instruments"]:
                issues.append(f"instruments: missing {inst}")
            else:
                issues += _missing(doc["instruments"][inst],
                                   PERFORMANCE_REQUIRED[inst], f"instruments.{inst}")
    if not isinstance(doc["landmarks"], list):
        issues.append("landmarks must be a list")
    else:
        for i, lm in enumerate(doc["landmarks"]):
            issues += _missing(lm, LANDMARK_REQUIRED, f"landmarks[{i}]")
            if lm.get("type") not in LANDMARK_TYPES:
                issues.append(f"landmarks[{i}]: invalid type {lm.get('type')!r}")
    if not isinstance(doc.get("readiness"), dict):
        issues.append("readiness must be an object")
    else:
        for domain in READINESS_DOMAINS + ("generation_ready",):
            if not isinstance(doc["readiness"].get(domain), bool):
                issues.append(f"readiness.{domain} must be boolean")
    return issues


def compute_readiness(doc) -> dict:
    """Derive per-domain readiness from EAB content (no auto-YES).

    generation_ready is True only when every domain is ready: harmony
    alone never implies generation readiness (the M2 conceptual fix).
    """
    structure_known = any(s.get("type") != "unknown"
                          for s in doc.get("structure", []))
    groove_known = doc.get("groove", {}).get("feel") not in (UNKNOWN, UNSPECIFIED, None)
    landmarks = doc.get("landmarks", [])

    def perf_ready(inst):
        perf = doc.get("instruments", {}).get(inst, {})
        musical = [k for k in PERFORMANCE_REQUIRED[inst]
                   if k not in ("confidence", "provenance")]
        known = [k for k in musical
                 if perf.get(k) not in (UNKNOWN, UNSPECIFIED, None, [], "")]
        return len(known) > 0 and perf.get("confidence", 0) >= 0.5

    readiness = {
        "harmony_ready": bool(doc.get("harmony"))
                         and all(ev.get("evidence") in EVIDENCE_TYPES
                                 for ev in doc["harmony"]),
        "structure_ready": bool(structure_known),
        "groove_ready": bool(groove_known),
        "drums_ready": perf_ready("drums"),
        "bass_ready": perf_ready("bass"),
        "guitar_ready": perf_ready("guitar"),
        "piano_ready": perf_ready("piano"),
        "landmarks_ready": len(landmarks) > 0,
    }
    readiness["generation_ready"] = all(readiness[d] for d in READINESS_DOMAINS)
    return readiness


def validate_generation_request(req) -> list:
    issues = []
    if not isinstance(req, dict):
        return ["GenerationRequest must be an object"]
    if req.get("contract_version") != IRGC_VERSION:
        issues.append(f"contract_version must be {IRGC_VERSION!r}")
    issues += _missing(req, REQUEST_REQUIRED, "request")
    if req.get("instrument") not in INSTRUMENTS:
        issues.append(f"request: invalid instrument {req.get('instrument')!r}")
    gen = req.get("generation")
    if not isinstance(gen, dict):
        issues.append("request.generation must be an object")
    else:
        issues += _missing(gen, GENERATION_REQUIRED, "request.generation")
    return issues


def validate_generation_result(res) -> list:
    issues = []
    if not isinstance(res, dict):
        return ["GenerationResult must be an object"]
    if res.get("contract_version") != IRGC_VERSION:
        issues.append(f"contract_version must be {IRGC_VERSION!r}")
    issues += _missing(res, RESULT_REQUIRED, "result")
    if res.get("instrument") not in INSTRUMENTS:
        issues.append(f"result: invalid instrument {res.get('instrument')!r}")
    audio = res.get("audio")
    if not isinstance(audio, dict) or audio.get("kind") not in ("wav", "events", "midi"):
        issues.append("result.audio.kind must be one of wav/events/midi")
    comp = res.get("compliance")
    if not isinstance(comp, dict):
        issues.append("result.compliance must be an object")
    else:
        issues += _missing(comp, COMPLIANCE_REQUIRED, "result.compliance")
    return issues


class GeneratorAdapter(ABC):
    """Common interface for instrument reconstruction generators.

    No concrete generator is implemented in M2R.1.
    """

    instrument: str = ""

    @abstractmethod
    def validate_request(self, request: dict) -> list:
        """Return a list of request issues; empty means acceptable."""

    @abstractmethod
    def generate(self, request: dict) -> dict:
        """Produce a GenerationResult (never reference audio)."""

    @abstractmethod
    def validate_result(self, result: dict) -> list:
        """Return a list of result issues; empty means compliant."""


class DrumGeneratorAdapter(GeneratorAdapter):
    instrument = "drums"


class BassGeneratorAdapter(GeneratorAdapter):
    instrument = "bass"


class GuitarGeneratorAdapter(GeneratorAdapter):
    instrument = "guitar"


class PianoGeneratorAdapter(GeneratorAdapter):
    instrument = "piano"
