"""T1-B7: Octave independence detector.

Experimental module. Distinguishes between:
- Case A: fundamental played, octave present only as harmonic
- Case B: fundamental and octave played independently
- Case C: octave played without fundamental
- Case D: fundamental re-articulated (harmonics re-triggered)

Uses temporal evidence: independent attack, energy persistence, spectral growth.
Does not modify T1-B2, T1-B3, T1-B5, or T1-B6.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
import librosa
from scipy.signal import find_peaks

from rebuilder.t1b2_polyphonic import (
    CandidateNote,
    GUITAR_MIN_MIDI,
    GUITAR_MAX_MIDI,
)

# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class OctaveEvidence:
    """Evidence for octave independence decision."""
    fundamental_midi: int
    octave_midi: int
    onset_sec: float
    # Temporal features
    fundamental_attack_independent: bool  # fundamental has its own attack
    octave_attack_independent: bool  # octave has its own attack
    energy_ratio: float  # octave_energy / fundamental_energy
    temporal_correlation: float  # correlation between energy envelopes
    harmonic_growth_rate: float  # how fast octave energy grows vs fundamental
    persistence_ratio: float  # octave sustain / fundamental sustain
    # Decision
    decision: str  # "A" (harmonic only), "B" (independent), "C" (octave only), "D" (re-articulation), "ambiguous"
    confidence: float
    reason: str


@dataclass
class OctaveDecision:
    """Result of octave independence analysis."""
    notes: List[CandidateNote]
    rejected_octaves: List[Tuple[int, int, str]]  # (fundamental, octave, reason)
    ambiguous: List[OctaveEvidence]
    decisions: List[OctaveEvidence]


# ---------------------------------------------------------------------------
# 1. Temporal feature extraction
# ---------------------------------------------------------------------------

def extract_octave_features(y: np.ndarray, sr: int,
                            fundamental_midi: int, octave_midi: int,
                            onset_sec: float) -> OctaveEvidence:
    """Extract temporal features for octave independence decision.

    Analyzes energy envelopes, attack patterns, and spectral growth
    to determine if the octave is an independent note or a harmonic.
    """
    fund_freq = 440.0 * (2 ** ((fundamental_midi - 69) / 12.0))
    oct_freq = 440.0 * (2 ** ((octave_midi - 69) / 12.0))

    n_fft = 2048
    hop = 256
    D = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    frames_per_sec = sr / hop

    # Find frequency bins
    fund_bin = np.argmin(np.abs(freqs - fund_freq))
    oct_bin = np.argmin(np.abs(freqs - oct_freq))

    # Energy envelopes (100ms windows)
    window_frames = int(0.1 * frames_per_sec)
    fund_energy = np.array([np.mean(D[fund_bin, max(0, i-window_frames//2):i+window_frames//2+1])
                           for i in range(D.shape[1])])
    oct_energy = np.array([np.mean(D[oct_bin, max(0, i-window_frames//2):i+window_frames//2+1])
                          for i in range(D.shape[1])])

    # Onset frame
    onset_frame = int(onset_sec * frames_per_sec)

    # Attack independence: check if octave energy rises independently
    # Look at 50ms before and after onset
    pre_start = max(0, onset_frame - int(0.05 * frames_per_sec))
    pre_end = onset_frame
    post_start = onset_frame
    post_end = min(len(fund_energy), onset_frame + int(0.1 * frames_per_sec))

    fund_pre = np.mean(fund_energy[pre_start:pre_end]) if pre_end > pre_start else 0
    fund_post = np.mean(fund_energy[post_start:post_end]) if post_end > post_start else 0
    oct_pre = np.mean(oct_energy[pre_start:pre_end]) if pre_end > pre_start else 0
    oct_post = np.mean(oct_energy[post_start:post_end]) if post_end > post_start else 0

    # Attack independence: octave has significant energy increase at onset
    # Attack independence: a note "attacks" if it has significant energy
    # in the post-onset window. For harmonic analysis, we consider both
    # as attacking if they have energy (the decision is based on temporal
    # correlation and energy ratio, not just attack presence).
    # Sustain computation (before attack fallback)
    sustain_start = onset_frame + int(0.1 * frames_per_sec)
    sustain_end = min(len(fund_energy), onset_frame + int(0.5 * frames_per_sec))
    fund_sustain = np.mean(fund_energy[sustain_start:sustain_end]) if sustain_end > sustain_start and len(fund_energy[sustain_start:sustain_end]) > 0 else 0.0
    oct_sustain = np.mean(oct_energy[sustain_start:sustain_end]) if sustain_end > sustain_start and len(oct_energy[sustain_start:sustain_end]) > 0 else 0.0

    # Attack independence
    fund_attack = fund_post > 0.01 if fund_post > 0 else False
    oct_attack = oct_post > 0.01 if oct_post > 0 else False
    if not fund_attack and fund_sustain > 0:
        fund_attack = True
    if not oct_attack and oct_sustain > 0:
        oct_attack = True

    # Energy ratio (octave / fundamental) in sustain region
    energy_ratio = oct_sustain / (fund_sustain + 1e-10)

    # Temporal correlation between energy envelopes (in sustain region)
    fund_seg = fund_energy[sustain_start:sustain_end]
    oct_seg = oct_energy[sustain_start:sustain_end]
    if len(fund_seg) > 1 and len(oct_seg) > 1 and np.std(fund_seg) > 0 and np.std(oct_seg) > 0:
        corr = np.corrcoef(fund_seg, oct_seg)[0, 1]
        if np.isnan(corr):
            corr = 0.0
    else:
        corr = 0.0

    # Harmonic growth rate: how fast octave grows relative to fundamental
    # In first 50ms after onset
    growth_frames = int(0.05 * frames_per_sec)
    fund_growth = fund_energy[onset_frame:onset_frame + growth_frames]
    oct_growth = oct_energy[onset_frame:onset_frame + growth_frames]
    if len(fund_growth) >= 2 and len(oct_growth) >= 2:
        fund_rate = np.polyfit(np.arange(len(fund_growth)), fund_growth, 1)[0]
        oct_rate = np.polyfit(np.arange(len(oct_growth)), oct_growth, 1)[0]
        if abs(fund_rate) > 1e-10:
            harmonic_growth_rate = oct_rate / fund_rate
        else:
            harmonic_growth_rate = 0.0
    else:
        harmonic_growth_rate = 0.0

    # Persistence ratio: octave sustain duration / fundamental sustain duration
    # Find when each drops below 10% of peak
    fund_peak = np.max(fund_energy[onset_frame:]) if onset_frame < len(fund_energy) else 0
    oct_peak = np.max(oct_energy[onset_frame:]) if onset_frame < len(oct_energy) else 0
    fund_thresh = fund_peak * 0.1
    oct_thresh = oct_peak * 0.1

    # Cap sustain frames at 2 seconds to avoid absurd ratios
    max_sustain = int(2.0 * (sr / 256))
    fund_sustain_frames = 0
    for i in range(onset_frame, min(len(fund_energy), onset_frame + max_sustain)):
        if fund_energy[i] >= fund_thresh:
            fund_sustain_frames += 1
        else:
            break

    oct_sustain_frames = 0
    for i in range(onset_frame, min(len(oct_energy), onset_frame + max_sustain)):
        if oct_energy[i] >= oct_thresh:
            oct_sustain_frames += 1
        else:
            break

    persistence_ratio = oct_sustain_frames / (fund_sustain_frames + 1e-10)

    # Decision logic
    decision, confidence, reason = _make_decision(
        fundamental_midi, octave_midi, onset_sec,
        fund_attack, oct_attack, energy_ratio, corr,
        harmonic_growth_rate, persistence_ratio
    )

    return OctaveEvidence(
        fundamental_midi=fundamental_midi,
        octave_midi=octave_midi,
        onset_sec=onset_sec,
        fundamental_attack_independent=fund_attack,
        octave_attack_independent=oct_attack,
        energy_ratio=round(energy_ratio, 4),
        temporal_correlation=round(corr, 4),
        harmonic_growth_rate=round(harmonic_growth_rate, 4),
        persistence_ratio=round(persistence_ratio, 4),
        decision=decision,
        confidence=round(confidence, 3),
        reason=reason,
    )


def _make_decision(fund_midi, oct_midi, onset_sec,
                   fund_attack, oct_attack, energy_ratio, corr,
                   growth_rate, persistence_ratio) -> Tuple[str, float, str]:
    """Make octave independence decision based on temporal features.

    Case A: harmonic only (octave is harmonic of fundamental)
    Case B: independent (both played)
    Case C: octave only (no fundamental)
    Case D: re-articulation (fundamental re-triggered)
    """
    # Case C: octave only (fundamental not present)
    if not fund_attack and oct_attack:
        return "C", 0.7, "octave present without fundamental attack"

    # Case A: harmonic only
    # Conditions: high temporal correlation (> 0.8), growth rate < 1.0
    # (harmonic grows slower than fundamental), and energy ratio < 1.0
    # (octave not louder than fundamental). Energy ratio threshold is
    # relaxed to 1.0 because real guitar harmonics can be strong.
    if fund_attack and oct_attack:
        if corr > 0.8 and growth_rate < 1.0 and energy_ratio < 1.0:
            return "A", 0.75, "octave correlated with fundamental, growth slower, er < 1.0"

    if fund_attack and not oct_attack:
        if corr > 0.7 and growth_rate < 1.0 and energy_ratio < 1.0:
            return "A", 0.8, "octave follows fundamental, high correlation, er < 1.0"

    # Case B: independent
    # Conditions: both have independent attacks, low correlation,
    # energy ratio >= 0.3, growth rate >= 0.8
    if fund_attack and oct_attack:
        if corr < 0.6 and energy_ratio >= 0.3 and growth_rate >= 0.8:
            return "B", 0.75, "independent attacks, low correlation, sufficient energy"

    # Case B variant: both attack, octave has its own persistence
    # Gate: only if correlation is NOT high (not a harmonic)
    if fund_attack and oct_attack:
        if corr < 0.8 and persistence_ratio > 0.8 and energy_ratio >= 0.2 and growth_rate >= 0.5:
            return "B", 0.65, "octave persists independently"

    # Case D: re-articulation (fundamental re-triggered with harmonics)
    if fund_attack and not oct_attack and corr > 0.5:
        return "D", 0.6, "fundamental re-articulated, octave follows"

    # Ambiguous: cannot decide
    return "ambiguous", 0.3, "insufficient evidence for decision"


# ---------------------------------------------------------------------------
# 3. Octave independence detector (main entry point)
# ---------------------------------------------------------------------------

def detect_octave_independence(y: np.ndarray, sr: int,
                              candidate_notes: List,
                              onset_hop: int = 256) -> OctaveDecision:
    """Analyze octave relationships among candidate notes.

    For each note that has an octave counterpart (12 semitones above),
    extract temporal features and make an independence decision.

    Returns OctaveDecision with decisions, rejected octaves, and ambiguous cases.
    """
    decisions = []
    rejected = []
    ambiguous = []

    # Build note lookup by onset
    notes_by_onset = {}
    for n in candidate_notes:
        key = round(n.onset_sec, 2)
        notes_by_onset.setdefault(key, []).append(n)

    # Find octave pairs
    for n in candidate_notes:
        octave_midi = n.midi + 12
        if octave_midi > GUITAR_MAX_MIDI:
            continue

        # Check if octave note exists in candidates
        octave_note = None
        for n2 in candidate_notes:
            if n2.midi == octave_midi and abs(n2.onset_sec - n.onset_sec) < 0.1:
                octave_note = n2
                break

        if octave_note is None:
            continue  # no octave candidate, skip

        # Extract features
        ev = extract_octave_features(y, sr, n.midi, octave_midi, n.onset_sec)
        decisions.append(ev)

        if ev.decision == "A":
            rejected.append((n.midi, octave_midi, ev.reason))
        elif ev.decision == "ambiguous":
            ambiguous.append(ev)

    return OctaveDecision(
        notes=candidate_notes,
        rejected_octaves=rejected,
        ambiguous=ambiguous,
        decisions=decisions,
    )


def filter_octave_false_positives(notes: List, y: np.ndarray, sr: int) -> Tuple[List, List, List]:
    """Filter octave false positives from a list of notes.

    Returns (filtered_notes, rejected, ambiguous).
    """
    decision = detect_octave_independence(y, sr, notes)
    rejected_set = set((f, o) for f, o, _ in decision.rejected_octaves)

    filtered = []
    for n in notes:
        # Check if this note is a rejected octave
        is_rejected = False
        for f, o, _ in decision.rejected_octaves:
            if n.midi == o:
                for n2 in notes:
                    if n2.midi == f and abs(n2.onset_sec - n.onset_sec) < 0.1:
                        is_rejected = True
                        break
            if is_rejected:
                break
        if not is_rejected:
            n.provenance = "T1B7_OCTAVE"
            filtered.append(n)

    return filtered, decision.rejected_octaves, decision.ambiguous


# ---------------------------------------------------------------------------
# 4. Experimental transcription with octave independence
# ---------------------------------------------------------------------------

def transcribe_with_octave_independence(y, sr, onset_hop=256):
    """Run T1-B3 transcription + octave independence filtering."""
    from rebuilder.t1b3_polyphonic import transcribe_polyphonic_v3

    # Run base transcription
    result = transcribe_polyphonic_v3(y, sr, onset_hop=onset_hop)

    # Apply octave filtering
    filtered_notes, rejected, ambiguous = filter_octave_false_positives(
        result.notes, y, sr
    )

    # Update result
    result.notes = filtered_notes
    result.uncertainty_notes = result.uncertainty_notes + [
        "Octave filter: %d rejected, %d ambiguous" % (len(rejected), len(ambiguous))
    ]

    return result, rejected, ambiguous


def save_octave_result(result, rejected, ambiguous, path: Path):
    """Save octave independence result to JSON."""
    def _py(v):
        if isinstance(v, (np.bool_,)):
            return bool(v)
        if isinstance(v, (np.integer,)):
            return int(v)
        if isinstance(v, (np.floating,)):
            return float(v)
        if isinstance(v, (np.ndarray,)):
            return v.tolist()
        return v

    data = {
        "method": "T1B7_OCTAVE_INDEPENDENCE_V1",
        "duration_sec": _py(result.duration_sec),
        "sample_rate": int(result.sample_rate),
        "note_count": len(result.notes),
        "group_count": len(result.groups),
        "uncertainty_notes": result.uncertainty_notes,
        "rejected_octaves": [{"fundamental": int(f), "octave": int(o), "reason": r} for f, o, r in rejected],
        "ambiguous_count": len(ambiguous),
        "ambiguous": [
            {
                "fundamental_midi": int(e.fundamental_midi),
                "octave_midi": int(e.octave_midi),
                "onset_sec": _py(e.onset_sec),
                "decision": e.decision,
                "confidence": _py(e.confidence),
                "reason": e.reason,
                "energy_ratio": _py(e.energy_ratio),
                "temporal_correlation": _py(e.temporal_correlation),
                "fundamental_attack": bool(e.fundamental_attack_independent),
                "octave_attack": bool(e.octave_attack_independent),
            }
            for e in ambiguous
        ],
        "notes": [
            {
                "onset_sec": _py(n.onset_sec),
                "offset_sec": _py(n.offset_sec),
                "offset_known": bool(n.offset_known),
                "midi": int(n.midi),
                "confidence": _py(n.confidence),
                "intensity": _py(n.intensity),
                "is_simultaneous": bool(n.is_simultaneous),
                "alternatives": [int(a) for a in n.alternatives],
                "provenance": n.provenance,
            }
            for n in result.notes
        ],
    }
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
