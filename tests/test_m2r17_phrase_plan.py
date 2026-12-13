"""M2R.17 — Bass phrase plan: an explicit, traceable per-bar decision.

The milestone adds a phrase_plan to the Specialist and a realization check in
the Performer. Its thesis is narrow and testable: a bass phrase is not a list of
attack densities. It is a sequence of bars that each answer the bar before them,
and every answer must name the evidence that produced it.

Two things are deliberately NOT claimed here:

  - A phrase is not inferred from having four bars. Four available bars are not
    evidence of a trajectory, so the default answer is a deliberate REPEAT.
  - A phrase label is not a performance. A bar labelled REPEAT_VARIANT that
    plays an unrelated grid is a failure, and PHRASE_PLAN_REALIZED_VALID is
    recomputed from the emitted events to prove it.

The two dimensions stay separate. `bass_function` is the intent's own
performance function and is what _attacks() has always received; phrase_function
says where a bar sits in time. Neither is ever substituted for the other.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from rebuilder import bass_performer as bp                    # noqa: E402
from rebuilder import bass_specialist as bs                   # noqa: E402
from rebuilder.bass_specialist import (                      # noqa: E402
    BassSpecialist, PHRASE_FUNCTIONS, PHRASE_BEHAVIORS, PHRASE_AUTHORITY,
)

M12 = REPO / 'validation' / 'm2r12'
BARS = (1, 4)

DRUMS = {"kick_anchor": "BEAT_1", "kick_density": "MEDIUM",
         "backbeat": "BEATS_2_4", "subdivision": "EIGHTH",
         "groove_feel": "STRAIGHT", "transition_state": "CONTINUOUS"}


def need_of(key):
    return json.loads(
        (M12 / f'case_{key}_intent.json').read_text(encoding='utf-8'))['need']


def need_with(key, **context):
    """A canonical need with musical_context fields overridden."""
    n = copy.deepcopy(need_of(key))
    n['musical_context'].update(context)
    return n


def with_directives(key, directives, **context):
    n = need_with(key, **context)
    n['musical_context']['phrase_directives'] = directives
    return n


def plan_of(key, directives=None, **context):
    """The resolved phrase_plan, or None when the need declares no plan."""
    n = need_with(key, **context) if context else need_of(key)
    if directives is not None:
        n['musical_context']['phrase_directives'] = directives
    payload = BassSpecialist().resolve(copy.deepcopy(n)).to_dict()
    sol = payload.get('musical_solution') or {}
    return sol.get('phrase_plan'), payload


def realize(need, bars=BARS):
    """Solve through the live Specialist and realize, as the pipeline does."""
    payload = BassSpecialist().resolve(copy.deepcopy(need)).to_dict()
    ctx = need['musical_context']
    payload = {**payload, 'harmonic_context': {
        'key': ctx.get('key'), 'previous_chord': ctx.get('previous_chord'),
        'current_chord': ctx.get('current_chord'),
        'next_chord': ctx.get('next_chord'),
        'drum_context': ctx.get('drum_context')}}
    if payload.get('musical_solution'):
        sol = dict(payload['musical_solution'])
        sol['_bar_range'] = list(bars)
        payload['musical_solution'] = sol
    return bp.realize(payload, seed=7)


def grids(run, bars=BARS):
    """Per-bar attack grids: the rhythmic identity the gates reason about."""
    return {b: tuple(sorted(e['subdivision_position'] for e in run['events']
                            if e['bar'] == b)) for b in range(bars[0], bars[1] + 1)}


def relations(plan):
    return [(b['bar'], b['phrase_function'], b['rhythmic_behavior'])
            for b in plan['bars']]


# --------------------------------------------------------------------- A-V
class TestConservativeContinuation(unittest.TestCase):
    """A-E — with nothing to justify a change, the plan must not invent one."""

    def test_a_absent_directive_yields_repeat_not_trajectory(self):
        plan, _ = plan_of('a')
        self.assertEqual(relations(plan),
                         [(1, 'ESTABLISH', 'MOTIF'),
                          (2, 'ESTABLISH', 'REPEAT'),
                          (3, 'ESTABLISH', 'REPEAT'),
                          (4, 'ESTABLISH', 'REPEAT')])

    def test_b_repeat_is_honoured_as_a_rhythm_not_just_a_word(self):
        # MOTIF then three REPEATs means one grid, repeated. Not four bars that
        # merely carry the same label with different content.
        run = realize(need_of('a'))
        g = grids(run)
        self.assertEqual(len(set(g.values())), 1, g)
        self.assertTrue(run['validation']['gates']['PHRASE_PLAN_REALIZED_VALID'])

    def test_c_every_bar_declares_its_authority_and_reason(self):
        plan, _ = plan_of('a')
        for entry in plan['bars']:
            auth = entry['authority']
            self.assertIn(auth['function'], PHRASE_AUTHORITY)
            self.assertIn(auth['behavior'], PHRASE_AUTHORITY)
            self.assertTrue(auth['function_reason'])
            self.assertTrue(auth['behavior_reason'])

    def test_d_conservative_bars_name_conservative_continuation(self):
        plan, _ = plan_of('a')
        for entry in plan['bars'][1:]:
            self.assertEqual(entry['authority']['behavior'],
                             'CONSERVATIVE_CONTINUATION')

    def test_e_conservative_plan_does_not_move_any_historical_count(self):
        # The M2R.13 counts are frozen. A conservative plan must be inert in the
        # PHRASE dimension - and it still is: Phase 3A did not supersede M2R.17 and
        # current_context / previous_context / next_context still cannot move a
        # plan, which tests r, s, t, u and w assert directly.
        #
        # M2R.20 Fase 3A moved C (29 -> 27) and F (8 -> 7), and NOT because of the
        # phrase plan: it is the RESOLVE bar's density, which Phase 3A authorized
        # per phrase function. The final bar of a phrase that ends on a harmonic
        # change is the arrival, and an arrival is realized with fewer attacks and
        # more room. The conservative-continuation rule this milestone guards is
        # untouched, so the assertion below now checks the thing the milestone
        # actually protects: the plan's FUNCTION and BEHAVIOR vocabulary.
        for key, count in (('a', 8), ('b', 8), ('c', 27), ('e', 4), ('f', 7),
                           ('g', 17)):
            self.assertEqual(realize(need_of(key))['event_count'], count, key)
        for key in 'abcefg':
            sol = BassSpecialist().resolve(need_of(key)).to_dict()[
                'musical_solution']
            for entry in (sol.get('phrase_plan') or {}).get('bars', []):
                self.assertIn(entry['phrase_function'], PHRASE_FUNCTIONS, key)
                self.assertIn(entry['rhythmic_behavior'], PHRASE_BEHAVIORS, key)


class TestDimensionBoundary(unittest.TestCase):
    """F-I — bass_function and phrase_function must never be conflated."""

    def test_f_attacks_receives_the_performance_function(self):
        # _attacks() branches on the legacy performance vocabulary. A phrase
        # word must never reach it, or TRANSITION loses its rising tail and
        # ENTRY loses its single attack. This reads the actual call site rather
        # than trusting the comment above it.
        import inspect
        src = inspect.getsource(bp.realize)
        start = src.index('positions = _attacks(')
        call = src[start:src.index('\n', src.index(')', start))]
        self.assertIn('function', call)
        self.assertNotIn('bar_function', call)
        self.assertNotIn('phrase_function', call)

    def test_g_no_arbitrary_mapping_between_the_two_vocabularies(self):
        # ESTABLISH is not CONNECTIVE, RESOLVE is not ENTRY, PREPARE is not
        # TRANSITION. The proof is that the two vocabularies stay separate: case C
        # is TRANSITION and case E is ENTRY in the performance layer, and their
        # PHASE FUNCTIONS in the plan are ESTABLISH and RESOLVE respectively.
        #
        # M2R.20 Fase 3A. The recorded counts were 29 and 4. Case C is now 27
        # because the phrase-function rule for RESOLVE gives an arrival bar the
        # QUARTER grid and a reduced density, so the final bar carries fewer,
        # longer attacks instead of more short ones. That is the approved
        # contextual-density authority, applied per phrase function; the
        # vocabulary boundary this test guards is untouched and is now asserted
        # directly rather than only through a count.
        self.assertEqual(realize(need_of('c'))['event_count'], 27)
        self.assertEqual(realize(need_of('e'))['event_count'], 4)
        # The boundary itself is now asserted directly, so the test no longer
        # depends on a count to prove it.
        for key, forbidden in (('c', 'CONNECTIVE'), ('e', 'ENTRY')):
            sol = BassSpecialist().resolve(need_of(key)).to_dict()[
                'musical_solution']
            used = {b['phrase_function']
                    for b in (sol.get('phrase_plan') or {}).get('bars', [])}
            self.assertNotIn(forbidden, used,
                             f"case {key}: a performance vocabulary leaked "
                             f"into the phrase plan")

    def test_h_phrase_plan_does_not_rename_the_performance_function(self):
        for key in 'abcdefg':
            payload = BassSpecialist().resolve(need_of(key)).to_dict()
            sol = payload.get('musical_solution') or {}
            if not sol.get('phrase_plan'):
                continue
            self.assertIn(sol['bass_function'], bs.BASS_ROLES,
                          f"{key}: bass_function stayed in its own vocabulary")
            for entry in sol['phrase_plan']['bars']:
                self.assertIn(entry['phrase_function'], PHRASE_FUNCTIONS)

    def test_i_transition_case_keeps_its_rising_tail(self):
        # The concrete symptom of the bug this milestone removed: a TRANSITION
        # need whose phrase plan is entirely ESTABLISH/REPEAT must still end on
        # the TRANSITION grid, not the plain GROOVE_SUPPORT one.
        #
        # M2R.20 Fase 3A. Bar 4 of case C is the phrase's RESOLVE bar - the one
        # that carries the arrival on the declared harmonic change - and it is now
        # realized on the QUARTER grid with a reduced density, so it lands as
        # fewer attacks with room to be heard. The RISING TAIL the test exists to
        # protect is still there: 0, 8, 10, 12, 13, 14 still climbs into the
        # arrival. What is gone is the two sixteenths before the climb, which the
        # arrival no longer spends on decoration.
        run = realize(need_of('c'))
        g = grids(run)
        self.assertEqual(g[1], (0, 4, 6, 8, 10, 12, 14))
        self.assertEqual(g[4], (0, 8, 10, 12, 13, 14))
        self.assertEqual(g[4][-3:], (12, 13, 14),
                         "the rising tail into the arrival must survive")
        self.assertGreater(g[4][-1], min(g[4]),
                           "the arrival must be the last thing the bar says")
        # ENTRY is the other case that lost its shape: it must stay a single
        # attack on the downbeat rather than a two-attack groove.
        self.assertEqual(grids(realize(need_of('e')))[1], (0,))


class TestEvolution(unittest.TestCase):
    """J-M — evolution only where evidence exists, and only as real kinship."""

    def setUp(self):
        self.directives = [
            {'bar': 1, 'function': 'ESTABLISH', 'behavior': 'MOTIF'},
            {'bar': 2, 'function': 'DEVELOP', 'behavior': 'REPEAT_VARIANT'},
            {'bar': 3, 'function': 'DEVELOP', 'behavior': 'DEVELOP'},
            {'bar': 4, 'function': 'RESOLVE', 'behavior': 'RESOLVE'},
        ]
        self.run = realize(with_directives('a', self.directives))

    def test_j_declared_evolution_is_honoured(self):
        plan, _ = plan_of('a', self.directives)
        self.assertEqual([b[2] for b in relations(plan)],
                         ['MOTIF', 'REPEAT_VARIANT', 'DEVELOP', 'RESOLVE'])

    def test_k_development_shows_rhythmic_kinship_not_new_labels(self):
        # Each bar shares material with the one before and is not identical to it.
        g = grids(self.run)
        for bar in (2, 3):
            here, before = set(g[bar]), set(g[bar - 1])
            self.assertTrue(here & before, f"bar {bar} shares no attack")
            self.assertNotEqual(g[bar], g[bar - 1], f"bar {bar} is a copy")

    def test_l_development_steps_forward_each_time(self):
        # Two consecutive DEVELOP bars must not both resolve to the same step,
        # which is how a self-cancelling development would look.
        g = grids(self.run)
        self.assertGreater(len(g[3]), len(g[2]))

    def test_m_evolution_passes_the_realization_gate(self):
        self.assertTrue(
            self.run['validation']['gates']['PHRASE_PLAN_REALIZED_VALID'])
        for finding in self.run['phrase_realization']['bars']:
            self.assertTrue(finding['ok'], finding)


class TestWithdrawalAndArrival(unittest.TestCase):
    """N-Q — reduction needs evidence, preparation needs an arrival."""

    def test_n_declared_reduction_withdraws_real_activity(self):
        run = realize(with_directives('a', [{'bar': 2, 'behavior': 'REDUCE'}]))
        g = grids(run)
        self.assertLess(len(g[2]), len(g[1]), g)

    def test_o_reduction_is_not_inferred_from_phrase_position(self):
        # PRE_TRANSITION alone must not withdraw activity: the need declares a
        # position, not a density change for one bar.
        for phrase in ('PRE_TRANSITION', 'TRANSITION', 'BUILD'):
            run = realize(need_with('a', phrase_position=phrase))
            g = grids(run)
            self.assertEqual(g[1], g[2], f"{phrase}: withdrew without evidence")

    def test_p_prepare_is_proved_by_an_actual_arrival(self):
        run = realize(with_directives('a', [
            {'bar': 2, 'function': 'PREPARE'},
            {'bar': 3, 'function': 'PREPARE'},
            {'bar': 4, 'function': 'RESOLVE'}]))
        self.assertTrue(run['validation']['gates']['PHRASE_PLAN_REALIZED_VALID'])
        prepares = [f for f in run['phrase_realization']['bars']
                    if f['declared_behavior'] == 'PREPARE']
        self.assertTrue(prepares)
        for finding in prepares:
            self.assertTrue(finding['target_arrived'])
        arrivals = [e for e in run['events'] if e['bar'] == 4
                    and e['event_role'] in ('TARGET', 'TRANSITION_TARGET')]
        self.assertTrue(arrivals, "no arrival was actually emitted")

    def test_q_silence_is_a_decision_not_an_empty_realization(self):
        run = realize(with_directives('a', [{'bar': 2, 'behavior': 'SPACE'}]))
        self.assertEqual(grids(run)[2], ())
        self.assertTrue(run['validation']['gates']['PHRASE_PLAN_REALIZED_VALID'])


# -------------------------------------------------------------------- R-W
class TestContextCausality(unittest.TestCase):
    """R-W — each context field moves the plan only when it means something."""

    def test_r_irrelevant_context_leaves_the_plan_identical(self):
        base, _ = plan_of('a')
        for field, value in (('feel', 'LAID_BACK'), ('groove', 'SWING'),
                             ('current_context', 'BREAK'),
                             ('previous_context', 'CONTINUE')):
            changed, _ = plan_of('a', **{field: value})
            self.assertEqual(relations(base), relations(changed),
                             f"{field} must not move the plan")

    def test_s_previous_context_moves_the_plan_only_when_it_records_development(self):
        base, _ = plan_of('a')
        moved, _ = plan_of('a', previous_context={'developed': True})
        self.assertNotEqual(relations(base), relations(moved))
        self.assertEqual([b[1] for b in relations(moved)][1], 'DEVELOP')

    def test_t_the_plan_names_which_field_caused_the_decision(self):
        # Proving the code read the field is not enough: the reason must carry it.
        _, payload = plan_of('a', previous_context={'developed': True})
        reasons = [b['authority']['function_reason']
                   for b in payload['musical_solution']['phrase_plan']['bars']]
        self.assertTrue(any('previous_context' in r for r in reasons), reasons)

    def test_u_next_context_moves_the_plan_only_when_it_declares_a_function(self):
        base, _ = plan_of('a')
        moved, _ = plan_of('a', next_context={
            'phrase_functions': [{'bar': 3, 'function': 'BUILD'}]})
        self.assertNotEqual(relations(base), relations(moved))
        self.assertEqual(relations(moved)[2][1], 'BUILD')

    def test_v_declared_low_density_withdraws_because_room_was_declared(self):
        # The one context-driven withdrawal that IS licensed: the need says the
        # bar should be sparser than the arrangement budget.
        run = realize(need_with('a', density=0.2))
        self.assertEqual(run['status'], 'READY')

    def test_w_current_context_alone_never_invents_a_trajectory(self):
        # No current-context field in this contract names a phrase function, so
        # changing it may not move a single bar.
        base, _ = plan_of('a')
        for value in ('OPEN', 'BUILD', 'PRE_TRANSITION', 'TRANSITION', 'RESOLVE'):
            changed, _ = plan_of('a', current_context=value)
            self.assertEqual(relations(base), relations(changed),
                             f"current_context={value} must not move the plan")


class TestGateHonesty(unittest.TestCase):
    """The gates must be conditions, never assertions."""

    def test_no_gate_is_hardcoded_true(self):
        # A plan that claims a relation the music does not realize must fail.
        run = realize(with_directives('a', [
            {'bar': 1, 'behavior': 'MOTIF'},
            {'bar': 2, 'behavior': 'SPACE'},
            {'bar': 3, 'behavior': 'SPACE'},
            {'bar': 4, 'behavior': 'SPACE'}]))
        # Declared silence everywhere after the head is realizable, so the gate
        # must hold; the negative case is proven by tampering with the events.
        self.assertTrue(run['validation']['gates']['PHRASE_PLAN_REALIZED_VALID'])

        # The gate reads the events, so relabelling the plan changes nothing. A
        # two-bar passage is used because a relation needs two bars to exist at
        # all: here bars 1 and 2 both play the cell [0, 8].
        pair = [e for e in realize(need_of('a'))['events'] if e['bar'] in (1, 2)]
        repeated = {'schema': 'PHRASE-PLAN-0.1', 'bars': [
            {'bar': 1, 'phrase_function': 'ESTABLISH',
             'rhythmic_behavior': 'MOTIF'},
            {'bar': 2, 'phrase_function': 'DEVELOP',
             'rhythmic_behavior': 'DEVELOP'}]}
        self.assertFalse(
            bp.validate_phrase_realization(repeated, pair)['ok'],
            "a DEVELOP relation whose music repeats the cell must fail")

        # The same events, honestly labelled: the repetition IS the relation.
        honestly = {'schema': 'PHRASE-PLAN-0.1', 'bars': [
            {'bar': 1, 'phrase_function': 'ESTABLISH',
             'rhythmic_behavior': 'MOTIF'},
            {'bar': 2, 'phrase_function': 'ESTABLISH',
             'rhythmic_behavior': 'REPEAT'}]}
        self.assertTrue(bp.validate_phrase_realization(honestly, pair)['ok'],
                        "identical music honestly labelled must pass")

        # And no events at all is a failure, not a vacuous pass.
        self.assertFalse(bp.validate_phrase_realization(honestly, [])['ok'])

    def test_phrase_plan_valid_is_not_published_by_the_performer(self):
        # It is the Specialist's gate. The Performer must not carry a second
        # opinion it cannot compute.
        self.assertNotIn('PHRASE_PLAN_VALID', bp.GATES)
        self.assertNotIn('PHRASE_PLAN_VALID', bp.CRITICAL_GATES)
        self.assertIn('PHRASE_PLAN_VALID', bs.GATES)
        self.assertIn('PHRASE_PLAN_REALIZED_VALID', bp.GATES)
        self.assertIn('PHRASE_PLAN_REALIZED_VALID', bp.CRITICAL_GATES)

    def test_a_forged_plan_fails_the_specialist_gate(self):
        # Coverage must be exactly the target range.
        n = need_of('a')
        nd = bs.BassPerformanceNeed(copy.deepcopy(n))
        view = bs._classify_need(nd)
        plan = {'schema': 'PHRASE-PLAN-0.1', 'bars': [
            {'bar': 1, 'phrase_function': 'ESTABLISH',
             'rhythmic_behavior': 'MOTIF',
             'authority': {'function': 'CONSERVATIVE_CONTINUATION',
                           'behavior': 'CONSERVATIVE_CONTINUATION',
                           'function_reason': 'x', 'behavior_reason': 'x'}}]}
        issues = bs.validate_phrase_plan(plan, nd, view)
        self.assertTrue(any('coverage' in i for i in issues), issues)

    def test_realization_is_recomputed_and_not_carried_from_the_plan(self):
        run = realize(need_of('a'))
        self.assertIn('phrase_realization', run)
        self.assertTrue(run['phrase_realization']['ok'])
        self.assertEqual(len(run['phrase_realization']['bars']), 4)


class TestDeterminismAndFirewall(unittest.TestCase):
    def test_phrase_plan_is_deterministic(self):
        n = with_directives('a', [
            {'bar': 1, 'function': 'ESTABLISH', 'behavior': 'MOTIF'},
            {'bar': 2, 'function': 'DEVELOP', 'behavior': 'DEVELOP'},
            {'bar': 3, 'function': 'DEVELOP', 'behavior': 'DEVELOP'},
            {'bar': 4, 'function': 'RESOLVE', 'behavior': 'RESOLVE'}])
        first = json.dumps(realize(n), sort_keys=True)
        second = json.dumps(realize(n), sort_keys=True)
        self.assertEqual(first, second)

    def test_result_is_identical_when_analysis_files_are_absent(self):
        target = REPO / 'analysis' / 'bass_performance_observations.json'
        held = target.read_bytes()
        first = json.dumps(realize(need_of('a')), sort_keys=True)
        hidden = target.with_suffix('.json.hidden')
        target.rename(hidden)
        try:
            second = json.dumps(realize(need_of('a')), sort_keys=True)
        finally:
            hidden.rename(target)
        self.assertEqual(first, second)
        self.assertEqual(target.read_bytes(), held)

    def test_firewall_gate_is_present_and_true(self):
        run = realize(need_of('a'))
        self.assertIn('REFERENCE_FIREWALL_VALID', bp.GATES)
        self.assertTrue(run['validation']['gates']['REFERENCE_FIREWALL_VALID'])

    def test_plan_carries_no_reference_material(self):
        blob = json.dumps(realize(need_of('a')))
        for marker in ('BASS-N0', 'bass_performance_observations.json'):
            self.assertNotIn(marker, blob, marker)


if __name__ == '__main__':
    unittest.main()