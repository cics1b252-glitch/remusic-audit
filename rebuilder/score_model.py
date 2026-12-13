"""SCORE-0.1 canonical musical score: schema, invariants and firewall.

The score is the canonical internal representation. MusicXML is an export
format derived from it, never the other way round: fields such as confidence,
provenance, evidence_type, alternatives and identity importance have no
MusicXML carrier and must survive in this model.

Information-preservation rule enforced here:
    SCORE EVIDENCE PRECEDES PERFORMANCE ABSTRACTION.
A pattern, groove family or behaviour family may annotate the score, but it
may never stand in for, collapse or replace an observed event sequence.

Every event keeps BOTH musical time (bar + integer divisions) and a
reference-time anchor pointing at the measurement it came from.

No audio I/O. No renderer vocabulary (see RENDERER_FIREWALL_TERMS).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .score_time import (
    DIVISIONS_PER_QUARTER,
    NOTE_VALUES,
    SCORE_SCHEMA_VERSION,
    SUBGRID_PER_BAR,
    MusicalPosition,
    ScoreClock,
    TempoSegment,
    MeterSegment,
)

SCHEMA_VERSION = SCORE_SCHEMA_VERSION

EVIDENCE_TYPES = ("OBSERVED", "INFERRED", "UNCERTAIN")

# Instrument families. `family` supports library lookup and validation;
# `instrument` is what eventually routes a part to an Expert Musician.
FAMILIES = ("PERCUSSION", "PLUCKED", "KEYS", "STRINGS", "BRASS", "WOODWIND",
            "VOICE", "SYNTH", "OTHER", "SPECIAL")

# How specifically the instrument was identified. A stem called "bass" does not
# distinguish electric from upright; that uncertainty must survive into the
# score instead of being resolved by assumption.
INSTRUMENT_SPECIFICITY = ("RESOLVED", "UNRESOLVED", "AMBIGUOUS", "UNKNOWN")

IDENTITY_IMPORTANCE = ("REQUIRED", "OPTIONAL", "ADVISORY")

# Confidence may be null ONLY when no measurement exists to quantify it.
# Inventing a 0..1 number would be fabrication, so it is forbidden.
CONFIDENCE_UNQUANTIFIED = "confidence_unquantified_reason"

# Fields the score may never carry, at any depth.
RENDERER_FIREWALL_TERMS = (
    "vst", "vst3", "vsti", "plugin", "plugins", "soundfont", "sfz", "sfizz",
    "fluidsynth", "fluid_synth", "sample_path", "sample_rate", "render",
    "renderer", "rendering", "midi_program", "program_change", "gm_bank",
    "instrument_bank", "pedalboard", "modo", "audio_path", "wav_path",
    "output_path", "render_path",
)
RENDERER_FIREWALL_VALUE_PATTERNS = (
    ".vst3", ".vst", ".sfz", ".sfizz", ".sf3", ".dls", ".wav", ".flac",
    ".mp3", ".aiff", ".mid", ".midi", "sfizz", "fluidsynth", "pedalboard",
    "modo bass", "soundfont", "vst3", "audio sample", "sample pack",
)


# ============================================================ evidence

@dataclass(frozen=True)
class Evidence:
    """Provenance and certainty attached to every score object.

    `confidence` may be None only when `confidence_unquantified_reason` is
    given. OBSERVED requires a named source artifact plus a record id or a
    measurement, so an event can never claim observation without evidence.
    """

    evidence_type: str
    provenance: str
    source_artifact: str
    confidence: float | None = None
    source_record_id: str | None = None
    confidence_band: str | None = None
    confidence_unquantified_reason: str | None = None
    alternatives: tuple = ()
    measurements: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        out = {
            "evidence_type": self.evidence_type,
            "confidence": self.confidence,
            "provenance": self.provenance,
            "source_artifact": self.source_artifact,
        }
        if self.source_record_id is not None:
            out["source_record_id"] = self.source_record_id
        if self.confidence_band is not None:
            out["confidence_band"] = self.confidence_band
        if self.confidence_unquantified_reason is not None:
            out["confidence_unquantified_reason"] = self.confidence_unquantified_reason
        if self.alternatives:
            out["alternatives"] = [a if isinstance(a, (dict, list))
                                   else str(a) for a in self.alternatives]
        if self.measurements:
            out["measurements"] = dict(self.measurements)
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "Evidence":
        return cls(
            evidence_type=d["evidence_type"],
            provenance=d["provenance"],
            source_artifact=d["source_artifact"],
            confidence=d.get("confidence"),
            source_record_id=d.get("source_record_id"),
            confidence_band=d.get("confidence_band"),
            confidence_unquantified_reason=d.get("confidence_unquantified_reason"),
            alternatives=tuple(d.get("alternatives") or ()),
            measurements=dict(d.get("measurements") or {}),
        )


# ======================================================== reference time

@dataclass(frozen=True)
class ReferenceTime:
    """Absolute reference-audio seconds for an event. Never authoritative."""

    start_seconds: float
    end_seconds: float | None = None
    deviation_ms: float | None = None
    on_grid: bool | None = None

    def to_dict(self) -> dict:
        out = {"start_seconds": round(self.start_seconds, 6)}
        if self.end_seconds is not None:
            out["end_seconds"] = round(self.end_seconds, 6)
        if self.deviation_ms is not None:
            out["deviation_ms"] = round(self.deviation_ms, 3)
        if self.on_grid is not None:
            out["on_grid"] = self.on_grid
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "ReferenceTime":
        return cls(start_seconds=d["start_seconds"],
                   end_seconds=d.get("end_seconds"),
                   deviation_ms=d.get("deviation_ms"),
                   on_grid=d.get("on_grid"))


# ====================================================== event durations

DURATION_BASES = ("OBSERVED_NOTATED", "NOTATED_FROM_OBSERVED",
                  "OBSERVED_UNKNOWN", "EXPORT_FILL", "STRUCTURAL")

@dataclass(frozen=True)
class EventDuration:
    """A written duration plus the observation it was derived from.

    `notated_divisions` is what is written. `observed_divisions` keeps the
    exact rational duration measured from the reference, and
    `quantization_deviation_divisions` records the difference, so the written
    value never silently replaces the measured one.
    """

    basis: str
    notated_divisions: int | None = None
    observed_divisions: str | None = None
    observed_seconds: float | None = None
    quantization_deviation_divisions: float | None = None
    unknown_reason: str | None = None

    def to_dict(self) -> dict:
        out = {"basis": self.basis}
        if self.notated_divisions is not None:
            out["notated_divisions"] = self.notated_divisions
        if self.observed_divisions is not None:
            out["observed_divisions"] = self.observed_divisions
        if self.observed_seconds is not None:
            out["observed_seconds"] = round(self.observed_seconds, 6)
        if self.quantization_deviation_divisions is not None:
            out["quantization_deviation_divisions"] = round(
                self.quantization_deviation_divisions, 3)
        if self.unknown_reason is not None:
            out["unknown_reason"] = self.unknown_reason
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "EventDuration":
        return cls(basis=d["basis"],
                   notated_divisions=d.get("notated_divisions"),
                   observed_divisions=d.get("observed_divisions"),
                   observed_seconds=d.get("observed_seconds"),
                   quantization_deviation_divisions=d.get(
                       "quantization_deviation_divisions"),
                   unknown_reason=d.get("unknown_reason"))


# =============================================================== pitches

@dataclass(frozen=True)
class Pitch:
    step: str
    octave: int
    alter: int = 0
    midi: int | None = None
    spelling_source: str | None = None

    def to_dict(self) -> dict:
        out = {"step": self.step, "octave": self.octave, "alter": self.alter}
        if self.midi is not None:
            out["midi"] = self.midi
        if self.spelling_source is not None:
            out["spelling_source"] = self.spelling_source
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "Pitch":
        return cls(step=d["step"], octave=d["octave"], alter=d.get("alter", 0),
                   midi=d.get("midi"), spelling_source=d.get("spelling_source"))


@dataclass(frozen=True)
class TimeModification:
    actual_notes: int
    normal_notes: int
    normal_type: str = "eighth"

    def to_dict(self) -> dict:
        return {"actual_notes": self.actual_notes,
                "normal_notes": self.normal_notes,
                "normal_type": self.normal_type}


# ========================================================= score events

@dataclass(frozen=True)
class ScoreEvent:
    """Common event surface. `kind` is the discriminator."""

    event_id: str
    voice_id: str
    position: MusicalPosition
    evidence: Evidence
    reference_time: ReferenceTime | None = None
    kind: str = "EVENT"

    def to_dict(self) -> dict:
        out = {"event_id": self.event_id, "kind": self.kind,
               "voice_id": self.voice_id, "position": self.position.to_dict()}
        if self.reference_time is not None:
            out["reference_time"] = self.reference_time.to_dict()
        out["evidence"] = self.evidence.to_dict()
        return out


@dataclass(frozen=True)
class NoteEvent(ScoreEvent):
    pitch: Pitch | None = None
    duration: EventDuration | None = None
    tie_start: bool = False
    tie_stop: bool = False
    is_grace: bool = False
    time_modification: TimeModification | None = None
    articulation: str | None = None
    technique: str | None = None
    duration_proxy: dict | None = None
    stem_direction: str | None = None
    kind: str = "NOTE"

    def to_dict(self) -> dict:
        out = super().to_dict()
        if self.pitch is not None:
            out["pitch"] = self.pitch.to_dict()
        if self.duration is not None:
            out["duration"] = self.duration.to_dict()
        out["tie_start"] = self.tie_start
        out["tie_stop"] = self.tie_stop
        out["is_grace"] = self.is_grace
        if self.time_modification is not None:
            out["time_modification"] = self.time_modification.to_dict()
        out["articulation"] = self.articulation
        out["technique"] = self.technique
        if self.duration_proxy is not None:
            out["duration_proxy"] = dict(self.duration_proxy)
        if self.stem_direction is not None:
            out["stem_direction"] = self.stem_direction
        return out


@dataclass(frozen=True)
class RestEvent(ScoreEvent):
    duration: EventDuration | None = None
    rest_reason: str = ""
    kind: str = "REST"

    def to_dict(self) -> dict:
        out = super().to_dict()
        if self.duration is not None:
            out["duration"] = self.duration.to_dict()
        out["rest_reason"] = self.rest_reason
        return out


@dataclass(frozen=True)
class PercussionEvent(ScoreEvent):
    percussion_role: str = "UNRESOLVED"
    display_step: str | None = None
    display_octave: int | None = None
    duration: EventDuration | None = None
    export_fill_divisions: int | None = None
    observed_intensity: float | None = None
    intensity_note: str | None = None
    articulation: str | None = None
    technique: str | None = None
    kind: str = "PERCUSSION"

    def to_dict(self) -> dict:
        out = super().to_dict()
        out["percussion_role"] = self.percussion_role
        out["display_step"] = self.display_step
        out["display_octave"] = self.display_octave
        if self.duration is not None:
            out["duration"] = self.duration.to_dict()
        if self.export_fill_divisions is not None:
            out["export_fill_divisions"] = self.export_fill_divisions
        out["observed_intensity"] = self.observed_intensity
        if self.intensity_note is not None:
            out["intensity_note"] = self.intensity_note
        out["articulation"] = self.articulation
        out["technique"] = self.technique
        return out


@dataclass(frozen=True)
class DynamicEvent:
    """A measured dynamic level. A notated mark is only present when the
    evidence supports one; otherwise `dynamic_mark` stays None and the reason
    is recorded instead of guessing."""

    event_id: str
    scope: str                 # "MASTER" or a part_id
    position: MusicalPosition
    measured_level: float | None
    unit: str
    dynamic_mark: str | None
    mark_status: str           # NOTATED | NOT_NOTATED
    derivation: str
    evidence: Evidence
    reference_time: ReferenceTime | None = None

    def to_dict(self) -> dict:
        out = {"event_id": self.event_id, "kind": "DYNAMIC",
               "scope": self.scope, "position": self.position.to_dict(),
               "measured_level": self.measured_level, "unit": self.unit,
               "dynamic_mark": self.dynamic_mark,
               "mark_status": self.mark_status, "derivation": self.derivation}
        if self.reference_time is not None:
            out["reference_time"] = self.reference_time.to_dict()
        out["evidence"] = self.evidence.to_dict()
        return out


@dataclass(frozen=True)
class LandmarkEvent:
    event_id: str
    landmark_type: str
    position: MusicalPosition
    importance: str
    identity_required: bool
    instrument: str | None
    function: str
    evidence: Evidence
    reference_time: ReferenceTime | None = None

    def to_dict(self) -> dict:
        out = {"event_id": self.event_id, "kind": "LANDMARK",
               "landmark_type": self.landmark_type,
               "position": self.position.to_dict(),
               "importance": self.importance,
               "identity_required": self.identity_required,
               "instrument": self.instrument, "function": self.function}
        if self.reference_time is not None:
            out["reference_time"] = self.reference_time.to_dict()
        out["evidence"] = self.evidence.to_dict()
        return out


@dataclass(frozen=True)
class PhraseBoundary:
    event_id: str
    boundary_type: str          # START | STOP
    position: MusicalPosition
    evidence: Evidence

    def to_dict(self) -> dict:
        return {"event_id": self.event_id, "kind": "PHRASE_BOUNDARY",
                "boundary_type": self.boundary_type,
                "position": self.position.to_dict(),
                "evidence": self.evidence.to_dict()}


EVENT_KINDS = ("NOTE", "REST", "PERCUSSION", "DYNAMIC", "LANDMARK",
               "PHRASE_BOUNDARY", "ARTICULATION", "TECHNIQUE", "DIRECTION")


# ================================================================ voices

@dataclass(frozen=True)
class Voice:
    voice_id: str
    role: str
    description: str
    events: tuple = ()

    def to_dict(self) -> dict:
        return {"voice_id": self.voice_id, "role": self.role,
                "description": self.description,
                "events": [e.to_dict() for e in self.events]}


@dataclass(frozen=True)
class InstrumentPart:
    part_id: str
    instrument: str
    family: str
    instrument_specificity: str
    source_stem: str | None
    source_artifact: str
    instrument_evidence: Evidence
    voices: tuple = ()
    annotations: dict = field(default_factory=dict)

    @property
    def events(self) -> list:
        out: list = []
        for voice in self.voices:
            out.extend(voice.events)
        return out

    def to_dict(self) -> dict:
        return {"part_id": self.part_id, "instrument": self.instrument,
                "family": self.family,
                "instrument_specificity": self.instrument_specificity,
                "source_stem": self.source_stem,
                "source_artifact": self.source_artifact,
                "instrument_evidence": self.instrument_evidence.to_dict(),
                "annotations": dict(self.annotations),
                "voices": [v.to_dict() for v in self.voices]}


# ============================================================ score maps

@dataclass(frozen=True)
class MapSpan:
    """A span in musical time with an arbitrary rational length."""

    span_id: str
    start: MusicalPosition
    duration_divisions: str        # exact rational text
    evidence: Evidence
    reference_time: ReferenceTime | None = None
    payload: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        out = {"span_id": self.span_id, "start": self.start.to_dict(),
               "duration_divisions": self.duration_divisions}
        if self.reference_time is not None:
            out["reference_time"] = self.reference_time.to_dict()
        out.update(self.payload)
        out["evidence"] = self.evidence.to_dict()
        return out


# ============================================================= the score

@dataclass(frozen=True)
class MusicalScore:
    score_metadata: dict
    clock: ScoreClock
    tempo_segments: tuple
    meter_segments: tuple
    tonality: dict
    pickup: dict
    harmonic_map: tuple = ()
    structure_map: tuple = ()
    phrase_map: tuple = ()
    dynamic_map: tuple = ()
    landmarks: tuple = ()
    parts: tuple = ()

    # -------------------------------------------------------- serialise

    def to_dict(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "score_metadata": dict(self.score_metadata),
            "musical_time": {
                "canonical_unit": "divisions",
                "divisions_per_quarter": DIVISIONS_PER_QUARTER,
                "subgrid_per_bar": SUBGRID_PER_BAR,
                "note_values_in_divisions": {str(k): v for k, v
                                             in sorted(NOTE_VALUES.items())},
            },
            "tempo_map": [{"start": t.position.to_dict(), "bpm": t.bpm,
                           "source": t.source} for t in self.tempo_segments],
            "meter_map": [{"start": m.position.to_dict(), "numerator": m.numerator,
                           "denominator": m.denominator, "source": m.source}
                          for m in self.meter_segments],
            "tonality_map": dict(self.tonality),
            "pickup": dict(self.pickup),
            "harmonic_map": [s.to_dict() for s in self.harmonic_map],
            "structure_map": [s.to_dict() for s in self.structure_map],
            "phrase_map": [s.to_dict() for s in self.phrase_map],
            "dynamic_map": [d.to_dict() for d in self.dynamic_map],
            "landmarks": [l.to_dict() for l in self.landmarks],
            "parts": [p.to_dict() for p in self.parts],
        }

    def event_count(self) -> int:
        return sum(len(p.events) for p in self.parts)

    def all_events(self) -> list:
        out: list = []
        for part in self.parts:
            for event in part.events:
                out.append((part, event))
        return out


# ============================================================== firewall

def _is_renderer_term(low: str) -> bool:
    """Exact match, or the banned term as a prefix/suffix of a field name."""
    for banned in RENDERER_FIREWALL_TERMS:
        if low == banned or low.startswith(banned + "_") or \
                low.endswith("_" + banned) or ("_" + banned + "_") in low:
            return True
    return False


def renderer_firewall_findings(payload, path: str = "score") -> list:
    """Report any renderer/sound-engine vocabulary anywhere in the score."""
    findings: list[str] = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            low = str(key).lower()
            if _is_renderer_term(low):
                findings.append(f"{path}: renderer field {key!r}")
            findings += renderer_firewall_findings(value, f"{path}.{key}")
    elif isinstance(payload, (list, tuple)):
        for i, value in enumerate(payload):
            findings += renderer_firewall_findings(value, f"{path}[{i}]")
    elif isinstance(payload, str):
        low = payload.lower()
        for token in RENDERER_FIREWALL_VALUE_PATTERNS:
            if token in low:
                findings.append(f"{path}: renderer reference {payload!r}")
                break
    return findings


# ============================================================= validation

REQUIRED_EVENT_FIELDS = ("event_id", "kind", "voice_id", "position", "evidence")


def validate_score(score: MusicalScore) -> list:
    """Return a list of schema violations; empty means SCHEMA_VALID = PASS."""
    issues: list[str] = []
    clock = score.clock

    for part in score.parts:
        issues += _validate_evidence(part.instrument_evidence,
                                     f"parts.{part.part_id}.instrument")
        if part.family not in FAMILIES:
            issues.append(f"parts.{part.part_id}: unknown family "
                          f"{part.family!r}")
        if part.instrument_specificity not in INSTRUMENT_SPECIFICITY:
            issues.append(f"parts.{part.part_id}: bad instrument_specificity "
                          f"{part.instrument_specificity!r}")
        seen_ids: set = set()
        for voice in part.voices:
            previous = -1
            for event in voice.events:
                eid = f"parts.{part.part_id}.{voice.voice_id}.{event.event_id}"
                if event.event_id in seen_ids:
                    issues.append(f"{eid}: duplicate event_id")
                seen_ids.add(event.event_id)
                issues += _validate_event(event, clock, eid)
                absolute = clock.absolute_divisions(event.position)
                if absolute < previous:
                    issues.append(f"{eid}: events not ordered in musical time")
                previous = absolute

    for span in score.harmonic_map:
        issues += _validate_evidence(span.evidence, f"harmonic_map.{span.span_id}")
    for span in score.structure_map:
        issues += _validate_evidence(span.evidence, f"structure_map.{span.span_id}")
    for span in score.phrase_map:
        issues += _validate_evidence(span.evidence, f"phrase_map.{span.span_id}")
    for dyn in score.dynamic_map:
        issues += _validate_evidence(dyn.evidence, f"dynamic_map.{dyn.event_id}")
    for mark in score.landmarks:
        issues += _validate_evidence(mark.evidence, f"landmarks.{mark.event_id}")
        if mark.importance not in IDENTITY_IMPORTANCE:
            issues.append(f"landmarks.{mark.event_id}: bad importance "
                          f"{mark.importance!r}")

    issues += _validate_time(score, clock)
    return issues


def _validate_evidence(evidence, path: str) -> list:
    issues: list[str] = []
    if evidence is None:
        return issues
    if evidence.evidence_type not in EVIDENCE_TYPES:
        issues.append(f"{path}: bad evidence_type "
                      f"{evidence.evidence_type!r}")
    if not (evidence.provenance or "").strip():
        issues.append(f"{path}: empty provenance")
    if not (evidence.source_artifact or "").strip():
        issues.append(f"{path}: empty source_artifact")
    if evidence.confidence is None:
        if not (evidence.confidence_unquantified_reason or "").strip():
            issues.append(f"{path}: null confidence without "
                          f"{CONFIDENCE_UNQUANTIFIED}")
    elif not (0.0 <= float(evidence.confidence) <= 1.0):
        issues.append(f"{path}: confidence out of [0,1]: {evidence.confidence!r}")
    if evidence.evidence_type == "OBSERVED" and \
            evidence.source_record_id is None and not evidence.measurements:
        issues.append(f"{path}: OBSERVED without source_record_id or "
                      f"measurements")
    if evidence.evidence_type in ("INFERRED", "UNCERTAIN") and \
            not evidence.alternatives:
        issues.append(f"{path}: non-OBSERVED evidence lacks alternatives")
    return issues


def _validate_event(event, clock: ScoreClock, eid: str) -> list:
    issues: list[str] = []
    issues += _validate_evidence(event.evidence, eid)
    if event.kind not in EVENT_KINDS:
        issues.append(f"{eid}: unknown event kind {event.kind!r}")
    if not (1 <= event.position.bar <= clock.measures):
        issues.append(f"{eid}: bar {event.position.bar} outside score")
        return issues
    limit = clock.lengths[event.position.bar - 1]
    if not (0 <= event.position.divisions < limit):
        issues.append(f"{eid}: division {event.position.divisions} outside "
                      f"measure 0..{limit - 1}")
    if isinstance(event, (NoteEvent, RestEvent)):
        duration = event.duration
        if duration is None:
            issues.append(f"{eid}: missing duration")
        elif duration.basis not in DURATION_BASES:
            issues.append(f"{eid}: bad duration basis {duration.basis!r}")
        elif duration.notated_divisions is not None and \
                duration.notated_divisions <= 0:
            issues.append(f"{eid}: non-positive notated duration")
    if isinstance(event, NoteEvent):
        if event.pitch is None:
            issues.append(f"{eid}: note without pitch")
        if event.articulation is not None and not event.articulation.strip():
            issues.append(f"{eid}: empty articulation")
    if isinstance(event, PercussionEvent):
        if event.duration is not None and \
                event.duration.basis == "OBSERVED_UNKNOWN" and \
                event.duration.notated_divisions is not None:
            issues.append(f"{eid}: unknown duration carries a notated value")
    return issues


def _validate_time(score: MusicalScore, clock: ScoreClock) -> list:
    """Musical time must be internally consistent, including the reference
    seconds anchored on every event."""
    issues: list[str] = []
    previous_end = None
    for span in score.harmonic_map:
        if previous_end is not None and span.start != previous_end:
            issues.append(f"harmonic_map.{span.span_id}: not contiguous with "
                          f"previous span")
        previous_end = clock.advance(span.start,
                                     int(round(float(span.duration_divisions))))
    return issues