"""R4: Playback-aware score panel (presentation only, no audio).

Generates a self-contained HTML panel that mirrors the M3.3 score workspace
and adds a deterministic transport (play/pause/stop, seek, mute/solo) driven by
the precomputed SCORE-PLAYBACK-0.1 schedule. No audio is generated; no
synthesizer is connected.

This module is purely additive: it imports the existing stage-1 helpers
(`prepare_workspace`, `load_and_convert`, `PlaybackController`, `ScoreClock`)
without modifying them.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .score_workspace_view import prepare_workspace
from .score_playback import load_and_convert, DIVISIONS_PER_QUARTER
from .playback_controller import PlaybackController

UI_DIR = Path(__file__).resolve().parent / "ui"


def _read_ui(name: str) -> str:
    return (UI_DIR / name).read_text(encoding="utf-8")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def prepare_playback(score: dict) -> dict:
    """Build the playback payload from a SCORE and its SCORE-PLAYBACK-0.1 doc.

    Returns a dict with:
      - schedule: list of {tick, action, event_key, kind, pitch_midi} sorted by tick
      - total_ticks: end of scored timeline
      - divisions_per_quarter: 480
      - tempo_bpm: first tempo from SCORE (or 120.0)
    """
    doc = load_and_convert_from_score(score)
    controller = PlaybackController(doc)
    controller.play()
    fired = controller.all_fired()

    # Build a compact schedule: one entry per fired action.
    schedule = []
    for f in fired:
        schedule.append({
            "tick": f.tick,
            "action": f.action,
            "event_key": list(f.event_key),
            "kind": f.kind,
            "pitch_midi": f.pitch_midi,
        })

    # Tempo from SCORE
    tempo_bpm = 120.0
    tempo_map = score.get("tempo_map", [])
    if tempo_map:
        try:
            tempo_bpm = float(tempo_map[0].get("bpm", 120.0))
        except (TypeError, ValueError):
            tempo_bpm = 120.0

    return {
        "schedule": schedule,
        "total_ticks": controller.total_ticks,
        "divisions_per_quarter": DIVISIONS_PER_QUARTER,
        "tempo_bpm": tempo_bpm,
        "event_count": doc.get("event_count", 0),
    }


def load_and_convert_from_score(score: dict):
    """Convert a SCORE dict to SCORE-PLAYBACK-0.1 without re-reading from disk."""
    # score_playback.load_and_convert reads from a path; replicate for in-memory.
    from .score_playback import convert_score_to_playback
    return convert_score_to_playback(score)


def render_playback_panel(score: dict) -> str:
    """Render the playback-aware panel HTML from a SCORE dict."""
    workspace = prepare_workspace(score)
    playback = prepare_playback(score)

    combined_data = {
        "workspace": workspace,
        "playback": playback,
    }

    template = _read_ui("score_playback_panel.html")
    style = _read_ui("score_playback_panel.css")
    script = _read_ui("score_playback_panel.js")
    script_hash = _sha256_text(script)

    data_json = json.dumps(combined_data, ensure_ascii=False, separators=(",", ":"))
    raw_json = json.dumps(score, ensure_ascii=False, separators=(",", ":"))
    # Escape </script> in raw JSON for safe embedding
    raw_escaped = raw_json.replace("</", "<\\/")

    html = template
    html = html.replace("@@STYLE@@", style)
    html = html.replace("@@SCRIPT@@", script)
    html = html.replace("@@SCRIPT_HASH@@", script_hash)
    html = html.replace("@@DATA@@", data_json)
    html = html.replace("@@RAW@@", raw_escaped)
    return html


def generate_playback_panel(score_path: str | Path, output_path: str | Path) -> Path:
    """Read SCORE from path, render panel, write to output_path. Refuses overwrite."""
    score_path = Path(score_path)
    output_path = Path(output_path)
    score = json.loads(score_path.read_text(encoding="utf-8"))
    html = render_playback_panel(score)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("x", encoding="utf-8") as f:
        f.write(html)
    return output_path


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(
        description="Generate the R4 playback-aware score panel (no audio).")
    parser.add_argument("score", help="Path to SCORE JSON")
    parser.add_argument("output", help="Output HTML path")
    args = parser.parse_args(argv)
    out = generate_playback_panel(args.score, args.output)
    print("Generated:", out)


if __name__ == "__main__":
    main()
