import copy
import json
import re
import unittest
from pathlib import Path

from rebuilder.drum_performer import (
    realize, validate_intent, VOICES, HANDS, FEET, MAX_HANDS, MAX_FEET,
    MAX_SIMULTANEOUS, MICRO_LIMIT, VEL_MIN, VEL_MAX, GATES, CRITICAL_GATES,
    PERFORMER_VERSION,
)

REPO = Path(__file__).resolve().parents[1]
M7 = REPO / "validation" / "m2r7"
M8 = REPO / "validation" / "m2r8"
BARS = {"case_a": [1, 4], "case_b": [9, 10], "case_c": [13, 13]}


def intent_of(case):
    d = json.loads((M7 / f"{case}_performance_intent.json").read_text(encoding="utf-8"))
    d["musical_solution"]["_bar_range"] = BARS[case]
    if case == "case_b":
        # Required transition fill, attached in memory only (M2R.7 untouched).
        d["musical_solution"]["fill_behavior"] = {
            "present": True, "function": "SECTION_TRANSITION",
            "contour": "BUILDING"}
        d["landmark_compliance"] = [
            {"type": "drum_fill", "bar": BARS[case][1], "beat": 3,
             "importance": "REQUIRED", "satisfied": True, "function": "BUILDING"}]
    return d


def stress_intent(base="case_a", bars=(1, 1)):
    d = copy.deepcopy(intent_of(base))
    d["musical_solution"]["_bar_range"] = list(bars)
    d["musical_solution"]["kick_behavior"] = {"anchor": "BEAT_1",
                                              "density": "HIGH",
                                              "syncopation": "MODERATE"}
    d["musical_solution"]["hat_behavior"] = {"subdivision": "SIXTEENTH",
                                             "continuity": "STABLE",
                                             "accent_behavior": "DOWNBEAT_LEAD"}
    d["musical_solution"]["fill_behavior"] = {"present": True,
                                              "function": "SECTION_TRANSITION",
                                              "contour": "BUILDING"}
    d["musical_solution"]["transition_behavior"]["in"] = "EXPLICIT_ENTRY"
    d["landmark_compliance"] = [{"type": "drum_fill", "bar": bars[0], "beat": 3,
                                 "importance": "REQUIRED", "satisfied": True,
                                 "function": "BUILDING"}]
    return d


def conflict_intent():
    d = stress_intent(bars=(20, 20))
    d["musical_solution"]["hat_behavior"] = {"subdivision": "EIGHTH",
                                             "continuity": "STABLE",
                                             "accent_behavior": "DOWNBEAT_LEAD"}
    return d


class DrumPerformerTests(unittest.TestCase):
    # 1
    def test_valid_intent(self):
        res = realize(intent_of("case_a"), seed=7)
        self.assertEqual(res["status"], "READY")
        self.assertEqual(res["contract_version"], "PERF-EVENTS-0.1")

    # 2
    def test_malformed_intent(self):
        for bad in ({"nope": 1}, dict(intent_of("case_a"), instrument="bass"),
                    dict(intent_of("case_a"), status="WEIRD")):
            res = realize(bad, seed=7)
            self.assertEqual(res["status"], "UNRESOLVED", bad)
            self.assertEqual(res["event_count"], 0)

    # 3
    def test_unresolved_intent_rejected(self):
        d = intent_of("case_a")
        d["status"] = "UNRESOLVED"
        res = realize(d, seed=7)
        self.assertEqual(res["status"], "UNRESOLVED")
        self.assertEqual(res["event_count"], 0)
        self.assertIn("UNRESOLVED", " ".join(res["validation"]["issues"]))

    # 4
    def test_case_a_realization(self):
        res = realize(intent_of("case_a"), seed=7)
        self.assertGreater(res["event_count"], 0)
        self.assertFalse(any(e["landmark"] == "drum_fill" for e in res["events"]))

    # 5
    def test_case_b_transition(self):
        res = realize(intent_of("case_b"), seed=7)
        self.assertEqual(res["status"], "READY")
        self.assertTrue(any(e["landmark"] == "drum_fill" for e in res["events"]))

    # 6
    def test_case_c_break_zero_events(self):
        res = realize(intent_of("case_c"), seed=7)
        self.assertEqual(res["status"], "READY")
        self.assertEqual(res["event_count"], 0)

    # 7 / 24
    def test_case_d_physical_feasibility(self):
        res = realize(stress_intent(), seed=7)
        self.assertEqual(res["status"], "READY")
        buckets = {}
        for e in res["events"]:
            buckets.setdefault((e["bar"], e["subdivision_position"]), []).append(e)
        for group in buckets.values():
            self.assertLessEqual(len(group), MAX_SIMULTANEOUS)
            self.assertLessEqual(sum(1 for e in group if e["limb"] in HANDS), MAX_HANDS)
            self.assertLessEqual(sum(1 for e in group if e["limb"] in FEET), MAX_FEET)
            self.assertEqual(len({e["limb"] for e in group}), len(group))

    # 8
    def test_case_e_landmark_conflict_resolution(self):
        res = realize(conflict_intent(), seed=7)
        self.assertEqual(res["status"], "READY")
        fills = [e for e in res["events"] if e["landmark"] == "drum_fill"]
        self.assertTrue(fills, "required fill must survive the conflict")
        self.assertTrue(all(t["realized"] for t in res["landmark_trace"]))
        self.assertGreater(res["realization_stats"]["limb_reassignments"], 0)

    # 9
    def test_kick_anchor(self):
        res = realize(intent_of("case_a"), seed=7)
        kicks = [e for e in res["events"] if e["voice"] == "KICK"]
        self.assertTrue(kicks)
        self.assertTrue(any(e["subdivision_position"] == 0 for e in kicks))

    # 10
    def test_backbeat(self):
        res = realize(intent_of("case_a"), seed=7)
        for bar in (1, 2, 3, 4):
            pos = {e["subdivision_position"] for e in res["events"]
                   if e["voice"] == "SNARE" and e["bar"] == bar}
            self.assertTrue({4, 12} <= pos, f"bar {bar} backbeat {pos}")

    # 11
    def test_hat_subdivision(self):
        res = realize(intent_of("case_a"), seed=7)
        for bar in (1, 2, 3, 4):
            hats = sorted(e["subdivision_position"] for e in res["events"]
                          if e["voice"] == "HAT_CLOSED" and e["bar"] == bar)
            self.assertEqual(hats, [0, 4, 8, 12])
        res16 = realize(stress_intent(), seed=7)
        hats16 = {e["subdivision_position"] for e in res16["events"]
                  if e["voice"] == "HAT_CLOSED"}
        self.assertEqual(hats16, {0, 2, 4, 6, 8, 10, 12, 14})

    # 12
    def test_ghost_hierarchy(self):
        res = realize(intent_of("case_a"), seed=7)
        ghosts = [e["velocity"] for e in res["events"]
                  if e["articulation"] == "GHOST"]
        backs = [e["velocity"] for e in res["events"]
                 if e["voice"] == "SNARE" and e["articulation"] == "STANDARD"]
        if ghosts and backs:
            self.assertLess(max(ghosts), min(backs))

    # 13
    def test_fill_function(self):
        res = realize(intent_of("case_b"), seed=7)
        fills = [e for e in res["events"] if e["landmark"] == "drum_fill"]
        self.assertTrue(fills)
        self.assertTrue(all(e["source_intent"] == "fill/SECTION_TRANSITION"
                            for e in fills))
        per_bar = {}
        for e in fills:
            per_bar.setdefault(e["bar"], []).append(e["voice"])
        for bar, voices in per_bar.items():
            self.assertEqual(voices, ["SNARE", "TOM_MID", "TOM_LOW"], bar)
        self.assertEqual(sorted(per_bar), [9, 10])

    # 14
    def test_no_invented_fill(self):
        res = realize(intent_of("case_a"), seed=7)
        self.assertFalse(any(e["landmark"] == "drum_fill" for e in res["events"]))

    # 15
    def test_velocity_hierarchy(self):
        res = realize(stress_intent(), seed=7)
        by_role = {}
        for e in res["events"]:
            by_role.setdefault(e["voice"], []).append(e["velocity"])
        crash = by_role.get("CRASH", [0])
        hats = by_role.get("HAT_CLOSED", [0])
        self.assertGreaterEqual(max(crash), max(hats))

    # 16
    def test_velocity_bounds(self):
        for seed in (7, 42, 99):
            res = realize(stress_intent(), seed=seed)
            for e in res["events"]:
                self.assertGreaterEqual(e["velocity"], VEL_MIN)
                self.assertLessEqual(e["velocity"], VEL_MAX)

    # 17
    def test_microtiming_bounds(self):
        for seed in (7, 42, 99):
            res = realize(stress_intent(), seed=seed)
            for e in res["events"]:
                self.assertLessEqual(abs(e["microtiming_ms"]), MICRO_LIMIT)

    # 18
    def test_backbeat_microtiming_stability(self):
        stable = []
        for seed in range(12):
            res = realize(intent_of("case_a"), seed=seed)
            offs = [abs(e["microtiming_ms"]) for e in res["events"]
                    if e["voice"] == "SNARE" and e["articulation"] == "STANDARD"]
            stable.append(max(offs) if offs else 0)
        self.assertLessEqual(max(stable), 5.0)

    # 19
    def test_same_seed_determinism(self):
        a = realize(stress_intent(), seed=7)
        b = realize(stress_intent(), seed=7)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    # 20
    def test_different_seed_controlled_variation(self):
        a = realize(stress_intent(), seed=7)
        b = realize(stress_intent(), seed=99)
        self.assertEqual(a["status"], b["status"])
        self.assertEqual(a["event_count"], b["event_count"])
        self.assertEqual([e["voice"] for e in a["events"]],
                         [e["voice"] for e in b["events"]])
        self.assertNotEqual([e["velocity"] for e in a["events"]],
                            [e["velocity"] for e in b["events"]])

    # 21
    def test_limb_assignment_present(self):
        res = realize(intent_of("case_a"), seed=7)
        for e in res["events"]:
            self.assertIn(e["limb"], HANDS + FEET)

    # 22 / 23 / 24
    def test_limits_never_exceeded_any_case(self):
        for intent in (intent_of("case_a"), intent_of("case_b"),
                       intent_of("case_c"), stress_intent(), conflict_intent()):
            res = realize(intent, seed=7)
            buckets = {}
            for e in res["events"]:
                buckets.setdefault((e["bar"], e["subdivision_position"]), []).append(e)
            for group in buckets.values():
                self.assertLessEqual(len(group), MAX_SIMULTANEOUS)
                self.assertLessEqual(sum(1 for e in group if e["limb"] in HANDS),
                                     MAX_HANDS)
                self.assertLessEqual(sum(1 for e in group if e["limb"] in FEET),
                                     MAX_FEET)

    # 25
    def test_landmark_traceability(self):
        res = realize(intent_of("case_b"), seed=7)
        self.assertTrue(res["landmark_trace"])
        for t in res["landmark_trace"]:
            self.assertTrue(t["landmark_id"])
            self.assertTrue(t["realized"])
            self.assertTrue(t["intent_satisfied"])
            self.assertTrue(t["event_ids"])

    # 26
    def test_provenance_chain(self):
        res = realize(intent_of("case_b"), seed=7)
        for e in res["events"]:
            stages = {p["stage"] for p in e["provenance"]}
            self.assertIn("REALIZATION", stages)
            real = [p for p in e["provenance"]
                    if p["origin"] == "PERFORMER_REALIZATION"]
            self.assertTrue(real)
            self.assertTrue(all(p["epistemic"] == "GENERATED" for p in real))
            self.assertFalse(any(p["epistemic"] == "OBSERVED" for p in e["provenance"]))

    # 27
    def test_events_inside_segment(self):
        d = stress_intent(bars=(5, 6))
        res = realize(d, seed=7)
        self.assertTrue(all(5 <= e["bar"] <= 6 for e in res["events"]))
        self.assertTrue(res["gates_check"] if "gates_check" in res else True)
        self.assertTrue(res["validation"]["gates"]["EVENTS_WITHIN_SEGMENT"])

    # 28
    def test_renderer_independence(self):
        res = realize(stress_intent(), seed=7)
        blob = json.dumps(res).lower()
        for banned in ("sfz", "vst", "sfizz", "fluid", "black_pearl",
                       "red_zeppelin", "sample", "preset", ".wav"):
            self.assertNotIn(banned, blob, banned)

    # 29
    def test_no_gm_notes(self):
        res = realize(stress_intent(), seed=7)
        blob = json.dumps(res).lower()
        for banned in ("gm_", "_gm", "gmnote", "gm note", "midi_note",
                       '"key"', "program change", "midi"):
            self.assertNotIn(banned, blob, banned)
        for e in res["events"]:
            self.assertNotIn("note", e)
            self.assertNotIn("gm", e)

    # 30
    def test_no_sfz_or_sample_paths(self):
        src = (REPO / "rebuilder" / "drum_performer.py").read_text(encoding="utf-8")
        for banned in ("import soundfile", "import subprocess", "sfizz_render",
                       "open("):
            self.assertNotIn(banned, src)
        # Renderer words may appear only inside the guard lists.
        guards = ""
        for marker in ("RENDERER_WORDS = (", "GM_WORDS = ("):
            if marker in src:
                guards += src.split(marker)[1].split(")")[0]
        body = src
        for chunk in guards.split(","):
            body = body.replace(chunk.strip().strip('"'), "")
        for banned in ("sfizz", "black_pearl", "red_zeppelin"):
            self.assertNotIn(banned, body.lower(), banned)

    # 31 / 32
    def test_no_template_reads(self):
        src = (REPO / "rebuilder" / "drum_performer.py").read_text(encoding="utf-8")
        for banned in ("m2r3b", "m2r5", "drums_abstracted", "drums_naturalized"):
            self.assertNotIn(banned, src)

    # 33
    def test_zero_events_for_silent(self):
        d = intent_of("case_c")
        d["musical_solution"]["role"] = "SILENT / REDUCED"
        res = realize(d, seed=7)
        self.assertEqual(res["event_count"], 0)
        self.assertTrue(res["validation"]["gates"]["REST_BEHAVIOR_VALID"])

    # 34
    def test_invalid_realization_cannot_be_ready(self):
        d = stress_intent()
        d["musical_solution"]["_bar_range"] = None
        res = realize(d, seed=7)
        self.assertEqual(res["status"], "UNRESOLVED")
        self.assertFalse(res["validation"]["gates"]["GRID_VALID"])

    # gates
    def test_gates_derived(self):
        res = realize(stress_intent(), seed=7)
        self.assertEqual(sorted(res["validation"]["gates"]), sorted(GATES))
        self.assertTrue(all(res["validation"]["gates"].values()))
        self.assertTrue(res["validation"]["gates"]["RENDERER_INDEPENDENCE_VALID"])

    def test_m2r8_artifacts(self):
        for name in ("case_a_events.json", "case_b_events.json",
                     "case_c_events.json", "case_d_events.json",
                     "case_e_result.json", "m2r8_report.json"):
            self.assertTrue((M8 / name).exists(), name)
        rep = json.loads((M8 / "m2r8_report.json").read_text(encoding="utf-8"))
        self.assertFalse(rep["m2r7_intents_modified"])
        self.assertTrue(rep["determinism"]["same_seed_identical"])
        self.assertEqual(rep["performer_version"], PERFORMER_VERSION)


if __name__ == "__main__":
    unittest.main()
