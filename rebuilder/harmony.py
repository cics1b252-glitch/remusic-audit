"""M1.2 timed harmonic blueprint: schema and structural validation.

No audio I/O. Inference policy: an event is OBSERVED only when the local
harmonic evidence (harmonic-stem chroma, original-track chroma, bass
fundamental) converges on one triad; INFERRED when local evidence is too
weak and the chord is completed from neighbours / bass / D-major field /
repetition; UNCERTAIN when sources conflict or separation holes degrade the
evidence. Non-OBSERVED events must record an alternative hypothesis.
"""
from __future__ import annotations

VALID_EVIDENCE_TYPES = ("OBSERVED", "INFERRED", "UNCERTAIN")
REQUIRED_FIELDS = ("start_sec", "end_sec", "chord", "evidence_type", "confidence", "provenance")

# Triads native to D major plus borrowings attested in pop/gospel practice
# (bVII C major, v Am) that the M1.2 evidence supports bar-by-bar.
D_MAJOR_DIATONIC = {"D", "Em", "F#m", "G", "A", "Bm", "C#dim"}
BORROWED_TOLERATED = {"C", "Am"}
KNOWN_CHORDS = D_MAJOR_DIATONIC | BORROWED_TOLERATED

EPS = 1e-6


def _root(chord: str) -> str:
    base = chord.split("/")[0]
    if len(base) >= 2 and base[1] in ("#", "b"):
        return base[:2]
    return base[:1]


def validate_timed_chord_events(events, start_sec: float, end_sec: float) -> list:
    """Return a list of structural issue strings; empty means structurally valid."""
    issues = []
    if not events:
        return ["no timed_chord_events"]
    for i, ev in enumerate(events):
        for field in REQUIRED_FIELDS:
            if field not in ev:
                issues.append(f"event {i}: missing field {field}")
        if ev.get("evidence_type") not in VALID_EVIDENCE_TYPES:
            issues.append(f"event {i}: invalid evidence_type {ev.get('evidence_type')!r}")
        conf = ev.get("confidence")
        if not isinstance(conf, (int, float)) or not (0.0 <= conf <= 1.0):
            issues.append(f"event {i}: confidence out of [0,1]: {conf!r}")
        if not isinstance(ev.get("chord"), str) or not ev.get("chord"):
            issues.append(f"event {i}: empty chord")
        elif ev["chord"] not in KNOWN_CHORDS:
            issues.append(f"event {i}: chord {ev['chord']!r} outside D-major field + tolerated borrowings")
        if not isinstance(ev.get("provenance"), str) or not ev.get("provenance", "").strip():
            issues.append(f"event {i}: empty provenance")
        if ev.get("evidence_type") in ("INFERRED", "UNCERTAIN") and not ev.get("alternative"):
            issues.append(f"event {i}: non-OBSERVED event lacks alternative hypothesis")
        s, e = ev.get("start_sec"), ev.get("end_sec")
        if not (isinstance(s, (int, float)) and isinstance(e, (int, float)) and e > s):
            issues.append(f"event {i}: invalid time span [{s!r},{e!r}]")
    for prev, cur in zip(events, events[1:]):
        if cur["start_sec"] < prev["start_sec"] - EPS:
            issues.append("events not in chronological order")
            break
        if cur["start_sec"] < prev["end_sec"] - EPS:
            issues.append(f"overlap: [{prev['start_sec']},{prev['end_sec']}] vs [{cur['start_sec']},{cur['end_sec']}]")
        if cur["start_sec"] > prev["end_sec"] + 1e-3:
            issues.append(f"gap: {prev['end_sec']} -> {cur['start_sec']}")
    if abs(events[0]["start_sec"] - start_sec) > 1e-3:
        issues.append(f"coverage starts at {events[0]['start_sec']}, expected {start_sec}")
    if abs(events[-1]["end_sec"] - end_sec) > 1e-3:
        issues.append(f"coverage ends at {events[-1]['end_sec']}, expected {end_sec}")
    return issues


def coverage_seconds(events) -> float:
    return float(sum(ev["end_sec"] - ev["start_sec"] for ev in events))


def summarize(events) -> dict:
    counts = {t: sum(1 for ev in events if ev["evidence_type"] == t) for t in VALID_EVIDENCE_TYPES}
    return {"count": len(events), **{f"{t.lower()}_events": c for t, c in counts.items()},
            "coverage_seconds": coverage_seconds(events)}
