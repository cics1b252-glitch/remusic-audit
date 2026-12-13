"""T1-B3: Refined polyphonic guitar transcription (fixed tracking)."""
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

# T1-B3 specific constants
ENERGY_DECAY_THRESHOLD = 0.1  # note ends when energy < 10% of peak
MIN_NOTE_DURATION_SEC = 0.05
HARMONIC_SUBTRACTION_FACTOR = 0.8


def _freq_to_midi(f: float) -> float:
    if f <= 0:
        return 0.0
    return 69.0 + 12.0 * np.log2(f / 440.0)


def estimate_multipitch_frame_v3(spec, freqs, min_midi=GUITAR_MIN_MIDI,
                                 max_midi=GUITAR_MAX_MIDI):
    """Estimate multiple pitches from a spectrum frame with harmonic suppression.

    Uses a global noise floor (5% of original spectrum max) to prevent
    side-lobe false positives. Iterative harmonic subtraction.
    """
    spec = spec.copy()
    original_max = float(np.max(spec))
    noise_floor = original_max * 0.20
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

        is_harmonic = False
        for r_midi, r_freq, _, _, _ in results:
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

        alternatives = []
        for idx2 in order[1:]:
            f2 = freqs[peaks[idx2]]
            m2 = _freq_to_midi(f2)
            if abs(m2 - m) < 0.5 and int(round(m2)) != mr:
                alternatives.append(int(round(m2)))
        alternatives = list(set(alternatives))[:3]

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

        results.append((mr, best_freq, intensity, conf, alternatives))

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

    return results


def track_notes_v3(y, sr, onset_times, hop_length=256):
    """Track notes from onset to offset using energy decay.

    For each onset, estimate multi-pitch, then track each note's energy
    frame-by-frame until it drops below threshold.
    """
    n_fft = 4096
    D = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop_length))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    frames_per_sec = sr / hop_length

    notes = []

    for onset in onset_times:
        # Multi-pitch at this onset
        center_frame = int(onset * frames_per_sec)
        half_window = int(0.05 * frames_per_sec / 2)
        s = max(0, center_frame - half_window)
        e = min(D.shape[1], center_frame + half_window + 1)
        if e <= s:
            continue
        spec = np.mean(D[:, s:e], axis=1)
        pitches = estimate_multipitch_frame_v3(spec, freqs)

        onset_sample = int(onset * sr)
        window_samples = int(0.05 * sr)
        segment = y[onset_sample:onset_sample + window_samples]
        intensity = float(np.sqrt(np.mean(segment ** 2))) if len(segment) > 0 else 0.0

        for midi, freq, height, conf, alternatives in pitches:
            bin_idx = np.argmin(np.abs(freqs - freq))

            # Track energy from onset forward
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

            # Confidence calibration
            cal_conf = conf
            if duration < 0.1:
                cal_conf *= 0.7
            if intensity < 0.01:
                cal_conf *= 0.5

            note = CandidateNote(
                onset_sec=round(onset, 4),
                offset_sec=round(offset_sec, 4),
                offset_known=offset_known,
                midi=midi,
                confidence=round(min(1.0, cal_conf), 3),
                intensity=round(intensity, 4),
                is_simultaneous=False,
                alternatives=alternatives,
                provenance="T1B3_POLYPHONIC",
            )
            notes.append(note)

    return notes


def transcribe_polyphonic_v3(y, sr, onset_hop=256):
    """Refined polyphonic transcription with temporal tracking.

    Pipeline: onset detection -> multi-pitch at onsets (harmonic suppression)
    -> note tracking (energy-based offset) -> chord grouping.
    """
    from rebuilder.t1b2_polyphonic import detect_onsets_poly, group_chords

    uncertainty_notes = []

    # 1. Onset detection (conservative: high threshold)
    from rebuilder.t1b2_polyphonic import detect_onsets_poly
    raw_onsets = detect_onsets_poly(y, sr, hop_length=onset_hop)

    # Filter offset transients: remove onsets in the last 0.5s of audio
    # (offset transients typically occur near the end of a note/signal)
    # Also remove onsets where energy is NOT increasing (release, not attack)
    audio_duration = len(y) / sr
    onsets = []
    for t in raw_onsets:
        # Skip onsets in the last 0.5s (likely offset transients)
        if t > audio_duration - 0.5:
            continue
        # Check energy trend: real attacks have increasing energy
        pre_start = max(0, int((t - 0.05) * sr))
        pre_end = int(t * sr)
        post_start = int(t * sr)
        post_end = min(len(y), int((t + 0.1) * sr))
        pre_rms = np.sqrt(np.mean(y[pre_start:pre_end]**2)) if pre_end > pre_start else 0.0
        post_rms = np.sqrt(np.mean(y[post_start:post_end]**2)) if post_end > post_start else 0.0
        # Keep if energy is increasing or pre-energy is near zero (silence before attack)
        if pre_rms < 0.001 or post_rms >= pre_rms * 0.9:
            onsets.append(t)

    if len(onsets) == 0:
        # Fall back to first onset
        onsets = raw_onsets[:1] if raw_onsets else []

    if len(onsets) == 0:
        uncertainty_notes.append("no onsets detected")
        return TranscriptionResult(notes=[], groups=[], duration_sec=len(y)/sr,
                                   sample_rate=sr, uncertainty_notes=uncertainty_notes,
                                   method="T1B3_POLYPHONIC_V1")

    # Filter spurious onsets: remove offset transients.
    # An offset transient has predominantly negative spectral flux (energy
    # decreasing), while a real attack has positive flux. Check the sign of
    # the unrectified spectral flux at each onset.
    n_fft = 2048
    hop = 256
    D = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop))
    # Signed flux: sum of (current - previous) across all frequency bins
    signed_flux = np.zeros(D.shape[1])
    signed_flux[1:] = np.sum(D[:, 1:] - D[:, :-1], axis=0)

    frames_per_sec = sr / hop
    filtered_onsets = [onsets[0]]
    for i in range(1, len(onsets)):
        t = onsets[i]
        frame_idx = min(int(t * frames_per_sec), len(signed_flux) - 1)
        # Keep onset only if signed flux is positive (energy increasing = attack)
        if signed_flux[frame_idx] > 0:
            filtered_onsets.append(t)
    onsets = filtered_onsets

    # 2-3. Multi-pitch + tracking
    notes = track_notes_v3(y, sr, onsets, hop_length=onset_hop)

    # Filter spurious notes: remove duplicates (same MIDI within 0.5s of previous)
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

    # Filter spurious notes: remove near-duplicate MIDI (within 1 semitone
    # of a higher-confidence note at the same onset)
    filtered = []
    for n in sorted(notes, key=lambda x: (-x.confidence, x.onset_sec)):
        is_dup = False
        for kept in filtered:
            if abs(n.midi - kept.midi) <= 1 and abs(n.onset_sec - kept.onset_sec) < 0.1:
                is_dup = True
                break
        if not is_dup:
            filtered.append(n)
    notes = filtered

    # Filter very short notes
    notes = [n for n in notes if (n.offset_sec - n.onset_sec) >= 0.1]

    # 4. Chord grouping
    groups = group_chords(notes)

    # Uncertainty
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

    return TranscriptionResult(
        notes=notes,
        groups=groups,
        duration_sec=round(len(y) / sr, 4),
        sample_rate=sr,
        method="T1B3_POLYPHONIC_V1",
        uncertainty_notes=uncertainty_notes,
    )


def save_result_v3(result, path):
    """Save T1-B3 result to JSON."""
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
