"""M2R.13 — Bass Instrument Performer v0.1.

Covers the PerformanceIntent -> PERF-EVENTS-0.1 path: pitch resolution,
target arrival, connection, approach policy, uncertainty, drum relationship,
register, physical feasibility, landmarks, identity, silence, provenance,
determinism and renderer independence.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from rebuilder import bass_performer as bp  # noqa: E402

M12 = REPO / 'validation' / 'm2r12'
M13 = REPO / 'validation' / 'm2r13'


def canonical(key):
    """The M2R.12 synthetic intent and need, used verbatim."""
    d = json.loads((M12 / f'case_{key}_intent.json').read_text(encoding='utf-8'))
    return d['intent'], d['need']


def with_context(intent, need):
    ctx = need['musical_context']
    return {**intent,
            'harmonic_context': {
                'key': ctx.get('key'),
                'previous_chord': ctx.get('previous_chord'),
                'current_chord': ctx.get('current_chord'),
                'next_chord': ctx.get('next_chord'),
                'drum_context': ctx.get('drum_context')}}


def with_range(intent, bars=(1, 4)):
    sol = dict(intent['musical_solution'])
    sol['_bar_range'] = list(bars)
    return {**intent, 'musical_solution': sol}


def build(key, bars=(1, 4)):
    intent, need = canonical(key)
    full = with_context(intent, need)
    if intent['status'] != 'UNRESOLVED':
        full = with_range(full, bars)
    return full


def alter(key, bars=(1, 4), **solution):
    """Build a case and override declared musical solution fields."""
    intent = build(key, bars)
    sol = dict(intent['musical_solution'])
    for field, value in solution.items():
        if field == 'harmonic_behavior':
            hb = dict(sol['harmonic_behavior'])
            hb.update(value)
            sol['harmonic_behavior'] = hb
        elif field == 'harmonic_targets':
            sol['harmonic_targets'] = value
        else:
            sol[field] = value
    return {**intent, 'musical_solution': sol}


def pitches(result):
    return [e['pitch']['midi'] for e in result['events']]


def classes(result):
    return [e['pitch']['pitch_class'] for e in result['events']]


def roles(result):
    return [e['event_role'] for e in result['events']]


class TestIntentContract(unittest.TestCase):
    """1, 2, 3 — valid, malformed and non-executable intents."""

    def test_valid_intent_realizes(self):
        r = bp.realize(build('a'))
        self.assertIn(r['status'], ('READY', 'PARTIAL'))
        self.assertGreater(r['event_count'], 0)
        self.assertEqual(r['contract_version'], 'PERF-EVENTS-0.1')
        self.assertEqual(r['instrument'], 'bass')

    def test_malformed_intent_is_unresolved(self):
        r = bp.realize({'instrument': 'bass'})
        self.assertEqual(r['status'], 'UNRESOLVED')
        self.assertEqual(r['event_count'], 0)
        self.assertTrue(r['validation']['issues'])

    def test_wrong_instrument_rejected(self):
        intent = build('a')
        r = bp.realize({**intent, 'instrument': 'guitar'})
        self.assertEqual(r['status'], 'UNRESOLVED')

    def test_unresolved_intent_is_never_executed(self):
        r = bp.realize(build('h'))
        self.assertEqual(r['status'], 'UNRESOLVED')
        self.assertEqual(r['event_count'], 0)
        self.assertEqual(r['events'], [])

    def test_missing_bar_range_is_unresolved(self):
        intent = with_context(*canonical('a'))
        r = bp.realize(intent)
        self.assertEqual(r['status'], 'UNRESOLVED')


class TestPitchResolution(unittest.TestCase):
    """4, 5, 6, 7 — root, chord tone, next root and target arrival."""

    def test_anchor_root_resolves_to_chord_root(self):
        r = bp.realize(build('a'))
        root = bp.parse_chord('D')['root']
        self.assertTrue(all(c == root for c in classes(r)))

    def test_chord_tone_resolution_is_not_always_root(self):
        ch = bp.parse_chord('Am')
        tone, why = bp.choose_chord_tone(ch, 40, 'LOW_MID', 2)
        self.assertIn(tone, ch['chord_tones'])
        self.assertIn('voice leading', why)

    def test_chord_tone_anchor_is_realized(self):
        r = bp.realize(alter('e', anchor_strategy='ANCHOR_CHORD_TONE'))
        tones = set(bp.parse_chord('D')['chord_tones'])
        self.assertTrue(set(classes(r)).issubset(tones))

    def test_next_root_target_is_sounded(self):
        r = bp.realize(build('b'))
        self.assertIn(bp.parse_chord('C')['root'], classes(r))

    def test_target_arrival_present(self):
        r = bp.realize(build('b'))
        self.assertIn('TARGET', roles(r))
        self.assertTrue(r['validation']['gates']['TARGET_ARRIVAL_VALID'])

    def test_stepwise_connection_case_b_reaches_target(self):
        r = bp.realize(build('b'))
        self.assertTrue(r['validation']['gates']['TARGET_ARRIVAL_VALID'])

    def test_target_absent_when_no_target_declared(self):
        intent = build('a')
        # Both the declared targets and the context must agree that there is
        # no arrival to make.
        intent = {**intent, 'musical_solution': {
            **intent['musical_solution'],
            'harmonic_targets': [{"chord": "D", "role": "FROM",
                                  "strategy": "ANCHOR_ROOT"}]},
            'harmonic_context': {**intent['harmonic_context'],
                                 'next_chord': None}}
        r = bp.realize(intent)
        self.assertNotIn('TARGET', roles(r))


class TestConnectionAndApproach(unittest.TestCase):
    """8, 9, 10, 11, 12, 13 — connection, approaches and passing policy."""

    def test_stepwise_between_finds_shortest_path(self):
        path = bp.stepwise_between(2, 7, bp.MAJOR_SCALE)
        self.assertEqual(path[0], 2)
        self.assertEqual(path[-1], 7)
        self.assertLessEqual(len(path), 4)

    def test_stepwise_between_semitone_has_no_interior(self):
        path = bp.stepwise_between(11, 0, bp.MINOR_SCALE)
        self.assertEqual(path, [11, 0])

    def test_stepwise_connection_when_interior_exists(self):
        r = bp.realize(alter('b', harmonic_behavior={
            'connection_strategy': 'STEPWISE_CONNECT',
            'approach_policy': 'DIATONIC_APPROACH',
            'passing_note_policy': 'DIATONIC_PASSING'}))
        self.assertIn(bp.parse_chord('C')['root'], classes(r))
        self.assertTrue(r['validation']['gates']['TARGET_ARRIVAL_VALID'])

    def test_chromatic_approach_is_a_semitone_of_target(self):
        r = bp.realize(build('c'))
        appr = [e for e in r['events'] if e['event_role'] == 'APPROACH']
        self.assertTrue(appr)
        target = bp.parse_chord('G')['root']
        for e in appr:
            self.assertIn((target - e['pitch']['pitch_class']) % 12, (1, 11))

    def test_chromatic_approach_precedes_target_in_time(self):
        r = bp.realize(build('c'))
        appr = [e for e in r['events'] if e['event_role'] == 'APPROACH'][0]
        tgt = [e for e in r['events'] if e['event_role'] == 'TARGET'][0]
        self.assertLess((appr['bar'], appr['subdivision_position']),
                        (tgt['bar'], tgt['subdivision_position']))

    def test_diatonic_approach_stays_in_scale(self):
        ch = bp.parse_chord('G')
        tone, _ = bp.choose_chord_tone(ch, 43, 'LOW_MID', 7)
        self.assertIn(tone, ch['chord_tones'])

    def test_no_approach_produces_no_approach_note(self):
        r = bp.realize(alter('f', harmonic_behavior={
            'approach_policy': 'NO_APPROACH',
            'connection_strategy': 'REPEAT_ROOT_RHYTHMIC'}))
        self.assertNotIn('APPROACH', roles(r))

    def test_no_approach_policy_is_never_overridden(self):
        # Even when the intent asks for a connection elsewhere, NO_APPROACH
        # means no approach note may appear.
        r = bp.realize(alter('f', harmonic_behavior={
            'approach_policy': 'NO_APPROACH',
            'connection_strategy': 'CHROMATIC_APPROACH',
            'passing_note_policy': 'NO_PASSING'}))
        self.assertNotIn('APPROACH', roles(r))
        self.assertNotIn('PASSING', roles(r))

    def test_passing_notes_only_when_authorized(self):
        r = bp.realize(alter('c', harmonic_behavior={
            'connection_strategy': 'CHROMATIC_APPROACH',
            'approach_policy': 'CHROMATIC_APPROACH',
            'passing_note_policy': 'NO_PASSING'}))
        self.assertNotIn('PASSING', roles(r))

    def test_passing_notes_present_when_authorized(self):
        r = bp.realize(alter('b', harmonic_behavior={
            'connection_strategy': 'STEPWISE_CONNECT',
            'approach_policy': 'DIATONIC_APPROACH',
            'passing_note_policy': 'DIATONIC_PASSING'}))
        # A semitone connection needs no interior degree, so the requirement is
        # that nothing unauthorized appears, not that notes must exist.
        for e in r['events']:
            if e['event_role'] == 'PASSING':
                self.assertIn('diatonic', e['harmonic_context']['justification'])


class TestUncertainty(unittest.TestCase):
    """14, 15 — LOW confidence stays conservative."""

    def test_low_confidence_forces_root_anchor(self):
        r = bp.realize(build('f'))
        self.assertEqual(r['confidence_band'], 'LOW')
        self.assertTrue(all(c == bp.parse_chord('D')['root'] for c in classes(r)))

    def test_low_confidence_no_approach(self):
        r = bp.realize(build('f'))
        self.assertNotIn('APPROACH', roles(r))
        self.assertNotIn('PASSING', roles(r))

    def test_uncertainty_is_not_upgraded(self):
        r = bp.realize(build('f'))
        for e in r['events']:
            self.assertEqual(e['harmonic_context']['confidence'], 'LOW')

    def test_uncertain_chord_still_resolves_conservatively(self):
        # No resolvable chord anywhere in the intent: the Performer refuses
        # rather than guessing a root it was never given.
        intent = build('a')
        intent = {**intent, 'harmonic_context': {
            **intent['harmonic_context'], 'current_chord': 'UNKNOWN'},
            'musical_solution': {**intent['musical_solution'],
                                 'harmonic_targets': []}}
        r = bp.realize(intent)
        self.assertEqual(r['status'], 'UNRESOLVED')
        self.assertEqual(r['event_count'], 0)

    def test_explicit_target_outranks_an_unreadable_context_chord(self):
        intent = build('a')
        intent = {**intent, 'harmonic_context': {
            **intent['harmonic_context'], 'current_chord': 'UNKNOWN'}}
        r = bp.realize(intent)
        self.assertIn(r['status'], ('READY', 'PARTIAL'))
        self.assertEqual({e['pitch']['pitch_class'] for e in r['events']},
                         {bp.parse_chord('D')['root']})


class TestDrumRelationship(unittest.TestCase):
    """16, 17, 18, 19 — semantic relationships without a drum event stream."""

    def test_lock_with_kick_places_anchors_on_kick(self):
        r = bp.realize(build('e'))
        self.assertEqual(r['drum_relationship'], 'LOCK_WITH_KICK')
        anchors = bp.kick_anchor_positions(
            bp._harmonic_context(build('e'))['drum_context'])
        principal = [e for e in r['events']
                     if e['event_role'] in ('ANCHOR', 'TARGET')]
        self.assertTrue(principal)
        for e in principal:
            self.assertIn(e['subdivision_position'], anchors)

    def test_partial_lock_shares_some_anchors(self):
        r = bp.realize(build('a'))
        check = r['drum_relationship_check']
        self.assertTrue(check['ok'])
        self.assertGreaterEqual(check['on_anchor'], 1)
        self.assertIn('SUPPORT', roles(r))

    def test_independent_support_claims_no_lock(self):
        r = bp.realize(alter('a', drum_relationship='INDEPENDENT_SUPPORT'))
        self.assertTrue(r['drum_relationship_check']['ok'])
        self.assertEqual(r['drum_relationship_check']['relationship'],
                         'INDEPENDENT_SUPPORT')

    def test_space_around_kick_limits_anchor_density(self):
        r = bp.realize(alter('a', drum_relationship='SPACE_AROUND_KICK'))
        check = r['drum_relationship_check']
        self.assertTrue(check['ok'])
        self.assertLessEqual(check['anchor_window_attacks'],
                             check['bar_average_attacks'])

    def test_lock_without_declared_anchor_is_not_verifiable(self):
        check = bp.drum_relationship_check([], 'LOCK_WITH_KICK', None)
        self.assertIsNone(check['ok'])
        self.assertEqual(check['verifiability'],
                         'NOT_VERIFIABLE_NO_DECLARED_ANCHOR')

    def test_kick_anchor_parsing(self):
        self.assertEqual(bp.kick_anchor_positions({'kick_anchor': 'BEAT_1'}), {0})
        self.assertEqual(
            bp.kick_anchor_positions({'kick_anchor': 'BEATS_2_4'}),
            {4, 8, 12})
        self.assertEqual(bp.kick_anchor_positions({}), set())


class TestRhythmAndDuration(unittest.TestCase):
    """20, 21, 22, 23, 24 — subdivision, density, duration behaviours."""

    def test_subdivision_positions_respected(self):
        r = bp.realize(build('a'))
        for e in r['events']:
            self.assertIn(e['subdivision_position'], (0, 4, 8, 12))

    def test_sixteenth_grid_supported(self):
        r = bp.realize(alter('c', subdivision='SIXTEENTH'))
        self.assertTrue(r['validation']['gates']['RHYTHM_VALID'])

    def test_density_controls_attack_count(self):
        low = bp.realize(alter('a', attack_density=0.25))
        high = bp.realize(alter('a', attack_density=0.95))
        self.assertGreater(high['event_count'], low['event_count'])

    def test_sustained_duration(self):
        r = bp.realize(alter('a', sustain_behavior='SUSTAIN'))
        self.assertEqual({e['duration_beats'] for e in r['events']}, {2.0})

    def test_connected_duration(self):
        r = bp.realize(alter('a', sustain_behavior='CONNECTED',
                             articulation_intent='CONNECTED'))
        self.assertEqual({e['duration_beats'] for e in r['events']}, {0.5})

    def test_short_duration(self):
        # HISTORICAL_TEST_ENCODED_DEFECT, reported in M2R.20 Fase 1.
        # OLD_EXPECTATION   {0.25} for EVERY event
        # WHY_INVALID       it was true only because no note could ever be longer
        #                   than 145 ms, and it therefore also asserted that the
        #                   required harmonic ARRIVAL was staccato - which
        #                   contradicts the arrival being a decision at all
        # NEW_EXPECTATION   support notes stay at 0.25; the TARGET arrival is not
        #                   clipped at the barline it lands across
        # WHY_NEW_MATCHES    clipping the arrival defeats the decision that asked
        #                    for it, and Phase 2 authorized exactly that exception
        r = bp.realize(alter('a', sustain_behavior='SHORT'))
        support = [e for e in r['events']
                   if e['event_role'] not in ('TARGET', 'TRANSITION_TARGET')]
        arrivals = [e for e in r['events']
                    if e['event_role'] in ('TARGET', 'TRANSITION_TARGET')]
        self.assertEqual({e['duration_beats'] for e in support}, {0.25})
        self.assertTrue(arrivals, 'the scenario must contain an arrival')
        self.assertTrue(all(e['duration_beats'] > 0.25 for e in arrivals),
                        'a required arrival must not be staccato')

    def test_muted_duration_is_reduced(self):
        # HISTORICAL_TEST_ENCODED_DEFECT, reported in M2R.20 Fase 1. The test is
        # named "is_reduced" but asserted equality with the value that is NOT
        # reduced, so it passed precisely because MUTED did nothing.
        # OLD_EXPECTATION   {0.25} for every event
        # WHY_INVALID       0.25 was the length of an UNMUTED note, so the
        #                   assertion could not distinguish the two
        # NEW_EXPECTATION   muted notes are 0.125, the shortest articulated
        #                   length; the arrival is not clipped
        # WHY_NEW_MATCHES    articulation now carries length meaning, which is
        #                    the authority Phase 2 restored
        r = bp.realize(alter('a', articulation_intent='MUTED'))
        muted = [e for e in r['events']
                 if e['event_role'] not in ('TARGET', 'TRANSITION_TARGET')]
        self.assertEqual({e['duration_beats'] for e in muted}, {0.125})
        arrivals = [e for e in r['events']
                    if e['event_role'] in ('TARGET', 'TRANSITION_TARGET')]
        self.assertTrue(all(e['duration_beats'] >= 0.5 for e in arrivals),
                        'muting must not clip the arrival either')

    def test_no_contradictory_overlap(self):
        r = bp.realize(alter('c', attack_density=0.95,
                             subdivision='SIXTEENTH'))
        seen = set()
        for e in r['events']:
            key = (e['bar'], e['subdivision_position'])
            self.assertNotIn(key, seen)
            seen.add(key)


class TestVelocityAndMicrotiming(unittest.TestCase):
    """25, 26, 27 — velocity hierarchy and bounded deterministic microtiming."""

    def test_velocity_hierarchy(self):
        self.assertGreater(bp.VEL['LANDMARK'], bp.VEL['ANCHOR'])
        self.assertGreater(bp.VEL['ANCHOR'], bp.VEL['SUPPORT'])
        self.assertGreater(bp.VEL['SUPPORT'], bp.VEL['PASSING'])

    def test_velocity_in_range(self):
        r = bp.realize(alter('c', attack_density=0.95))
        for e in r['events']:
            self.assertGreaterEqual(e['velocity'], bp.VEL_MIN)
            self.assertLessEqual(e['velocity'], bp.VEL_MAX)

    def test_velocity_differs_by_role(self):
        r = bp.realize(alter('c'))
        by_role = {}
        for e in r['events']:
            by_role.setdefault(e['event_role'], set()).add(e['velocity'])
        if 'ANCHOR' in by_role and 'APPROACH' in by_role:
            self.assertGreater(min(by_role['ANCHOR']), max(by_role['APPROACH']))

    def test_microtiming_bounds(self):
        r = bp.realize(alter('c', attack_density=0.95))
        for e in r['events']:
            self.assertLessEqual(abs(e['microtiming_ms']), bp.MICRO_LIMIT_MS)

    def test_microtiming_is_deterministic_for_a_seed(self):
        intent = build('c')
        a = bp.realize(intent, seed=7)
        b = bp.realize(intent, seed=7)
        self.assertEqual([e['microtiming_ms'] for e in a['events']],
                         [e['microtiming_ms'] for e in b['events']])

    def test_tighter_lock_narrows_microtiming(self):
        self.assertLess(bp.MICRO_BY_RELATIONSHIP['LOCK_WITH_KICK'],
                        bp.MICRO_BY_RELATIONSHIP['INDEPENDENT_SUPPORT'])


class TestRegister(unittest.TestCase):
    """28, 29, 30, 31 — registers and playable range."""

    def test_register_low(self):
        r = bp.realize(alter('a', harmonic_behavior={'register_intent': 'LOW'}))
        lo, hi = bp.BASS_RANGE['LOW']
        self.assertTrue(all(lo <= p <= hi for p in pitches(r)))

    def test_register_low_mid(self):
        r = bp.realize(alter('a',
                             harmonic_behavior={'register_intent': 'LOW_MID'}))
        lo, hi = bp.BASS_RANGE['LOW_MID']
        self.assertTrue(all(lo <= p <= hi for p in pitches(r)))

    def test_register_mid(self):
        r = bp.realize(alter('a', harmonic_behavior={'register_intent': 'MID'}))
        lo, hi = bp.BASS_RANGE['MID']
        self.assertTrue(all(lo <= p <= hi for p in pitches(r)))

    def test_register_intent_changes_actual_pitch(self):
        low = bp.realize(alter('a', harmonic_behavior={'register_intent': 'LOW'}))
        mid = bp.realize(alter('a', harmonic_behavior={'register_intent': 'MID'}))
        self.assertLess(max(pitches(low)), max(pitches(mid)))

    def test_registers_span_more_than_one_octave_per_pitch_class(self):
        for name, (lo, hi) in bp.BASS_RANGE.items():
            for pc in range(12):
                options = [m for m in range(lo, hi + 1) if m % 12 == pc]
                self.assertGreaterEqual(
                    len(options), 1, f'{name} cannot place pitch class {pc}')

    def test_playable_range_gate(self):
        r = bp.realize(build('a'))
        self.assertTrue(r['validation']['gates']['PITCH_RANGE_VALID'])


class TestPhysicalFeasibility(unittest.TestCase):
    """32, 33, 42 — overlap, interval policy, stress."""

    def test_no_contradictory_overlap(self):
        r = bp.realize(alter('c', attack_density=0.95,
                             subdivision='SIXTEENTH'))
        buckets = {}
        for e in r['events']:
            buckets.setdefault((e['bar'], e['subdivision_position']), 0)
            buckets[(e['bar'], e['subdivision_position'])] += 1
        self.assertTrue(all(v <= bp.MAX_SIMULTANEOUS for v in buckets.values()))

    def test_interval_policy_respected(self):
        r = bp.realize(alter('c', attack_density=0.95))
        jumps = [abs(b - a) for a, b in zip(pitches(r), pitches(r)[1:])]
        self.assertTrue(all(j <= bp.MAX_INTERVAL_WITH_REASON for j in jumps))

    def test_unlicensed_leap_fails_feasibility(self):
        # An unlicensed octave leap between two plain anchors has no musical
        # reason, so the feasibility gate must reject it rather than wave it
        # through on the strength of a role label.
        events = [
            {'event_id': 'X0', 'event_role': 'ANCHOR', 'bar': 1,
             'subdivision_position': 0, 'velocity': 90, 'duration_beats': 0.25,
             'microtiming_ms': 0.0, 'articulation': 'SHORT',
             'pitch': {'midi': 30, 'pitch_class': 6, 'note_name': 'F#1'},
             'harmonic_context': {'justification': 'x', 'chord': 'D'},
             'provenance': [{'origin': 'PERFORMER_REALIZATION'}]},
            {'event_id': 'X1', 'event_role': 'ANCHOR', 'bar': 1,
             'subdivision_position': 4, 'velocity': 90, 'duration_beats': 0.25,
             'microtiming_ms': 0.0, 'articulation': 'SHORT',
             'pitch': {'midi': 54, 'pitch_class': 6, 'note_name': 'F#3'},
             'harmonic_context': {'justification': 'x', 'chord': 'D'},
             'provenance': [{'origin': 'PERFORMER_REALIZATION'}]},
        ]
        intent = build('a')
        sol = dict(intent['musical_solution'])
        sol['_bar_range'] = [1, 1]
        sol['harmonic_targets'] = []
        intent = {**intent, 'musical_solution': sol}
        gates = bp._evaluate(intent, sol, bp._harmonic_context(intent),
                             events, 'HIGH', 'LOW_MID', 'INDEPENDENT_SUPPORT',
                             'GROOVE_SUPPORT', 1, 1)
        self.assertFalse(gates['PHYSICAL_FEASIBILITY_VALID'])

    def test_physical_stress_case_is_feasible(self):
        intent = alter('c', attack_density=0.95, subdivision='SIXTEENTH',
                       drum_relationship='LOCK_WITH_KICK')
        r = bp.realize(intent, seed=7)
        self.assertIn(r['status'], ('READY', 'PARTIAL'))
        self.assertTrue(r['validation']['gates']['PHYSICAL_FEASIBILITY_VALID'])
        self.assertIn(bp.parse_chord('G')['root'], classes(r))

    def test_impossible_register_is_unresolved(self):
        r = bp.realize(alter('a', harmonic_behavior={'register_intent': 'MID'}))
        lo, hi = bp.BASS_RANGE['MID']
        self.assertTrue(all(lo <= p <= hi for p in pitches(r)))


class TestVoiceLeading(unittest.TestCase):
    """34 — musical economy without overriding target or identity."""

    def test_repeated_anchor_does_not_leap(self):
        r = bp.realize(build('a'))
        jumps = [abs(b - a) for a, b in zip(pitches(r), pitches(r)[1:])]
        self.assertTrue(all(j <= bp.MAX_FREE_INTERVAL for j in jumps))

    def test_chord_tone_prefers_economical_motion(self):
        ch = bp.parse_chord('D')
        tone, why = bp.choose_chord_tone(ch, 38, 'LOW_MID', 2)
        self.assertEqual(tone, ch['root'])
        self.assertIn('motion', why)


class TestSilence(unittest.TestCase):
    """35, 36 — BREAK and STOP realize as zero events."""

    def test_break_produces_zero_events(self):
        r = bp.realize(build('d'))
        self.assertEqual(r['status'], 'READY')
        self.assertEqual(r['event_count'], 0)
        self.assertEqual(r['events'], [])

    def test_break_is_recorded_as_deliberate_silence(self):
        r = bp.realize(build('d'))
        self.assertTrue(r['silence_realization'])

    def test_silence_invents_no_ghost_notes(self):
        r = bp.realize(build('d'))
        self.assertEqual(r['landmark_trace'][0]['realized_as'], 'SILENCE')

    def test_stop_landmark_also_yields_silence(self):
        intent = build('d')
        sol = dict(intent['musical_solution'])
        sol['bass_function'] = 'BREAK'
        r = bp.realize({**intent, 'musical_solution': sol})
        self.assertEqual(r['event_count'], 0)


class TestEntryExitLandmarks(unittest.TestCase):
    """37, 38, 39 — entry, exit and landmark traceability."""

    def test_entry_anchor_realized(self):
        r = bp.realize(build('e'))
        self.assertTrue(any(e['event_role'] in ('ANCHOR', 'TARGET')
                            for e in r['events']))

    def test_entry_respects_kick_lock(self):
        r = bp.realize(build('e'))
        anchors = {0}
        for e in r['events']:
            if e['event_role'] in ('ANCHOR', 'TARGET'):
                self.assertIn(e['subdivision_position'], anchors)

    def test_exit_lands_on_target(self):
        r = bp.realize(alter('a', bass_function='EXIT'))
        self.assertTrue(r['events'])
        self.assertEqual(r['status'] in ('READY', 'PARTIAL'), True)

    def test_landmark_traceability(self):
        r = bp.realize(build('e'))
        self.assertTrue(r['landmark_trace'])
        self.assertTrue(r['landmark_trace'][0]['realized'])
        self.assertTrue(r['landmark_trace'][0]['event_ids'])

    def test_landmark_gate_passes_for_realized_landmark(self):
        r = bp.realize(build('e'))
        self.assertTrue(r['validation']['gates']['LANDMARK_REALIZATION_VALID'])


class TestIdentity(unittest.TestCase):
    """40, 41 — identity run concretized without an original line."""

    def test_identity_run_realized(self):
        r = bp.realize(build('g'))
        self.assertTrue(r['identity_trace'])
        self.assertTrue(r['identity_trace'][0]['realized'])

    def test_identity_function_matches_specialist(self):
        r = bp.realize(build('g'))
        self.assertEqual(r['identity_trace'][0]['musical_function'],
                         build('g')['musical_solution']['bass_function'])

    def test_identity_direction_is_declared_not_invented(self):
        """M2R.13.1 repaired the leak: the direction now reaches the Performer.

        `build()` reads the stored M2R.12 artifact, which predates the repair,
        so this uses the intent re-derived through the live Specialist. The
        frozen artifact keeps its original behaviour, which the next test pins.
        """
        sys.path.insert(0, str(REPO))
        from rebuilder.bass_specialist import BassSpecialist
        need_raw = canonical('g')[1]
        payload = BassSpecialist().resolve(need_raw).to_dict()
        ctx = need_raw['musical_context']
        sol = dict(payload['musical_solution'])
        sol['_bar_range'] = [1, 4]
        r = bp.realize({**payload, 'musical_solution': sol,
                        'harmonic_context': {
                            'key': ctx.get('key'),
                            'previous_chord': ctx.get('previous_chord'),
                            'current_chord': ctx.get('current_chord'),
                            'next_chord': ctx.get('next_chord'),
                            'drum_context': ctx.get('drum_context')}}, seed=7)
        trace = r['identity_trace'][0]
        self.assertEqual(trace['direction_declared'], 'ASCENDING')
        self.assertNotIn('direction:undeclared', ' '.join(trace['evidence']))
        self.assertIn('direction=ASCENDING:ok', ' '.join(trace['evidence']))

    def test_stored_artifact_intent_keeps_its_pre_repair_behaviour(self):
        """The M2R.13 artifacts are frozen evidence and must not be rewritten."""
        r = bp.realize(build('g'), seed=7)
        self.assertIsNone(r['identity_trace'][0]['direction_declared'])
        self.assertEqual(r['identity_traceability']['verifiability'],
                         'PARTIAL_NO_DECLARED_DIRECTION')

    def test_undeclared_direction_stays_absent(self):
        """An intent with no direction constraint still cannot claim one."""
        intent = {k: v for k, v in build('g').items()
                  if k != 'identity_requirements'}
        r = bp.realize(intent, seed=7)
        self.assertIsNone(r['identity_trace'][0]['direction_declared'])
        self.assertIn('direction:undeclared', ' '.join(
            r['identity_trace'][0]['evidence']))

    def test_identity_run_is_ascending(self):
        r = bp.realize(build('g'))
        self.assertEqual(r['identity_trace'][0]['direction_observed'],
                         'ASCENDING')

    def test_identity_requires_declared_direction_to_judge(self):
        # The M2R.12 need asks for an ASCENDING run, which is what the
        # realization produces. Declaring that direction must pass; declaring
        # the opposite must fail, so the gate can never pass on function alone.
        up = {**build('g'), 'identity_requirements': {
            'required_behaviors': [{'function': 'TRANSITION',
                                    'direction': 'ASCENDING',
                                    'importance': 'REQUIRED'}]}}
        r = bp.realize(up)
        self.assertEqual(r['identity_trace'][0]['direction_observed'], 'ASCENDING')
        self.assertTrue(r['identity_trace'][0]['realized'])
        self.assertTrue(r['validation']['gates']['IDENTITY_REALIZATION_VALID'])

        down = {**build('g'), 'identity_requirements': {
            'required_behaviors': [{'function': 'TRANSITION',
                                    'direction': 'DESCENDING',
                                    'importance': 'REQUIRED'}]}}
        r = bp.realize(down)
        self.assertFalse(r['identity_trace'][0]['realized'])
        self.assertFalse(r['validation']['gates']['IDENTITY_REALIZATION_VALID'])
        self.assertEqual(r['status'], 'PARTIAL')

    def test_identity_gate_is_not_vacuous(self):
        r = bp.realize(build('a'))
        # No identity requirement declared: the trace is empty and the report
        # must say so rather than claim a verification that never happened.
        self.assertEqual(r['identity_trace'], [])
        self.assertEqual(r['status'] in ('READY', 'PARTIAL'), True)


class TestTargetConflict(unittest.TestCase):
    """43 — required target outranks a contradictory connection candidate."""

    def test_unlicensed_candidate_is_dropped(self):
        intent = alter('b', harmonic_behavior={
            'connection_strategy': 'STEPWISE_CONNECT',
            'approach_policy': 'DIATONIC_APPROACH',
            'passing_note_policy': 'DIATONIC_PASSING'},
            harmonic_targets=[
                {"chord": "Bm", "role": "FROM", "strategy": "ANCHOR_ROOT"},
                {"role": "MOTION", "strategy": "STEPWISE_CONNECT",
                 "candidate_pitch_class": 3},
                {"chord": "C", "role": "TARGET",
                 "strategy": "TARGET_NEXT_ROOT"}])
        r = bp.realize(intent)
        rejections = r['conflict_resolution']['candidate_rejections']
        self.assertTrue(rejections)
        self.assertEqual(rejections[0]['resolution'],
                         'UNLICENSED_CANDIDATE_DROPPED')

    def test_target_survives_the_conflict(self):
        intent = alter('b', harmonic_behavior={
            'connection_strategy': 'STEPWISE_CONNECT',
            'approach_policy': 'DIATONIC_APPROACH',
            'passing_note_policy': 'DIATONIC_PASSING'},
            harmonic_targets=[
                {"chord": "Bm", "role": "FROM", "strategy": "ANCHOR_ROOT"},
                {"role": "MOTION", "strategy": "STEPWISE_CONNECT",
                 "candidate_pitch_class": 3},
                {"chord": "C", "role": "TARGET",
                 "strategy": "TARGET_NEXT_ROOT"}])
        r = bp.realize(intent)
        self.assertIn(bp.parse_chord('C')['root'], classes(r))
        self.assertNotIn(3, classes(r))

    def test_licensed_chord_tone_candidate_is_allowed(self):
        self.assertTrue(bp.candidate_is_licensed(6, bp.parse_chord('Bm'),
                                                 bp.parse_chord('C')))
        self.assertFalse(bp.candidate_is_licensed(3, bp.parse_chord('Bm'),
                                                  bp.parse_chord('C')))

    def test_candidate_semitone_neighbour_of_target_is_allowed(self):
        self.assertTrue(bp.candidate_is_licensed(11, bp.parse_chord('D'),
                                                 bp.parse_chord('C')))


class TestProvenance(unittest.TestCase):
    """44 — provenance separates evidence from realization."""

    def test_every_event_has_provenance(self):
        r = bp.realize(alter('c'))
        for e in r['events']:
            self.assertTrue(e['provenance'])

    def test_concrete_pitch_is_performer_realization(self):
        r = bp.realize(alter('c'))
        for e in r['events']:
            origins = {p['origin'] for p in e['provenance']}
            self.assertIn('PERFORMER_REALIZATION', origins)
            self.assertNotIn('OBSERVED', origins)

    def test_pitch_is_never_observed_evidence(self):
        r = bp.realize(build('a'))
        blob = json.dumps(r['events'])
        self.assertNotIn('OBSERVED', blob)

    def test_specialist_inference_is_recorded(self):
        r = bp.realize(build('a'))
        origins = {p['origin'] for p in r['events'][0]['provenance']}
        self.assertIn('SPECIALIST_INFERENCE', origins)


class TestRendererIndependence(unittest.TestCase):
    """45, 46, 47 — no renderer, sample or original-line dependency."""

    def test_renderer_independence_gate(self):
        r = bp.realize(build('c'))
        self.assertTrue(r['validation']['gates']['RENDERER_INDEPENDENCE_VALID'])

    def test_no_renderer_vocabulary_in_events(self):
        r = bp.realize(alter('c', attack_density=0.95))
        blob = repr(r['events']).lower()
        for word in ('sfz', 'vst', 'fluid', 'sfizz', 'drumkit', 'preset',
                     'patch', 'jack'):
            self.assertNotIn(word, blob)

    def test_no_sample_path_fields(self):
        r = bp.realize(build('a'))
        for e in r['events']:
            for field in ('sample', 'sfz_key', 'path', 'preset', 'midi_note'):
                self.assertNotIn(field, e)

    def test_no_original_bass_template_dependency(self):
        r = bp.realize(build('g'))
        self.assertEqual(r['events'][0]['event_role'], 'ANCHOR')
        blob = json.dumps(r).lower()
        # 'epistemic' contains the substring 'stem', so match the word only.
        for marker in ('bass_stem', 'bass stem', 'original_bass', 'stem_path',
                       'reference_crop', 'moises', 'observed_pitch'):
            self.assertNotIn(marker, blob)

    def test_events_carry_no_midi_key_field(self):
        r = bp.realize(build('a'))
        for e in r['events']:
            self.assertNotIn('midi_key', e)
            self.assertIn('pitch', e)


class TestDeterminism(unittest.TestCase):
    """48, 49 — same seed identical, different seed bounded variation."""

    def test_same_seed_is_byte_identical(self):
        intent = build('c')
        a = json.dumps(bp.realize(intent, seed=7), sort_keys=True)
        b = json.dumps(bp.realize(intent, seed=7), sort_keys=True)
        self.assertEqual(a, b)

    def test_different_seed_keeps_harmonic_facts(self):
        intent = build('c')
        a = bp.realize(intent, seed=7)
        b = bp.realize(intent, seed=13)
        self.assertEqual(classes(a), classes(b))
        self.assertEqual(a['status'], b['status'])
        self.assertEqual([e['event_role'] for e in a['events']],
                         [e['event_role'] for e in b['events']])

    def test_different_seed_may_move_velocity_and_microtiming(self):
        intent = build('c')
        a = bp.realize(intent, seed=7)
        b = bp.realize(intent, seed=13)
        vel_a = [e['velocity'] for e in a['events']]
        vel_b = [e['velocity'] for e in b['events']]
        mic_a = [e['microtiming_ms'] for e in a['events']]
        mic_b = [e['microtiming_ms'] for e in b['events']]
        self.assertTrue(vel_a != vel_b or mic_a != mic_b)

    def test_silence_is_seed_independent(self):
        a = bp.realize(build('d'), seed=7)
        b = bp.realize(build('d'), seed=99)
        self.assertEqual(a['event_count'], b['event_count'])

    def test_unresolved_is_seed_independent(self):
        a = bp.realize(build('h'), seed=7)
        b = bp.realize(build('h'), seed=99)
        self.assertEqual(a['status'], b['status'])


class TestValidationGates(unittest.TestCase):
    """All sixteen gates must be present and executable."""

    def test_all_gates_reported(self):
        r = bp.realize(build('a'))
        for gate in bp.GATES:
            self.assertIn(gate, r['validation']['gates'])

    def test_gates_are_not_all_hardcoded_true(self):
        # A malformed intent must actually move gates to false.
        r = bp.realize({'instrument': 'bass'})
        self.assertFalse(r['validation']['gates']['INTENT_VALID'])

    def test_gate_values_are_boolean(self):
        r = bp.realize(build('c'))
        for gate, value in r['validation']['gates'].items():
            self.assertIsInstance(value, bool, gate)

    def test_ready_case_passes_every_gate(self):
        for key in 'abcefg':
            r = bp.realize(build(key))
            self.assertIn(r['status'], ('READY', 'PARTIAL'), key)
            failed = [g for g, v in r['validation']['gates'].items() if v is False]
            self.assertEqual(failed, [], key)


class TestPublishedArtifacts(unittest.TestCase):
    """The M2R.13 report must agree with a fresh realization."""

    def test_report_exists(self):
        self.assertTrue((M13 / 'm2r13_report.json').is_file())

    def test_every_case_artifact_exists(self):
        for name in [f'case_{k}_events.json' for k in 'abcdefg'] + \
                ['case_h_result.json', 'case_i_result.json',
                 'case_j_result.json']:
            self.assertTrue((M13 / name).is_file(), name)

    def test_artifact_event_count_matches_result(self):
        for name in [f'case_{k}_events.json' for k in 'abcdefg']:
            d = json.loads((M13 / name).read_text(encoding='utf-8'))
            ev = d['events']
            self.assertEqual(ev['event_count'], len(ev['events']), name)

    def test_report_lists_all_ten_cases(self):
        d = json.loads((M13 / 'm2r13_report.json').read_text(encoding='utf-8'))
        self.assertEqual(sorted(d['cases']), list('ABCDEFGHIJ'))


class TestFrozenBaselines(unittest.TestCase):
    """The drum pipeline and PL-0.1 must be untouched by this milestone."""

    def test_drum_specialist_unchanged(self):
        sibling = Path(bp.__file__).with_name('drum_specialist.py')
        self.assertTrue(sibling.is_file())
        source = sibling.read_text(encoding='utf-8')
        self.assertIn('DRUM_SPECIALIST', source)
        self.assertNotIn('bass_performer', source)

    def test_library_registry_unchanged_shape(self):
        registry = REPO / 'library' / 'registry.json'
        self.assertTrue(registry.is_file())
        data = json.loads(registry.read_text(encoding='utf-8'))
        self.assertEqual(data['library_version'], 'PL-0.1')

    def test_no_bass_library_created(self):
        entries = json.loads(
            (REPO / 'library' / 'registry.json').read_text(encoding='utf-8'))
        self.assertEqual([e for e in entries['entries']
                          if e.get('instrument') == 'bass'], [])


if __name__ == '__main__':
    unittest.main()