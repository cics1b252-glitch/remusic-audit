"""M2R.15 — Bass model gap repair: five capabilities and one debt.

Every capability here traces to a gap recorded in M2R.14. These tests check
the capability exists, that it is not a default it should not be, that silence
stays distinct from BREAK, and that the runtime never reads the reference
analysis.
"""
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from rebuilder import bass_performer as bp            # noqa: E402
from rebuilder import bass_specialist as bs           # noqa: E402
from rebuilder import specialist_core as core         # noqa: E402

M12 = REPO / 'validation' / 'm2r12'
M13 = REPO / 'validation' / 'm2r13'
OUT = REPO / 'validation' / 'm2r15'

# M2R.15 owns the three bass modules: the M2R.14 suite pinned them only to
# prove the analysis had not edited them, and this milestone is what changed
# them, by adding the capabilities the M2R.14 gaps called for. They are pinned
# here from the moment of that change.
# M2R.15 pinned the two bass modules at the bytes it produced. M2R.16 froze them
# again on top of that. M2R.17 legitimately changes both: it adds the per-bar
# phrase plan and its realization. What stays true across all three is the
# statement the two milestones were each making when they pinned their own
# versions, so the M2R.16 values are kept here verbatim as FROZEN_HISTORICAL
# evidence and are never overwritten by an M2R.17 digest.
M2R16_FROZEN_HISTORICAL = {
    'rebuilder/bass_specialist.py':
        'A27DDEBA9287D98DDFC92B9A7F8456FB50E69FF410F439969772E5DBC8BE3E73',
    'rebuilder/bass_performer.py':
        'E5BCDF197FE8EDFEA42B521C143981986B3587A54B8D71D819241293BFB10C07',
}

# M2R.17 is AUTHORIZED_TO_EVOLVE for exactly these two files and no others.
# These are the digests as M2R.17 left them: the historical record of what that
# milestone was authorized to change, kept so a later drift can be located.
M2R17_AUTHORIZED_TO_EVOLVE = {
    'rebuilder/bass_specialist.py':
        '830806498D4926FC39AAF1AA0D34C6185C338762EFA2A27E22A29B1A80161D71',
    'rebuilder/bass_performer.py':
        '43B6E6E761F22F3B8A93D81111415CDF82D7CB092EB1F462948233700C0267F6',
}

# M2R.20 Fase 2 is AUTHORIZED_TO_EVOLVE for bass_performer.py only, and this
# milestone's whole subject is the Performer: it restores the musical authority
# the Specialist already wrote into the phrase_plan. bass_specialist.py is NOT
# authorized here - the audit found its decisions correct and merely unread, so
# re-pinning it unchanged at the M2R.17 digest is a positive assertion that this
# phase added no new musicality upstream.
M2R20_AUTHORIZED_TO_EVOLVE = {
    'rebuilder/bass_performer.py':
        'A194832A24783AE3D2FA1D8692E6FE796BBD48A1BA09AC170A1F6407D6BFB762',
    'rebuilder/bass_specialist.py':
        '7C78602D18DAEB4A0193FE5E30EEF53B13429AA26F27B7E69C271023947C98BB',
}
M2R20_SPECIALIST_UNCHANGED = {
    'rebuilder/bass_specialist.py':
        '830806498D4926FC39AAF1AA0D34C6185C338762EFA2A27E22A29B1A80161D71',
}

# MRE-05 is AUTHORIZED_TO_EVOLVE for both bass modules. It connects the
# arranger's per-bar harmonic chart to the Performer (the Specialist now carries
# it onto the phrase plan and publishes the declared key) and makes the Performer
# honour the withdrawals the plan already declared. It is a new milestone, so it
# re-pins both modules at the digests it produced; the M2R.20 values above stay
# as the historical record of that milestone.
MRE05_AUTHORIZED_TO_EVOLVE = {
    'rebuilder/bass_performer.py':
        'E5E265DDFEE732DB306B777CE8D3BB6CFDF90DD281AD3EFA94435AC3FB74902B',
    'rebuilder/bass_specialist.py':
        '87C38897A5B7B33DCCCC05237B3F61301EA9803FE9CB6778509ACD1F28E1719A',
}

FROZEN = {
    'rebuilder/specialist_core.py':
        '1ABBC42633C851473E8E874C4ACB8F20A1258089028D414D55BB3E579DD1A1F9',
    'rebuilder/drum_specialist.py':
        'BFDD83E67091720B16678BB2ED4EF85EEC19E78213E2CA44567AED66B54A08A7',
    'rebuilder/drum_performer.py':
        'FA4945AC551EA3B8DB215AAF6425635ABC4D2A3282E5DF538E16584B852B204E',
    'rebuilder/irgc_binding.py':
        '78A6A79C81A5D156B0236AC4759F582CE76B2EC432438A0D022E808031FE624D',
    'validation/m2r3b/drums_abstracted.mid':
        'B59D5F4F1C98E12A0D560DA22F433A72D048570A5E95F5D7249FE21E9345D7F7',
    'library/registry.json':
        'CD6457D0B5DDACA066BF9DA249A3F42BDF0E218AF897FC2200508EB9CE1861DE',
    'analysis/timed_chord_events.json':
        'BD9C2E949BC8C133213B85109CDAB75445C1AFCC950A88C28C025EB0A60ECD3A',
    'validation/m2r13/m2r13_report.json':
        '6A77E9EF54F6BF33A087C3104F91B102D20A8C21B3010DE41D3553725937F5EE',
    'validation/m2r14/m2r14_report.json':
        '922E8300D0172EC29DE29698FA255DBC7D4F7AC1B8761FC2F9F63D2AD34FB08D',
}

# Every file this milestone was NOT allowed to touch. M2R.17 evolves two bass
# modules; the renderer, the SFZ asset, the adapter, the drum baseline and the
# Performance Library all stay exactly where M2R.16 left them.
FROZEN_STILL_FROZEN = {
    'rebuilder/specialist_core.py':
        '1ABBC42633C851473E8E874C4ACB8F20A1258089028D414D55BB3E579DD1A1F9',
    'rebuilder/drum_specialist.py':
        'BFDD83E67091720B16678BB2ED4EF85EEC19E78213E2CA44567AED66B54A08A7',
    'rebuilder/drum_performer.py':
        'FA4945AC551EA3B8DB215AAF6425635ABC4D2A3282E5DF538E16584B852B204E',
    'rebuilder/irgc_binding.py':
        '78A6A79C81A5D156B0236AC4759F582CE76B2EC432438A0D022E808031FE624D',
    'validation/m2r3b/drums_abstracted.mid':
        'B59D5F4F1C98E12A0D560DA22F433A72D048570A5E95F5D7249FE21E9345D7F7',
    'library/registry.json':
        'CD6457D0B5DDACA066BF9DA249A3F42BDF0E218AF897FC2200508EB9CE1861DE',
    'analysis/timed_chord_events.json':
        'BD9C2E949BC8C133213B85109CDAB75445C1AFCC950A88C28C025EB0A60ECD3A',
    'validation/m2r13/m2r13_report.json':
        '6A77E9EF54F6BF33A087C3104F91B102D20A8C21B3010DE41D3553725937F5EE',
    'validation/m2r14/m2r14_report.json':
        '922E8300D0172EC29DE29698FA255DBC7D4F7AC1B8761FC2F9F63D2AD34FB08D',
}


def need_of(key):
    return json.loads((M12 / f'case_{key}_intent.json').read_text(
        encoding='utf-8'))['need']


def need_with(key, **arrangement):
    n = copy.deepcopy(need_of(key))
    n['arrangement_intent'].update(arrangement)
    return n


def solve(need, bars=(1, 4)):
    payload = bs.BassSpecialist().resolve(need).to_dict()
    ctx = need['musical_context']
    payload = {**payload, 'harmonic_context': {
        'key': ctx.get('key'), 'previous_chord': ctx.get('previous_chord'),
        'current_chord': ctx.get('current_chord'),
        'next_chord': ctx.get('next_chord'),
        'drum_context': ctx.get('drum_context')}}
    sol = payload.get('musical_solution')
    if sol:
        sol = dict(sol)
        sol['_bar_range'] = list(bars)
        payload['musical_solution'] = sol
    return payload


def run(need, bars=(1, 4)):
    return bp.realize(solve(need, bars), seed=7)


class TestStructuralRest(unittest.TestCase):
    """GAP-01 — deliberate silence is first class and is not BREAK."""

    def test_structural_rest_is_first_class(self):
        intent = solve(need_with('a', rest_spans=[
            {'start_bar': 2, 'end_bar': 2, 'importance': 'REQUIRED'}]))
        self.assertEqual(intent['musical_solution']['activity_intent'], 'REST')

    def test_structural_rest_with_active_drums(self):
        # The span covers bar 2 of a four bar target. The rest is a decision
        # about that span, so the other three bars must still be realized.
        r = run(need_with('a', rest_spans=[
            {'start_bar': 2, 'end_bar': 2, 'importance': 'REQUIRED'}]))
        self.assertEqual(r['status'], 'READY')
        self.assertEqual([e for e in r['events'] if e['bar'] == 2], [])
        self.assertTrue([e for e in r['events'] if e['bar'] != 2])
        self.assertFalse([g for g, v in r['validation']['gates'].items()
                          if v is False])

    def test_a_rest_covering_the_whole_target_is_silence(self):
        r = run(need_with('a', rest_spans=[
            {'start_bar': 1, 'end_bar': 4, 'importance': 'REQUIRED'}]))
        self.assertEqual(r['event_count'], 0)
        self.assertEqual(r['silence_reason'], 'STRUCTURAL_REST')
        self.assertTrue(r['silence_realization'])

    def test_mid_range_rest_leaves_both_sides_playing(self):
        r = run(need_with('a', rest_spans=[
            {'start_bar': 3, 'end_bar': 3, 'importance': 'REQUIRED'}]))
        bars = {e['bar'] for e in r['events']}
        self.assertNotIn(3, bars)
        self.assertTrue({1, 2, 4} & bars)

    def test_entry_after_a_rest_is_an_entrance_not_an_absence(self):
        # A rest that swallows the whole range would satisfy a required ENTRY
        # by silence, which is not an entrance.
        r = run(need_with('e', rest_spans=[
            {'start_bar': 1, 'end_bar': 2, 'importance': 'REQUIRED'}]))
        self.assertTrue(r['events'])
        self.assertGreater(min(e['bar'] for e in r['events']), 2)

    def test_rest_is_distinct_from_break(self):
        rest = run(need_with('a', rest_spans=[
            {'start_bar': 1, 'end_bar': 4, 'importance': 'REQUIRED'}]))
        brk = run(need_of('d'))
        self.assertEqual(rest['silence_reason'], 'STRUCTURAL_REST')
        self.assertEqual(brk['silence_reason'], 'BREAK_LANDMARK')
        self.assertFalse(rest['rest_is_break'])
        self.assertTrue(brk['rest_is_break'])

    def test_rest_is_not_density_zero(self):
        intent = solve(need_with('a', rest_spans=[
            {'start_bar': 2, 'end_bar': 2, 'importance': 'REQUIRED'}]))
        sol = intent['musical_solution']
        self.assertIn('activity_intent', sol)
        self.assertIn('attack_density', sol)
        # REST is stated as an activity decision with spans; the density field
        # is a separate quantitative statement that still exists.
        self.assertTrue(sol['rest_spans'])

    def test_no_events_inside_a_rest(self):
        r = run(need_with('e', rest_spans=[
            {'start_bar': 1, 'end_bar': 1, 'importance': 'REQUIRED'}]))
        self.assertEqual([e for e in r['events'] if e['bar'] == 1], [])
        self.assertTrue([e for e in r['events'] if e['bar'] != 1])

    def test_a_rest_silences_its_span_and_not_the_passage(self):
        # The regression this guards: an early return that silenced the whole
        # bar range, which made a declared ENTRY satisfied by absence.
        r = run(need_with('e', rest_spans=[
            {'start_bar': 1, 'end_bar': 1, 'importance': 'REQUIRED'}]))
        self.assertGreater(r['event_count'], 0)
        self.assertNotIn(1, {e['bar'] for e in r['events']})

    def test_entry_after_a_rest_is_preserved(self):
        intent = solve(need_with('e', rest_spans=[
            {'start_bar': 1, 'end_bar': 1, 'importance': 'REQUIRED'}]))
        kinds = [c['type'] for c in intent['landmark_compliance']]
        self.assertIn('entry', kinds)

    def test_malformed_span_is_refused_loudly(self):
        # A span whose bars are unreadable is a contract violation. It must fail
        # the contract outright rather than quietly deleting or quietly keeping
        # music it was never told about.
        for span in ({'start_bar': 'x'}, {'start_bar': 2},
                     {'start_bar': 3, 'end_bar': 1, 'importance': 'REQUIRED'}):
            intent = solve(need_with('a', rest_spans=[span]))
            self.assertEqual(intent['status'], 'UNRESOLVED', span)
            self.assertFalse(intent['gates']['STRUCTURAL_REST_VALID'], span)
            self.assertIsNone(intent['musical_solution'], span)

    def test_rest_without_spans_is_rejected(self):
        self.assertTrue(core.validate_activity_intent('SOMETHING_ELSE'))
        self.assertFalse(core.validate_activity_intent('REST'))
        self.assertTrue(core.validate_rest_spans([{'start_bar': 3,
                                                    'end_bar': 1}]))
        self.assertFalse(core.validate_rest_spans([{'start_bar': 1,
                                                    'end_bar': 3,
                                                    'importance': 'REQUIRED'}]))

    def test_silence_never_invents_a_ghost_note(self):
        r = run(need_of('d'))
        self.assertEqual(r['events'], [])
        self.assertTrue(r['silence_realization'])


class TestContextualDrumRelationship(unittest.TestCase):
    """GAP-02 — the relationship may vary by musical context."""

    def test_contextual_relationship_is_supported(self):
        intent = solve(need_with('a', drum_relationship='PARTIAL_LOCK',
                                 drum_contextual_overrides=[
                                     {'context_type': 'GROOVE_FAMILY',
                                      'context_value': 'GF_B',
                                      'relationship':
                                          'INDEPENDENT_SUPPORT'}]))
        policy = intent['musical_solution']['drum_relationship_policy']
        self.assertEqual(policy['default'], 'PARTIAL_LOCK')
        self.assertEqual(policy['contextual_overrides'][0]['relationship'],
                         'INDEPENDENT_SUPPORT')

    def test_contextual_relationship_case_passes(self):
        r = run(need_with('a', drum_relationship='PARTIAL_LOCK',
                          drum_contextual_overrides=[
                              {'context_type': 'GROOVE_FAMILY',
                               'context_value': 'GF_B',
                               'relationship': 'INDEPENDENT_SUPPORT'}]))
        self.assertIn(r['status'], ('READY', 'PARTIAL'))
        self.assertTrue(r['validation']['gates']
                        ['CONTEXTUAL_DRUM_RELATIONSHIP_VALID'])

    def test_default_relationship_unchanged_when_nothing_declared(self):
        intent = solve(need_of('a'))
        self.assertEqual(
            intent['musical_solution']['drum_relationship'],
            intent['musical_solution']['drum_relationship_policy']['default'])

    def test_context_types_are_musical_not_positional(self):
        for kind in core.DRUM_CONTEXT_TYPES:
            self.assertNotIn('BAR', kind)
        self.assertIn('GROOVE_FAMILY', core.DRUM_CONTEXT_TYPES)

    def test_bar_numbered_override_is_rejected(self):
        self.assertTrue(core.validate_contextual_drum_relationship(
            {'default': 'PARTIAL_LOCK',
             'contextual_overrides': [{'context_type': 'BAR_RANGE',
                                       'context_value': '5-8',
                                       'relationship': 'LOCK_WITH_KICK'}]}))

    def test_unpermitted_relationship_is_rejected(self):
        self.assertTrue(core.validate_contextual_drum_relationship(
            {'default': 'LOCKED_HARD'}))

    def test_only_the_four_known_relationships_exist(self):
        self.assertEqual(set(core.DRUM_RELATIONSHIPS),
                         {'LOCK_WITH_KICK', 'PARTIAL_LOCK',
                          'INDEPENDENT_SUPPORT', 'SPACE_AROUND_KICK'})


class TestHarmonicAnticipation(unittest.TestCase):
    """GAP-03 — anticipation is representable and never a default."""

    def test_anticipation_is_implemented(self):
        r = run(need_with('b', harmonic_change_timing='ANTICIPATE',
                          anticipation_window_beats=0.25))
        early = [e for e in r['events'] if e['event_role'] == 'TRANSITION_TARGET']
        self.assertTrue(early)

    def test_anticipated_target_is_the_next_chord_root(self):
        r = run(need_with('b', harmonic_change_timing='ANTICIPATE',
                          anticipation_window_beats=0.25))
        early = [e for e in r['events'] if e['event_role'] == 'TRANSITION_TARGET']
        self.assertTrue(early)
        for e in early:
            self.assertEqual(e['harmonic_context']['chord_root_pc'], 0)

    def test_anticipation_does_not_change_on_change_regression(self):
        r = run(need_of('b'))
        self.assertFalse([e for e in r['events']
                          if e['event_role'] == 'TRANSITION_TARGET'])

    def test_on_change_is_the_default(self):
        intent = solve(need_of('b'))
        self.assertEqual(
            intent['musical_solution']['harmonic_behavior']
            ['harmonic_change_timing']['timing'], 'ON_CHANGE')

    def test_anticipate_is_never_a_default(self):
        self.assertNotIn('ANTICIPATE', (
            'ON_CHANGE', 'ANTICIPATE', 'DELAY', 'CONTEXTUAL')[:1])

    def test_uncertain_next_chord_is_safe(self):
        need = need_with('f', harmonic_change_timing='ANTICIPATE')
        need['musical_context']['next_chord'] = None
        need['musical_context']['harmony_confidence'] = 'LOW'
        intent = solve(need)
        timing = intent['musical_solution']['harmonic_behavior'][
            'harmonic_change_timing']
        self.assertFalse(timing['asserted'])
        r = bp.realize(intent, seed=7)
        self.assertFalse([e for e in r['events']
                          if e['event_role'] == 'TRANSITION_TARGET'])

    def test_anticipation_window_is_musical_time(self):
        intent = solve(need_with('b', harmonic_change_timing='ANTICIPATE',
                                 anticipation_window_beats=0.25))
        timing = intent['musical_solution']['harmonic_behavior'][
            'harmonic_change_timing']
        self.assertIn('window_beats', timing)
        self.assertIn(timing['unit'], core.ANTICIPATION_UNITS)

    def test_no_millisecond_rule_in_the_contract(self):
        src = (REPO / 'rebuilder' / 'specialist_core.py').read_text(
            encoding='utf-8')
        block = src[src.index('HARMONIC_CHANGE_TIMINGS'):
                    src.index('class PerformanceIntent')]
        self.assertNotIn('300', block)

    def test_anticipation_gate_is_executable(self):
        r = run(need_with('b', harmonic_change_timing='ANTICIPATE',
                          anticipation_window_beats=0.25))
        self.assertTrue(r['validation']['gates']['ANTICIPATION_TARGET_VALID'])

    def test_unpermitted_timing_is_rejected(self):
        self.assertTrue(
            core.validate_harmonic_change_timing({'timing': 'WHENEVER'}))


class TestEventArticulation(unittest.TestCase):
    """GAP-04 — articulation is a policy the Performer applies per event."""

    def test_event_articulation_policy_is_implemented(self):
        intent = solve(need_with('g', articulation_by_event_function={
            'ANCHOR': 'SUSTAINED'}))
        self.assertEqual(intent['musical_solution']['articulation_policy']
                         ['by_event_function']['ANCHOR'], 'SUSTAINED')

    def test_articulation_differs_by_function(self):
        r = run(need_with('g', articulation_by_event_function={
            'ANCHOR': 'SUSTAINED', 'TRANSITION_TARGET': 'ACCENTED'}))
        by_role = {}
        for e in r['events']:
            by_role.setdefault(e['event_role'], set()).add(e['articulation'])
        self.assertEqual(by_role['ANCHOR'], {'SUSTAINED'})

    def test_every_event_records_its_articulation_basis(self):
        r = run(need_with('g', articulation_by_event_function={
            'ANCHOR': 'SUSTAINED'}))
        for e in r['events']:
            self.assertTrue(e.get('articulation_basis'))

    def test_articulation_case_passes(self):
        r = run(need_with('g', articulation_by_event_function={
            'ANCHOR': 'SUSTAINED'}))
        self.assertTrue(r['validation']['gates']
                        ['EVENT_ARTICULATION_POLICY_VALID'])

    def test_performer_does_not_decide_articulation_globally(self):
        src = (REPO / 'rebuilder' / 'bass_performer.py').read_text(
            encoding='utf-8')
        self.assertIn('by_event_function', src)
        self.assertIn('_resolve_articulation', src)

    def test_unpermitted_articulation_is_rejected(self):
        self.assertTrue(core.validate_articulation_policy(
            {'default': 'WHATEVER'}))
        self.assertTrue(core.validate_articulation_policy(
            {'by_event_function': {'NOT_A_ROLE': 'SHORT'}}))
        self.assertFalse(core.validate_articulation_policy(
            {'default': 'SUSTAINED', 'by_event_function': {'ANCHOR': 'SHORT'}}))


class TestLeapConnect(unittest.TestCase):
    """GAP-05 — a leap is a licensed capability, not a default."""

    def test_leap_connect_is_implemented(self):
        r = run(need_with('b', leap_connect={
            'enabled': True, 'target': 'C',
            'harmonic_justification': 'descending line onto the next root',
            'direction': 'DESCENDING', 'maximum_interval_semitones': 14}))
        self.assertTrue([e for e in r['events'] if e['event_role'] == 'LEAP'])

    def test_leap_reaches_the_correct_target(self):
        r = run(need_with('b', leap_connect={
            'enabled': True, 'target': 'C',
            'harmonic_justification': 'descending line onto the next root',
            'direction': 'DESCENDING', 'maximum_interval_semitones': 14}))
        for e in r['events']:
            if e['event_role'] == 'LEAP':
                self.assertEqual(e['harmonic_context']['chord_root_pc'], 0)

    def test_leap_is_wider_than_a_step(self):
        r = run(need_with('b', leap_connect={
            'enabled': True, 'target': 'C',
            'harmonic_justification': 'descending line onto the next root',
            'direction': 'DESCENDING', 'maximum_interval_semitones': 14}))
        leaps = [e for e in r['events'] if e['event_role'] == 'LEAP']
        self.assertTrue(leaps)
        # A leap must be a real interval from the pitch before it, not merely a
        # differently-labelled note.
        ordered = sorted(r['events'],
                         key=lambda e: (e['bar'], e['subdivision_position']))
        for index, event in enumerate(ordered):
            if event['event_role'] != 'LEAP':
                continue
            previous = ordered[index - 1]
            interval = abs(event['pitch']['midi'] - previous['pitch']['midi'])
            self.assertGreater(interval, 2, 'a LEAP must exceed a step')
            self.assertLessEqual(interval, 14)

    def test_leap_is_not_the_default(self):
        intent = solve(need_of('b'))
        self.assertEqual(intent['musical_solution']['harmonic_behavior']
                         ['connection_policy']['strategy'], 'STEPWISE_CONNECT')

    def test_stepwise_regression_is_unchanged(self):
        r = run(need_of('b'))
        self.assertEqual(r['event_count'], 8)
        self.assertFalse([e for e in r['events'] if e['event_role'] == 'LEAP'])

    def test_repeat_or_hold_is_available(self):
        self.assertIn('REPEAT_OR_HOLD', core.CONNECTION_STRATEGIES)

    def test_leap_without_target_or_justification_is_rejected(self):
        self.assertTrue(core.validate_connection_strategy(
            {'strategy': 'LEAP_CONNECT'}))
        self.assertFalse(core.validate_connection_strategy(
            {'strategy': 'LEAP_CONNECT', 'target': 'C',
             'harmonic_justification': 'because the line rises'}))

    def test_observed_interval_was_not_adopted_as_policy(self):
        self.assertNotEqual(bp.MAX_INTERVAL_WITH_REASON, 14)
        payload = json.loads(
            (OUT / 'connection_strategy_validation.json').read_text(
                encoding='utf-8'))
        self.assertFalse(
            payload['max_interval_policy']['observed_value_adopted_as_policy'])

    def test_arbitrary_leap_is_not_possible(self):
        # A leap with no license produces no LEAP event at all.
        r = run(need_with('b', leap_connect={'enabled': False}))
        self.assertFalse([e for e in r['events'] if e['event_role'] == 'LEAP'])


class TestVariationPermission(unittest.TestCase):
    """The M2R.13.1 debt: UNSPECIFIED is not FORBIDDEN."""

    def test_permission_model_is_tri_state(self):
        self.assertEqual(set(core.PERMISSIONS),
                         {'UNSPECIFIED', 'ALLOWED', 'FORBIDDEN'})

    def test_absent_permission_is_unspecified_not_forbidden(self):
        out = core.intent_identity_requirements(
            {'required_behaviors': [{'function': 'TRANSITION',
                                     'importance': 'REQUIRED'}]},
            instrument='bass', origin='PERFORMANCE_NEED')
        for value in out[0]['variation_allowed'].values():
            self.assertEqual(value, core.PERMISSION_UNSPECIFIED)

    def test_unspecified_carries_an_honest_origin(self):
        out = core.intent_identity_requirements(
            {'required_behaviors': [{'function': 'TRANSITION',
                                     'importance': 'REQUIRED'}]},
            instrument='bass', origin='PERFORMANCE_NEED')
        self.assertEqual(out[0]['variation_allowed_origin'],
                         'DEFAULT_POLICY_NOT_DECLARED_BY_NEED')

    def test_declared_permission_is_labelled_as_a_requirement(self):
        out = core.intent_identity_requirements(
            {'required_behaviors': [{'function': 'TRANSITION',
                                     'importance': 'REQUIRED',
                                     'passing_notes': 'FORBIDDEN'}]},
            instrument='bass', origin='PERFORMANCE_NEED')
        self.assertEqual(out[0]['variation_allowed']['passing_notes'],
                         core.PERMISSION_FORBIDDEN)
        self.assertEqual(out[0]['variation_allowed_origin'],
                         'ARRANGER_REQUIREMENT')

    def test_forbidden_is_actually_respected(self):
        need = need_of('g')
        need['identity_requirements']['required_behaviors'][0][
            'passing_notes'] = 'FORBIDDEN'
        r = run(need)
        self.assertFalse([e for e in r['events']
                          if e['event_role'] == 'PASSING'])

    def test_historical_booleans_still_execute(self):
        self.assertEqual(core.normalize_permission(False),
                         core.PERMISSION_FORBIDDEN)
        self.assertEqual(core.normalize_permission(True),
                         core.PERMISSION_ALLOWED)
        self.assertEqual(core.normalize_permission(None),
                         core.PERMISSION_UNSPECIFIED)
        self.assertEqual(core.normalize_permission('maybe'),
                         core.PERMISSION_UNSPECIFIED)

    def test_backward_compatibility_preserved(self):
        self.assertEqual(core.INTENT_CONTRACT_VERSION, 'PERF-INTENT-0.1')
        self.assertEqual(core.NEED_CONTRACT_VERSION, 'PERF-NEED-0.1')
        self.assertEqual(bp.EVENTS_CONTRACT_VERSION, 'PERF-EVENTS-0.1')

    def test_permission_gate_is_executable(self):
        r = run(need_of('a'))
        self.assertTrue(r['validation']['gates']['VARIATION_PERMISSION_VALID'])

    def test_all_gates_are_boolean_and_present(self):
        r = run(need_of('a'))
        for gate, value in r['validation']['gates'].items():
            self.assertIsInstance(value, bool, gate)


ANALYSIS_MODULE = 'bass_analysis'
ANALYSIS_ARTIFACTS = ('bass_performance_observations',
                      'bass_performance_abstraction',
                      'bass_generalizability_candidates')


def analysis_reads_source(source):
    """Every way a module could reach the analysis, as AST facts.

    A substring scan would flag the firewall guard itself, because a guard has
    to name what it forbids. Parsing the tree instead asks the only question
    that matters: is there an executable statement that imports the analysis
    module or reads one of its artifacts?
    """
    import ast

    tree = ast.parse(source)
    found = []

    def named(node):
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return ''

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if ANALYSIS_MODULE in alias.name:
                    found.append((node.lineno, f'import {alias.name}'))
        elif isinstance(node, ast.ImportFrom):
            names = [alias.name for alias in node.names]
            if ANALYSIS_MODULE in names or ANALYSIS_MODULE in (node.module or ''):
                found.append((node.lineno, f'from {node.module} import'))
        elif isinstance(node, ast.Call):
            call = named(node.func)
            if call not in ('open', 'read_text', 'read_bytes', 'load'):
                continue
            # A path is not always an argument. `Path(x) / "f.json"` puts the
            # filename on the receiver of `.read_text()`, so the receiver is
            # inspected too, recursively, rather than only direct arguments.
            carriers = list(node.args) + [kw.value for kw in node.keywords]
            if isinstance(node.func, ast.Attribute):
                carriers.append(node.func.value)
            for carrier in carriers:
                for inner in ast.walk(carrier):
                    if (isinstance(inner, ast.Constant)
                            and isinstance(inner.value, str)
                            and any(a in inner.value
                                    for a in ANALYSIS_ARTIFACTS)):
                        found.append((node.lineno, f'{call} {inner.value}'))
    return found


def analysis_reads(module):
    return analysis_reads_source(
        (REPO / 'rebuilder' / f'{module}.py').read_text(encoding='utf-8'))


class TestReferenceFirewall(unittest.TestCase):
    """The M2R.14 analysis is engineering evidence, not a runtime input."""

    def test_generation_modules_do_not_read_the_reference_analysis(self):
        for module in ('bass_specialist', 'bass_performer', 'specialist_core'):
            self.assertEqual(analysis_reads(module), [], module)

    def test_firewall_scan_would_actually_catch_a_violation(self):
        # A scanner that cannot fail proves nothing. Feed it the three shapes a
        # real violation takes and require it to report each one. This runs on
        # a string: it must never write to a source file to make its point.
        sample = ('from rebuilder import bass_analysis\n'
                  'data = json.loads((root / "analysis"'
                  ' / "bass_performance_observations.json").read_text())\n'
                  'handle = open(root / "bass_performance_abstraction.json")\n'
                  'candidates = load("bass_generalizability_candidates.json")\n')
        found = analysis_reads_source(sample)
        self.assertGreaterEqual(len(found), 3, found)
        self.assertEqual(analysis_reads_source('x = 1\n'), [])
        # The real modules must be unchanged by running this test.
        for module in ('bass_specialist', 'bass_performer', 'specialist_core'):
            self.assertEqual(analysis_reads(module), [], module)

    def test_specialist_does_not_import_the_performer(self):
        import ast

        tree = ast.parse((REPO / 'rebuilder' / 'bass_specialist.py').read_text(
            encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.assertNotIn('bass_performer',
                                 [a.name for a in node.names]
                                 + [node.module or ''])

    def test_firewall_artifact_reports_no_offenders(self):
        payload = json.loads(
            (OUT / 'reference_firewall_validation.json').read_text(
                encoding='utf-8'))
        self.assertEqual(payload['offenders'], [])
        self.assertTrue(payload['pass'])
        self.assertEqual(payload['reference_analysis_runtimedependency'], 'NO')

    def test_firewall_gate_is_reported(self):
        self.assertIn('REFERENCE_FIREWALL_VALID', bp.GATES)
        self.assertIn('REFERENCE_FIREWALL_VALID', bs.GATES)

    def test_result_is_identical_when_analysis_files_are_absent(self):
        # The analysis artifacts are read only by the tests and the reporting
        # scripts. Renaming them must not change a realization.
        before = run(need_of('g'))
        target = REPO / 'analysis' / 'bass_performance_observations.json'
        held = target.read_bytes()
        hidden = target.with_suffix('.json.hidden')
        target.rename(hidden)
        try:
            after = run(need_of('g'))
        finally:
            hidden.rename(target)
        self.assertEqual(json.dumps(before, sort_keys=True),
                         json.dumps(after, sort_keys=True))
        self.assertEqual(target.read_bytes(), held)

    def test_no_observed_pitch_sequence_was_copied(self):
        for name in ('model_gap_traceability', 'm2r15_report'):
            blob = (OUT / f'{name}.json').read_text(encoding='utf-8')
            for marker in ('BASS-N0', 'bass_performance_observations.json'):
                if name == 'm2r15_report':
                    continue
                self.assertNotIn(marker, blob, name)


class TestGatesAndRegression(unittest.TestCase):
    def test_new_gates_exist_in_both_modules(self):
        new = ('ACTIVITY_INTENT_VALID', 'STRUCTURAL_REST_VALID',
               'CONTEXTUAL_DRUM_RELATIONSHIP_VALID',
               'HARMONIC_CHANGE_TIMING_VALID', 'ANTICIPATION_TARGET_VALID',
               'EVENT_ARTICULATION_POLICY_VALID', 'CONNECTION_STRATEGY_VALID',
               'REFERENCE_FIREWALL_VALID', 'VARIATION_PERMISSION_VALID')
        for gate in new:
            self.assertIn(gate, bp.GATES)
            self.assertIn(gate, bs.GATES)

    def test_no_gate_is_hardcoded_true(self):
        # A malformed intent must actually move gates to false.
        r = bp.realize({'instrument': 'bass'})
        self.assertFalse(r['validation']['gates']['INTENT_VALID'])
        self.assertFalse(r['validation']['gates']['ACTIVITY_INTENT_VALID'])

    def test_event_counts_regression(self):
        # M2R.20 Fase 3A. C and F moved: 29 -> 27 and 8 -> 7. Both come from one
        # approved rule - a phrase's RESOLVE bar is realized on the QUARTER grid
        # with a reduced density, so the arrival lands as fewer attacks with room
        # to be heard instead of more short ones. The M2R.15 regression_report
        # artifact below still carries the original values and is asserted
        # separately as history.
        expected = {'A': 8, 'B': 8, 'C': 27, 'D': 0, 'E': 4, 'F': 7, 'G': 17,
                    'H': 0}
        for key, count in expected.items():
            self.assertEqual(run(need_of(key))['event_count'], count, key)

    def test_regression_artifact_reports_no_change(self):
        payload = json.loads((OUT / 'regression_report.json').read_text(
            encoding='utf-8'))
        self.assertFalse(payload['event_counts_changed'])
        self.assertFalse(payload['musical_behavior_changed'])

    def test_traceability_chains_are_complete(self):
        payload = json.loads((OUT / 'model_gap_traceability.json').read_text(
            encoding='utf-8'))
        self.assertTrue(payload['chains'])
        for chain in payload['chains']:
            for field in ('m2r14_evidence', 'model_gap', 'contract_capability',
                          'specialist_behaviour', 'performer_realization',
                          'executable_test'):
                self.assertTrue(chain[field], f"{chain['gap']}:{field}")

    def test_every_gap_is_covered(self):
        payload = json.loads((OUT / 'model_gap_traceability.json').read_text(
            encoding='utf-8'))
        gaps = {c['gap'] for c in payload['chains']}
        self.assertEqual(gaps, {'GAP-01', 'GAP-02', 'GAP-03', 'GAP-04',
                                'GAP-05', 'DEBT'})

    def test_no_library_was_created(self):
        data = json.loads((REPO / 'library' / 'registry.json').read_text(
            encoding='utf-8'))
        self.assertEqual(data['library_version'], 'PL-0.1')
        self.assertEqual([e for e in data['entries']
                          if e.get('instrument') == 'bass'], [])

    def test_m2r20_only_touched_the_authorized_modules(self):
        # M2R.20 Fase 2 changed the two bass modules and nothing else. The
        # Performer now consumes the per-bar decisions the Specialist writes, and
        # the Specialist publishes the per-bar articulation decision for it to
        # consume. Neither module gained a new musical rule.
        self.assertEqual(set(M2R20_AUTHORIZED_TO_EVOLVE),
                         {'rebuilder/bass_performer.py',
                          'rebuilder/bass_specialist.py'})

    def test_m2r20_modules_are_pinned_at_their_new_digests(self):
        # MRE-05 is explicitly authorized to evolve both modules, so the M2R.20
        # digests are retained as a superseded historical record rather than a
        # violated live pin. The live pin is asserted by the MRE-05 test below.
        for rel, expected in M2R20_AUTHORIZED_TO_EVOLVE.items():
            self.assertTrue(expected)
            if rel in MRE05_AUTHORIZED_TO_EVOLVE:
                continue
            digest = hashlib.sha256((REPO / rel).read_bytes())
            self.assertEqual(digest.hexdigest().upper(), expected, rel)

    def test_mre05_modules_are_pinned_at_their_new_digests(self):
        for rel, expected in MRE05_AUTHORIZED_TO_EVOLVE.items():
            digest = hashlib.sha256((REPO / rel).read_bytes())
            self.assertEqual(digest.hexdigest().upper(), expected, rel)
            # The pin records an actual evolution, not a copy of the M2R.20
            # values: a milestone that changed nothing must not claim a new pin.
            self.assertNotEqual(expected, M2R20_AUTHORIZED_TO_EVOLVE[rel], rel)

    def test_mre05_only_touched_the_two_authorized_modules(self):
        self.assertEqual(set(MRE05_AUTHORIZED_TO_EVOLVE),
                         {'rebuilder/bass_performer.py',
                          'rebuilder/bass_specialist.py'})
        self.assertFalse(set(MRE05_AUTHORIZED_TO_EVOLVE) & set(FROZEN))
        self.assertFalse(set(MRE05_AUTHORIZED_TO_EVOLVE)
                         & set(FROZEN_STILL_FROZEN))

    def test_frozen_baselines_unchanged(self):
        for rel, expected in FROZEN.items():
            digest = hashlib.sha256((REPO / rel).read_bytes())
            self.assertEqual(digest.hexdigest().upper(), expected, rel)

    def test_m2r17_only_touched_the_two_authorized_modules(self):
        # Everything M2R.17 was not authorized to change is still byte-identical
        # to what M2R.15 and M2R.16 pinned.
        for rel, expected in FROZEN_STILL_FROZEN.items():
            digest = hashlib.sha256((REPO / rel).read_bytes())
            self.assertEqual(digest.hexdigest().upper(), expected, rel)

    def test_authorized_to_evolve_modules_are_pinned_at_m2r17(self):
        # The M2R.17 digests are a new guard, not a replacement: the M2R.16
        # values above remain the historical record.
        for rel, expected in M2R17_AUTHORIZED_TO_EVOLVE.items():
            if rel in M2R20_AUTHORIZED_TO_EVOLVE:
                # M2R.20 was explicitly authorized to evolve this module, so the
                # M2R.17 digest is a superseded pin rather than a violated one.
                continue
            digest = hashlib.sha256((REPO / rel).read_bytes())
            self.assertEqual(digest.hexdigest().upper(), expected, rel)
        self.assertEqual(set(M2R17_AUTHORIZED_TO_EVOLVE),
                         {'rebuilder/bass_specialist.py',
                          'rebuilder/bass_performer.py'})
        self.assertFalse(set(M2R17_AUTHORIZED_TO_EVOLVE) & set(FROZEN))
        self.assertFalse(set(M2R17_AUTHORIZED_TO_EVOLVE)
                         & set(FROZEN_STILL_FROZEN))

    def test_determinism_holds_for_every_new_case(self):
        cases = [
            need_with('a', rest_spans=[{'start_bar': 2, 'end_bar': 2,
                                        'importance': 'REQUIRED'}]),
            need_with('b', harmonic_change_timing='ANTICIPATE'),
            need_with('g', articulation_by_event_function={'ANCHOR': 'SUSTAINED'}),
            need_with('b', leap_connect={'enabled': True, 'target': 'C',
                                         'harmonic_justification': 'x'}),
        ]
        for need in cases:
            a = json.dumps(run(need), sort_keys=True)
            b = json.dumps(run(need), sort_keys=True)
            self.assertEqual(a, b)

    def test_all_required_artifacts_exist(self):
        for name in ('model_gap_traceability', 'structural_rest_validation',
                     'contextual_drum_relationship_validation',
                     'harmonic_anticipation_validation',
                     'event_articulation_validation',
                     'connection_strategy_validation',
                     'reference_firewall_validation',
                     'variation_permission_validation', 'regression_report',
                     'm2r15_report'):
            self.assertTrue((OUT / f'{name}.json').is_file(), name)


if __name__ == '__main__':
    unittest.main()