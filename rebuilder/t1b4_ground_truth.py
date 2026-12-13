"""T1-B4: Ground truth validation for polyphonic transcription.

Creates synthetic guitar audio with known notes, measures T1-B2 and T1-B3
without modifying either module. Computes precision, recall, F1, onset/offset
errors, and per-category breakdown.

No algorithm changes. No threshold tuning. No SCORE/performer/renderer/UI
modifications.
"""
from __future__ import annotations

import json
import hashlib
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import List, Tuple, Optional

import numpy as np

SR = 22050


@dataclass
class GroundTruthNote:
    """A known note in a ground truth example."""
    onset_sec: float
    offset_sec: float
    midi: int
    velocity: float = 0.5
    provenance: str = "SYNTHETIC"


@dataclass
class GroundTruthExample:
    """A ground truth example with audio and known notes."""
    name: str
    category: str  # "single", "chord", "arpeggio", "repeated", "mixed"
    audio: np.ndarray
    sr: int
    notes: List[GroundTruthNote]
    split: str  # "dev" or "eval"
    is_synthetic: bool = True


# ---------------------------------------------------------------------------
# Synthetic guitar sound generator
# ---------------------------------------------------------------------------

def guitar_tone(midi: int, duration: float, sr: int = SR,
                amplitude: float = 0.4) -> np.ndarray:
    """Generate a synthetic guitar tone with harmonics and decay."""
    freq = 440.0 * (2 ** ((midi - 69) / 12.0))
    t = np.arange(int(duration * sr)) / sr
    # Fundamental + harmonics with decay
    signal = np.zeros_like(t)
    for k in range(1, 8):
        amp = amplitude / (k ** 1.5)
        decay = np.exp(-k * 0.5 * t / duration) if duration > 0 else np.ones_like(t)
        signal += amp * decay * np.sin(2 * np.pi * freq * k * t)
    # Add attack envelope (fast attack, exponential decay)
    attack = np.minimum(t / 0.005, 1.0)
    decay_env = np.exp(-2.0 * t / max(duration, 0.01))
    signal = signal * attack * decay_env
    return signal


def place_note(audio: np.ndarray, onset: float, midi: int,
               duration: float, sr: int = SR, amplitude: float = 0.4) -> GroundTruthNote:
    """Place a guitar note in an audio buffer."""
    tone = guitar_tone(midi, duration, sr, amplitude)
    start = int(onset * sr)
    end = min(len(audio), start + len(tone))
    audio[start:end] += tone[:end - start]
    return GroundTruthNote(onset_sec=onset, offset_sec=onset + duration, midi=midi)


# ---------------------------------------------------------------------------
# Ground truth dataset
# ---------------------------------------------------------------------------

def build_ground_truth_dataset() -> List[GroundTruthExample]:
    """Build a ground truth dataset with known notes.

    Split: examples with odd indices go to dev, even to eval.
    Categories: single, chord, arpeggio, repeated, mixed.
    """
    examples = []
    idx = 0

    # --- Single notes ---
    for i, midi in enumerate([40, 45, 52, 57, 60, 64, 69, 76]):
        dur = 1.0
        audio = np.zeros(int((dur + 0.5) * SR))
        note = place_note(audio, 0.2, midi, dur, amplitude=0.35 + (i % 3) * 0.05)
        examples.append(GroundTruthExample(
            name="single_midi%d" % midi,
            category="single",
            audio=audio,
            sr=SR,
            notes=[note],
            split="dev" if idx % 2 == 0 else "eval",
        ))
        idx += 1

    # --- Chords (2-4 notes) ---
    chords = [
        [48, 52, 55],       # C major (3 notes)
        [52, 55, 59],       # E minor (3 notes)
        [40, 45, 52, 55],   # A minor 7 (4 notes)
        [48, 52],           # C-E (2 notes)
        [55, 59, 62, 67],   # G major 7 (4 notes)
        [43, 47, 50],       # G major (3 notes)
    ]
    for i, chord in enumerate(chords):
        dur = 1.5
        audio = np.zeros(int((dur + 0.5) * SR))
        notes = []
        for midi in chord:
            n = place_note(audio, 0.3 + i*0.02, midi, dur, amplitude=0.28 + i*0.03)
            notes.append(n)
        examples.append(GroundTruthExample(
            name="chord_%d" % i,
            category="chord",
            audio=audio,
            sr=SR,
            notes=notes,
            split="dev" if idx % 2 == 0 else "eval",
        ))
        idx += 1

    # --- Arpeggios ---
    arpeggios = [
        [48, 52, 55, 60, 55, 52],  # C major arpeggio
        [40, 45, 52, 55, 52, 45],   # A minor arpeggio
        [55, 59, 62, 67, 62, 59],   # G major arpeggio
    ]
    for i, arp in enumerate(arpeggios):
        dur_per_note = 0.3
        total_dur = len(arp) * dur_per_note + 0.5
        audio = np.zeros(int(total_dur * SR))
        notes = []
        for j, midi in enumerate(arp):
            onset = 0.2 + i*0.05 + j * dur_per_note
            n = place_note(audio, onset, midi, dur_per_note * 0.9, amplitude=0.33 + i*0.04)
            notes.append(n)
        examples.append(GroundTruthExample(
            name="arpeggio_%d" % i,
            category="arpeggio",
            audio=audio,
            sr=SR,
            notes=notes,
            split="dev" if idx % 2 == 0 else "eval",
        ))
        idx += 1

    # --- Repeated same-pitch notes ---
    for i in range(3):
        audio = np.zeros(int(3.0 * SR))
        notes = []
        base_onset = 0.2 + i * 0.1
        for j in range(4):
            onset = base_onset + j * (0.5 + i * 0.1)
            n = place_note(audio, onset, 60, 0.35 + i * 0.05, amplitude=0.35 + i * 0.05)
            notes.append(n)
        examples.append(GroundTruthExample(
            name="repeated_%d" % i,
            category="repeated",
            audio=audio,
            sr=SR,
            notes=notes,
            split="dev" if idx % 2 == 0 else "eval",
        ))
        idx += 1

    # --- Mixed (simultaneous + sequential) ---
    mixed_examples = [
        # Bass note + melody
        [(40, 0.2, 1.5), (55, 0.2, 0.3), (59, 0.5, 0.3), (62, 0.8, 0.3)],
        # Chord + arpeggio
        [(48, 0.2, 1.5), (52, 0.2, 1.5), (55, 0.5, 0.3), (60, 0.8, 0.3)],
    ]
    for i, mixed in enumerate(mixed_examples):
        max_end = max(onset + dur for _, onset, dur in mixed) + 0.5
        audio = np.zeros(int(max_end * SR))
        notes = []
        for midi, onset, dur in mixed:
            n = place_note(audio, onset + i*0.03, midi, dur, amplitude=0.32 + i*0.05)
            notes.append(n)
        examples.append(GroundTruthExample(
            name="mixed_%d" % i,
            category="mixed",
            audio=audio,
            sr=SR,
            notes=notes,
            split="dev" if idx % 2 == 0 else "eval",
        ))
        idx += 1

    # --- Notes with different durations ---
    for i in range(2):
        audio = np.zeros(int(3.0 * SR))
        amp = 0.35 + i * 0.1
        notes = [
            place_note(audio, 0.2 + i*0.05, 60, 0.2, amplitude=amp),
            place_note(audio, 0.5 + i*0.05, 64, 1.0, amplitude=amp),
            place_note(audio, 0.8 + i*0.05, 67, 0.5, amplitude=amp),
        ]
        examples.append(GroundTruthExample(
            name="durations_%d" % i,
            category="durations",
            audio=audio,
            sr=SR,
            notes=notes,
            split="dev" if idx % 2 == 0 else "eval",
        ))
        idx += 1

    # --- Weak attacks ---
    for i in range(2):
        audio = np.zeros(int(2.0 * SR))
        notes = [
            place_note(audio, 0.3 + i*0.1, 60, 0.8, amplitude=0.08 + i*0.02),
            place_note(audio, 1.0 + i*0.1, 64, 0.8, amplitude=0.35 + i*0.1),
        ]
        examples.append(GroundTruthExample(
            name="weak_%d" % i,
            category="weak",
            audio=audio,
            sr=SR,
            notes=notes,
            split="dev" if idx % 2 == 0 else "eval",
        ))
        idx += 1

    return examples


# ---------------------------------------------------------------------------
# Matching and metrics
# ---------------------------------------------------------------------------

ONSET_TOLERANCE_SEC = 0.05  # 50ms
PITCH_TOLERANCE_SEMITONES = 0  # exact pitch


def match_notes(predicted: List, ground_truth: List[GroundTruthNote],
                onset_tol: float = ONSET_TOLERANCE_SEC) -> Tuple[List, List, List]:
    """Match predicted notes to ground truth (one-to-one).

    Returns: (matched_pairs, unmatched_predictions, unmatched_ground_truth)
    """
    # Sort both by onset, keeping original indices
    def _get_onset(p):
        if hasattr(p, 'onset_sec'):
            return p.onset_sec
        if isinstance(p, dict):
            return p.get('onset_sec', 0)
        return 0
    pred_with_idx = [(i, p) for i, p in enumerate(predicted)]
    pred_sorted = sorted(pred_with_idx, key=lambda x: _get_onset(x[1]))
    gt_sorted = sorted(ground_truth, key=lambda g: g.onset_sec)

    matched = []
    used_pred = set()
    used_gt = set()

    for gi, gt in enumerate(gt_sorted):
        best_orig_pi = None
        best_dist = float('inf')
        for orig_pi, pred in pred_sorted:
            if orig_pi in used_pred:
                continue
            pred_onset = _get_onset(pred)
            pred_midi = getattr(pred, 'midi', 0) if hasattr(pred, 'midi') else (pred.get('midi', 0) if isinstance(pred, dict) else 0)
            dist = abs(pred_onset - gt.onset_sec)
            if dist <= onset_tol and pred_midi == gt.midi and dist < best_dist:
                best_dist = dist
                best_orig_pi = orig_pi
        if best_orig_pi is not None:
            matched.append((best_orig_pi, gi))
            used_pred.add(best_orig_pi)
            used_gt.add(gi)

    unmatched_pred = [i for i in range(len(predicted)) if i not in used_pred]
    unmatched_gt = [i for i in range(len(gt_sorted)) if i not in used_gt]
    return matched, unmatched_pred, unmatched_gt


def compute_metrics(predicted: List, ground_truth: List[GroundTruthNote]) -> dict:
    """Compute precision, recall, F1, and error metrics."""
    matched, unmatched_pred, unmatched_gt = match_notes(predicted, ground_truth)

    tp = len(matched)
    fp = len(unmatched_pred)
    fn = len(unmatched_gt)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

    # Onset errors
    onset_errors = []
    for pi, gi in matched:
        pred = predicted[pi] if isinstance(predicted[pi], dict) else predicted[pi]
        gt = ground_truth[gi]
        if isinstance(pred, dict):
            pred_onset = pred.get('onset_sec', 0)
        else:
            pred_onset = getattr(pred, 'onset_sec', 0)
        onset_errors.append(abs(pred_onset - gt.onset_sec))

    # Offset errors (only for matched with known offsets)
    offset_errors = []
    for pi, gi in matched:
        pred = predicted[pi] if isinstance(predicted[pi], dict) else predicted[pi]
        gt = ground_truth[gi]
        if isinstance(pred, dict):
            pred_offset = pred.get('offset_sec', None)
            pred_offset_known = pred.get('offset_known', True)
        else:
            pred_offset = getattr(pred, 'offset_sec', None)
            pred_offset_known = getattr(pred, 'offset_known', True)
        if pred_offset_known and pred_offset is not None:
            offset_errors.append(abs(pred_offset - gt.offset_sec))

    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "onset_error_mean_ms": round(np.mean(onset_errors) * 1000, 2) if onset_errors else None,
        "onset_error_max_ms": round(np.max(onset_errors) * 1000, 2) if onset_errors else None,
        "offset_error_mean_ms": round(np.mean(offset_errors) * 1000, 2) if offset_errors else None,
        "offset_count": len(offset_errors),
    }


def evaluate_algorithm(algorithm, examples: List[GroundTruthExample]) -> dict:
    """Evaluate an algorithm on a set of examples."""
    all_metrics = []
    by_category = {}

    for ex in examples:
        # Run algorithm
        result = algorithm(ex.audio, ex.sr)
        predicted = result.notes if hasattr(result, 'notes') else result

        # Convert predicted to list of objects with onset_sec, midi, offset_sec, offset_known
        metrics = compute_metrics(predicted, ex.notes)
        metrics["name"] = ex.name
        metrics["category"] = ex.category
        metrics["predicted_count"] = len(predicted)
        metrics["gt_count"] = len(ex.notes)
        all_metrics.append(metrics)

        cat = ex.category
        if cat not in by_category:
            by_category[cat] = []
        by_category[cat].append(metrics)

    # Aggregate
    total_tp = sum(m["tp"] for m in all_metrics)
    total_fp = sum(m["fp"] for m in all_metrics)
    total_fn = sum(m["fn"] for m in all_metrics)
    total_pred = sum(m["predicted_count"] for m in all_metrics)
    total_gt = sum(m["gt_count"] for m in all_metrics)

    agg_precision = total_tp / (total_tp + total_fp) if (total_tp + total_fp) > 0 else 0.0
    agg_recall = total_tp / (total_tp + total_fn) if (total_tp + total_fn) > 0 else 0.0
    agg_f1 = 2 * agg_precision * agg_recall / (agg_precision + agg_recall) if (agg_precision + agg_recall) > 0 else 0.0

    # Per-category aggregation
    cat_summary = {}
    for cat, ms in by_category.items():
        ctp = sum(m["tp"] for m in ms)
        cfp = sum(m["fp"] for m in ms)
        cfn = sum(m["fn"] for m in ms)
        cp = ctp / (ctp + cfp) if (ctp + cfp) > 0 else 0.0
        cr = ctp / (ctp + cfn) if (ctp + cfn) > 0 else 0.0
        cf = 2 * cp * cr / (cp + cr) if (cp + cr) > 0 else 0.0
        cat_summary[cat] = {
            "examples": len(ms),
            "tp": ctp, "fp": cfp, "fn": cfn,
            "precision": round(cp, 4),
            "recall": round(cr, 4),
            "f1": round(cf, 4),
            "predicted": sum(m["predicted_count"] for m in ms),
            "ground_truth": sum(m["gt_count"] for m in ms),
        }

    return {
        "aggregate": {
            "examples": len(all_metrics),
            "tp": total_tp, "fp": total_fp, "fn": total_fn,
            "precision": round(agg_precision, 4),
            "recall": round(agg_recall, 4),
            "f1": round(agg_f1, 4),
            "predicted_total": total_pred,
            "ground_truth_total": total_gt,
        },
        "by_category": cat_summary,
        "per_example": all_metrics,
    }


def run_validation() -> dict:
    """Run full validation of T1-B2 and T1-B3."""
    examples = build_ground_truth_dataset()

    # Split
    dev_examples = [e for e in examples if e.split == "dev"]
    eval_examples = [e for e in examples if e.split == "eval"]

    # Import algorithms
    from rebuilder.t1b2_polyphonic import transcribe_polyphonic as algo_b2
    from rebuilder.t1b3_polyphonic import transcribe_polyphonic_v3 as algo_b3

    # Adapt algorithm interface
    def run_b2(audio, sr):
        return algo_b2(audio, sr)

    def run_b3(audio, sr):
        return algo_b3(audio, sr)

    # Evaluate on dev set
    dev_b2 = evaluate_algorithm(run_b2, dev_examples)
    dev_b3 = evaluate_algorithm(run_b3, dev_examples)

    # Evaluate on eval set
    eval_b2 = evaluate_algorithm(run_b2, eval_examples)
    eval_b3 = evaluate_algorithm(run_b3, eval_examples)

    # Save examples metadata (without audio)
    examples_meta = []
    for ex in examples:
        examples_meta.append({
            "name": ex.name,
            "category": ex.category,
            "split": ex.split,
            "is_synthetic": ex.is_synthetic,
            "note_count": len(ex.notes),
            "notes": [{"onset": n.onset_sec, "offset": n.offset_sec, "midi": n.midi} for n in ex.notes],
        })

    return {
        "dataset": {
            "total_examples": len(examples),
            "dev_examples": len(dev_examples),
            "eval_examples": len(eval_examples),
            "categories": sorted(set(e.category for e in examples)),
            "examples": examples_meta,
        },
        "dev": {"b2": dev_b2, "b3": dev_b3},
        "eval": {"b2": eval_b2, "b3": eval_b3},
    }


def save_validation_report(result: dict, path: Path):
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    result = run_validation()
    out = Path("C:/Temp/p1work/t1b4_validation.json")
    save_validation_report(result, out)
    print("Dev B2:", result["dev"]["b2"]["aggregate"])
    print("Dev B3:", result["dev"]["b3"]["aggregate"])
    print("Eval B2:", result["eval"]["b2"]["aggregate"])
    print("Eval B3:", result["eval"]["b3"]["aggregate"])
