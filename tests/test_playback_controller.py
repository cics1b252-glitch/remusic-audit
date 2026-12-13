"""R3: deterministic scheduler tests. R6: safe termination tests."""
import json
import unittest
from pathlib import Path

from rebuilder.score_playback import convert_score_to_playback, load_and_convert
from rebuilder.playback_controller import (
    NOTE,
    NOTE_OFF,
    NOTE_ON,
    PAUSED,
    PLAYING,
    REST,
    STOPPED,
    PlaybackController,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "validation/m3_1/score.json"
DOC_SHA = "d4448f82f5681f0db151a62cf9d078597fbe63b2cb727341d191d717bc80aa27"


def make_controller():
    doc = load_and_convert(SOURCE)
    return PlaybackController(doc), doc


class SchedulerStateTest(unittest.TestCase):
    def setUp(self):
        self.c, self.doc = make_controller()

    def test_initial_state_stopped(self):
        self.assertEqual(self.c.state, STOPPED)
        self.assertEqual(self.c.playhead, 0)
        self.assertEqual(self.c.active_count(), 0)

    def test_play_transitions(self):
        self.c.play()
        self.assertEqual(self.c.state, PLAYING)
        self.c.pause()
        self.assertEqual(self.c.state, PAUSED)
        self.c.play()
        self.assertEqual(self.c.state, PLAYING)

    def test_stop_clears_everything(self):
        self.c.play()
        self.c.step(2000)
        terminated = self.c.stop()
        self.assertEqual(self.c.state, STOPPED)
        self.assertEqual(self.c.playhead, 0)
        self.assertEqual(self.c.active_count(), 0)
        self.assertIsInstance(terminated, list)

    def test_seek_only_when_stopped(self):
        self.c.seek(4000)
        self.assertEqual(self.c.playhead, 4000)
        with self.assertRaises(RuntimeError):
            self.c.play()
            self.c.seek(100)

    def test_step_when_not_playing_is_noop(self):
        self.assertEqual(self.c.step(100), [])
        self.c.pause()
        self.assertEqual(self.c.step(100), [])


class SchedulerCoverageTest(unittest.TestCase):
    """Every applicable event must be scheduled exactly once."""

    @classmethod
    def setUpClass(cls):
        cls.doc = load_and_convert(SOURCE)
        cls.c = PlaybackController(cls.doc)
        cls.c.play()
        cls.fired = cls.c.all_fired()

    def test_no_duplicate_fired_actions(self):
        seen = set()
        for f in self.fired:
            key = (f.tick, f.action, f.event_key)
            self.assertNotIn(key, seen, "duplicate: %s" % (key,))
            seen.add(key)

    def test_no_event_lost(self):
        doc_events = {(e["part_id"], e["voice_id"], e["event_id"])
                      for t in self.doc["tracks"] for e in t["events"]}
        fired_keys = {f.event_key for f in self.fired}
        # Every event must appear at least once (NOTE_ON or NOTE_OFF).
        self.assertTrue(doc_events <= fired_keys)

    def test_note_on_count(self):
        note_ons = sum(1 for t in self.doc["tracks"] for e in t["events"]
                       if e["kind"] in ("NOTE", "PERCUSSION"))
        self.assertEqual(self.c.note_on_count(), note_ons)

    def test_note_off_count(self):
        note_offs = sum(1 for t in self.doc["tracks"] for e in t["events"]
                        if e["kind"] == "NOTE" and e["duration"]["known"])
        rest_count = sum(1 for t in self.doc["tracks"] for e in t["events"]
                         if e["kind"] == "REST")
        self.assertEqual(self.c.note_off_count(), note_offs + rest_count)

    def test_rest_produces_no_note_on(self):
        rest_keys = {(e["part_id"], e["voice_id"], e["event_id"])
                     for t in self.doc["tracks"] for e in t["events"]
                     if e["kind"] == "REST"}
        note_on_keys = {f.event_key for f in self.fired if f.action == NOTE_ON}
        self.assertEqual(rest_keys & note_on_keys, set())

    def test_percussion_not_tracked_as_active(self):
        # PERCUSSION is one-shot: after firing, it must not remain active.
        self.c.stop()
        self.c.play()
        for tick in range(0, 500):
            self.c.step(1)
        active_kinds = {e["kind"] for e in self.c.active_events()}
        self.assertNotIn("PERCUSSION", active_kinds)

    def test_fired_actions_sorted_by_tick(self):
        ticks = [f.tick for f in self.fired]
        self.assertEqual(ticks, sorted(ticks))

    def test_total_ticks_covers_last_event(self):
        last = max(e["absolute_divisions"] for t in self.doc["tracks"]
                   for e in t["events"])
        self.assertGreaterEqual(self.c.total_ticks, last)


class SimultaneousEventTest(unittest.TestCase):
    def test_deterministic_ordering(self):
        # Events at the same tick: note_off before note_on, then track order.
        doc = {
            "contract_version": "SCORE-PLAYBACK-0.1",
            "event_count": 3,
            "tracks": [
                {"part_id": "P_BASS", "voice_id": "V_BASS",
                 "instrument": "BASS", "family": "PLUCKED", "role": "X",
                 "events": [
                     {"event_id": "N1", "part_id": "P_BASS",
                      "voice_id": "V_BASS", "kind": "NOTE",
                      "absolute_divisions": 0,
                      "position": {"bar": 1, "divisions": 0},
                      "duration": {"known": True, "basis": "B",
                                   "notated_divisions": 480},
                      "pitch": {"step": "A", "octave": 1, "alter": 0,
                                "midi": 33},
                      "tie_start": False, "tie_stop": False,
                      "source_evidence": {}},
                     {"event_id": "N2", "part_id": "P_BASS",
                      "voice_id": "V_BASS", "kind": "NOTE",
                      "absolute_divisions": 480,
                      "position": {"bar": 1, "divisions": 480},
                      "duration": {"known": True, "basis": "B",
                                   "notated_divisions": 480},
                      "pitch": {"step": "B", "octave": 1, "alter": 0,
                                "midi": 35},
                      "tie_start": False, "tie_stop": False,
                      "source_evidence": {}},
                 ]},
            ],
        }
        c = PlaybackController(doc)
        c.play()
        fired = c.step(960)
        # At tick 480: N1 note_off must fire before N2 note_on.
        tick480 = [f for f in fired if f.tick == 480]
        self.assertEqual([f.action for f in tick480], [NOTE_OFF, NOTE_ON])
        self.assertEqual(tick480[0].event_key[2], "N1")
        self.assertEqual(tick480[1].event_key[2], "N2")


class CrossTrackSimultaneousTest(unittest.TestCase):
    """Cross-track: note_off must fire before note_on at the same tick,
    regardless of track order."""

    def test_cross_track_note_off_before_note_on(self):
        doc = {
            "contract_version": "SCORE-PLAYBACK-0.1",
            "event_count": 2,
            "tracks": [
                {"part_id": "P_BASS", "voice_id": "V_BASS",
                 "instrument": "BASS", "family": "PLUCKED", "role": "X",
                 "events": [
                     {"event_id": "N1", "part_id": "P_BASS",
                      "voice_id": "V_BASS", "kind": "NOTE",
                      "absolute_divisions": 0,
                      "position": {"bar": 1, "divisions": 0},
                      "duration": {"known": True, "basis": "B",
                                   "notated_divisions": 480},
                      "pitch": {"step": "A", "octave": 1, "alter": 0,
                                "midi": 33},
                      "tie_start": False, "tie_stop": False,
                      "source_evidence": {}},
                 ]},
                {"part_id": "P_DRUMS", "voice_id": "V_DRUMS",
                 "instrument": "DRUMS", "family": "PERCUSSION", "role": "X",
                 "events": [
                     {"event_id": "N2", "part_id": "P_DRUMS",
                      "voice_id": "V_DRUMS", "kind": "NOTE",
                      "absolute_divisions": 480,
                      "position": {"bar": 1, "divisions": 480},
                      "duration": {"known": True, "basis": "B",
                                   "notated_divisions": 480},
                      "pitch": {"step": "C", "octave": 4, "alter": 0,
                                "midi": 60},
                      "tie_start": False, "tie_stop": False,
                      "source_evidence": {}},
                 ]},
            ],
        }
        c = PlaybackController(doc)
        c.play()
        fired = c.step(481)
        tick480 = [f for f in fired if f.tick == 480]
        self.assertEqual(len(tick480), 2)
        self.assertEqual(tick480[0].action, NOTE_OFF)
        self.assertEqual(tick480[0].event_key[0], "P_BASS")
        self.assertEqual(tick480[1].action, NOTE_ON)
        self.assertEqual(tick480[1].event_key[0], "P_DRUMS")


class StaleNoteOffTest(unittest.TestCase):
    """A scheduled note_off from an earlier note must not kill a newer
    note in the same voice (monophonic policy)."""

    def test_stale_note_off_preserves_newer_note(self):
        c_doc = {
            "contract_version": "SCORE-PLAYBACK-0.1",
            "event_count": 2,
            "tracks": [
                {"part_id": "P_BASS", "voice_id": "V_BASS",
                 "instrument": "BASS", "family": "PLUCKED", "role": "X",
                 "events": [
                     {"event_id": "A", "part_id": "P_BASS",
                      "voice_id": "V_BASS", "kind": "NOTE",
                      "absolute_divisions": 0,
                      "position": {"bar": 1, "divisions": 0},
                      "duration": {"known": True, "basis": "B",
                                   "notated_divisions": 480},
                      "pitch": {"step": "A", "octave": 1, "alter": 0,
                                "midi": 33},
                      "tie_start": False, "tie_stop": False,
                      "source_evidence": {}},
                     {"event_id": "B", "part_id": "P_BASS",
                      "voice_id": "V_BASS", "kind": "NOTE",
                      "absolute_divisions": 240,
                      "position": {"bar": 1, "divisions": 240},
                      "duration": {"known": True, "basis": "B",
                                   "notated_divisions": 480},
                      "pitch": {"step": "B", "octave": 1, "alter": 0,
                                "midi": 35},
                      "tie_start": False, "tie_stop": False,
                      "source_evidence": {}},
                 ]},
            ],
        }
        c = PlaybackController(c_doc)
        c.play()
        c.step(481)  # past A's note_off at 480, B still sustaining
        active_ids = {e["event_id"] for e in c.active_events()}
        self.assertEqual(active_ids, {"B"})


class TerminationPolicyTest(unittest.TestCase):
    """R6: unknown-duration events must be terminated by explicit policy,
    never recorded as observed offsets."""

    def _doc_with_unknown(self):
        return {
            "contract_version": "SCORE-PLAYBACK-0.1",
            "event_count": 2,
            "tracks": [
                {"part_id": "P_BASS", "voice_id": "V_BASS",
                 "instrument": "BASS", "family": "PLUCKED", "role": "X",
                 "events": [
                     {"event_id": "UNK1", "part_id": "P_BASS",
                      "voice_id": "V_BASS", "kind": "NOTE",
                      "absolute_divisions": 0,
                      "position": {"bar": 1, "divisions": 0},
                      "duration": {"known": False,
                                   "basis": "OBSERVED_UNKNOWN"},
                      "pitch": {"step": "A", "octave": 1, "alter": 0,
                                "midi": 33},
                      "tie_start": False, "tie_stop": False,
                      "source_evidence": {}},
                     {"event_id": "UNK2", "part_id": "P_BASS",
                      "voice_id": "V_BASS", "kind": "NOTE",
                      "absolute_divisions": 960,
                      "position": {"bar": 2, "divisions": 0},
                      "duration": {"known": False,
                                   "basis": "OBSERVED_UNKNOWN"},
                      "pitch": {"step": "B", "octave": 1, "alter": 0,
                                "midi": 35},
                      "tie_start": False, "tie_stop": False,
                      "source_evidence": {}},
                 ]},
            ],
        }

    def test_unknown_duration_has_no_scheduled_note_off(self):
        c = PlaybackController(self._doc_with_unknown())
        note_offs = [a for a in c._actions if a.action == NOTE_OFF]
        self.assertEqual(len(note_offs), 0)

    def test_next_event_terminates_previous(self):
        c = PlaybackController(self._doc_with_unknown())
        c.play()
        c.step(1)  # UNK1 fires at tick 0
        self.assertEqual(c.active_count(), 1)
        c.step(960)  # advance to tick 960 where UNK2 fires
        self.assertEqual(c.active_count(), 1)  # UNK2 now active
        active_ids = {e["event_id"] for e in c.active_events()}
        self.assertEqual(active_ids, {"UNK2"})

    def test_stop_terminates_all_active(self):
        c = PlaybackController(self._doc_with_unknown())
        c.play()
        c.step(1)
        self.assertEqual(c.active_count(), 1)
        terminated = c.stop()
        self.assertEqual(c.active_count(), 0)
        self.assertEqual(len(terminated), 1)
        self.assertEqual(terminated[0]["event_id"], "UNK1")

    def test_operational_termination_not_recorded_as_offset(self):
        doc = self._doc_with_unknown()
        c = PlaybackController(doc)
        c.play()
        c.step(1)
        c.stop()
        # The source event must still have duration.known=False.
        self.assertFalse(doc["tracks"][0]["events"][0]["duration"]["known"])

    def test_no_stuck_events_after_full_run(self):
        c, _ = make_controller()
        c.play()
        c.step(c.total_ticks + 1000)
        self.assertEqual(c.active_count(), 0)

    def test_percussion_never_stuck(self):
        c, _ = make_controller()
        c.play()
        for _ in range(c.total_ticks + 100):
            c.step(1)
        self.assertEqual(c.active_count(), 0)

    def test_rest_terminates_voice(self):
        doc = {
            "contract_version": "SCORE-PLAYBACK-0.1",
            "event_count": 2,
            "tracks": [
                {"part_id": "P_BASS", "voice_id": "V_BASS",
                 "instrument": "BASS", "family": "PLUCKED", "role": "X",
                 "events": [
                     {"event_id": "N1", "part_id": "P_BASS",
                      "voice_id": "V_BASS", "kind": "NOTE",
                      "absolute_divisions": 0,
                      "position": {"bar": 1, "divisions": 0},
                      "duration": {"known": False,
                                   "basis": "OBSERVED_UNKNOWN"},
                      "pitch": {"step": "A", "octave": 1, "alter": 0,
                                "midi": 33},
                      "tie_start": False, "tie_stop": False,
                      "source_evidence": {}},
                     {"event_id": "R1", "part_id": "P_BASS",
                      "voice_id": "V_BASS", "kind": "REST",
                      "absolute_divisions": 480,
                      "position": {"bar": 1, "divisions": 480},
                      "duration": {"known": True, "basis": "B",
                                   "notated_divisions": 480},
                      "pitch": None, "percussion_role": None,
                      "tie_start": False, "tie_stop": False,
                      "source_evidence": {}},
                 ]},
            ],
        }
        c = PlaybackController(doc)
        c.play()
        c.step(1)
        self.assertEqual(c.active_count(), 1)
        c.step(480)  # REST at tick 480 fires
        self.assertEqual(c.active_count(), 0)


class IdentityPreservationTest(unittest.TestCase):
    def test_identity_through_scheduling(self):
        c, doc = make_controller()
        c.play()
        c.step(c.total_ticks + 100)
        src = {(e["part_id"], e["voice_id"], e["event_id"]): e
               for t in doc["tracks"] for e in t["events"]}
        self.assertEqual(len(src), 375)


class NoInventedParametersTest(unittest.TestCase):
    def test_controller_adds_no_musical_parameters(self):
        src = (ROOT / "rebuilder/playback_controller.py").read_text(
            encoding="utf-8")
        for forbidden in ("velocity", "articulation", "microtiming",
                          "rearticulation"):
            self.assertNotIn(forbidden, src,
                             "controller must not reference %s" % forbidden)


if __name__ == "__main__":
    unittest.main()
