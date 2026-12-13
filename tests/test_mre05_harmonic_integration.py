"""MRE-05 - per-bar harmony reaches the bass Performer.

The milestone asked one question: when the arranger's chart says the chord moves
every bar, does the realized line move with it? These tests answer that from the
outside (Need -> Intent -> events) and from the gate that owns the claim
(HARMONY_VALID), plus the two regressions that made the old answer misleading:

  * RELEASE was declared and then sounded anyway, because _attacks() floors the
    count at one;
  * a bar with no declared subdivision (a withdrawal) was failed by the duration
    and phrase gates even when it was correctly silent.

No test here reads the reference audio. The chart is synthetic, so a pass proves
the wiring, not a copy of the recording.
"""
import copy
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from rebuilder import bass_performer as bp  # noqa: E402
from rebuilder import bass_specialist as bs  # noqa: E402


def make_need(chords=("C", "F", "G", "Am"), rests=(4,), key="C major",
              confidences=None, with_grid=True):
    """A small, complete PERF-NEED-0.1 with an optional per-bar chart."""
    chords = tuple(chords)
    n = len(chords)
    confidences = confidences or ("HIGH",) * n
    grid = []
    if with_grid:
        for index, chord in enumerate(chords):
            band = confidences[index]
            grid.append({
                "bar": index + 1,
                "chord": chord,
                "confidence": band,
                "evidence": "OBSERVED" if band == "HIGH" else "UNCERTAIN",
                "confidence_value": 0.9 if band == "HIGH" else 0.4,
                "provenance": "TEST_CHART",
            })
    behaviours = [
        {"bar": bar, "function": "RELEASE", "importance": "REQUIRED",
         "reason": "test declares this bar silent"}
        for bar in rests
    ]
    context = {
        "tempo": 120.0,
        "meter": [4, 4],
        "groove": "straight",
        "subdivision": "8th",
        "feel": "straight",
        "energy": 0.5,
        "density": 0.3,
        "phrase_position": "OPEN",
        "previous_context": {"phrase_functions": [], "developed": False},
        "current_context": {"phrase_functions": ["ESTABLISH"],
                            "developed": False},
        "next_context": {"phrase_functions": ["CONTINUE"],
                         "developed": False},
        "key": key,
        "current_chord": chords[0],
        "previous_chord": None,
        "next_chord": chords[1],
        "harmonic_rhythm": "one chord per bar",
        "harmony_confidence": "HIGH",
        "drum_context": {
            "kick_anchor": "BEAT_1",
            "kick_density": "MEDIUM",
            "backbeat": "BEATS_2_4",
            "subdivision": "EIGHTH",
            "groove_feel": "laid-back",
        },
        "required_behavior_by_bar": behaviours,
    }
    if with_grid:
        context["harmonic_grid"] = grid
    return {
        "contract_version": "PERF-NEED-0.1",
        "song_id": "mre05-synthetic",
        "instrument": "bass",
        "target": {
            "section_id": "mre05-synthetic",
            "start_bar": 1,
            "end_bar": n,
            "role": "ROOT_SUPPORT",
        },
        "musical_context": context,
        "arrangement_intent": {
            "role": "ROOT_SUPPORT",
            "function": "sustained harmonic anchor",
            "energy": 0.5,
            "density": 0.3,
            "interaction_requirements": {"drum_relationship": "PARTIAL_LOCK"},
            "drum_relationship": "PARTIAL_LOCK",
            "connection_strategy": "SUSTAIN_THROUGH_CHANGE",
            "articulation_by_event_function": {
                "ANCHOR": "SUSTAINED",
                "SUPPORT": "CONNECTED",
                "TARGET": "SUSTAINED",
                "PASSING": "SHORT",
                "APPROACH": "SHORT",
            },
            "leap_connect": {"enabled": False},
        },
        "identity_requirements": {
            "landmarks": [],
            "required_behaviors": [],
            "structural_requirements": ["state the chord in force"],
            "rhythmic_requirements": ["one sustained root per sounding bar"],
        },
        "library_policy": {"allow_hybrid": False},
        "similarity_policy": {"target": "arrangement"},
        "generation_policy": {"seed": 7, "variation": 0.0,
                              "humanization": "NONE"},
    }


def resolve(need):
    intent = bs.BassSpecialist().resolve(need).to_dict()
    if intent["status"] != "UNRESOLVED":
        intent["bar_range"] = [need["target"]["start_bar"],
                               need["target"]["end_bar"]]
        intent["musical_solution"]["_bar_range"] = intent["bar_range"]
    return intent


def realize(need):
    intent = resolve(need)
    return intent, bp.realize(intent, seed=7)


class TestGridValidation(unittest.TestCase):
    def test_well_formed_grid_is_accepted(self):
        self.assertEqual(bs.validate_need(make_need()), [])

    def test_unreadable_chord_is_rejected(self):
        need = make_need()
        need["musical_context"]["harmonic_grid"][1]["chord"] = "Hxyz"
        issues = bs.validate_need(need)
        self.assertTrue(any("harmonic_grid" in issue for issue in issues), issues)

    def test_duplicate_bar_is_rejected(self):
        need = make_need()
        need["musical_context"]["harmonic_grid"][1]["bar"] = 1
        issues = bs.validate_need(need)
        self.assertTrue(any("more than once" in issue for issue in issues), issues)

    def test_out_of_range_bar_is_rejected(self):
        need = make_need()
        need["musical_context"]["harmonic_grid"][1]["bar"] = 99
        issues = bs.validate_need(need)
        self.assertTrue(any("outside the target range" in issue
                            for issue in issues), issues)

    def test_unknown_confidence_vocabulary_is_rejected(self):
        need = make_need()
        need["musical_context"]["harmonic_grid"][0]["confidence"] = "SORT_OF"
        issues = bs.validate_need(need)
        self.assertTrue(any("confidence" in issue for issue in issues), issues)


class TestPlanCarriesTheChart(unittest.TestCase):
    def test_every_planned_bar_names_its_chord(self):
        need = make_need(chords=("C", "F", "G", "Am"), rests=())
        intent = resolve(need)
        plan = intent["musical_solution"]["phrase_plan"]
        chords = {entry["bar"]: entry["harmonic"]["chord"]
                  for entry in plan["bars"]}
        self.assertEqual(chords, {1: "C", 2: "F", 3: "G", 4: "Am"})

    def test_next_chord_comes_from_the_next_bar_not_the_phrase(self):
        need = make_need(chords=("C", "F", "G", "Am"), rests=())
        plan = resolve(need)["musical_solution"]["phrase_plan"]
        by_bar = {entry["bar"]: entry for entry in plan["bars"]}
        self.assertEqual(by_bar[1]["harmonic"]["next_chord"], "F")
        self.assertEqual(by_bar[2]["harmonic"]["next_chord"], "G")
        self.assertEqual(by_bar[3]["harmonic"]["next_chord"], "Am")

    def test_declared_key_reaches_the_intent_unchanged(self):
        need = make_need(chords=("Am", "D", "Am", "G"), key="D major",
                         rests=())
        intent = resolve(need)
        self.assertEqual(intent["harmonic_context"]["key"], "D major")

    def test_legacy_need_carries_no_per_bar_harmonic(self):
        need = make_need(with_grid=False)
        intent = resolve(need)
        for entry in intent["musical_solution"]["phrase_plan"]["bars"]:
            self.assertNotIn("harmonic", entry)


class TestPerBarRealization(unittest.TestCase):
    def test_each_sounding_bar_plays_its_own_chord_root(self):
        need = make_need(chords=("C", "F", "G", "Am"), rests=(4,))
        intent, result = realize(need)
        self.assertEqual(result["status"], "READY", result["validation"])
        for bar, chord in ((1, "C"), (2, "F"), (3, "G")):
            rows = [event for event in result["events"]
                    if event["bar"] == bar]
            self.assertEqual(len(rows), 1, (bar, rows))
            self.assertEqual(rows[0]["harmonic_context"]["chord"], chord)
            self.assertIn(rows[0]["pitch"]["pitch_class"],
                          bp.parse_chord(chord)["chord_tones"])

    def test_certified_bar_uses_root_only(self):
        # Bar 2 is declared LOW confidence while the phrase is HIGH. Confidence
        # never recovers per bar: the uncertain bar must not be ornamented.
        need = make_need(chords=("C", "F", "G", "Am"), rests=(4,),
                         confidences=("HIGH", "LOW", "HIGH", "HIGH"))
        intent, result = realize(need)
        rows = [event for event in result["events"] if event["bar"] == 2]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["pitch"]["pitch_class"],
                         bp.parse_chord("F")["root"])
        self.assertEqual(rows[0]["event_role"], "ANCHOR")

    def test_declared_key_is_recorded_on_every_event(self):
        need = make_need(chords=("Am", "D", "Am", "G"), key="D major",
                         rests=(4,))
        intent, result = realize(need)
        for event in result["events"]:
            self.assertEqual(event["harmonic_context"]["key"], "D major")

    def test_legacy_intent_still_uses_the_whole_phrase_chord(self):
        need = make_need(with_grid=False)
        intent, result = realize(need)
        global_symbol = bp._harmonic_context(intent)["current_chord"]
        for event in result["events"]:
            if event["bar"] != need["target"]["end_bar"]:
                self.assertEqual(event["harmonic_context"]["chord"],
                                 global_symbol)


class TestDeclaredWithdrawal(unittest.TestCase):
    def test_release_bar_is_silent_and_still_gates_ready(self):
        need = make_need(chords=("C", "F", "G", "Am"), rests=(3,))
        intent, result = realize(need)
        self.assertFalse([event for event in result["events"]
                          if event["bar"] == 3])
        finding = next(item for item in result["phrase_realization"]["bars"]
                       if item["bar"] == 3)
        self.assertTrue(finding["ok"], finding)
        self.assertTrue(finding["declared_withdrawal"], finding)
        self.assertTrue(result["validation"]["gates"]
                        ["MUSICAL_DURATION_COHERENT"])
        self.assertEqual(result["status"], "READY", result["validation"])

    def test_release_with_density_is_not_a_withdrawal(self):
        # The mission forbids assuming RELEASE == silence. A planned bar that
        # still carries a subdivision and a density is not withdrawn.
        self.assertFalse(bp._declared_withdrawal(
            {"rhythmic_behavior": "SUSTAIN", "subdivision": "EIGHTH",
             "attack_density": 0.25}))
        self.assertTrue(bp._declared_withdrawal(
            {"rhythmic_behavior": "SUSTAIN", "subdivision": "NONE",
             "attack_density": 0.0}))

    def test_absent_entry_is_never_a_withdrawal(self):
        self.assertFalse(bp._declared_withdrawal(None))
        self.assertFalse(bp._declared_withdrawal({}))


class TestHarmonyGate(unittest.TestCase):
    def test_gate_rejects_a_bar_sounding_the_wrong_chord(self):
        need = make_need(chords=("C", "F", "G", "Am"), rests=(4,))
        intent, result = realize(need)
        self.assertEqual(result["status"], "READY")
        harmony = bp._harmonic_context(intent)
        events = copy.deepcopy(result["events"])
        bar_two = next(event for event in events if event["bar"] == 2)
        bar_two["harmonic_context"]["chord"] = "C"
        self.assertFalse(bp._harmonic_consistency(intent, events, harmony))

    def test_gate_rejects_a_non_chord_tone(self):
        need = make_need(chords=("C", "F", "G", "Am"), rests=(4,))
        intent, result = realize(need)
        harmony = bp._harmonic_context(intent)
        events = copy.deepcopy(result["events"])
        bar_one = next(event for event in events if event["bar"] == 1)
        bar_one["pitch"]["pitch_class"] = (bar_one["pitch"]["pitch_class"] + 1) % 12
        self.assertFalse(bp._harmonic_consistency(intent, events, harmony))

    def test_gate_accepts_the_realized_line(self):
        need = make_need(chords=("C", "F", "G", "Am"), rests=(4,))
        intent, result = realize(need)
        self.assertTrue(bp._harmonic_consistency(
            intent, result["events"], bp._harmonic_context(intent)))


class TestDeterminism(unittest.TestCase):
    def test_two_runs_are_identical(self):
        need = make_need(chords=("C", "F", "G", "Am"), rests=(4,))
        first = bp.realize(resolve(need), seed=7)
        second = bp.realize(resolve(need), seed=7)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
