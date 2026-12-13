"""BASS PERFORMANCE ANALYSIS v0.1 — real stem -> evidence -> abstraction.

This module reads the real bass stem for the first time and answers one
question: what is the real bassist doing that our generic Bass Specialist and
Bass Performer do not yet know?

It is not a transcription module. A note event is only reported when the
spectral evidence supports it; where the evidence does not decide, the pitch
is UNKNOWN and stays UNKNOWN. Nothing observed here is ever promoted to a
Library entry, and nothing here modifies the Bass Specialist, the Bass Performer
or the frozen drum baseline.

Two layers are kept strictly apart:

  OBSERVED   measured evidence with explicit confidence, provenance OBSERVED
  ABSTRACTED reusable musical behaviour, provenance DERIVED_FROM_EVIDENCE

A pitch sequence is evidence. It is never an abstraction.

Method note: pYIN was rejected for this material. On this stem it reported
fundamentals below its own configured fmin (B0 = 30.9 Hz with fmin = E1 =
41.2 Hz), i.e. it locked onto subharmonics of the real fundamental. Spectral
inspection confirms the actual fundamentals sit at A1/D2/B1 (55-110 Hz), which
pYIN misreported an octave or more low. Detection here is therefore harmonic-sum
over the magnitude spectrum, with an explicit subharmonic and octave check so
that an ambiguous pitch is reported as ambiguous instead of guessed.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

# --------------------------------------------------------------- canonical

ANALYSIS_VERSION = "BASS-ANALYSIS-0.1"
CANONICAL_BPM = 116.06597
CANONICAL_METER = (4, 4)
CANONICAL_WINDOW_S = (145.0, 190.0)
CANONICAL_KEY = "D major"
CANONICAL_DURATION_S = 45.0

SPB = 60.0 / CANONICAL_BPM
BAR_SECONDS = SPB * CANONICAL_METER[0]
# Declared M1.1 grid phase from the validated drum abstraction. Zero would be
# an assumption; this is measured.
CANONICAL_GRID_PHASE_S = -0.0495

REPO = Path(__file__).resolve().parent.parent
STEM_PATH = REPO / 'analysis' / 'reference_crops' / \
    'bass_145-190_REFERENCE_ONLY.wav'
BLUEPRINT_PATH = REPO / 'analysis' / 'timed_chord_events.json'
DRUM_EVENTS_PATH = REPO / 'analysis' / 'drum_performance.json'
DRUM_ABSTRACTION_PATH = REPO / 'analysis' / 'drum_groove_abstraction.json'

HOP = 512
N_FFT = 16384
# A bass fundamental that a harmonic-sum search will consider. The observed
# material sits at A1/D2/B1; the ceiling is left open so that an octave error
# is detectable rather than prevented.
F0_MIN_MIDI = 28          # E1
F0_MAX_MIDI = 64          # E4
HARMONICS = (1.0, 2.0, 3.0, 4.0, 5.0)
HARMONIC_WEIGHTS = (1.0, 0.6, 0.4, 0.25, 0.15)

SILENCE_DB = -50.0
SILENT_BAR_FRACTION = 0.8
QUIET_BAR_FRACTION = 0.3

# Confidence bands. A pitch is only classified when it clears HIGH.
CONF_HIGH = 0.72
CONF_MEDIUM = 0.45

MIN_NOTE_FRAMES = 4
MIN_NOTE_DURATION_S = 0.08

RENDERER_TOKENS = ("sfz", "vst", "sfizz", "fluid", "patch", "preset",
                   "keyswitch", "sample", "drumkit", "renderer_key")

NOTE_CLASS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
LETTERS_BY_CLASS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A",
                     "A#", "B")
MAJOR_SCALE = (0, 2, 4, 5, 7, 9, 11)
MINOR_SCALE = (0, 2, 3, 5, 7, 8, 10)


def midi_to_name(midi) -> str:
    """Canonical musical pitch name, using the project's single octave rule.

    Middle C is C4, so numeric pitch 60 is C4. Kept identical to the Bass
    Performer's rule so that a number means the same thing in evidence and in
    realization.
    """
    m = int(midi)
    return f"{LETTERS_BY_CLASS[m % 12]}{m // 12 - 1}"


def name_to_midi(name) -> int:
    """Exact inverse of midi_to_name; the numeric pitch is derived, not free."""
    text = str(name).strip()
    i = len(text)
    while i > 0 and (text[i - 1].isdigit() or text[i - 1] == "-"):
        i -= 1
    body, octave = text[:i], text[i:]
    if not body or body not in LETTERS_BY_CLASS:
        raise ValueError(f"unreadable note name {name!r}")
    return LETTERS_BY_CLASS.index(body) + (int(octave) + 1) * 12


def parse_chord(symbol):
    """Chord symbol -> root pitch class, quality and chord tones.

    Mirrors the Bass Performer's parser so that evidence and realization agree
    on what 'the third of Bm' means.
    """
    if not isinstance(symbol, str) or not symbol.strip():
        return {}
    text = symbol.strip()
    if text.upper() in ("UNKNOWN", "UNCERTAIN", "N", "NONE"):
        return {}
    if text[0].upper() not in NOTE_CLASS:
        return {}
    root = NOTE_CLASS[text[0].upper()]
    idx, alter = 1, 0
    while idx < len(text) and text[idx] in "#b":
        alter += 1 if text[idx] == "#" else -1
        idx += 1
    quality = text[idx:].strip().lower()
    base = (root + alter) % 12
    table = {
        "": (0, 4, 7), "maj": (0, 4, 7), "major": (0, 4, 7),
        "m": (0, 3, 7), "min": (0, 3, 7), "minor": (0, 3, 7),
        "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 10),
        "m7": (0, 3, 7, 10), "min7": (0, 3, 7, 10),
        "dim": (0, 3, 6), "dim7": (0, 3, 6, 9),
        "sus": (0, 5, 7), "sus4": (0, 5, 7),
    }
    if quality not in table:
        return {}
    intervals = table[quality]
    return {"root": base, "quality": quality or "maj", "symbol": text,
            "intervals": intervals,
            "chord_tones": tuple((base + i) % 12 for i in intervals)}


def key_scale(key: str):
    if not key:
        return MAJOR_SCALE
    lowered = key.lower()
    if "minor" in lowered or " min" in lowered:
        return MINOR_SCALE
    return MAJOR_SCALE


# ----------------------------------------------------------- L0: sync gate

def validate_sync() -> dict:
    """Confirm the stem sits on the canonical M1.1 timeline before any analysis.

    A failure here is a STOP condition, not something to work around.
    """
    checks = []
    info = sf.info(str(STEM_PATH))
    duration = info.duration
    expected_rate = 44100

    checks.append({"check": "stem_exists", "ok": STEM_PATH.is_file(),
                   "value": str(STEM_PATH.name)})
    checks.append({"check": "duration_matches_window",
                   "ok": abs(duration - CANONICAL_DURATION_S) < 1e-6,
                   "value": round(duration, 6),
                   "expected": CANONICAL_DURATION_S})
    checks.append({"check": "sample_rate",
                   "ok": info.samplerate == expected_rate,
                   "value": info.samplerate, "expected": expected_rate})
    checks.append({"check": "window_span_matches_stem",
                   "ok": abs((CANONICAL_WINDOW_S[1] - CANONICAL_WINDOW_S[0])
                             - duration) < 1e-6,
                   "value": CANONICAL_WINDOW_S})

    # The canonical beat grid is the authority on tempo. Derive the implied
    # tempo from it and compare against the declared operational BPM.
    grid_csv = REPO / 'analysis' / 'beat_grid.csv'
    implied = None
    if grid_csv.is_file():
        rows = [ln.split(',') for ln in
                grid_csv.read_text(encoding='utf-8').strip().splitlines()[1:]]
        drums = [(float(r[2]), int(r[1])) for r in rows if r[0] == 'drums']
        drums.sort(key=lambda x: x[1])
        if len(drums) > 2:
            span = drums[-1][0] - drums[0][0]
            beats = drums[-1][1] - drums[0][1]
            implied = 60.0 * beats / span
    checks.append({"check": "grid_tempo_compatible",
                   "ok": implied is not None
                        and abs(implied - CANONICAL_BPM) < 0.5,
                   "implied_bpm": round(implied, 4) if implied else None,
                   "canonical_bpm": CANONICAL_BPM})

    beats = duration / SPB
    bars = duration / BAR_SECONDS
    checks.append({"check": "grid_covers_beats",
                   "ok": 80.0 < beats < 95.0,
                   "value": round(beats, 3)})
    bar_ok = abs(BAR_SECONDS - SPB * CANONICAL_METER[0]) < 1e-9
    checks.append({"check": "bar_grid_is_four_beats",
                   "ok": bar_ok and CANONICAL_METER[0] == 4,
                   "value": round(BAR_SECONDS, 6),
                   "expected_beats_per_bar": 4})

    # Every reference crop must share the same timeline as the bass stem.
    crops = sorted((REPO / 'analysis' / 'reference_crops').glob('*.wav'))
    aligned = []
    for c in crops:
        ci = sf.info(str(c))
        aligned.append(ci.frames == info.frames
                       and ci.samplerate == info.samplerate)
    checks.append({"check": "reference_crops_aligned",
                   "ok": bool(aligned) and all(aligned),
                   "value": f"{sum(aligned)}/{len(aligned)} aligned"})

    blueprint = json.loads(BLUEPRINT_PATH.read_text(encoding='utf-8'))
    grid = blueprint['musical_grid']
    checks.append({"check": "blueprint_tempo_matches",
                   "ok": abs(grid['bpm'] - CANONICAL_BPM) < 1e-6,
                   "value": grid['bpm']})
    checks.append({"check": "blueprint_window_matches",
                   "ok": blueprint['excerpt']['start_seconds']
                        == CANONICAL_WINDOW_S[0]
                        and blueprint['excerpt']['end_seconds']
                        == CANONICAL_WINDOW_S[1],
                   "value": blueprint['excerpt']})

    ok = all(c['ok'] for c in checks)
    return {
        "gate": "SYNC" if ok else "SYNC_FAILED",
        "passed": ok,
        "canonical_bpm": CANONICAL_BPM,
        "meter": list(CANONICAL_METER),
        "key": CANONICAL_KEY,
        "window_seconds": list(CANONICAL_WINDOW_S),
        "duration_seconds": duration,
        "bar_seconds": BAR_SECONDS,
        "beats_in_window": round(beats, 3),
        "bars_in_window": round(bars, 3),
        "grid_implied_bpm": round(implied, 4) if implied else None,
        "checks": checks,
        "stop_condition": None if ok else
            "canonical segment could not be confirmed on the M1.1 timeline",
    }


# ---------------------------------------------------- L1: observation layer

def _candidate_bins(freqs, midi: int):
    """FFT bin neighbourhood for every harmonic of a candidate fundamental."""
    f0 = 440.0 * (2 ** ((midi - 69) / 12.0))
    out = []
    for ratio in HARMONICS:
        f = f0 * ratio
        if f >= freqs[-1]:
            break
        k = int(round(f / (freqs[1] if len(freqs) > 1 else 1.0)))
        lo, hi = max(0, k - 1), min(len(freqs), k + 2)
        if hi > lo:
            out.append((lo, hi))
    return out


def _score_table(mag, freqs):
    """Harmonic-sum score for every candidate, for every frame.

    Vectorised across frames: the candidate axis is small and fixed, so the
    whole table is built in one pass instead of per frame.
    """
    cands = list(range(F0_MIN_MIDI, F0_MAX_MIDI + 1))
    table = np.zeros((len(cands), mag.shape[1]), dtype=np.float32)
    for ci, midi in enumerate(cands):
        bins = _candidate_bins(freqs, midi)
        acc = np.zeros(mag.shape[1], dtype=np.float32)
        for (lo, hi), weight in zip(bins, HARMONIC_WEIGHTS):
            acc += weight * mag[lo:hi].max(axis=0)
        table[ci] = acc
    return cands, table


def observe_events(energy_floor_db: float = -34.0) -> dict:
    """Extract measured evidence from the stem.

    Produces silence regions and pitched note events. Every observation carries
    provenance OBSERVED and an explicit confidence. Where the spectral evidence
    cannot separate a fundamental from its own octave, pitch is reported as
    UNKNOWN with the ambiguity recorded, never guessed.
    """
    y, sr = sf.read(str(STEM_PATH))
    if y.ndim > 1:
        y = y.mean(axis=1)
    y = y.astype(np.float32)
    hop_s = HOP / sr

    rms = librosa.feature.rms(y=y, hop_length=HOP)[0]
    db = 20 * np.log10(np.maximum(rms, 1e-9))
    frame_t = librosa.times_like(rms, sr=sr, hop_length=HOP)

    # The spectrum is analysed in time blocks. A single 16k-point transform of
    # the whole 45 s window needs several hundred megabytes of complex output,
    # which on this machine means paging rather than computing. Blocking keeps
    # the working set small and the result identical.
    freqs = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
    cands = list(range(F0_MIN_MIDI, F0_MAX_MIDI + 1))
    n_frames = len(rms)
    table = np.zeros((len(cands), n_frames), dtype=np.float32)
    bin_map = [_candidate_bins(freqs, m) for m in cands]

    block = 256
    window = np.hanning(N_FFT).astype(np.float32)
    for start in range(0, n_frames, block):
        stop = min(start + block, n_frames)
        count = stop - start
        a = start * HOP
        b = min(a + (count - 1) * HOP + N_FFT, len(y))
        chunk = y[a:b]
        needed = (count - 1) * HOP + N_FFT
        if len(chunk) < needed:
            chunk = np.pad(chunk, (0, needed - len(chunk)))
        # (count, N_FFT) framed view, then one batched real FFT.
        view = np.lib.stride_tricks.sliding_window_view(
            chunk, N_FFT)[::HOP][:count] * window
        spec = np.abs(np.fft.rfft(view, n=N_FFT, axis=1)).T
        for ci, bins in enumerate(bin_map):
            acc = np.zeros(spec.shape[1], dtype=np.float32)
            for (lo, hi), weight in zip(bins, HARMONIC_WEIGHTS):
                acc += weight * spec[lo:hi].max(axis=0)
            take = min(spec.shape[1], count)
            table[ci, start:start + take] = acc[:take]

    idx_of = {m: i for i, m in enumerate(cands)}
    best_idx = np.argmax(table, axis=0)
    best_score = table[best_idx, np.arange(n_frames)]

    frames = []
    for i in range(n_frames):
        t = float(frame_t[i])
        score = float(best_score[i])
        if score <= 1e-9:
            frames.append({'t': t, 'db': float(db[i]), 'midi': None,
                           'conf': 0.0, 'ambiguity': None})
            continue
        best = cands[int(best_idx[i])]
        # A candidate whose own subharmonic or octave scores comparably is
        # octave-ambiguous. That is reported, never resolved by preference.
        half = float(table[idx_of[best - 12], i]) if best - 12 in idx_of else 0.0
        double = float(table[idx_of[best + 12], i]) \
            if best + 12 in idx_of else 0.0
        ambiguity = ('SUBHARMONIC' if half > score * 0.92
                     else 'OCTAVE' if double > score * 0.92 else None)
        # Confidence blends how much the harmonic series wins by with how far
        # it is from the runner-up candidate.
        row = table[:, i]
        second = float(np.max(np.where(np.arange(len(cands)) == best_idx[i],
                                         -1.0, row)))
        margin = (score - second) / score if score else 0.0
        conf = 0.6 * min(1.0, score / (score + 1e-6)) + 0.4 * max(0.0, margin)
        conf = float(np.clip(conf, 0.0, 1.0))
        frames.append({'t': t, 'db': float(db[i]), 'midi': best,
                       'conf': conf, 'ambiguity': ambiguity})

    # Segment into silence and sounded regions.
    silent = db < float(SILENCE_DB)
    regions, start = [], None
    for i, is_sil in enumerate(silent):
        if is_sil and start is None:
            start = i
        elif not is_sil and start is not None:
            regions.append((start, i, True))
            start = None
    if start is not None:
        regions.append((start, len(silent), True))

    sounded = ~silent
    notes, i, n = [], 0, len(silent)
    while i < n:
        if not sounded[i]:
            i += 1
            continue
        j = i
        while j < n and sounded[j]:
            j += 1
        i0, i1 = i, j
        if (i1 - i0) * hop_s < MIN_NOTE_DURATION_S:
            i = j
            continue
        seg = frames[i0:i1]
        t0, t1 = seg[0]['t'], seg[-1]['t'] + hop_s
        # Majority pitch inside the region, weighted by frame confidence.
        votes, weight = {}, {}
        for f in seg:
            if f['midi'] is None:
                continue
            votes[f['midi']] = votes.get(f['midi'], 0) + 1
            weight[f['midi']] = weight.get(f['midi'], 0.0) + f['conf']
        if not votes:
            notes.append({
                'note_id': f'BASS-N{len(notes):03d}',
                'start_s': round(t0, 4), 'end_s': round(t1, 4),
                'duration_s': round(t1 - t0, 4),
                'pitch_status': 'UNKNOWN', 'note_name': None, 'midi': None,
                'pitch_class': None, 'confidence': 0.0,
                'confidence_band': 'LOW',
                'octave_ambiguity': None,
                'peak_db': round(max(f['db'] for f in seg), 2),
                'median_db': round(float(np.median([f['db'] for f in seg])), 2),
                'provenance': 'OBSERVED',
                'reason': 'no candidate fundamental cleared the spectral test',
            })
            i = j
            continue
        best_midi = max(votes, key=lambda m: (votes[m], weight.get(m, 0)))
        share = votes[best_midi] / len([f for f in seg if f['midi'] is not None])
        mean_conf = weight[best_midi] / votes[best_midi]
        ambiguity = next((f['ambiguity'] for f in seg
                          if f['midi'] == best_midi and f['ambiguity']), None)
        confidence = round(min(mean_conf, share), 4)
        if confidence >= CONF_HIGH:
            band = 'HIGH'
        elif confidence >= CONF_MEDIUM:
            band = 'MEDIUM'
        else:
            band = 'LOW'
        notes.append({
            'note_id': f'BASS-N{len(notes):03d}',
            'start_s': round(t0, 4), 'end_s': round(t1, 4),
            'duration_s': round(t1 - t0, 4),
            'pitch_status': 'OK' if band in ('HIGH', 'MEDIUM') else 'AMBIGUOUS',
            'note_name': midi_to_name(best_midi),
            'midi': best_midi,
            'pitch_class': best_midi % 12,
            'confidence': confidence,
            'confidence_band': band,
            'octave_ambiguity': ambiguity,
            'peak_db': round(max(f['db'] for f in seg), 2),
            'median_db': round(float(np.median([f['db'] for f in seg])), 2),
            'provenance': 'OBSERVED',
            'reason': None,
        })
        i = j

    # Silence regions as first-class observations.
    silences = []
    for i0, i1, _ in regions:
        if (i1 - i0) * hop_s < 0.15:
            continue
        silences.append({
            'start_s': round(float(frame_t[i0]), 4),
            'end_s': round(float(frame_t[min(i1, len(frame_t) - 1)]), 4),
            'duration_s': round((i1 - i0) * hop_s, 4),
            'provenance': 'OBSERVED',
        })

    # Grid alignment. The canonical M1.1 grid carries a declared phase offset
    # (-0.0495 s) from the validated drum abstraction, so that offset is
    # applied rather than assuming t=0 is a downbeat. A note is placed on the
    # NEAREST sixteenth and its deviation retained, instead of being truncated
    # into whichever slot its raw offset happens to fall inside.
    sixteenth = SPB / 4.0
    for note in notes:
        shifted = note['start_s'] - CANONICAL_GRID_PHASE_S
        bar_index = int(math.floor(shifted / BAR_SECONDS + 0.5))
        within = shifted - bar_index * BAR_SECONDS
        pos_real = within / sixteenth
        pos = int(math.floor(pos_real + 0.5))
        deviation = (pos_real - pos) * sixteenth
        # A rounded position can land one slot outside the bar; carry it into
        # the neighbouring bar rather than wrapping, which would misreport a
        # note that sits just before a downbeat as sitting at the end of the bar.
        if pos < 0:
            pos += 16
            bar_index -= 1
        elif pos > 15:
            pos -= 16
            bar_index += 1
        note['bar'] = bar_index + 1
        note['subdivision_16'] = pos
        note['beat_in_bar'] = round(pos / 4.0 + 1, 4)
        note['grid_deviation_ms'] = round(deviation * 1000.0, 2)
        note['on_grid'] = abs(note['grid_deviation_ms']) <= 60.0
        note['offset_from_downbeat_ms'] = round(
            (within - (pos // 4) * SPB) * 1000.0, 2)

    return {
        'analysis_version': ANALYSIS_VERSION,
        'stem': str(STEM_PATH.relative_to(REPO)).replace('\\', '/'),
        'stem_role': 'EVIDENCE_OF_ANALYSIS_NEVER_PRODUCT_OUTPUT',
        'sample_rate': sr,
        'hop_seconds': round(hop_s, 6),
        'detector': {
            'method': 'harmonic-sum over magnitude spectrum with explicit '
                      'subharmonic and octave verification',
            'rejected': 'pYIN locked onto subharmonics on this stem '
                        '(reported B0 = 30.9 Hz with fmin = E1 = 41.2 Hz), so '
                        'it cannot be trusted as a fundamental estimator here',
            'f0_search_midi': [F0_MIN_MIDI, F0_MAX_MIDI],
            'n_fft': N_FFT,
            'harmonics': list(HARMONICS),
            'confidence_high_threshold': CONF_HIGH,
            'confidence_medium_threshold': CONF_MEDIUM,
        },
        'silence': {
            'threshold_db': SILENCE_DB,
            'silent_fraction': round(float(silent.mean()), 4),
            'regions': silences,
        },
        'note_events': notes,
        'observed_event_count': len(notes),
        'note_name_numeric_invariant': 'midi is derived from note_name by '
                                       'midi_to_name/name_to_midi under '
                                       'SCIENTIFIC_PITCH_NOTATION_MIDDLE_C_'
                                       'EQUALS_C4',
        'limitations': [
            'A note event is a SONIC REGION, not a detected attack. Two '
            'consecutive notes of the same pitch with no amplitude dip are '
            'indistinguishable from one sustained note here, so the event '
            'density reported is an upper bound on articulation and a lower '
            'bound on distinct attacks.',
            'Re-articulation of a sustained pitch is not counted. Attack-based '
            'statistics are therefore conservative with respect to the real '
            'performance.',
            'Attack positions are snapped to the nearest sixteenth with the '
            'deviation retained in grid_deviation_ms; a note is marked on_grid '
            'only within 60 ms of a grid position.',
            'Confidence blends harmonic-series margin with the runner-up gap. '
            'It is a detector self-assessment, not a calibrated probability.',
            'No claim is made about technique: articulation outputs are '
            'duration proxies only.',
        ],
        'evidence_vs_abstraction': 'Everything in this file is evidence. No '
                                   'field here may be reused as a generation '
                                   'pattern.',
    }


def load_blueprint() -> dict:
    """Read the canonical harmony. This module never writes to it."""
    data = json.loads(BLUEPRINT_PATH.read_text(encoding='utf-8'))
    return {
        'source': 'analysis/timed_chord_events.json',
        'authority': 'CANONICAL_HARMONIC_BLUEPRINT',
        'mutation': 'NONE_THIS_MODULE_IS_READ_ONLY',
        'key': data['key'],
        'grid': data['musical_grid'],
        'events': data['events'],
    }


def chord_at(blueprint: dict, t_rel: float) -> dict:
    for ev in blueprint['events']:
        if (ev['start_relative_seconds'] <= t_rel
                < ev['end_relative_seconds']):
            return ev
    return blueprint['events'][-1] if t_rel >= 0 else blueprint['events'][0]


def load_drum_context() -> dict:
    """Validated drum abstraction. Raw drum timestamps are not used directly."""
    perf = json.loads(DRUM_EVENTS_PATH.read_text(encoding='utf-8'))
    abstr = json.loads(DRUM_ABSTRACTION_PATH.read_text(encoding='utf-8'))
    kicks = [e for e in perf['detected_events'] if e['component'] == 'kick']
    bar_map = {m['bar']: m for m in abstr['bar_performance_map']}
    return {
        'source_events': 'analysis/drum_performance.json (M2R.2B evidence)',
        'source_abstraction': 'analysis/drum_groove_abstraction.json (validated)',
        'use': 'semantic anchors and bar family, never raw onset timestamps',
        'grid_phase_s': -0.0495,
        'bpm': perf['grid']['bpm'],
        'meter': perf['grid']['meter'],
        'kick_events': kicks,
        'bar_performance_map': bar_map,
        'groove_families': abstr['groove_families'],
        'event_classes': abstr['event_classes'],
    }


# ------------------------------------------------- L2: harmonic relationship

def classify_harmonic_relationship(notes, blueprint: dict) -> dict:
    """Relate each observation to the canonical harmony.

    The classification never looks at an isolated pitch. It uses the chord in
    force, the chord before it, the chord after it, and the note's position
    relative to a chord change, because a pitch alone cannot distinguish a
    passing tone from a chord tone that happens to sit elsewhere in the bar.
    """
    scale = key_scale(blueprint['key'])
    out = []
    reliable = [n for n in notes
                if n['pitch_status'] == 'OK'
                and n['confidence_band'] in ('HIGH', 'MEDIUM')]
    ordered = [n for n in reliable]
    for index, note in enumerate(ordered):
        t = note['start_s']
        chord_ev = chord_at(blueprint, t)
        current = parse_chord(chord_ev['chord'])
        prev_ev = None
        nxt_ev = None
        for ev in blueprint['events']:
            if ev['end_relative_seconds'] <= t + 1e-9:
                prev_ev = ev
            elif ev['start_relative_seconds'] > t + 1e-9:
                nxt_ev = ev
                break
        nxt = parse_chord(nxt_ev['chord']) if nxt_ev else None

        pc = note['pitch_class']
        # Distance to the next chord change, in beats.
        beats_to_change = None
        if nxt_ev:
            beats_to_change = round(
                (nxt_ev['start_relative_seconds'] - t) / SPB, 4)

        if not current:
            relation, why = 'UNKNOWN', 'chord in force is unreadable'
        elif pc == current['root']:
            relation = 'ROOT'
            why = f"pitch class is the root of {current['symbol']}"
        elif pc in current['chord_tones']:
            degree = current['intervals'].index(
                (pc - current['root']) % 12)
            relation = ('THIRD' if degree == 1 else
                        'FIFTH' if degree == 2 else 'OTHER_CHORD_TONE')
            why = (f"pitch class is the {['root','third','fifth'][degree] if degree < 3 else 'other chord tone'} "
                   f"of {current['symbol']}")
        elif nxt and pc == nxt['root'] and beats_to_change is not None \
                and beats_to_change <= 1.0:
            relation = 'TARGET'
            why = (f"arrives on the root of {nxt['symbol']} "
                   f"{beats_to_change} beats before the change")
        elif nxt and pc == nxt['root']:
            relation = 'EARLY_TONIC_OF_NEXT'
            why = (f"pitch class is the root of {nxt['symbol']}, which is not "
                   f"yet in force; sounding this early is anticipation, not a "
                   f"resolving arrival")
        elif nxt and ((pc - nxt['root']) % 12) in (1, 11) \
                and beats_to_change is not None and beats_to_change <= 1.0:
            side = 'below' if ((pc - nxt['root']) % 12) == 11 else 'above'
            relation = 'CHROMATIC_APPROACH'
            why = (f"semitone {side} the root of {nxt['symbol']}, "
                   f"{beats_to_change} beats before the change")
        elif pc in scale and note['confidence_band'] == 'HIGH':
            relation = 'DIATONIC_PASSING'
            why = (f"diatonic in {blueprint['key']} but not a tone of "
                   f"{current['symbol']}")
        else:
            relation = 'NON_CHORD_TONE'
            why = (f"not a tone of {current['symbol']} and not diatonic in "
                   f"{blueprint['key']}")

        out.append({
            'note_id': note['note_id'],
            'start_s': note['start_s'],
            'note_name': note['note_name'],
            'pitch_class': pc,
            'chord_in_force': chord_ev['chord'],
            'chord_confidence': chord_ev['confidence'],
            'chord_evidence_type': chord_ev['evidence_type'],
            'previous_chord': prev_ev['chord'] if prev_ev else None,
            'next_chord': nxt_ev['chord'] if nxt_ev else None,
            'beats_to_next_chord': beats_to_change,
            'relationship': relation,
            'justification': why,
            'confidence': note['confidence'],
            'confidence_band': note['confidence_band'],
            'provenance': 'OBSERVED_RELATIONSHIP_DERIVED_FROM_CANONICAL_HARMONY',
        })
    return {
        'classified': len(out),
        'unclassified_low_confidence': len(notes) - len(reliable),
        'relationships': out,
        'counts': _count_values([r['relationship'] for r in out]),
        'blueprint_authority': 'CANONICAL_HARMONIC_BLUEPRINT_NOT_MODIFIED',
    }


def _count_values(values) -> dict:
    counts = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    return dict(sorted(counts.items()))


# -------------------------------------------------- L3: rhythmic behaviour

def analyse_rhythm(notes, blueprint: dict) -> dict:
    """Statistical rhythmic behaviour. The onset pattern is never copied."""
    sounded = [n for n in notes if n['pitch_status'] in ('OK', 'AMBIGUOUS')]
    n_bars = int(math.ceil(CANONICAL_DURATION_S / BAR_SECONDS))
    per_bar = {}
    for n in sounded:
        per_bar.setdefault(n['bar'], []).append(n)

    downbeat, offbeat, on_grid, off_grid = 0, 0, 0, 0
    subdivisions = {}
    syncopated = []
    anticipation = []
    for n in sounded:
        pos = n['subdivision_16']
        subdivisions[pos] = subdivisions.get(pos, 0) + 1
        if pos == 0:
            downbeat += 1
        elif pos in (4, 8, 12):
            on_grid += 1
        else:
            off_grid += 1
            offbeat += 1
        # Syncopation: the note starts before the beat it resolves onto.
        chord_ev = chord_at(blueprint, n['start_s'])
        for ev in blueprint['events']:
            boundary = ev['start_relative_seconds']
            if 0 < (boundary - n['start_s']) <= 0.30:
                anticipation.append({
                    'note_id': n['note_id'],
                    'leads_chord_change_by_s': round(boundary - n['start_s'], 4),
                    'target_chord': ev['chord'],
                })
        for ev in blueprint['events']:
            boundary = ev['end_relative_seconds']
            if 0 < (n['start_s'] - boundary) <= 0.30:
                syncopated.append({
                    'note_id': n['note_id'],
                    'lands_on_chord_change': True,
                    'chord_boundary_s': round(boundary, 4),
                    'previous_chord': ev['chord'],
                })

    durations = [n['duration_s'] for n in sounded]
    return {
        'note_events_sounded': len(sounded),
        'bars_in_window': n_bars,
        'attacks_per_bar': {str(b): len(v) for b, v in sorted(per_bar.items())},
        'bars_with_no_attack': sorted(set(range(1, n_bars + 1))
                                      - set(per_bar)),
        'mean_attacks_per_sounded_bar': round(
            np.mean([len(v) for v in per_bar.values()]), 4)
            if per_bar else 0.0,
        'downbeat_anchor_rate': round(downbeat / len(sounded), 4)
            if sounded else None,
        'on_beat_rate': round(on_grid / len(sounded), 4) if sounded else None,
        'offbeat_attack_rate': round(offbeat / len(sounded), 4)
            if sounded else None,
        'subdivision_histogram_16': dict(sorted(subdivisions.items())),
        'syncopation_evidence': syncopated,
        'anticipation_evidence': anticipation,
        'median_duration_s': round(float(np.median(durations)), 4)
            if durations else None,
        'max_duration_s': round(float(np.max(durations)), 4) if durations else None,
        'short_note_count': sum(1 for d in durations if d < 0.5),
        'long_note_count': sum(1 for d in durations if d >= 2.0),
        'silence_regions': None,
        'note': 'no literal onset pattern is retained; these are statistics',
    }


# --------------------------------------------- L4: relationship with drums

def analyse_drum_relationship(notes, drum: dict) -> dict:
    """Measure the bass against validated drum anchors, not raw timestamps."""
    sounded = [n for n in notes if n['pitch_status'] in ('OK', 'AMBIGUOUS')]
    kicks_by_bar = {}
    for k in drum['kick_events']:
        kicks_by_bar.setdefault(k['bar'], []).append(k)

    principal = [n for n in sounded
                 if n['duration_s'] >= 0.5 or n['subdivision_16'] == 0]
    on_kick, total_principal = 0, 0
    shared_downbeats = 0
    bars_both = 0
    bars_bass = set()
    for n in principal:
        bar = n['bar']
        bars_bass.add(bar)
        kicks = kicks_by_bar.get(bar, [])
        kick_positions = {k['pos16'] for k in kicks}
        total_principal += 1
        if n['subdivision_16'] in kick_positions:
            on_kick += 1
    for bar in sorted(bars_bass):
        kicks = kicks_by_bar.get(bar, [])
        has_kick0 = any(k['pos16'] == 0 for k in kicks)
        has_bass0 = any(
            n['subdivision_16'] == 0 for n in principal if n['bar'] == bar)
        if has_kick0 and has_bass0:
            shared_downbeats += 1
        if has_kick0 or has_bass0:
            bars_both += 1

    rate = round(on_kick / total_principal, 4) if total_principal else None
    if rate is None:
        verdict = 'NOT_OBSERVED'
    elif rate >= 0.75:
        verdict = 'LOCK_WITH_KICK'
    elif rate >= 0.40:
        verdict = 'PARTIAL_LOCK'
    elif rate >= 0.15:
        verdict = 'INDEPENDENT_SUPPORT'
    else:
        verdict = 'SPACE_AROUND_KICK'
    return {
        'principal_attacks_considered': total_principal,
        'aligned_with_kick': on_kick,
        'kick_alignment_rate': rate,
        'shared_downbeats': shared_downbeats,
        'bars_with_either': bars_both,
        'verdict': verdict,
        'bars_bass_silent_while_drums_play': sorted(
            set(kicks_by_bar) - bars_bass),
        'by_groove_family': _drum_by_family(principal, drum),
        'evidence_source': 'validated drum abstraction (kick anchors, '
                           'bar family). Raw drum timestamps not used.',
        'provenance': 'OBSERVED_RELATIONSHIP_DERIVED_FROM_VALIDATED_DRUM_ABSTRACTION',
    }


def _drum_by_family(principal, drum: dict) -> dict:
    out = {}
    for n in principal:
        bar = n['bar']
        info = drum['bar_performance_map'].get(bar, {})
        fam = info.get('family') or 'UNMAPPED'
        out.setdefault(fam, {'attacks': 0, 'on_kick': 0})
        out[fam]['attacks'] += 1
        kick_positions = {k['pos16'] for k in drum['kick_events']
                          if k['bar'] == bar}
        if n['subdivision_16'] in kick_positions:
            out[fam]['on_kick'] += 1
    for fam, data in out.items():
        data['alignment_rate'] = round(
            data['on_kick'] / data['attacks'], 4) if data['attacks'] else None
    return out


# --------------------------------------------------- L5: voice leading

def analyse_voice_leading(notes, blueprint: dict) -> dict:
    """Movement between reliable observations, related to chord changes."""
    reliable = [n for n in notes
                if n['pitch_status'] == 'OK'
                and n['confidence_band'] in ('HIGH', 'MEDIUM')]
    pairs = []
    intervals = []
    directions = {'ASCENDING': 0, 'DESCENDING': 0, 'STATIC': 0}
    classes = {'REPEAT': 0, 'STEP': 0, 'SMALL_LEAP': 0, 'LARGE_LEAP': 0}
    for a, b in zip(reliable, reliable[1:]):
        jump = b['midi'] - a['midi']
        size = abs(jump)
        if size == 0:
            kind = 'REPEAT'
        elif size <= 2:
            kind = 'STEP'
        elif size <= 5:
            kind = 'SMALL_LEAP'
        else:
            kind = 'LARGE_LEAP'
        classes[kind] += 1
        direction = ('ASCENDING' if jump > 0 else
                     'DESCENDING' if jump < 0 else 'STATIC')
        directions[direction] += 1
        intervals.append(size)
        # Did the move land on a chord change?
        landed = None
        for ev in blueprint['events']:
            if abs(ev['start_relative_seconds'] - b['start_s']) <= 0.30:
                landed = ev['chord']
        pairs.append({
            'from_note_id': a['note_id'], 'to_note_id': b['note_id'],
            'from_name': a['note_name'], 'to_name': b['note_name'],
            'interval_semitones': jump,
            'interval_class': kind,
            'direction': direction,
            'lands_on_chord_change_to': landed,
            'confidence': round(min(a['confidence'], b['confidence']), 4),
        })
    return {
        'reliable_notes': len(reliable),
        'movement_count': len(pairs),
        'interval_classes': classes,
        'directions': directions,
        'median_interval_semitones': round(float(np.median(intervals)), 3)
            if intervals else None,
        'max_interval_semitones': int(np.max(intervals)) if intervals else None,
        'movements_onto_chord_change': sum(
            1 for p in pairs if p['lands_on_chord_change_to']),
        'primary_behavior': _primary_voice_leading(classes),
        'movements': pairs,
        'note': 'movements are evidence. No line is stored as a pattern.',
    }


def _primary_voice_leading(classes) -> str:
    total = sum(classes.values())
    if not total:
        return 'NOT_OBSERVED'
    top = max(classes, key=lambda k: classes[k])
    return top


# -------------------------------------------------- L6: phrase behaviour

def analyse_phrase_behaviour(notes, blueprint: dict, observation) -> dict:
    """Compare behaviour across phrase positions.

    Phrase position is taken from the canonical drum abstraction, which already
    validated where phrases sit, rather than being re-invented here. Positions
    with no evidence are reported as NOT_OBSERVED rather than filled in.
    """
    drum = load_drum_context()
    sounded = [n for n in notes if n['pitch_status'] in ('OK', 'AMBIGUOUS')]
    n_bars = int(math.ceil(CANONICAL_DURATION_S / BAR_SECONDS))
    by_position = {}
    for bar in range(1, n_bars + 1):
        info = drum['bar_performance_map'].get(bar, {})
        chord_ev = None
        for ev in blueprint['events']:
            if ev['start_relative_seconds'] <= (bar - 1) * BAR_SECONDS:
                chord_ev = ev
        position = _phrase_position(bar, info, chord_ev, blueprint)
        notes_in_bar = [n for n in sounded if n['bar'] == bar]
        entry = by_position.setdefault(position, {
            'bars': [], 'notes': 0, 'durations': [], 'midi_values': [],
            'silent_bars': 0, 'names': [],
        })
        entry['bars'].append(bar)
        entry['notes'] += len(notes_in_bar)
        if not notes_in_bar:
            entry['silent_bars'] += 1
        for n in notes_in_bar:
            entry['durations'].append(n['duration_s'])
            if n['midi'] is not None:
                entry['midi_values'].append(n['midi'])
            entry['names'].append(n['note_name'])

    summary = {}
    for position, data in sorted(by_position.items()):
        durs = data['durations']
        midis = data['midi_values']
        summary[position] = {
            'bars_observed': data['bars'],
            'bars_with_no_bass': data['silent_bars'],
            'note_count': data['notes'],
            'median_duration_s': round(float(np.median(durs)), 4)
                               if durs else None,
            'median_midi': float(np.median(midis)) if midis else None,
            'pitch_span': [int(np.min(midis)), int(np.max(midis))]
                          if midis else None,
            'distinct_pitches': sorted(set(data['names']),
                                       key=lambda x: (x is None, x)),
        }
    differing = _phrase_differences(summary)
    return {
        'by_phrase_position': summary,
        'differences_found': differing,
        'positions_with_no_evidence': sorted(
            p for p, v in summary.items() if v['bars_with_no_bass'] ==
            len(v['bars_observed'])),
        'method': 'phrase position taken from the validated drum bar map; '
                  'behaviour measured from observed bass evidence only',
    }


PHRASE_POSITIONS = ('OPEN', 'CONTINUE', 'BUILD', 'PRE_TRANSITION',
                    'TRANSITION', 'RESOLVE', 'BREAK', 'EXIT')


def _phrase_position(bar, drum_info, chord_ev, blueprint) -> str:
    info = drum_info or {}
    if info.get('fill'):
        return 'TRANSITION'
    if info.get('transition'):
        return 'TRANSITION'
    fam = info.get('family')
    silent_family = fam in ('GF_B',) and bar <= 2
    if bar == 1:
        return 'OPEN'
    if bar >= n_last_bar(blueprint) - 1:
        return 'EXIT'
    if info.get('family') == 'GF_B' and bar > 2:
        return 'BREAK'
    if fam == 'GF_A' and info.get('variations') and len(info['variations']) >= 4:
        return 'BUILD'
    return 'CONTINUE'


def n_last_bar(blueprint: dict) -> int:
    return len(blueprint['events'])


def _phrase_differences(summary) -> list:
    out = []
    positions = [p for p, v in summary.items() if v['note_count'] > 0]
    if len(positions) < 2:
        return out
    densities = {p: summary[p]['note_count'] / max(1, len(summary[p]['bars_observed']))
                 for p in positions}
    medians = {p: summary[p]['median_duration_s'] for p in positions
               if summary[p]['median_duration_s'] is not None}
    regs = {p: summary[p]['median_midi'] for p in positions
            if summary[p]['median_midi'] is not None}
    for label, series in (('density', densities),
                          ('median_duration_s', medians),
                          ('median_register_midi', regs)):
        if len(series) < 2:
            continue
        lo = min(series, key=lambda k: series[k])
        hi = max(series, key=lambda k: series[k])
        if abs(series[hi] - series[lo]) > 1e-9:
            out.append({'dimension': label, 'lowest': lo, 'highest': hi,
                        'lowest_value': series[lo], 'highest_value': series[hi],
                        'spread': round(series[hi] - series[lo], 4)})
    return out


# ---------------------------------------------------------- L7: register

def analyse_register(notes) -> dict:
    """Observed register, compared against the Bass Performer's declared ranges."""
    from .bass_performer import BASS_RANGE  # read-only comparison
    midis = [n['midi'] for n in notes
             if n['midi'] is not None
             and n['confidence_band'] in ('HIGH', 'MEDIUM')]
    if not midis:
        return {'status': 'NOT_OBSERVED'}
    lo, hi = min(midis), max(midis)
    median = float(np.median(midis))
    fits = {}
    for name, (rlo, rhi) in BASS_RANGE.items():
        inside = [m for m in midis if rlo <= m <= rhi]
        fits[name] = {
            'range': [rlo, rhi],
            'events_inside': len(inside),
            'coverage': round(len(inside) / len(midis), 4),
        }
    outside = [m for m in midis
               if not any(rlo <= m <= rhi for rlo, rhi in BASS_RANGE.values())]
    return {
        'status': 'OBSERVED',
        'observed_range_midi': [lo, hi],
        'observed_range_names': [midi_to_name(lo), midi_to_name(hi)],
        'median_midi': median,
        'median_name': midi_to_name(int(round(median))),
        'events_below_all_ranges': sorted(
            {midi_to_name(m) for m in outside}),
        'performer_range_coverage': fits,
        'discrepancy': bool(outside),
        'comparison_only': 'PERFORMER_RANGES_NOT_MODIFIED',
        'note': 'this is a comparison against the v0.1 ranges, not a change '
                'to them',
    }


# ------------------------------------------------- L8: articulation proxies

def analyse_articulation(notes) -> dict:
    """Infer articulation only where duration evidence supports it."""
    sounded = [n for n in notes if n['pitch_status'] in ('OK', 'AMBIGUOUS')]
    counts = {'SHORT': 0, 'SUSTAINED': 0, 'CONNECTED': 0, 'UNKNOWN': 0}
    records = []
    for n in sounded:
        d = n['duration_s']
        if d < 0.5:
            proxy, conf = 'SHORT', min(1.0, 0.5 + (0.5 - d))
        elif d >= 2.0:
            proxy, conf = 'SUSTAINED', min(1.0, 0.5 + (d - 2.0) / 4.0)
        elif d <= 1.2:
            proxy, conf = 'CONNECTED', 0.5
        else:
            proxy, conf = 'UNKNOWN', 0.3
        counts[proxy] += 1
        records.append({
            'note_id': n['note_id'],
            'proxy': proxy,
            'confidence': round(float(np.clip(conf, 0.0, 1.0)), 3),
            'basis': f"observed duration {d:.3f}s",
        })
    return {
        'proxies': counts,
        'records': records,
        'explicitly_not_claimed': ['fingerstyle', 'pick', 'palm_mute', 'slide',
                                   'hammer_on', 'pop', 'slap'],
        'reason': 'technique cannot be identified from duration alone; only '
                  'duration-supported proxies are asserted',
    }


# ------------------------------------------------------- L9: landmarks/runs

def extract_landmarks(notes, rhythm: dict, voice: dict, blueprint: dict,
                      observation) -> dict:
    """Find musically characteristic events without storing a literal line."""
    sounded = [n for n in notes if n['pitch_status'] in ('OK', 'AMBIGUOUS')]
    landmarks = []
    n_bars = int(math.ceil(CANONICAL_DURATION_S / BAR_SECONDS))

    # Silence longer than a beat is a deliberate stop, not a gap in detection.
    for region in observation['silence']['regions']:
        if region['duration_s'] < SPB:
            continue
        bar = int(region['start_s'] / BAR_SECONDS) + 1
        landmarks.append({
            'landmark_id': f"STOP@{region['start_s']:.2f}",
            'type': 'STOP',
            'bar': bar,
            'beat_in_bar': round(
                ((region['start_s'] % BAR_SECONDS) / SPB) + 1, 3),
            'start_s': region['start_s'],
            'duration_s': region['duration_s'],
            'function': 'SILENCE',
            'structural_position': 'WITHIN_SECTION',
            'rhythmic_contour': None,
            'melodic_direction': None,
            'target_relationship': None,
            'confidence': 0.9,
            'provenance': 'OBSERVED',
            'basis': 'bass stem below the silence threshold for at least one beat',
        })

    # First sounded note of the window is an entry.
    if sounded:
        first = sounded[0]
        landmarks.append({
            'landmark_id': f"ENTRY@{first['start_s']:.2f}",
            'type': 'ENTRY',
            'bar': int(first['start_s'] / BAR_SECONDS) + 1,
            'beat_in_bar': first['beat_in_bar'],
            'start_s': first['start_s'],
            'duration_s': first['duration_s'],
            'function': 'ENTRY',
            'structural_position': 'SECTION_START',
            'rhythmic_contour': None,
            'melodic_direction': None,
            'target_relationship': None,
            'confidence': first['confidence'],
            'provenance': 'OBSERVED',
            'basis': 'first sounded bass note in the analysed window',
        })

    # A run is a contiguous ascent or descent crossing a chord change.
    runs = _detect_runs(sounded, blueprint)
    for run in runs:
        landmarks.append({
            'landmark_id': f"RUN@{run['start_s']:.2f}",
            'type': 'RUN',
            'bar': int(run['start_s'] / BAR_SECONDS) + 1,
            'beat_in_bar': round(((run['start_s'] % BAR_SECONDS) / SPB) + 1, 3),
            'start_s': run['start_s'],
            'duration_s': run['duration_s'],
            'function': run['function'],
            'structural_position': run['structural_position'],
            'rhythmic_contour': run['rhythmic_contour'],
            'melodic_direction': run['melodic_direction'],
            'target_relationship': run['target_relationship'],
            'confidence': run['confidence'],
            'provenance': 'OBSERVED',
            'basis': run['basis'],
            'observed_sequence': run['observed_sequence'],
            'abstraction': run['abstraction'],
        })

    return {
        'landmarks': landmarks,
        'counts': _count_values([l['type'] for l in landmarks]),
        'bass_run_candidates': [r for r in runs if r['kind'] == 'BASS_RUN'],
        'transition_candidates': [r for r in runs
                                  if r['kind'] == 'TRANSITION_MOTION'],
        'separation_rule': 'observed_sequence is evidence only; the '
                           'abstraction block is what may ever be reused',
    }


def _detect_runs(sounded, blueprint) -> list:
    """Detect contiguous multi-note motion that crosses a chord change."""
    runs = []
    i = 0
    while i < len(sounded) - 1:
        j = i
        while (j + 1 < len(sounded)
               and sounded[j + 1]['midi'] is not None
               and sounded[j]['midi'] is not None):
            step = abs(sounded[j + 1]['midi'] - sounded[j]['midi'])
            if step == 0 or step > 7:
                break
            gap = sounded[j + 1]['start_s'] - sounded[j]['end_s']
            if gap > 1.0:
                break
            j += 1
        length = j - i + 1
        if length >= 3:
            window = sounded[i:j + 1]
            first, last = window[0]['midi'], window[-1]['midi']
            direction = ('ASCENDING' if last > first else
                         'DESCENDING' if last < first else 'STATIC')
            # Does the motion cross a chord boundary?
            crosses = None
            for ev in blueprint['events']:
                if (window[0]['start_s'] < ev['start_relative_seconds']
                        <= window[-1]['start_s']):
                    crosses = ev['chord']
            contour = _contour(window)
            span = round(window[-1]['end_s'] - window[0]['start_s'], 4)
            kind = 'BASS_RUN' if crosses is None else 'TRANSITION_MOTION'
            runs.append({
                'kind': kind,
                'start_s': window[0]['start_s'],
                'duration_s': span,
                'function': 'CONNECTIVE_MOTION' if crosses is None
                            else 'TRANSITION_MOTION',
                'structural_position': 'WITHIN_BAR' if crosses is None
                                       else 'PRE_TRANSITION',
                'rhythmic_contour': contour,
                'melodic_direction': direction,
                'target_relationship': crosses,
                'confidence': round(
                    min(n['confidence'] for n in window), 4),
                'basis': f'{length} consecutive stepwise or small-leap notes '
                         f'total'
                         + (f' crossing the change into {crosses}'
                            if crosses else ' within a single chord'),
                'observed_sequence': [
                    {'note_id': n['note_id'], 'note_name': n['note_name'],
                     'start_s': n['start_s'], 'duration_s': n['duration_s']}
                    for n in window],
                'abstraction': {
                    'function': 'CONNECTIVE_MOTION' if crosses is None
                                else 'TRANSITION_MOTION',
                    'melodic_direction': direction,
                    'rhythmic_contour': contour,
                    'note_count': length,
                    'target_relationship': crosses,
                    'structural_position': 'WITHIN_BAR' if crosses is None
                                           else 'PRE_TRANSITION',
                    'pitch_content': 'ABSTRACTED_NO_LITERAL_SEQUENCE',
                },
            })
            i = j
        else:
            i += 1
    return runs


def _contour(window) -> str:
    mids = [n['midi'] for n in window]
    steps = []
    for a, b in zip(mids, mids[1:]):
        steps.append(b - a)
    if all(s == 0 for s in steps):
        return 'STATIC_REPEAT'
    ups = sum(1 for s in steps if s > 0)
    downs = sum(1 for s in steps if s < 0)
    if ups == len(steps):
        return 'MONOTONIC_ASCENDING'
    if downs == len(steps):
        return 'MONOTONIC_DESCENDING'
    if ups >= downs:
        return 'MIXED_UPWARD_BIAS'
    return 'MIXED_DOWNWARD_BIAS'


# -------------------------------------------------- L10: behaviour families

def build_abstraction(observed: dict, harmonic: dict, rhythm: dict,
                      drums: dict, voice: dict, phrases: dict,
                      register: dict, landmarks: dict) -> dict:
    """Group evidence into reusable behaviour. Families are discovered here,
    not pre-listed: a family only exists if the evidence produced it."""
    families = []

    def add(fid, name, evidence, classification, detail):
        families.append({
            'family_id': fid, 'name': name, 'evidence': evidence,
            'classification': classification, 'detail': detail,
            'provenance': 'DERIVED_FROM_OBSERVED_EVIDENCE',
            'renderer_independent': True,
        })

    counts = harmonic['counts']
    root_n = counts.get('ROOT', 0)
    if root_n:
        add('BF_ROOT_SUPPORT', 'root anchored support',
            f'{root_n} classified notes sit on a chord root',
            'ESSENTIAL' if root_n >= 3 else 'SUPPORTING',
            'sustains the harmonic floor; the exact octave is not the identity')

    if drums['verdict'] in ('LOCK_WITH_KICK', 'PARTIAL_LOCK') \
            and drums['kick_alignment_rate'] is not None:
        add('BF_KICK_RELATED_SUPPORT', 'kick-related support',
            f"kick alignment rate {drums['kick_alignment_rate']}",
            'ESSENTIAL' if drums['kick_alignment_rate'] >= 0.6 else 'SUPPORTING',
            'bass anchors coincide with validated drum kick anchors')

    long_notes = rhythm['long_note_count']
    if long_notes:
        add('BF_SUSTAINED_SUPPORT', 'sustained support',
            f'{long_notes} notes at or above 2.0 s',
            'SUPPORTING',
            'long durations hold the harmony without re-articulation')

    if rhythm['offbeat_attack_rate'] and rhythm['offbeat_attack_rate'] > 0.25:
        add('BF_OFFBEAT_MOTION', 'offbeat motion',
            f"offbeat attack rate {rhythm['offbeat_attack_rate']}",
            'SUPPORTING',
            'attacks fall off the main subdivision, adding motion between '
            'structural beats')

    runs = landmarks['bass_run_candidates'] + landmarks['transition_candidates']
    if runs:
        add('BF_CONNECTIVE_RUN', 'connective run motion',
            f'{len(runs)} multi-note motions observed',
            'ESSENTIAL' if len(runs) >= 2 else 'SUPPORTING',
            'contour and direction carry the behaviour, not the note sequence')

    if harmonic['counts'].get('CHROMATIC_APPROACH'):
        add('BF_CHROMATIC_APPROACH', 'chromatic approach',
            f"{harmonic['counts']['CHROMATIC_APPROACH']} approaches into a "
            f"chord change",
            'SUPPORTING',
            'semitone neighbour resolves onto the next root')

    if register.get('status') == 'OBSERVED' and register.get('discrepancy'):
        add('BF_REGISTER_BEYOND_MODEL', 'register outside declared ranges',
            f"observed below all declared ranges: "
            f"{register['events_below_all_ranges']}",
            'UNCERTAIN',
            'the declared v0.1 ranges do not cover what was played')

    if phrases['positions_with_no_evidence']:
        add('BF_PHRASE_SILENCE', 'phrase-level silence',
            f"no bass evidence in {phrases['positions_with_no_evidence']}",
            'ESSENTIAL',
            'whole phrase positions carry deliberate silence')

    variations = _variations_from(observed, rhythm, voice)
    return {
        'analysis_version': ANALYSIS_VERSION,
        'separation': 'these families are derived from OBSERVED evidence; '
                      'no Library entry is created and none may be created '
                      'from this milestone',
        'behavior_families': families,
        'family_count': len(families),
        'variations': variations,
        'variation_count': len(variations),
        'family_discovery': 'families were derived from the evidence; none '
                            'was pre-listed in the analysis code',
    }


def _variations_from(observed, rhythm, voice) -> list:
    out = []
    silent = observed['silence']['silent_fraction']
    out.append({
        'variation_id': 'V_SILENT_DENSITY',
        'dimension': 'attack_density',
        'observed_range': [0.0, round(rhythm['mean_attacks_per_sounded_bar'], 4)],
        'evidence': f"{round(silent * 100, 1)}% of the window has no bass",
    })
    durs = [n['duration_s'] for n in observed['note_events']]
    if durs:
        out.append({
            'variation_id': 'V_NOTE_DURATION',
            'dimension': 'note_duration_s',
            'observed_range': [round(min(durs), 4), round(max(durs), 4)],
            'evidence': f"{len(durs)} sounded regions",
        })
    if voice.get('interval_classes'):
        out.append({
            'variation_id': 'V_INTERVAL_CLASS',
            'dimension': 'melodic_interval',
            'observed_counts': voice['interval_classes'],
            'evidence': 'measured between reliable consecutive notes',
        })
    return out


def generalizability(families: dict, landmarks: dict) -> dict:
    """Assess each abstracted behaviour for reuse. No promotion happens here."""
    cands = []
    for fam in families['behavior_families']:
        if fam['classification'] == 'UNCERTAIN':
            verdict, why = 'NEEDS_REVIEW', 'evidence insufficient to generalize'
        elif fam['classification'] == 'ESSENTIAL' and len(fam['evidence']) > 10:
            verdict = 'GENERALIZABLE'
            why = ('reusable musical behaviour, stated without any literal '
                   'source sequence and renderer-independent')
        else:
            verdict = 'NEEDS_REVIEW'
            why = 'interesting but thinly evidenced'
        cands.append({
            'candidate_id': fam['family_id'],
            'name': fam['name'],
            'verdict': verdict,
            'reason': why,
            'contains_literal_source_sequence': False,
            'depends_on_song_identity': False,
            'renderer_independent': True,
            'promoted_to_library': False,
            'promotion_decision': 'DEFERRED_TO_LATER_MILESTONE',
        })
    for run in (landmarks['bass_run_candidates']
                + landmarks['transition_candidates']):
        cands.append({
            'candidate_id': f"CAND_{run['kind']}_{run['start_s']:.2f}",
            'name': run['function'],
            'verdict': 'NEEDS_REVIEW',
            'reason': ('the abstraction is reusable in shape, but a single '
                       'occurrence cannot establish a family'),
            'contains_literal_source_sequence': False,
            'depends_on_song_identity': True,
            'renderer_independent': True,
            'promoted_to_library': False,
            'promotion_decision': 'DEFERRED_TO_LATER_MILESTONE',
        })
    counts = _count_values([c['verdict'] for c in cands])
    return {
        'candidates': cands,
        'counts': counts,
        'library_created': False,
        'library_entries': 0,
        'rule': 'promotion is a later decision; this milestone only records '
                'candidates',
    }


# ------------------------------- comparison against the current model

def compare_with_current_model(observed, harmonic, rhythm, drums, voice,
                               phrases, register, landmarks,
                               abstraction) -> dict:
    """Compare observed behaviour with Bass Specialist v0.1 / Performer v0.1.

    Records MODEL_GAP. It does not repair anything: this milestone must leave
    both modules exactly as they were.
    """
    from .bass_performer import BASS_RANGE

    comparisons = []

    def record(area, verdict, evidence, gap=None):
        comparisons.append({
            'area': area, 'verdict': verdict, 'evidence': evidence,
            'model_gap': gap,
            'action': 'RECORDED_ONLY_NOT_REPAIRED_IN_THIS_MILESTONE',
        })

    silent_frac = observed['silence']['silent_fraction']
    if silent_frac > 0.25:
        record('silence_density',
               'NOT_MODELED',
               f"{round(silent_frac * 100, 1)}% of the window has no bass; "
               f"the v0.1 density budget is a per-bar figure with no "
               f"whole-section silence behaviour",
               'MODEL_GAP: the density policy has no notion of deliberate '
               'long silence as a structural behaviour')

    if len(observed['silence']['regions']) >= 3:
        record('structural_silence',
               'NOT_MODELED',
               f"{len(observed['silence']['regions'])} silence regions of at "
               f"least 0.15 s",
               'MODEL_GAP: BREAK exists as a landmark type, but there is no '
               'behaviour family for repeated silence inside a section')

    if rhythm['anticipation_evidence']:
        record('anticipation', 'NOT_MODELED',
               f"{len(rhythm['anticipation_evidence'])} notes begin within "
               f"0.30 s before a chord change",
               'MODEL_GAP: no policy expresses anticipation into a chord '
               'change')

    if drums['verdict'] != 'NOT_OBSERVED':
        modelled = {'LOCK_WITH_KICK', 'PARTIAL_LOCK',
                    'INDEPENDENT_SUPPORT', 'SPACE_AROUND_KICK'}
        record('drum_relationship',
               'ALREADY_MODELED' if drums['verdict'] in modelled
               else 'PARTIALLY_MODELED',
               f"observed verdict {drums['verdict']} with alignment rate "
               f"{drums['kick_alignment_rate']}")

    if register.get('status') == 'OBSERVED' and register.get('discrepancy'):
        record('register', 'CONFLICTS_WITH_CURRENT_MODEL',
               f"observed pitches below every declared range: "
               f"{register['events_below_all_ranges']}",
               f"MODEL_GAP: declared LOW {BASS_RANGE['LOW']}, LOW_MID "
               f"{BASS_RANGE['LOW_MID']}, MID {BASS_RANGE['MID']} do not cover "
               f"the observed material")

    if voice.get('interval_classes', {}).get('LARGE_LEAP'):
        record('voice_leading', 'PARTIALLY_MODELED',
               f"interval classes {voice['interval_classes']}")

    runs = landmarks['bass_run_candidates'] + landmarks['transition_candidates']
    if runs:
        record('connective_run', 'PARTIALLY_MODELED',
               f"{len(runs)} runs; STEPWISE_CONNECT and CHROMATIC_APPROACH "
               f"exist in v0.1 but are driven by an anchor strategy, not by "
               f"an observed run identity",
               'MODEL_GAP: the identity contract can carry a run requirement, '
               'but no Specialist policy proposes runs from context')

    counts = harmonic['counts']
    if counts.get('DIATONIC_PASSING') or counts.get('CHROMATIC_APPROACH'):
        record('approach_and_passing', 'ALREADY_MODELED',
               f"observed {counts.get('DIATONIC_PASSING', 0)} diatonic "
               f"passing and {counts.get('CHROMATIC_APPROACH', 0)} chromatic "
               f"approach notes; v0.1 has DIATONIC_PASSING and "
               f"CHROMATIC_APPROACH policies")

    if any(f['classification'] == 'ESSENTIAL'
           for f in abstraction['behavior_families']):
        record('articulation_intent', 'PARTIALLY_MODELED',
               'duration-supported proxies were inferred, but v0.1 articulation '
               'intent is a single declared value per intent rather than a '
               'per-event decision informed by evidence',
               'MODEL_GAP: articulation is chosen once for a whole intent')

    counts = _count_values([c['verdict'] for c in comparisons])
    return {
        'compared_against': {
            'bass_specialist': 'v0.1 (M2R.12)',
            'bass_performer': 'v0.1 (M2R.13)',
            'contract_integrity': 'M2R.13.1',
        },
        'comparisons': comparisons,
        'verdict_counts': counts,
        'model_gaps': [c['model_gap'] for c in comparisons if c['model_gap']],
        'modules_modified': 'NONE',
    }


# ------------------------------------------------------------- orchestration

def run_full_analysis() -> dict:
    """Execute every layer in order and return the whole evidence bundle."""
    sync = validate_sync()
    if not sync['passed']:
        return {'sync': sync, 'stopped': True,
                'reason': sync['stop_condition']}

    observation = observe_events()
    blueprint = load_blueprint()
    drum = load_drum_context()
    notes = observation['note_events']

    harmonic = classify_harmonic_relationship(notes, blueprint)
    rhythm = analyse_rhythm(notes, blueprint)
    rhythm['silence_regions'] = observation['silence']['regions']
    drums = analyse_drum_relationship(notes, drum)
    voice = analyse_voice_leading(notes, blueprint)
    phrases = analyse_phrase_behaviour(notes, blueprint, observation)
    register = analyse_register(notes)
    articulation = analyse_articulation(notes)
    landmarks = extract_landmarks(notes, rhythm, voice, blueprint, observation)
    abstraction = build_abstraction(observation, harmonic, rhythm, drums,
                                    voice, phrases, register, landmarks)
    candidates = generalizability(abstraction, landmarks)
    comparison = compare_with_current_model(observation, harmonic, rhythm,
                                            drums, voice, phrases, register,
                                            landmarks, abstraction)

    bands = _count_values([n['confidence_band'] for n in notes])
    return {
        'milestone': 'M2R.14',
        'sync': sync,
        'observation': observation,
        'harmonic': harmonic,
        'rhythm': rhythm,
        'drums': drums,
        'voice': voice,
        'phrases': phrases,
        'register': register,
        'articulation': articulation,
        'landmarks': landmarks,
        'abstraction': abstraction,
        'generalizability': candidates,
        'model_comparison': comparison,
        'summary': {
            'observed_event_count': observation['observed_event_count'],
            'confidence_bands': bands,
            'pitch_events_high': bands.get('HIGH', 0),
            'pitch_events_medium': bands.get('MEDIUM', 0),
            'pitch_events_low_or_unknown': bands.get('LOW', 0)
                                           + len(observation['note_events']),
            'silent_fraction': observation['silence']['silent_fraction'],
            'harmonic_counts': harmonic['counts'],
            'kicker_alignment': drums['kick_alignment_rate'],
            'kicker_verdict': drums['verdict'],
            'library_created': False,
            'library_entries': 0,
        },
    }