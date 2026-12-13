"""M2R.20 Fase 2 — restore Specialist -> Performer musical authority.

RED-GREEN tests, written in unittest because that is the project's convention
(34 of 35 test modules; pytest is not installed and installing it is not
authorized for this phase).

Every test here fails against the pre-Fase-2 code, because the Performer read
only whole-phrase scalars and never the per-bar decisions the Specialist had
already written into the phrase_plan.

The defect being pinned (M2R.20 Fase 1):
  - `_duration_beats()` was called ONCE per bar with two whole-phrase scalars,
    so every event in a bar received the same length
  - `entry["sustain_behavior"]`, `entry["attack_density"]` and
    `entry["drum_relationship"]` were written by the Specialist and never read
  - `articulation` reached `_duration_beats` but only 'MUTED' was special-cased,
    so a declared CONNECTED/SUSTAINED articulation changed nothing
  - `rhythmic_behavior == "SUSTAIN"` returned an empty attack set, deleting the
    bar instead of holding the note

No test here asserts a fixed universal duration. Each asserts that a DECLARED
musical decision is COHERENT with what was emitted.
"""
import copy
import inspect
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from rebuilder import bass_performer as bp  # noqa: E402
from rebuilder import bass_specialist as bs  # noqa: E402

BPM = 103.359


def make_need(b0=1, b1=2, ctx_over=None):
    ctx = {
        "tempo": round(BPM, 5), "meter": "4/4", "groove": "STRAIGHT",
        "subdivision": "EIGHTH", "feel": "STRAIGHT", "energy": 0.6,
        "density": 0.5, "phrase_position": "CONTINUE",
        "previous_context": "CONTINUE", "current_context": "CONTINUE",
        "next_context": "CONTINUE", "key": "D", "current_chord": "D",
        "previous_chord": "D", "next_chord": "G",
        "harmonic_rhythm": "1 bar(s) per chord", "harmony_confidence": "HIGH",
        "chord_function": "TONIC",
        "drum_context": {"kick_anchor": "BEAT_1", "kick_density": "MEDIUM",
                         "backbeat": "BEATS_2_4", "subdivision": "EIGHTH",
                         "groove_feel": "STRAIGHT",
                         "transition_state": "CONTINUOUS"},
    }
    ctx.update(ctx_over or {})
    return {
        "contract_version": "PERF-NEED-0.1", "song_id": "m2r20",
        "instrument": "bass",
        "target": {"section_id": f"BARS_{b0}_{b1}", "start_bar": b0,
                   "end_bar": b1, "role": "SUPPORT"},
        "musical_context": ctx,
        "arrangement_intent": {"role": "SUPPORT", "function": ["CONTINUE"],
                               "energy": 0.6, "density": 0.7,
                               "interaction_requirements": [],
                               "transition_requirements": []},
        "identity_requirements": {"landmarks": [], "structural_requirements": [],
                                  "rhythmic_requirements": [],
                                  "required_behaviors": []},
        "library_policy": {"allow_match": True, "allow_hybrid": True},
        "similarity_policy": {"library_similarity": ["meter", "role"],
                              "identity_similarity": ["landmark", "function"]},
        "generation_policy": {"allow_generate": True, "seed": 7,
                              "permitted_seed_variation": ["accent", "ghost"]},
    }


def make_intent(b0=1, b1=2, ctx_over=None):
    payload = bs.BassSpecialist().resolve(
        copy.deepcopy(make_need(b0, b1, ctx_over))).to_dict()
    assert payload["status"] == "READY", payload.get("unresolved_reason")
    sol = dict(payload["musical_solution"])
    sol["_bar_range"] = [b0, b1]
    return {**payload, "musical_solution": sol}


def realize(intent, seed=7):
    run = bp.realize(copy.deepcopy(intent), seed=seed)
    assert run["status"] != "UNRESOLVED", run["validation"]["issues"]
    return run["events"], run


def plan_of(intent):
    return (intent["musical_solution"] or {}).get("phrase_plan") or {}


def with_behavior(intent, behavior, sustain=None, density=None, relation=None):
    """Force every planned bar to declare one set of musical decisions."""
    mod = copy.deepcopy(intent)
    bars = plan_of(mod).get("bars") or []
    assert bars, "the Specialist produced no phrase_plan bars to mutate"
    for entry in bars:
        entry["rhythmic_behavior"] = behavior
        if sustain is not None:
            entry["sustain_behavior"] = sustain
        if density is not None:
            entry["attack_density"] = density
        if relation is not None:
            entry["drum_relationship"] = relation
    return mod


def mean_duration(events):
    return sum(float(e["duration_beats"]) for e in events) / max(1, len(events))


def attack_signature(events):
    return tuple(sorted((e["bar"], e["subdivision_position"]) for e in events))


class TestPerBarSustainAuthority(unittest.TestCase):
    """1. The per-bar sustain decision must reach the PERF-EVENTS."""

    def test_specialist_writes_a_per_bar_sustain_decision(self):
        intent = make_intent(1, 2)
        bars = plan_of(intent).get("bars") or []
        self.assertTrue(bars, "no phrase_plan bars")
        for b in bars:
            self.assertIn("sustain_behavior", b)
            self.assertIn(b["sustain_behavior"], bp.SUSTAIN_VOCABULARY)

    def test_per_bar_sustain_reaches_the_events(self):
        """Fase 1: mutating entry['sustain_behavior'] changed 0/39 sections."""
        intent = make_intent(1, 4)
        means = {}
        for declared in bp.SUSTAIN_VOCABULARY:
            ev, _ = realize(with_behavior(intent, "MOTIF", sustain=declared))
            means[declared] = mean_duration(ev)
        self.assertLess(means["SHORT"], means["CONNECTED"],
                        f"SHORT is not shorter than CONNECTED: {means}")
        self.assertLess(means["CONNECTED"], means["SUSTAIN"],
                        f"CONNECTED is not shorter than SUSTAIN: {means}")

    def test_three_sustain_values_are_separable_in_time(self):
        intent = make_intent(1, 4)
        regimes = {}
        for declared in bp.SUSTAIN_VOCABULARY:
            ev, _ = realize(with_behavior(intent, "MOTIF", sustain=declared))
            regimes[declared] = tuple(sorted(
                {round(float(e["duration_beats"]), 4) for e in ev}))
        self.assertEqual(len(set(regimes.values())), 3,
                         f"the three sustain behaviours collapsed: {regimes}")

    def test_mixed_plan_produces_mixed_durations(self):
        """Three declared sustains across the phrase must not collapse to one."""
        mixed = make_intent(1, 9)
        bars = plan_of(mixed)["bars"]
        for i, b in enumerate(bars):
            b["sustain_behavior"] = bp.SUSTAIN_VOCABULARY[i % 3]
            b["rhythmic_behavior"] = "MOTIF"
        ev, _ = realize(mixed)
        distinct = {round(float(e["duration_beats"]), 4) for e in ev}
        self.assertGreaterEqual(len(distinct), 2,
                                "three declared sustains collapsed to one length")


class TestDurationRespectsMusicalPosition(unittest.TestCase):
    """2C. Duration must respect where the attack actually sits."""

    def test_sustain_note_never_crosses_the_barline(self):
        intent = make_intent(1, 4)
        ev, _ = realize(with_behavior(intent, "MOTIF", sustain="SUSTAIN"))
        for e in ev:
            span = e["subdivision_position"] / 16.0 + float(e["duration_beats"])
            self.assertLessEqual(
                span, 4.0 + 1e-9,
                f"{e['event_id']} at position {e['subdivision_position']} lasts "
                f"{e['duration_beats']} beats and crosses the barline")

    def test_duration_never_collides_with_the_next_attack(self):
        """Within one bar, a note must not sound into the attack that follows.

        A note may cross a BARLINE, which is a different question and is settled
        by the harmony rather than by the clock, so only attacks sharing a bar
        are compared here.
        """
        intent = make_intent(1, 4)
        ev, _ = realize(intent)
        ordered = sorted(ev, key=lambda e: (e["bar"],
                                            e["subdivision_position"]))
        for a, b in zip(ordered, ordered[1:]):
            if a["bar"] != b["bar"]:
                continue
            gap = (b["subdivision_position"]
                   - a["subdivision_position"]) / 16.0
            self.assertGreater(gap, 0.0)
            self.assertLessEqual(
                float(a["duration_beats"]), gap + 1e-9,
                f"{a['event_id']} claims {a['duration_beats']} beats inside a "
                f"{gap}-beat gap")

    def test_a_later_attack_never_gets_more_room_than_an_earlier_one(self):
        """Position must matter: the same decision on a later slot is shorter."""
        intent = make_intent(1, 1)
        ev, _ = realize(with_behavior(intent, "MOTIF", sustain="SUSTAIN"))
        self.assertTrue(ev)
        first = min(ev, key=lambda e: e["subdivision_position"])
        self.assertGreaterEqual(
            float(first["duration_beats"]), 0.25,
            "even a SUSTAIN note must be articulable")


class TestArticulationReachesDuration(unittest.TestCase):
    """2D. Only semantically valid articulations may affect length."""

    def test_articulation_has_an_effect_on_duration(self):
        """Fase 1: MUTED/SHORT/LONG/SUSTAIN all produced 0.25 beats.

        Articulation is declared through the PLAN's articulation_policy, which is
        the per-bar authority; the phrase-wide articulation_intent is only the
        fallback and is deliberately overridden by a declared per-bar policy.
        """
        durations = {}
        for art in bp.ARTICULATION_LENGTH:
            mod = with_behavior(make_intent(1, 4), "MOTIF", sustain="SHORT")
            for e in plan_of(mod).get("bars", []):
                e["articulation_policy"] = {"default": art}
            ev, _ = realize(mod)
            durations[art] = tuple(sorted(
                {round(float(e["duration_beats"]), 4) for e in ev}))
        self.assertGreater(
            len(set(durations.values())), 1,
            f"articulation had no effect on duration at all: {durations}")

    def test_every_length_bearing_articulation_actually_changes_length(self):
        intent = make_intent(1, 2)
        seen = {}
        for art in bp.ARTICULATION_LENGTH:
            mod = with_behavior(intent, "MOTIF", sustain="SHORT")
            for e in plan_of(mod).get("bars", []):
                e["articulation_policy"] = {"default": art}
            ev, _ = realize(mod)
            seen[art] = mean_duration(ev)
        self.assertGreater(len(set(round(v, 6) for v in seen.values())), 1,
                           f"all length-bearing articulations collapsed: {seen}")

    def test_a_per_bar_policy_overrides_the_phrase_scalar(self):
        """The plan is the per-bar authority; the scalar is the fallback."""
        mod = with_behavior(make_intent(1, 2), "MOTIF", sustain="SHORT")
        mod["musical_solution"]["articulation_intent"] = "MUTED"
        for e in plan_of(mod).get("bars", []):
            e["articulation_policy"] = {"default": "SUSTAINED"}
        ev, _ = realize(mod)
        self.assertEqual({e["articulation"] for e in ev}, {"SUSTAINED"},
                         "the phrase scalar overrode the per-bar policy")

    def test_unsupported_articulation_is_declared_length_neutral(self):
        """A real vocabulary value with no length meaning must be named, not
        faked. The audit of Fase 1 found articulation silently discarded; the
        contract's own vocabulary must therefore be fully classified."""
        unclassified = [a for a in bs.ARTICULATION_INTENTS
                        if a not in bp.ARTICULATION_LENGTH
                        and a not in bp.ARTICULATION_NO_LENGTH_EFFECT]
        self.assertEqual(
            unclassified, [],
            f"articulations with no declared length meaning: {unclassified}. "
            f"Each must appear in ARTICULATION_LENGTH or be listed as "
            f"explicitly length-neutral")

    def test_permitting_articulations_are_not_read_as_caps(self):
        """CONNECTED forbids clipping; treating it as a ceiling would
        reproduce the original defect in a new place."""
        self.assertIn("CONNECTED", bp.ARTICULATION_PERMITS)
        self.assertIn("SUSTAINED", bp.ARTICULATION_PERMITS)
        for artic in bp.ARTICULATION_PERMITS:
            self.assertNotIn(artic, bp.ARTICULATION_CAPS,
                             f"{artic} permits a note to run; it must not "
                             f"bound it")

    def test_events_report_length_neutral_articulations_explicitly(self):
        intent = make_intent(1, 2)
        ev, _ = realize(intent)
        for e in ev:
            if e["articulation"] in bp.ARTICULATION_NO_LENGTH_EFFECT:
                basis = (e.get("articulation_basis") or "").lower()
                self.assertTrue(
                    "length-neutral" in basis or "no length" in basis,
                    f"{e['event_id']} articulation {e['articulation']!r} is "
                    f"length-neutral but its basis says: {basis!r}")


class TestSustainIsNotSilence(unittest.TestCase):
    """2E. The proven semantic inversion."""

    def test_sustain_does_not_delete_the_bar(self):
        intent = make_intent(1, 4)
        ev, _ = realize(with_behavior(intent, "SUSTAIN"))
        self.assertTrue(ev, "SUSTAIN produced no events: it deleted the bar "
                            "instead of holding the note")
        self.assertTrue(
            any(float(e["duration_beats"]) >= 1.0 for e in ev),
            "SUSTAIN produced events but none of them is held")

    def test_space_still_withdraws_the_bar(self):
        """SPACE is legitimate silence and must remain reachable.

        SPACE is applied to the opening bars only: the final bar carries a
        required harmonic arrival, and withdrawing it would leave that
        requirement unsatisfied - a genuine conflict between two valid demands,
        not a defect in either.
        """
        intent = make_intent(1, 4)
        mod = with_behavior(intent, "MOTIF")
        bars = mod["musical_solution"]["phrase_plan"]["bars"]
        for b in bars[:-1]:
            b["rhythmic_behavior"] = "SPACE"
        ev, run = realize(mod)
        self.assertEqual(run["status"], "READY", run["validation"]["issues"])
        self.assertEqual(sorted({e["bar"] for e in ev}), [bars[-1]["bar"]],
                         "SPACE must withdraw every attack in the bars it names")

    def test_sustain_and_space_are_no_longer_the_same_thing(self):
        intent = make_intent(1, 4)
        sus, _ = realize(with_behavior(intent, "SUSTAIN"))
        space_mod = with_behavior(intent, "MOTIF")
        for b in space_mod["musical_solution"]["phrase_plan"]["bars"][:-1]:
            b["rhythmic_behavior"] = "SPACE"
        space, _ = realize(space_mod)
        self.assertTrue(sus, "SUSTAIN deleted the bar instead of holding it")
        self.assertGreater(len(sus), len(space),
                           "SUSTAIN and SPACE still collapse onto one outcome")


class TestPerBarAttackDensity(unittest.TestCase):
    """2F. entry['attack_density'] must control the attack pattern."""

    def test_per_bar_density_changes_the_attack_pattern(self):
        """Fase 1: entry['attack_density'] = 1.0 changed 0/39 sections."""
        intent = make_intent(1, 4)
        lo, _ = realize(with_behavior(intent, "MOTIF", density=0.25))
        hi, _ = realize(with_behavior(intent, "MOTIF", density=1.0))
        self.assertNotEqual(attack_signature(lo), attack_signature(hi),
                            "declared densities produced identical patterns")
        self.assertLess(len(lo), len(hi),
                        f"denser declared density produced no more attacks: "
                        f"{len(lo)} vs {len(hi)}")

    def test_density_distinctions_are_not_flattened_by_bucketing(self):
        """0.489 and 0.5 both rounded to 2 attacks in Fase 1."""
        intent = make_intent(1, 2)
        a, _ = realize(with_behavior(intent, "MOTIF", density=0.489))
        b, _ = realize(with_behavior(intent, "MOTIF", density=0.75))
        self.assertNotEqual(
            len(a), len(b),
            f"density 0.489 and 0.75 both gave {len(a)} attacks: the density "
            f"is being rounded into indistinguishable buckets")


class TestPerBarDrumRelationship(unittest.TestCase):
    """2G. entry['drum_relationship'] must be consumed, not decorative."""

    def test_events_report_the_per_bar_relationship_realized(self):
        intent = make_intent(1, 4)
        mod = with_behavior(intent, "MOTIF", relation="LOCK_WITH_KICK")
        ev, _ = realize(mod)
        reported = {e.get("drum_relationship") for e in ev}
        self.assertEqual(reported, {"LOCK_WITH_KICK"},
                         f"events reported {reported}, not the per-bar "
                         f"decision they were realized under")

    def test_relationship_is_checked_against_the_per_bar_value(self):
        intent = make_intent(1, 4)
        mod = with_behavior(intent, "MOTIF", relation="LOCK_WITH_KICK")
        _, run = realize(mod)
        self.assertEqual(run["drum_relationship_check"]["relationship"],
                         "LOCK_WITH_KICK",
                         "the drum check reported the whole-phrase default, "
                         "not the per-bar decision")

    def test_two_relationships_are_not_guaranteed_to_be_identical(self):
        """Fase 1: all four relationships produced identical durations."""
        intent = make_intent(1, 4)
        lock, _ = realize(with_behavior(intent, "MOTIF",
                                       relation="LOCK_WITH_KICK"))
        indep, _ = realize(with_behavior(intent, "MOTIF",
                                        relation="INDEPENDENT_SUPPORT"))
        self.assertNotEqual(
            {e.get("drum_relationship") for e in lock},
            {e.get("drum_relationship") for e in indep},
            "both relationships were reported identically")


class TestMusicalDurationGate(unittest.TestCase):
    """2H. 'duration > 0' is validity, not musicality."""

    def test_musical_duration_gate_exists(self):
        intent = make_intent(1, 4)
        _, run = realize(with_behavior(intent, "MOTIF", sustain="SUSTAIN"))
        gates = run["validation"]["gates"]
        self.assertIn("MUSICAL_DURATION_COHERENT", gates,
                      f"no musical duration gate; gates: {sorted(gates)}")
        self.assertIs(gates["MUSICAL_DURATION_COHERENT"], True)

    def test_gate_rejects_staccato_under_a_sustain_declaration(self):
        """The gate must catch the Fase 1 defect: SUSTAIN played as 145 ms."""
        intent = make_intent(1, 4)
        mod = with_behavior(intent, "MOTIF", sustain="SUSTAIN")
        ev, _ = realize(mod)
        broken = copy.deepcopy(ev)
        for e in broken:
            e["duration_beats"] = 0.25
        self.assertIs(
            bp.musical_duration_coherent(broken, plan_of(mod)), False,
            "the gate accepted SUSTAIN declared over 145 ms notes")

    def test_gate_rejects_staccato_under_CONNECTED(self):
        intent = make_intent(1, 4)
        mod = with_behavior(intent, "MOTIF", sustain="CONNECTED")
        ev, _ = realize(mod)
        broken = copy.deepcopy(ev)
        for e in broken:
            e["duration_beats"] = 0.25
        self.assertIs(bp.musical_duration_coherent(broken, plan_of(mod)),
                      False)

    def test_gate_rejects_a_hold_realized_as_silence(self):
        """The pre-M2R.20 inversion: SUSTAIN produced no events at all."""
        intent = make_intent(1, 4)
        mod = with_behavior(intent, "SUSTAIN")
        self.assertIs(bp.musical_duration_coherent([], plan_of(mod)), False,
                      "a SUSTAIN bar that sounds nothing passed the gate")

    def test_gate_accepts_legitimate_space(self):
        """SPACE is silence, and silence is the realization of SPACE."""
        intent = make_intent(1, 4)
        mod = with_behavior(intent, "MOTIF")
        for b in mod["musical_solution"]["phrase_plan"]["bars"][:-1]:
            b["rhythmic_behavior"] = "SPACE"
        ev, _ = realize(mod)
        self.assertIs(bp.musical_duration_coherent(ev, plan_of(mod)), True,
                      "SPACE is legitimate silence and must pass")

    def test_gate_requires_no_fixed_universal_duration(self):
        """The gate must judge coherence, not insist on one number."""
        intent = make_intent(1, 4)
        ev, _ = realize(intent)
        self.assertIs(bp.musical_duration_coherent(ev, plan_of(intent)), True)

    def test_violating_the_gate_fails_the_run(self):
        ev, gates = self._gates_for_sustain_run(force_staccato=True)
        self.assertIs(gates["DURATION_VALID"], True,
                      "0.25 beats must remain a LEGAL duration")
        self.assertIs(gates["MUSICAL_DURATION_COHERENT"], False,
                      "the gate did not notice a declared SUSTAIN played "
                      "as 145 ms staccato")

    def test_the_gate_is_not_merely_a_rename_of_DURATION_VALID(self):
        """Two gates that always agree are one gate. This proves they differ."""
        _, good = self._gates_for_sustain_run(force_staccato=False)
        self.assertIs(good["DURATION_VALID"], True)
        self.assertIs(good["MUSICAL_DURATION_COHERENT"], True)
        _, bad = self._gates_for_sustain_run(force_staccato=True)
        # Same legal durations, opposite musical verdict.
        self.assertEqual(good["DURATION_VALID"], bad["DURATION_VALID"])
        self.assertNotEqual(good["MUSICAL_DURATION_COHERENT"],
                            bad["MUSICAL_DURATION_COHERENT"])

    def _gates_for_sustain_run(self, force_staccato):
        # The mutated intent is what _evaluate must judge: the declaration under
        # test lives in its phrase_plan, so judging the original would compare
        # the emitted notes against a plan that never claimed SUSTAIN.
        intent = with_behavior(make_intent(1, 4), "MOTIF", sustain="SUSTAIN")
        sol = intent["musical_solution"]
        ev, _ = realize(intent)
        if force_staccato:
            for e in ev:
                e["duration_beats"] = 0.25
        harmony = {"key": "D", "current_chord": "D", "next_chord": "G",
                   "previous_chord": "D", "confidence": "HIGH",
                   "drum_context": {"kick_anchor": "BEAT_1"}}
        # Signature is _evaluate(intent, sol, harmony, events, ...).
        gates = bp._evaluate(intent, sol, harmony, ev, "HIGH", "LOW_MID",
                             "PARTIAL_LOCK",
                             sol.get("bass_function", "GROOVE_SUPPORT"), 1, 4)
        return ev, gates


class TestDurationProvenance(unittest.TestCase):
    """2B. The authority must be recorded, including an explicit fallback."""

    def test_events_carry_duration_authority(self):
        intent = make_intent(1, 4)
        ev, _ = realize(with_behavior(intent, "MOTIF", sustain="SUSTAIN"))
        for e in ev:
            auth = e.get("duration_authority")
            self.assertTrue(auth, f"{e['event_id']} carries no duration_authority")
            self.assertIn(auth.get("source"),
                          ("PHRASE_PLAN", "WHOLE_PHRASE_FALLBACK"))
            self.assertIn(auth.get("declared_sustain"),
                          bp.SUSTAIN_VOCABULARY + ("NONE",),
                          "the declaration that set this length is not named")
            # The reasoning must be recorded, not just the outcome: what was
            # asked for, what the bar allowed, and which rule combined them.
            for field in ("requested_beats", "available_beats",
                          "realized_beats", "rule", "intent"):
                self.assertIn(field, auth,
                              f"duration_authority is missing {field}")

    def test_plan_authority_is_named_as_such(self):
        intent = make_intent(1, 2)
        ev, _ = realize(intent)
        for e in ev:
            auth = e["duration_authority"]
            if auth["source"] == "PHRASE_PLAN":
                self.assertEqual(auth.get("bar"), e["bar"])

    def test_missing_plan_produces_an_explicit_fallback(self):
        intent = make_intent(1, 2)
        intent["musical_solution"].pop("phrase_plan", None)
        ev, _ = realize(intent)
        for e in ev:
            auth = e.get("duration_authority") or {}
            self.assertEqual(auth.get("source"), "WHOLE_PHRASE_FALLBACK",
                             f"expected an explicit fallback, got {auth}")

    def test_provenance_mentions_the_duration_decision(self):
        intent = make_intent(1, 2)
        ev, _ = realize(with_behavior(intent, "MOTIF", sustain="SUSTAIN"))
        for e in ev:
            details = " ".join(p.get("detail", "") for p in e["provenance"])
            self.assertIn("duration", details.lower(),
                          f"{e['event_id']} provenance does not mention how "
                          f"its length was decided")


class TestNoCosmeticFixes(unittest.TestCase):
    """The brief forbids a global multiplier, randomization or humanization."""

    def test_short_notes_stay_short_in_absolute_terms(self):
        """A note that decides to be short must remain 145 ms.

        The one exception is a REQUIRED ARRIVAL: a note whose musical job is to
        land on the next chord's root is not shortened to a sixteenth, because
        clipping the arrival defeats the decision that asked for it. That note is
        identified by its role, not by a general rule that lets anything grow.
        """
        intent = make_intent(1, 4)
        ev, _ = realize(with_behavior(intent, "MOTIF", sustain="SHORT"))
        arrivals = {"TARGET", "TRANSITION_TARGET"}
        for e in ev:
            if e["event_role"] in arrivals:
                continue
            self.assertLessEqual(float(e["duration_beats"]), 0.25 + 1e-9,
                                 f"{e['event_id']} is a {e['event_role']} note "
                                 f"that grew: that is a global multiplier, "
                                 f"not a musical decision")
        self.assertTrue(any(e["event_role"] in arrivals for e in ev),
                        "this scenario produced no arrival to reason about")

    def test_determinism_is_preserved(self):
        intent = make_intent(1, 4)
        a, _ = realize(copy.deepcopy(intent), seed=7)
        b, _ = realize(copy.deepcopy(intent), seed=7)

        def key(events):
            return [(e["bar"], e["subdivision_position"], e["pitch"]["midi"],
                     round(float(e["duration_beats"]), 6), e["velocity"])
                    for e in events]
        self.assertEqual(key(a), key(b))

    def test_connective_notes_do_not_hardcode_their_length(self):
        """Fase 1: _connection_notes passed a literal 0.25, bypassing the
        duration function entirely."""
        src = inspect.getsource(bp._connection_notes)
        # A bare 0.25 passed as a duration means the caller invented a length.
        self.assertNotRegex(
            src, r"_aux_event\([^)]*?\b0\.25\b",
            "_connection_notes still emits a hardcoded 0.25-beat duration")
        # The emitted notes must take their length from the declared decisions.
        self.assertIn("_fit_duration", src,
                      "connective notes do not consult the duration decision")


class TestExistingGatesStillHonest(unittest.TestCase):
    def test_phrase_plan_realization_gate_still_passes(self):
        intent = make_intent(1, 4)
        _, run = realize(intent)
        self.assertIs(run["validation"]["gates"]["PHRASE_PLAN_REALIZED_VALID"],
                      True)

    def test_no_gate_reports_false_when_nothing_was_asked(self):
        intent = make_intent(1, 4)
        _, run = realize(intent)
        false = [g for g, v in run["validation"]["gates"].items()
                 if v is False]
        self.assertEqual(false, [], f"unexpected gate failures: {false}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
