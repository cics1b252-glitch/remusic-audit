"""Isolated T1-R3 experiment: controlled false-positive reduction.

Builds on T1-B6 (attack-dedup) with targeted corrections for the FP
regressions observed on T1-R2 dev data:

1. Silence/noise gate: no candidates when overall signal energy is below
   threshold (eliminates dither-triggered detections).
2. Support and peak-error validation applied even when a candidate has no
   close predecessor (eliminates sub-harmonic false pitches).
3. Rearticulation handling: same-MIDI candidates within the tail of a kept
   note require a strong, resolved attack; otherwise rejected.
4. Decisions and ambiguities recorded in the trace (auditable).

Does not modify T1-B2, T1-B3, T1-B5, T1-B6, or T1-B7.
Preserves B5 onset/pitch/harmonic estimator and 0.1s minimum duration.
"""
from dataclasses import asdict
import numpy as np
import librosa
from rebuilder.t1b2_polyphonic import CandidateNote, TranscriptionResult, group_chords, detect_onsets_poly
from rebuilder.t1b5_polyphonic import estimate_multipitch_frame_v5

CONFIG = dict(hop=256, pitch_fft=4096, evidence_fft=8192, min_duration=.1,
              neighborhood_sec=.5, same_attack_sec=.03, min_support=.08,
              repeated_rise=1.3, neighbor_rise=1.12, broadband_attack_ratio=1.12,
              spectral_attack_ratio=1.35, continuity_gap_sec=.03,
              max_recovery_peak_error_cents=45,
              silence_rms_threshold=1e-3,
              rearticulation_rise=1.6, rearticulation_broadband=1.25)

METHOD = 'T1R3_FP_CONTROL_V1'


def onsets_b5(y, sr):
    hop = CONFIG['hop']
    raw = detect_onsets_poly(y, sr, hop_length=hop)
    onsets = []
    for t in raw:
        if t >= len(y) / sr - .5:
            continue
        pre = y[max(0, int((t - .05) * sr)):int(t * sr)]
        post = y[int(t * sr):min(len(y), int((t + .1) * sr))]
        a = np.sqrt(np.mean(pre ** 2)) if len(pre) else 0
        b = np.sqrt(np.mean(post ** 2)) if len(post) else 0
        if a < .001 or b >= a * .9:
            onsets.append(t)
    D = abs(librosa.stft(y, n_fft=2048, hop_length=hop))
    signed = np.r_[0, np.sum(np.diff(D, axis=1), axis=0)]
    out = onsets[:1] + [t for t in onsets[1:]
                        if signed[min(int(t * sr / hop), len(signed) - 1)] > 0]
    return out if out else raw[:1]


def candidate_pool(y, sr):
    # Silence / low-energy gate
    if float(np.sqrt(np.mean(np.asarray(y, dtype=float) ** 2))) < CONFIG['silence_rms_threshold']:
        return []

    hop = CONFIG['hop']
    nfft = CONFIG['pitch_fft']
    D = abs(librosa.stft(y, n_fft=nfft, hop_length=hop))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=nfft)
    fps = sr / hop
    notes = []
    for onset in onsets_b5(y, sr):
        frame = int(onset * fps)
        half = int(.05 * fps / 2)
        spectrum = np.mean(D[:, max(0, frame - half):min(D.shape[1], frame + half + 1)], axis=1)
        segment = y[int(onset * sr):int((onset + .05) * sr)]
        intensity = float(np.sqrt(np.mean(segment ** 2))) if len(segment) else 0
        for midi, freq, height, confidence, alternatives, harmonics in estimate_multipitch_frame_v5(spectrum, freqs):
            index = np.argmin(abs(freqs - freq))
            threshold = max(D[index, frame] * .1, 1e-6)
            stop = min(D.shape[1], frame + int(2 * fps))
            end = next((f for f in range(frame + 1, stop) if D[index, f] < threshold), None)
            offset = end / fps if end is not None else onset + 2
            duration = offset - onset
            if duration < .05:
                continue
            cal = confidence * (.7 if duration < .1 else 1) * (.5 if intensity < .01 else 1) * (.8 if harmonics < 2 else 1)
            if cal < .3:
                continue
            notes.append(CandidateNote(round(onset, 4), round(offset, 4), end is not None, midi,
                                     round(min(1, cal), 3), round(intensity, 4), False, alternatives,
                                     'T1R3_CANDIDATE'))
    return notes


def legacy_dedup_pool(notes):
    kept = []
    for n in sorted(notes, key=lambda n: n.onset_sec):
        if not any(abs(n.midi - p.midi) <= 1 and 0 < n.onset_sec - p.onset_sec < .5 for p in kept):
            kept.append(n)
    final = []
    for n in sorted(kept, key=lambda n: (-n.confidence, n.onset_sec)):
        if not any(abs(n.midi - p.midi) <= 1 and abs(n.onset_sec - p.onset_sec) < .1 for p in final):
            final.append(n)
    return sorted([n for n in final if n.offset_sec - n.onset_sec >= .1], key=lambda n: (n.onset_sec, n.midi))


def attack_dedup(notes, y, sr):
    hop = CONFIG['hop']
    nfft = CONFIG['evidence_fft']
    D = abs(librosa.stft(y, n_fft=nfft, hop_length=hop))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=nfft)
    kept = []
    decisions = []
    def frame(t):
        return min(D.shape[1] - 1, max(0, round(t * sr / hop)))

    def rms(a, b):
        chunk = y[max(0, round(a * sr)):min(len(y), round(b * sr))]
        return float(np.sqrt(np.mean(chunk ** 2))) if len(chunk) else 0.

    for n in sorted(notes, key=lambda n: (n.onset_sec, -n.confidence, n.midi)):
        t = n.onset_sec
        f = 440 * 2 ** ((n.midi - 69) / 12)
        bins = np.flatnonzero(abs(freqs - f) <= max(sr / nfft, f * .02))
        post = frame(t + .08)
        pre = frame(t - .08)
        before = float(np.max(D[bins, pre])) if len(bins) else 0.0
        after = float(np.max(D[bins, post])) if len(bins) else 0.0
        support = after / (float(np.max(D[:, post])) + 1e-12) if D.shape[1] > 0 else 0.0
        search = np.flatnonzero((freqs >= f * 2 ** (-2 / 12)) & (freqs <= f * 2 ** (2 / 12)))
        peak = int(search[np.argmax(D[search, post])]) if len(search) else 0
        refined = float(freqs[peak]) if (0 <= peak < len(freqs)) else f
        if 0 < peak < len(freqs) - 1:
            a, b, c = np.log(D[peak - 1:peak + 2, post] + 1e-12)
            denom = a - 2 * b + c
            delta = float(np.clip(.5 * (a - c) / denom, -.5, .5)) if abs(denom) > 1e-12 else 0
            refined = (peak + delta) * sr / nfft
        peak_error = float(1200 * np.log2(refined / f)) if refined > 0 else float('inf')
        rise = after / (before + 1e-9)
        broad = rms(t + .005, t + .045) / (rms(t - .045, t - .005) + 1e-9)
        near = [p for p in kept if abs(p.midi - n.midi) <= 1 and 0 <= t - p.onset_sec < CONFIG['neighborhood_sec']]
        reason = 'no_close_predecessor'
        accept = True

        # Support / peak-error validation always (not only when near)
        if support < CONFIG['min_support'] or abs(peak_error) > CONFIG['max_recovery_peak_error_cents']:
            accept = False
            reason = 'insufficient_spectral_support'

        if near and accept:
            same_time = [p for p in near if abs(t - p.onset_sec) < CONFIG['same_attack_sec']]
            same_pitch = any(p.midi == n.midi for p in near)
            rise_min = CONFIG['repeated_rise'] if same_pitch else CONFIG['neighbor_rise']
            # Rearticulation: same-pitch candidate whose predecessor hasn't ended
            # requires a stronger attack
            predecessor_ended = all(p.offset_known and p.offset_sec + CONFIG['continuity_gap_sec'] < t for p in near)
            if same_pitch and not predecessor_ended:
                rise_min = CONFIG['rearticulation_rise']
                broad_min = CONFIG['rearticulation_broadband']
            else:
                broad_min = CONFIG['broadband_attack_ratio']

            attack = (broad >= broad_min and rise >= rise_min) or rise >= CONFIG['spectral_attack_ratio']
            ended = predecessor_ended
            supported = support >= CONFIG['min_support'] and abs(peak_error) <= CONFIG['max_recovery_peak_error_cents']
            if any(p.midi == n.midi for p in same_time):
                accept = False
                reason = 'same_attack_duplicate'
            elif not (supported and (attack or ended)):
                accept = False
                reason = 'continuity_without_supported_new_attack'
            else:
                reason = 'new_attack_or_temporal_gap'

        # Duration filter remains after dedup
        if accept:
            kept.append(n)
        decisions.append(dict(onset_sec=t, midi=n.midi, accepted=accept, reason=reason,
                             fundamental_support=round(support, 4), spectral_rise=round(rise, 4),
                             broadband_ratio=round(broad, 4), peak_error_cents=round(peak_error, 1),
                             close_predecessors=[dict(onset_sec=p.onset_sec, midi=p.midi) for p in near]))

    final = [n for n in kept if n.offset_sec - n.onset_sec >= CONFIG['min_duration']]
    return final, decisions


def transcribe_experimental(y, sr):
    y = np.asarray(y, dtype=float)
    if y.ndim != 1:
        raise ValueError('Expected mono audio')
    if len(y) < CONFIG['evidence_fft'] or sr <= 0:
        raise ValueError('Audio too short or invalid sample rate')
    if not np.isfinite(y).all():
        raise ValueError('Non-finite audio')
    pool = candidate_pool(y, sr)
    notes, decisions = attack_dedup(pool, y, sr)
    result = TranscriptionResult(notes, group_chords(notes), len(y) / sr, sr, METHOD,
                                uncertainty_notes=["T1-R3 FP control variant"])
    return result, dict(decisions=decisions, legacy_pool=legacy_dedup_pool(pool),
                        config=dict(CONFIG))


CONFIG_T1R3 = CONFIG
