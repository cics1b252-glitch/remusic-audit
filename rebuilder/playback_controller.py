"""Deterministic playback scheduler for SCORE-PLAYBACK-0.1.

Pure scheduling: no audio I/O, no renderer, no synthesis. The controller
consumes a SCORE-PLAYBACK-0.1 document and produces a deterministic sequence
of note_on / note_off actions driven by an integer-division simulated clock.

Design rules
------------
- One clock source: the SCORE's own divisions (480 per quarter).
- Deterministic ordering: at any tick, note_offs fire before note_ons;
  within a group, events fire in (track_index, event_index) order.
- NOTE events with a known duration get a scheduled note_off.
- NOTE events with an unknown duration get NO scheduled note_off; they are
  terminated by explicit policy (next event in the same voice, end of score,
  or STOP).
- PERCUSSION events are one-shot: they fire a note_on and are never tracked
  as sustaining. No artificial sustain is invented.
- REST events produce no note_on; they terminate any active NOTE in the same
  voice (silence is not a sustained note).
- STOP terminates every active note and clears the playhead. After STOP the
  active set is empty by construction.
- Operational terminations are NEVER written back as observed durations.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .score_playback import DIVISIONS_PER_QUARTER

STOPPED = "STOPPED"
PLAYING = "PLAYING"
PAUSED = "PAUSED"

NOTE_ON = "note_on"
NOTE_OFF = "note_off"

# Event kind constants (mirror SCORE-PLAYBACK-0.1 contract values)
NOTE = "NOTE"
PERCUSSION = "PERCUSSION"
REST = "REST"


@dataclass(frozen=True)
class ScheduledAction:
    """One scheduled event in the playback timeline."""
    tick: int                       # absolute division from bar 1 beat 1
    priority: int                   # note_off < note_on; then track/event order
    action: str                     # NOTE_ON | NOTE_OFF
    event_key: tuple                # (part_id, voice_id, event_id)
    kind: str                       # NOTE | PERCUSSION | REST
    pitch_midi: int | None = None
    duration_known: bool = True
    track_idx: int = 0
    event_idx: int = 0

    def sort_key(self):
        return (self.tick, self.priority)


@dataclass
class FiredAction:
    """An action that has fired at a given playhead position."""
    tick: int
    playhead: int
    action: str
    event_key: tuple
    kind: str
    pitch_midi: int | None = None


class PlaybackController:
    """Deterministic scheduler over a SCORE-PLAYBACK-0.1 document."""

    def __init__(self, playback_doc: dict):
        self.doc = playback_doc
        self.state = STOPPED
        self.playhead = 0                 # absolute divisions
        self._actions: list[ScheduledAction] = []
        self._active: dict[tuple, dict] = {}   # event_key -> playback event
        self._by_tick: dict[int, list[ScheduledAction]] = {}
        self._build_schedule()

    # ------------------------------------------------------------ schedule
    def _build_schedule(self) -> None:
        actions: list[ScheduledAction] = []
        for track_idx, track in enumerate(self.doc["tracks"]):
            for event_idx, event in enumerate(track["events"]):
                key = (event["part_id"], event["voice_id"], event["event_id"])
                kind = event["kind"]
                if kind == "REST":
                    # REST terminates the voice but produces no note_on.
                    actions.append(ScheduledAction(
                        tick=event["absolute_divisions"],
                        priority=0 * 1_000_000 + track_idx * 1_000 + event_idx,
                        action=NOTE_OFF,
                        event_key=key,
                        kind=kind,
                        pitch_midi=None,
                        duration_known=True,
                        track_idx=track_idx,
                        event_idx=event_idx,
                    ))
                    continue

                # NOTE_ON for NOTE and PERCUSSION.
                actions.append(ScheduledAction(
                    tick=event["absolute_divisions"],
                    priority=1 * 1_000_000 + track_idx * 1_000 + event_idx,
                    action=NOTE_ON,
                    event_key=key,
                    kind=kind,
                    pitch_midi=(event.get("pitch") or {}).get("midi"),
                    duration_known=event["duration"]["known"],
                    track_idx=track_idx,
                    event_idx=event_idx,
                ))

                # NOTE_OFF only for NOTE with a known duration.
                # PERCUSSION is one-shot; unknown-duration NOTE has no
                # scheduled note_off (terminated by policy instead).
                if kind == "NOTE" and event["duration"]["known"]:
                    note_off_tick = (event["absolute_divisions"]
                                     + event["duration"]["notated_divisions"])
                    actions.append(ScheduledAction(
                        tick=note_off_tick,
                        priority=0 * 1_000_000 + track_idx * 1_000 + event_idx,
                        action=NOTE_OFF,
                        event_key=key,
                        kind=kind,
                        pitch_midi=(event.get("pitch") or {}).get("midi"),
                        duration_known=True,
                        track_idx=track_idx,
                        event_idx=event_idx,
                    ))

        actions.sort(key=ScheduledAction.sort_key)
        self._actions = actions

        by_tick: dict[int, list[ScheduledAction]] = {}
        for a in actions:
            by_tick.setdefault(a.tick, []).append(a)
        self._by_tick = by_tick

    # ------------------------------------------------------------ state
    def play(self) -> None:
        if self.state == STOPPED:
            self.playhead = 0
        self.state = PLAYING

    def pause(self) -> None:
        self.state = PAUSED

    def stop(self) -> list:
        """Terminate every active note, clear the playhead, return the
        terminated events. After STOP the active set is empty by construction."""
        self.state = STOPPED
        self.playhead = 0
        terminated = list(self._active.values())
        self._active.clear()
        return terminated

    def seek(self, divisions: int) -> None:
        """Set the playhead to an absolute division position (STOPPED only)."""
        if self.state != STOPPED:
            raise RuntimeError("seek is only valid when STOPPED")
        self.playhead = max(0, int(divisions))

    # ------------------------------------------------------------ stepping
    def step(self, divisions: int = 1) -> list[FiredAction]:
        """Advance the playhead by `divisions`, returning every action that
        fires in the half-open interval [old_playhead, new_playhead)."""
        if self.state != PLAYING:
            return []
        if divisions <= 0:
            return []
        start = self.playhead
        target = self.playhead + divisions
        fired: list[FiredAction] = []

        for tick in range(start, target):
            for action in self._by_tick.get(tick, ()):
                self._apply(action)
                fired.append(FiredAction(
                    tick=tick,
                    playhead=tick,
                    action=action.action,
                    event_key=action.event_key,
                    kind=action.kind,
                    pitch_midi=action.pitch_midi,
                ))

        self.playhead = target
        return fired

    def _apply(self, action: ScheduledAction) -> None:
        key = action.event_key
        voice = (key[0], key[1])
        if action.action == NOTE_ON:
            # Monophonic voice: a new NOTE/PERCUSSION terminates any
            # previous active NOTE in the same voice.
            for k in list(self._active):
                if (k[0], k[1]) == voice:
                    del self._active[k]
            # Only NOTE events are tracked as sustaining.
            if action.kind == "NOTE":
                event = self._event_for(key)
                if event is not None:
                    self._active[key] = event
        else:
            # REST terminates any active note in the voice.
            # Scheduled NOTE_OFF (known duration) terminates only its own note,
            # so a stale note_off cannot kill a newer note in the same voice.
            if action.kind == "REST":
                for k in list(self._active):
                    if (k[0], k[1]) == voice:
                        del self._active[k]
            else:
                if key in self._active:
                    del self._active[key]

    def _event_for(self, key: tuple) -> dict | None:
        for track in self.doc["tracks"]:
            if (track["part_id"], track["voice_id"]) != key[:2]:
                continue
            for event in track["events"]:
                if (event["part_id"], event["voice_id"],
                        event["event_id"]) == key:
                    return event
        return None

    # ------------------------------------------------------------ queries
    def active_events(self) -> list[dict]:
        """Playback events currently sustaining (NOTE with no note_off yet)."""
        return list(self._active.values())

    def active_count(self) -> int:
        return len(self._active)

    @property
    def total_ticks(self) -> int:
        """The end of the scored timeline in divisions."""
        if not self.doc["tracks"]:
            return 0
        last = 0
        for track in self.doc["tracks"]:
            for event in track["events"]:
                end = event["absolute_divisions"]
                if event["duration"]["known"]:
                    end += event["duration"]["notated_divisions"]
                last = max(last, end)
        return last

    def scheduled_action_count(self) -> int:
        return len(self._actions)

    def note_on_count(self) -> int:
        return sum(1 for a in self._actions if a.action == NOTE_ON)

    def note_off_count(self) -> int:
        return sum(1 for a in self._actions if a.action == NOTE_OFF)

    def all_fired(self) -> list[FiredAction]:
        """Run the entire timeline to completion and return every fired
        action in order. Leaves the controller STOPPED with an empty active
        set."""
        self.stop()
        self.play()
        fired: list[FiredAction] = []
        target = self.total_ticks
        # Step in chunks for efficiency; the clock is integer-exact.
        remaining = target - self.playhead
        while remaining > 0:
            chunk = min(remaining, 4096)
            fired.extend(self.step(chunk))
            remaining = target - self.playhead
        self.stop()
        return fired
