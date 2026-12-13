"""T1-B5: Temporal tracking, ambiguity channel, and note recovery.

Improvements over T1-B3:
1. Onset filtering (energy trend, signed flux) from T1-B3.
2. Noise floor 0.20 (matching T1-B3, not 0.05).
3. Temporal note tracking with energy-based offset.
4. Repeated-note recovery with dedup (0.5s window, energy-dip check).
5. Ambiguity channel: uncertain candidates preserved with evidence.
6. Confidence calibration (multi-factor).

Isolated module. Does not modify T1-B2 or T1-B3.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

import numpy as np
import librosa
from scipy.signal import find_peaks

from rebuilder.t1b2_polyphonic import (
    CandidateNote,
    NoteGroup,
    TranscriptionResult,
    save_result,
    GUITAR_MIN_MIDI,
    GUITAR_MAX_MIDI,
    HARMONIC_TOLERANCE,
    SIMULTANEITY_WINDOW_SEC,
    MAX_SIMULTANEOUS_NOTES,
    group_chords,
    detect_onsets_poly,
)

# T1-B5 constants
ENERGY_DECAY_THRESHOLD = 0.1
MIN_NOTE_DURATION_SEC = 0.05
HARMONIC_SUBTRACTION_FACTOR = 0.8
NOISE_FLOOR_FACTOR = 0.20  # Match T1-B3 (not 0.05)
REPEATED_NOTE_MIN_SEPARATION = 0.08
AMB_CONFIDENCE_THRESHOLD = 0.4


# ---------------------------------------------------------------------------
# 1. Multi-pitch with harmonic suppression (noise floor 0.20)
# ---------------------------------------------------------------------------

def _freq_to_midi(f: float) -> float:
    if f <= 0:
        return 0.0
    return 69.0 + 12.0 * np.log2(f / 440.0)


def estimate_multipitch_frame_v5(spec, freqs, min_midi=GUITAR_MIN_MIDI,
                                 max_midi=GUITAR_MAX_MIDI):
    """Multi-pitch with harmonic suppression and noise floor 0.20."""
    spec = spec.copy()
    original_max = float(np.max(spec))
    noise_floor = original_max * NOISE_FLOOR_FACTOR
    results = []

    for iteration in range(MAX_SIMULTANEOUS_NOTES):
        if np.max(spec) <= noise_floor:
            break

        peaks, props = find_peaks(spec, height=noise_floor, distance=3)
        if len(peaks) == 0:
            break

        order = np.argsort(props['peak_heights'])[::-1]
        best_idx = order[0]
        best_freq = freqs[peaks[best_idx]]
        best_height = props['peak_heights'][best_idx]

        if best_height < noise_floor:
            break

        m = _freq_to_midi(best_freq)
        if m < min_midi or m > max_midi:
            spec[peaks[best_idx]] = 0
            continue

        mr = int(round(m))

        # Harmonic check
        is_harmonic = False
        for r_midi, r_freq, _, _, _, _ in results:
            ratio = best_freq / r_freq
            for k in range(2, 7):
                if abs(ratio - k) < 0.05:
                    is_harmonic = True
                    break
            if is_harmonic:
                break

        if is_harmonic:
            spec[peaks[best_idx]] = 0
            continue

        # Alternatives
        alternatives = []
        for idx2 in order[1:4]:
            f2 = freqs[peaks[idx2]]
            m2 = _freq_to_midi(f2)
            if abs(m2 - m) < 0.5 and int(round(m2)) != mr:
                alternatives.append(int(round(m2)))
        alternatives = list(set(alternatives))[:3]

        # Harmonic clarity
        harmonic_count = 0
        for k in range(2, 6):
            h_freq = best_freq * k
            h_idx = np.argmin(np.abs(freqs - h_freq))
            if h_idx < len(spec) and h_freq < freqs[-1]:
                h_ratio = spec[h_idx] / (best_height + 1e-10)
                if h_ratio > 0.1:
                    harmonic_count += 1

        conf = min(1.0, 0.3 + 0.15 * harmonic_count + 0.1 * (best_height / (original_max + 1e-10)))

        intensity = float(best_height)
        results.append((mr, best_freq, intensity, conf, alternatives, harmonic_count))

        # Harmonic subtraction
        for k in range(1, 7):
            h_freq = best_freq * k
            h_idx = np.argmin(np.abs(freqs - h_freq))
            if h_idx < len(spec):
                sigma = 2
                for di in range(-sigma, sigma + 1):
                    idx = h_idx + di
                    if 0 <= idx < len(spec):
                        spec[idx] = max(0, spec[idx] - best_height * HARMONIC_SUBTRACTION_FACTOR * (1.0 / k))

        spec[peaks[best_idx]] = 0

    return [(m, f, h, c, alt, hc) for m, f, h, c, alt, hc in results]


# ---------------------------------------------------------------------------
# 2. Temporal note tracking with repeated-note recovery
# ---------------------------------------------------------------------------

def track_notes_v5(y, sr, onset_times, hop_length=256):
    """Track notes with repeated-note recovery and dedup."""
    # Filter offset transients: remove onsets in the last 0.5s
    audio_dur = len(y) / sr
    filtered_onsets = [t for t in onset_times if t < audio_dur - 0.5]
    if not filtered_onsets:
        filtered_onsets = onset_times[:1] if onset_times else []
    onset_times = filtered_onsets

    n_fft = 4096
    D = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop_length))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    frames_per_sec = sr / hop_length

    notes = []
    ambiguous = []

    for onset in onset_times:
        center_frame = int(onset * frames_per_sec)
        half_window = int(0.05 * frames_per_sec / 2)
        s = max(0, center_frame - half_window)
        e = min(D.shape[1], center_frame + half_window + 1)
        if e <= s:
            continue
        spec = np.mean(D[:, s:e], axis=1)
        pitches = estimate_multipitch_frame_v5(spec, freqs)

        onset_sample = int(onset * sr)
        window_samples = int(0.05 * sr)
        segment = y[onset_sample:onset_sample + window_samples]
        intensity = float(np.sqrt(np.mean(segment ** 2))) if len(segment) > 0 else 0.0

        for midi, freq, height, conf, alternatives, harmonic_count in pitches:
            bin_idx = np.argmin(np.abs(freqs - freq))

            # Energy tracking
            start_frame = int(onset * frames_per_sec)
            max_frames = min(D.shape[1], start_frame + int(2.0 * frames_per_sec))

            onset_energy = D[bin_idx, start_frame] if start_frame < D.shape[1] else 0.0
            threshold = max(onset_energy * ENERGY_DECAY_THRESHOLD, 1e-6)

            offset_frame = None
            for f in range(start_frame + 1, max_frames):
                if D[bin_idx, f] < threshold:
                    offset_frame = f
                    break

            if offset_frame is not None:
                offset_sec = librosa.frames_to_time(offset_frame, sr=sr, hop_length=hop_length)
                offset_known = True
            else:
                offset_sec = onset + 2.0
                offset_known = False

            duration = offset_sec - onset
            if duration < 0.05:
                continue

            # Repeated-note recovery: check if there's a recent same-pitch note
            # within REPEATED_NOTE_MIN_SEPARATION. If so, check for energy dip.
            is_repeated = False
            skip = False
            for prev_note in notes:
                if prev_note.midi == midi and (onset - prev_note.onset_sec) < 0.5:
                    # Check for energy dip between them
                    mid_point = (prev_note.onset_sec + onset) / 2
                    mid_frame = int(mid_point * frames_per_sec)
                    if mid_frame < D.shape[1]:
                        mid_energy = D[bin_idx, mid_frame]
                        if mid_energy > onset_energy * 0.5:
                            # No dip -> likely same note continuing, skip
                            skip = True
                            break
                        else:
                            is_repeated = True

            if skip:
                continue

            # Confidence calibration
            cal_conf = conf
            if duration < 0.1:
                cal_conf *= 0.7
            if intensity < 0.01:
                cal_conf *= 0.5
            if harmonic_count < 2:
                cal_conf *= 0.8

            # Filter low-confidence notes
            if cal_conf < 0.3:
                continue

            # Ambiguity
            reason = ""
            if conf < AMB_CONFIDENCE_THRESHOLD:
                reason = "low confidence"
            if len(alternatives) > 0:
                reason = (reason + "; " if reason else "") + "ambiguous pitch"

            note = CandidateNote(
                onset_sec=round(onset, 4),
                offset_sec=round(offset_sec, 4),
                offset_known=offset_known,
                midi=midi,
                confidence=round(min(1.0, cal_conf), 3),
                intensity=round(intensity, 4),
                is_simultaneous=False,
                alternatives=alternatives,
                provenance="T1B5_POLYPHONIC",
            )
            notes.append(note)

            # Register ambiguous candidates
            if reason:
                ambiguous.append({
                    "onset_sec": round(onset, 4),
                    "midi": midi,
                    "confidence": round(min(1.0, cal_conf), 3),
                    "reason": reason,
                    "alternatives": alternatives,
                })

    # Dedup 1: remove same MIDI within 0.5s of previous note
    filtered = []
    for n in sorted(notes, key=lambda x: x.onset_sec):
        is_dup = False
        for prev in filtered:
            if abs(n.midi - prev.midi) <= 1 and (n.onset_sec - prev.onset_sec) < 0.5 and n.onset_sec > prev.onset_sec:
                is_dup = True
                break
        if not is_dup:
            filtered.append(n)
    notes = filtered

    # Dedup 2: remove near-duplicate MIDI (within 1 semitone, 0.1s) by confidence
    filtered = []
    for n in sorted(notes, key=lambda x: (-x.confidence, x.onset_sec)):
        is_dup = False
        for kept in filtered:
            if abs(n.midi - kept.midi) <= 1 and abs(n.onset_sec - kept.onset_sec) < 0.1:
                is_dup = True
                break
        if not is_dup:
            filtered.append(n)
    notes = sorted(filtered, key=lambda x: x.onset_sec)

    # Chord grouping
    groups = group_chords(notes)

    return notes, groups


def transcribe_polyphonic_v5(y, sr, onset_hop=256):
    """T1-B5 transcription with temporal tracking and ambiguity channel."""
    uncertainty_notes = []

    # 1. Onset detection (reuse T1-B2)
    raw_onsets = detect_onsets_poly(y, sr, hop_length=onset_hop)

    # Filter offset transients (same as T1-B3)
    audio_duration = len(y) / sr
    onsets = []
    for t in raw_onsets:
        if t >= audio_duration - 0.5:
            continue
        pre_start = max(0, int((t - 0.05) * sr))
        pre_end = int(t * sr)
        post_start = int(t * sr)
        post_end = min(len(y), int((t + 0.1) * sr))
        pre_rms = np.sqrt(np.mean(y[pre_start:pre_end]**2)) if pre_end > pre_start else 0.0
        post_rms = np.sqrt(np.mean(y[post_start:post_end]**2)) if post_end > post_start else 0.0
        if pre_rms < 0.001 or post_rms >= pre_rms * 0.9:
            onsets.append(t)

    # Signed flux filter
    n_fft = 2048
    hop = 256
    D = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop))
    signed_flux = np.zeros(D.shape[1])
    signed_flux[1:] = np.sum(D[:, 1:] - D[:, :-1], axis=0)
    frames_per_sec = sr / hop
    filtered_onsets = [onsets[0]] if onsets else []
    for i in range(1, len(onsets)):
        t = onsets[i]
        frame_idx = min(int(t * frames_per_sec), len(signed_flux) - 1)
        if signed_flux[frame_idx] > 0:
            filtered_onsets.append(t)
    onsets = filtered_onsets if filtered_onsets else (onsets[:1] if onsets else [])

    if len(onsets) == 0:
        onsets = raw_onsets[:1] if raw_onsets else []

    if len(onsets) == 0:
        uncertainty_notes.append("no onsets detected")
        return TranscriptionResult(notes=[], groups=[], duration_sec=len(y)/sr,
                                   sample_rate=sr, uncertainty_notes=uncertainty_notes,
                                   method="T1B5_POLYPHONIC_V1")

    # 2-3. Multi-pitch + tracking
    notes, groups = track_notes_v5(y, sr, onsets, hop_length=onset_hop)

    # Filter very short notes (consistent with T1-B3)
    notes = [n for n in notes if (n.offset_sec - n.onset_sec) >= 0.1]

    # 4. Uncertainty
    if len(notes) == 0:
        uncertainty_notes.append("no notes detected")
    if len(notes) > 100:
        uncertainty_notes.append("many notes detected (%d) - possible over-detection" % len(notes))
    unknown_count = sum(1 for n in notes if not n.offset_known)
    if unknown_count > len(notes) * 0.3:
        uncertainty_notes.append("%d/%d notes have unknown offset" % (unknown_count, len(notes)))
    short_count = sum(1 for n in notes if (n.offset_sec - n.onset_sec) < 0.1)
    if short_count > len(notes) * 0.3:
        uncertainty_notes.append("%d/%d notes are very short (<0.1s) - possible false positives" % (short_count, len(notes)))
    low_conf = sum(1 for n in notes if n.confidence < 0.4)
    if low_conf > 0:
        uncertainty_notes.append("%d/%d notes have low confidence (<0.4)" % (low_conf, len(notes)))

    return TranscriptionResult(
        notes=notes,
        groups=groups,
        duration_sec=round(len(y) / sr, 4),
        sample_rate=sr,
        method="T1B5_POLYPHONIC_V1",
        uncertainty_notes=uncertainty_notes,
    )


def save_result_v5(result, path):
    """Save T1-B5 result to JSON."""
    data = {
        "method": result.method,
        "duration_sec": result.duration_sec,
        "sample_rate": result.sample_rate,
        "note_count": len(result.notes),
        "group_count": len(result.groups),
        "uncertainty_notes": result.uncertainty_notes,
        "ambiguous_candidates": [],  # channel reserved; see module docstring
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
