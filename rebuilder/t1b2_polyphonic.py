"""T1-B2: Experimental polyphonic guitar transcription.

Isolated module. Does not modify any existing code, SCORE, performers,
renderers, or contracts. No audio generation. No known notes/MIDI of
Tears in Heaven used as input.

Approach: onset detection (multi-resolution) -> multi-pitch estimation
(frame-level spectral peaks with harmonic verification) -> note tracking
(energy-based offset) -> chord grouping (temporal proximity).

All parameters are explicit and testable. Uncertainty is preserved.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
import librosa
from scipy.signal import find_peaks


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class CandidateNote:
    """A candidate note from multi-pitch estimation."""
    onset_sec: float
    offset_sec: float  # may be estimated (unknown if None)
    offset_known: bool
    midi: int
    confidence: float
    intensity: float  # RMS energy at onset
    is_simultaneous: bool  # part of a chord/arpeggio group
    alternatives: List[int] = field(default_factory=list)  # ambiguous pitches
    provenance: str = "T1B2_POLYPHONIC"


@dataclass
class NoteGroup:
    """A group of notes with nearby onsets (chord or arpeggio)."""
    onset_sec: float
    notes: List[CandidateNote]
    is_simultaneous: bool  # True if onsets within 30ms


@dataclass
class TranscriptionResult:
    """Result of polyphonic transcription."""
    notes: List[CandidateNote]
    groups: List[NoteGroup]
    duration_sec: float
    sample_rate: int
    method: str = "T1B2_POLYPHONIC_V1"
    uncertainty_notes: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Constants (explicit, testable)
# ---------------------------------------------------------------------------

GUITAR_MIN_MIDI = 40   # E2
GUITAR_MAX_MIDI = 84   # C6
HARMONIC_TOLERANCE = 0.05  # 5% tolerance for harmonic verification
ONSET_THRESHOLD_FACTOR = 0.15  # relative to max spectral flux
MIN_ONSET_SEPARATION_SEC = 0.03  # 30ms minimum between onsets
NOTE_ENERGY_THRESHOLD = 0.02  # relative energy threshold for note offset
SIMULTANEITY_WINDOW_SEC = 0.03  # 30ms window for chord grouping
MAX_SIMULTANEOUS_NOTES = 6  # guitar has 6 strings


# ---------------------------------------------------------------------------
# 1. Onset detection (multi-resolution)
# ---------------------------------------------------------------------------

def detect_onsets_poly(y: np.ndarray, sr: int,
                       hop_length: int = 256) -> List[float]:
    """Detect onset times using multi-band spectral flux.

    Returns sorted list of onset times in seconds.
    """
    # Compute STFT with multiple resolutions
    n_fft = 2048
    D = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop_length))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)

    # Spectral flux per frame
    flux = np.zeros(D.shape[1])
    flux[1:] = np.sum(np.maximum(D[:, 1:] - D[:, :-1], 0), axis=0)

    # Normalize
    if np.max(flux) > 0:
        flux = flux / np.max(flux)

    # Threshold
    threshold = ONSET_THRESHOLD_FACTOR * np.max(flux)
    # Also use adaptive threshold (local mean + std)
    from scipy.ndimage import uniform_filter1d
    local_mean = uniform_filter1d(flux, size=int(sr / hop_length * 0.5))
    local_std = np.sqrt(np.maximum(uniform_filter1d((flux - local_mean) ** 2, size=int(sr / hop_length * 0.5)), 0))
    adaptive_threshold = local_mean + 1.5 * local_std

    # Combine: peak must exceed both thresholds
    combined_threshold = np.maximum(threshold, adaptive_threshold)

    # Find peaks
    peaks, _ = find_peaks(flux, height=combined_threshold, distance=int(MIN_ONSET_SEPARATION_SEC * sr / hop_length))

    # Convert to seconds
    times = librosa.frames_to_time(peaks, sr=sr, hop_length=hop_length)
    return sorted(times.tolist())


# ---------------------------------------------------------------------------
# 2. Multi-pitch estimation (frame-level)
# ---------------------------------------------------------------------------

def _freq_to_midi(f: float) -> float:
    if f <= 0:
        return 0.0
    return 69.0 + 12.0 * np.log2(f / 440.0)


def estimate_multipitch_frame(spec: np.ndarray, freqs: np.ndarray,
                             min_midi: int = GUITAR_MIN_MIDI,
                             max_midi: int = GUITAR_MAX_MIDI) -> List[Tuple[int, float, float]]:
    """Estimate multiple pitches from a single spectrum frame.

    Returns list of (midi, frequency, intensity) for candidate notes.
    Uses spectral peak picking with harmonic verification.
    """
    # Find peaks
    peaks, props = find_peaks(spec, height=np.max(spec) * 0.03, distance=3)
    if len(peaks) == 0:
        return []

    peak_freqs = freqs[peaks]
    peak_heights = props['peak_heights']

    # Sort by height descending
    order = np.argsort(peak_heights)[::-1]

    selected = []
    for idx in order:
        f = peak_freqs[idx]
        h = peak_heights[idx]
        m = _freq_to_midi(f)
        if m < min_midi or m > max_midi:
            continue
        mr = int(round(m))

        # Check if this is a harmonic of an already selected note
        is_harmonic = False
        for s_mr, s_f, _, _ in selected:
            ratio = f / s_f
            for k in range(2, 7):
                if abs(ratio - k) < HARMONIC_TOLERANCE:
                    is_harmonic = True
                    break
            if is_harmonic:
                break

        # Check subharmonic: is there a lower peak that this is a harmonic of?
        # (already handled by ordering — lower peaks are processed first if taller)

        if not is_harmonic:
            # Find alternatives (pitches within 0.5 semitone of a peak)
            alternatives = []
            for idx2 in order:
                if idx2 == idx:
                    continue
                f2 = peak_freqs[idx2]
                m2 = _freq_to_midi(f2)
                if abs(m2 - m) < 0.5 and int(round(m2)) != mr:
                    alternatives.append(int(round(m2)))
            alternatives = list(set(alternatives))[:3]

            selected.append((mr, f, h, alternatives))
            if len(selected) >= MAX_SIMULTANEOUS_NOTES:
                break

    return [(m, f, h, alt) for m, f, h, alt in selected]


def estimate_multipitch(y: np.ndarray, sr: int,
                        onset_times: List[float],
                        hop_length: int = 256,
                        frame_window: float = 0.05) -> List[Tuple[float, List[Tuple[int, float, float, List[int]]]]]:
    """Estimate multi-pitch at each onset time.

    Returns list of (onset_time, [(midi, freq, intensity, alternatives), ...]).
    """
    n_fft = 4096
    D = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop_length))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    frames_per_sec = sr / hop_length

    results = []
    for onset in onset_times:
        # Get frames around onset
        center_frame = int(onset * frames_per_sec)
        half_window = int(frame_window * frames_per_sec / 2)
        start = max(0, center_frame - half_window)
        end = min(D.shape[1], center_frame + half_window + 1)

        if end <= start:
            continue

        # Average spectrum over window
        spec = np.mean(D[:, start:end], axis=1)

        # Estimate multipitch
        pitches = estimate_multipitch_frame(spec, freqs)

        # Compute intensity (RMS at onset)
        onset_sample = int(onset * sr)
        window_samples = int(0.05 * sr)
        segment = y[onset_sample:onset_sample + window_samples]
        intensity = float(np.sqrt(np.mean(segment ** 2))) if len(segment) > 0 else 0.0

        # Add intensity to each pitch
        pitches_with_intensity = [(m, f, intensity, alt) for m, f, _, alt in pitches]
        results.append((onset, pitches_with_intensity))

    return results


# ---------------------------------------------------------------------------
# 3. Note tracking (onset -> offset)
# ---------------------------------------------------------------------------

def track_notes(y: np.ndarray, sr: int,
                multipitch_results: List[Tuple[float, List[Tuple[int, float, float, List[int]]]]],
                hop_length: int = 256) -> List[CandidateNote]:
    """Track notes from onset to offset using energy decay.

    Each candidate note's offset is estimated by tracking when the note's
    energy drops below threshold. If energy never drops (sustained), offset
    is marked as unknown.
    """
    n_fft = 4096
    D = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop_length))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    frames_per_sec = sr / hop_length

    notes = []
    for onset, pitches in multipitch_results:
        for midi, freq, intensity, alternatives in pitches:
            # Find the frequency bin closest to this note
            bin_idx = np.argmin(np.abs(freqs - freq))

            # Track energy from onset forward
            start_frame = int(onset * frames_per_sec)
            # Search up to 2 seconds or end of audio
            max_frames = min(D.shape[1], start_frame + int(2.0 * frames_per_sec))

            # Energy threshold: 10% of onset energy
            onset_energy = D[bin_idx, start_frame] if start_frame < D.shape[1] else 0
            threshold = max(onset_energy * NOTE_ENERGY_THRESHOLD, 1e-6)

            # Find offset: first frame where energy drops below threshold
            offset_frame = None
            for f in range(start_frame + 1, max_frames):
                if D[bin_idx, f] < threshold:
                    offset_frame = f
                    break

            if offset_frame is not None:
                offset_sec = librosa.frames_to_time(offset_frame, sr=sr, hop_length=hop_length)
                offset_known = True
            else:
                offset_sec = onset + 2.0  # cap at 2s
                offset_known = False

            # Confidence: based on onset strength and harmonic clarity
            conf = min(1.0, intensity * 10 + 0.3)
            # Reduce confidence if many alternatives
            if len(alternatives) > 1:
                conf *= 0.8

            note = CandidateNote(
                onset_sec=round(onset, 4),
                offset_sec=round(offset_sec, 4),
                offset_known=offset_known,
                midi=midi,
                confidence=round(conf, 3),
                intensity=round(intensity, 4),
                is_simultaneous=False,  # set later
                alternatives=alternatives,
            )
            notes.append(note)

    return notes


# ---------------------------------------------------------------------------
# 4. Chord grouping
# ---------------------------------------------------------------------------

def group_chords(notes: List[CandidateNote],
                 window_sec: float = SIMULTANEITY_WINDOW_SEC) -> List[NoteGroup]:
    """Group notes into chords/arpeggios based on onset proximity."""
    if not notes:
        return []

    sorted_notes = sorted(notes, key=lambda n: n.onset_sec)
    groups = []
    current_group = [sorted_notes[0]]

    for note in sorted_notes[1:]:
        if note.onset_sec - current_group[-1].onset_sec <= window_sec:
            current_group.append(note)
        else:
            # Finalize current group
            onset = current_group[0].onset_sec
            is_sim = len(current_group) > 1 and (current_group[-1].onset_sec - current_group[0].onset_sec) <= 0.03
            for n in current_group:
                n.is_simultaneous = is_sim
            groups.append(NoteGroup(onset_sec=onset, notes=current_group, is_simultaneous=is_sim))
            current_group = [note]

    # Finalize last group
    if current_group:
        onset = current_group[0].onset_sec
        is_sim = len(current_group) > 1 and (current_group[-1].onset_sec - current_group[0].onset_sec) <= 0.03
        for n in current_group:
            n.is_simultaneous = is_sim
        groups.append(NoteGroup(onset_sec=onset, notes=current_group, is_simultaneous=is_sim))

    return groups


# ---------------------------------------------------------------------------
# 5. Main transcription entry point
# ---------------------------------------------------------------------------

def transcribe_polyphonic(y: np.ndarray, sr: int,
                          onset_hop: int = 256) -> TranscriptionResult:
    """Transcribe polyphonic guitar from audio.

    Pipeline: onset detection -> multi-pitch estimation -> note tracking ->
    chord grouping.
    """
    uncertainty_notes = []

    # 1. Onset detection
    onsets = detect_onsets_poly(y, sr, hop_length=onset_hop)
    if len(onsets) == 0:
        uncertainty_notes.append("No onsets detected")
        return TranscriptionResult(notes=[], groups=[], duration_sec=len(y)/sr,
                                   sample_rate=sr, uncertainty_notes=uncertainty_notes)

    # 2. Multi-pitch estimation
    multipitch = estimate_multipitch(y, sr, onsets, hop_length=onset_hop)

    # 3. Note tracking
    notes = track_notes(y, sr, multipitch, hop_length=onset_hop)

    # 4. Chord grouping
    groups = group_chords(notes)

    # Uncertainty notes
    if len(notes) < 5:
        uncertainty_notes.append("Very few notes detected (%d) - possible under-detection" % len(notes))
    if len(notes) > 200:
        uncertainty_notes.append("Many notes detected (%d) - possible over-detection / harmonics" % len(notes))

    # Check for sustained notes (offset unknown)
    unknown_count = sum(1 for n in notes if not n.offset_known)
    if unknown_count > len(notes) * 0.5:
        uncertainty_notes.append("%d/%d notes have unknown offset" % (unknown_count, len(notes)))

    return TranscriptionResult(
        notes=notes,
        groups=groups,
        duration_sec=round(len(y) / sr, 4),
        sample_rate=sr,
        uncertainty_notes=uncertainty_notes,
    )


def save_result(result: TranscriptionResult, path: Path):
    """Save transcription result to JSON."""
    data = {
        "method": result.method,
        "duration_sec": result.duration_sec,
        "sample_rate": result.sample_rate,
        "note_count": len(result.notes),
        "group_count": len(result.groups),
        "uncertainty_notes": result.uncertainty_notes,
        "notes": [
            {
                "onset_sec": n.onset_sec,
                "offset_sec": n.offset_sec,
                "offset_known": n.offset_known,
                "midi": n.midi,
                "confidence": n.confidence,
                "intensity": n.intensity,
                "is_simultaneous": n.is_simultaneous,
                "alternatives": n.alternatives,
                "provenance": n.provenance,
            }
            for n in result.notes
        ],
        "groups": [
            {
                "onset_sec": g.onset_sec,
                "note_count": len(g.notes),
                "is_simultaneous": g.is_simultaneous,
                "midis": [n.midi for n in g.notes],
            }
            for g in result.groups
        ],
    }
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
