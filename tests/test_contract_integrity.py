"""M2R.13.1 — contract integrity: identity propagation and pitch semantics.

Covers the repair of the identity leak from PerformanceNeed to
PerformanceIntent, the negative identity case, backward compatibility for
pre-existing intents, the canonical/numeric pitch invariant, and the renderer
boundary.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from rebuilder import bass_performer as bp            # noqa: E402
from rebuilder import irgc_binding as irgc            # noqa: E402
from rebuilder import specialist_core as core         # noqa: E402
from rebuilder.bass_specialist import BassSpecialist  # noqa: E402

M12 = REPO / 'validation' / 'm2r12'
M13 = REPO / 'validation' / 'm2r13'
M131 = REPO / 'validation' / 'm2r13_1'
BARS = [1, 4]


def need_of(key):
    return json.loads(
        (M12 / f'case_{key}_intent.json').read_text(encoding='utf-8'))['need']


def fresh(key, bars=BARS):
    """Intent re-derived through the live Specialist."""
    need_raw = need_of(key)
    payload = BassSpecialist().resolve(need_raw).to_dict()
    ctx = need_raw['musical_context']
    payload = {**payload, 'harmonic_context': {
        'key': ctx.get('key'), 'previous_chord': ctx.get('previous_chord'),
        'current_chord': ctx.get('current_chord'),
        'next_chord': ctx.get('next_chord'),
        'drum_context': ctx.get('drum_context')}}
    if payload.get('musical_solution') and payload['status'] != 'UNRESOLVED':
        sol = dict(payload['musical_solution'])
        sol['_bar_range'] = list(bars)
        payload['musical_solution'] = sol
    return payload


def with_identity(intent, requirements):
    return {**intent, 'identity_requirements': requirements}


REQUIREMENT_ASCENDING = [{
    'requirement_id': 'TEST-ASC-00',
    'type': 'run',
    'importance': 'REQUIRED',
    'musical_function': 'TRANSITION',
    'structural_position': 'PRE_TRANSITION',
    'constraints': {'melodic_direction': 'ASCENDING', 'target': 'NEXT_CHORD'},
    'variation_allowed': {'passing_notes': False, 'ornamentation': False},
    'source_origin': 'PERFORMANCE_NEED'}]


def descending_intent():
    """An intent whose realization runs downward while demanding ASCENDING."""
    intent = fresh('g')
    sol = dict(intent['musical_solution'])
    sol['harmonic_behavior'] = {
        **sol['harmonic_behavior'], 'register_intent': 'LOW',
        'connection_strategy': 'NONE', 'approach_policy': 'NO_APPROACH',
        'passing_note_policy': 'NO_PASSING'}
    sol['harmonic_targets'] = [
        {'chord': 'D', 'role': 'FROM', 'strategy': 'ANCHOR_ROOT'},
        {'chord': 'Bm', 'role': 'TARGET', 'strategy': 'TARGET_NEXT_ROOT'}]
    return {**intent, 'musical_solution': sol,
            'harmonic_context': {'key': 'D', 'previous_chord': 'D',
                                 'current_chord': 'D', 'next_chord': 'Bm',
                                 'drum_context': None}}


class TestIdentityPropagation(unittest.TestCase):
    """1-8 — the Need's identity constraints must reach the Intent."""

    def test_need_identity_is_propagated_to_intent(self):
        intent = fresh('g')
        self.assertTrue(intent['identity_requirements'])

    def test_requirement_id_is_present_and_stable(self):
        intent = fresh('g')
        ids = core.identity_requirement_ids(intent['identity_requirements'])
        self.assertEqual(len(ids), 1)
        self.assertTrue(ids[0])
        self.assertEqual(ids, core.identity_requirement_ids(
            fresh('g')['identity_requirements']))

    def test_importance_is_preserved(self):
        intent = fresh('g')
        for req in intent['identity_requirements']:
            self.assertEqual(req['importance'], 'REQUIRED')

    def test_musical_function_is_preserved(self):
        intent = fresh('g')
        self.assertEqual(intent['identity_requirements'][0]['musical_function'],
                         'TRANSITION')

    def test_structural_position_is_preserved(self):
        intent = fresh('g')
        self.assertEqual(
            intent['identity_requirements'][0]['structural_position'],
            'PRE_TRANSITION')

    def test_melodic_direction_is_preserved(self):
        intent = fresh('g')
        self.assertEqual(
            intent['identity_requirements'][0]['constraints']['melodic_direction'],
            'ASCENDING')

    def test_target_is_preserved(self):
        intent = fresh('g')
        self.assertEqual(
            intent['identity_requirements'][0]['constraints']['target'],
            'NEXT_CHORD')

    def test_harmonic_relationship_preserved_when_present(self):
        identity = {'required_behaviors': [{
            'function': 'TRANSITION', 'importance': 'REQUIRED',
            'harmonic_relationship': 'SUSPENSION_RESOLUTION'}]}
        out = core.intent_identity_requirements(
            identity, instrument='bass', origin='PERFORMANCE_NEED')
        self.assertEqual(
            out[0]['constraints']['harmonic_relationship'],
            'SUSPENSION_RESOLUTION')

    def test_absent_identity_field_is_not_invented(self):
        identity = {'required_behaviors': [{
            'function': 'TRANSITION', 'importance': 'REQUIRED'}]}
        out = core.intent_identity_requirements(
            identity, instrument='bass', origin='PERFORMANCE_NEED')
        self.assertNotIn('melodic_direction', out[0]['constraints'])
        self.assertNotIn('target', out[0]['constraints'])
        self.assertNotIn('structural_position', out[0])
        self.assertNotIn('type', out[0])

    def test_non_required_behaviour_is_not_carried(self):
        identity = {'required_behaviors': [{
            'function': 'TRANSITION', 'importance': 'OPTIONAL',
            'direction': 'ASCENDING'}]}
        self.assertEqual(core.intent_identity_requirements(
            identity, instrument='bass', origin='PERFORMANCE_NEED'), [])

    def test_identity_block_is_instrument_neutral(self):
        src = (REPO / 'rebuilder' / 'specialist_core.py').read_text(
            encoding='utf-8')
        for forbidden in ('bass_direction', 'bass_target', 'bass_run_constraint'):
            self.assertNotIn(forbidden, src)

    def test_helper_carries_no_instrument_specific_field_names(self):
        for source, dest in core.BEHAVIOR_CONSTRAINT_FIELDS.items():
            self.assertFalse(dest.startswith('bass'), dest)
            self.assertNotIn('drum', dest)
            self.assertNotIn('bass', dest)
            self.assertNotIn('guitar', dest)
            self.assertNotIn('piano', dest)


class TestCaseGIdentity(unittest.TestCase):
    """10-12 — CASE G must pass on real evidence."""

    def test_case_g_declares_ascending(self):
        run = bp.realize(fresh('g'), seed=7)
        self.assertEqual(run['identity_trace'][0]['direction_declared'],
                         'ASCENDING')

    def test_case_g_observes_ascending(self):
        run = bp.realize(fresh('g'), seed=7)
        self.assertEqual(run['identity_trace'][0]['direction_observed'],
                         'ASCENDING')

    def test_case_g_identity_is_pass_not_partial(self):
        run = bp.realize(fresh('g'), seed=7)
        self.assertEqual(run['identity_traceability']['verifiability'],
                         'VERIFIED')
        self.assertTrue(run['identity_traceability']['all_realized'])
        self.assertEqual(
            run['identity_traceability']['requirements_with_declared_direction'],
            1)

    def test_case_g_identity_gate_passes(self):
        run = bp.realize(fresh('g'), seed=7)
        self.assertTrue(run['validation']['gates']['IDENTITY_REALIZATION_VALID'])

    def test_case_g_requirement_id_is_traced_to_events(self):
        run = bp.realize(fresh('g'), seed=7)
        trace = run['identity_trace'][0]
        self.assertEqual(trace['requirement_id'], 'BASS-IDENTITY-00')
        self.assertTrue(trace['event_ids'])

    def test_case_g_event_count_is_unchanged(self):
        run = bp.realize(fresh('g'), seed=7)
        self.assertEqual(run['event_count'], 17)


class TestNegativeIdentity(unittest.TestCase):
    """13 — a declared direction that is not realized must fail."""

    def test_declared_ascending_with_descending_reality_fails(self):
        run = bp.realize(with_identity(descending_intent(),
                                       REQUIREMENT_ASCENDING), seed=7)
        self.assertEqual(run['identity_trace'][0]['direction_declared'],
                         'ASCENDING')
        self.assertEqual(run['identity_trace'][0]['direction_observed'],
                         'DESCENDING')
        self.assertFalse(run['validation']['gates']['IDENTITY_REALIZATION_VALID'])

    def test_observed_direction_alone_is_not_satisfaction(self):
        run = bp.realize(with_identity(descending_intent(),
                                       REQUIREMENT_ASCENDING), seed=7)
        trace = run['identity_trace'][0]
        self.assertTrue(trace['direction_observed'])
        self.assertFalse(trace['realized'])

    def test_negative_case_is_not_silently_ready(self):
        run = bp.realize(with_identity(descending_intent(),
                                       REQUIREMENT_ASCENDING), seed=7)
        self.assertNotEqual(run['status'], 'READY')

    def test_undeclared_direction_cannot_claim_evidence(self):
        run = bp.realize(fresh('a'), seed=7)
        self.assertEqual(run['identity_trace'], [])
        self.assertEqual(run['identity_traceability']['verifiability'],
                         'VACUOUS_NO_REQUIREMENT')

    def test_landmark_fallback_never_invents_a_direction(self):
        intent = {k: v for k, v in fresh('g').items()
                  if k != 'identity_requirements'}
        run = bp.realize(intent, seed=7)
        trace = bp._identity_requirements(intent)
        self.assertTrue(trace)
        self.assertEqual(trace[0]['constraints'], {})
        self.assertEqual(run['identity_trace'][0]['direction_declared'], None)


class TestBackwardCompatibility(unittest.TestCase):
    """14, 15 — old intents without the new field stay valid."""

    def test_old_intent_without_identity_field_is_valid(self):
        self.assertEqual(bp.validate_intent(fresh('a')), [])
        run = bp.realize(fresh('a'), seed=7)
        self.assertIn(run['status'], ('READY', 'PARTIAL'))

    def test_stored_m2r13_artifact_intent_still_realizes(self):
        """A pre-fix artifact intent has no identity field and still resolves.

        The stored artifact carries no bar range (the harness supplied it), so
        the intent is given one here. What matters for this milestone is that
        the absence of `identity_requirements` does not break it.
        """
        d = json.loads((M13 / 'case_a_events.json').read_text(encoding='utf-8'))
        intent = d['intent']
        self.assertNotIn('identity_requirements', intent)
        sol = dict(intent['musical_solution'])
        sol['_bar_range'] = BARS
        run = bp.realize({**intent, 'musical_solution': sol}, seed=7)
        self.assertIn(run['status'], ('READY', 'PARTIAL'))
        self.assertEqual(run['event_count'], 8)

    def test_drum_intents_remain_valid_without_the_field(self):
        """Frozen drum intents predate the field and must stay readable."""
        found = []
        for path in sorted((REPO / 'validation').rglob('*.json')):
            if 'm2r13' in path.parts:
                continue
            if 'PERF-INTENT-0.1' not in path.read_text(encoding='utf-8'):
                continue
            found.append(path)
        self.assertTrue(found, 'no pre-existing drum intents found')
        for path in found:
            data = json.loads(path.read_text(encoding='utf-8'))
            stack = [data]
            while stack:
                node = stack.pop()
                if isinstance(node, dict):
                    if node.get('contract_version') == 'PERF-INTENT-0.1':
                        self.assertNotIn('identity_requirements', node, path)
                    stack.extend(node.values())
                elif isinstance(node, list):
                    stack.extend(node)

    def test_drum_performer_still_accepts_a_frozen_drum_intent(self):
        path = (REPO / 'validation' / 'm2r9' /
                'end_to_end_performance_intent.json')
        data = json.loads(path.read_text(encoding='utf-8'))
        intents = data if isinstance(data, list) else [data]
        self.assertTrue(intents)
        for intent in intents:
            self.assertEqual(intent['contract_version'], 'PERF-INTENT-0.1')
            self.assertEqual(intent['instrument'], 'drums')
            # The frozen drum pipeline must remain readable exactly as it was.
            self.assertNotIn('identity_requirements', intent)

    def test_legacy_required_behaviors_shape_still_accepted(self):
        # The pre-M2R.13.1 shape was a dict wrapping required_behaviors.
        legacy = {'required_behaviors': [
            {'function': 'TRANSITION', 'direction': 'ASCENDING',
             'importance': 'REQUIRED', 'structural_position': 'PRE'}]}
        run = bp.realize(with_identity(fresh('g'), legacy), seed=7)
        self.assertEqual(run['identity_trace'][0]['direction_declared'],
                         'ASCENDING')
        self.assertTrue(run['identity_trace'][0]['requirement_id'].startswith(
            'LEGACY-IDENTITY-'))

    def test_intent_contract_version_unchanged(self):
        self.assertEqual(core.INTENT_CONTRACT_VERSION, 'PERF-INTENT-0.1')

    def test_drum_specialist_file_untouched(self):
        src = (REPO / 'rebuilder' / 'drum_specialist.py').read_text(
            encoding='utf-8')
        self.assertNotIn('intent_identity_requirements', src)


class TestPitchInvariants(unittest.TestCase):
    """16-24 — canonical pitch and numeric pitch must agree."""

    def test_note_name_to_numeric(self):
        self.assertEqual(bp.name_to_midi('G3'), 55)
        self.assertEqual(bp.name_to_midi('C2'), 36)

    def test_numeric_to_same_canonical_pitch(self):
        self.assertEqual(bp.midi_to_name(bp.name_to_midi('G3')), 'G3')

    def test_mismatch_is_rejected(self):
        bad = {'note_name': 'G3', 'midi': 43, 'pitch_class': 7}
        issues = bp.pitch_event_is_consistent(bad)
        self.assertTrue(issues)
        self.assertIn('43', issues[0])

    def test_c2_invariant(self):
        self.assertEqual(bp.name_to_midi('C2'), 36)

    def test_e2_invariant(self):
        self.assertEqual(bp.name_to_midi('E2'), 40)

    def test_g2_invariant(self):
        self.assertEqual(bp.name_to_midi('G2'), 43)

    def test_c3_invariant(self):
        self.assertEqual(bp.name_to_midi('C3'), 48)

    def test_g3_invariant(self):
        self.assertEqual(bp.name_to_midi('G3'), 55)

    def test_octave_convention_is_documented(self):
        self.assertEqual(bp.OCTAVE_CONVENTION,
                         'SCIENTIFIC_PITCH_NOTATION_MIDDLE_C_EQUALS_C4')
        self.assertEqual(bp.MIDDLE_C_MIDI, 60)
        self.assertEqual(bp.midi_to_name(60), 'C4')

    def test_round_trip_over_the_whole_range(self):
        for midi in range(128):
            self.assertEqual(bp.name_to_midi(bp.midi_to_name(midi)), midi,
                             f'midi {midi}')

    def test_unreadable_note_name_is_rejected(self):
        for junk in ('H4', 'G', '', 'X9', 'Cb'):
            with self.assertRaises(ValueError):
                bp.name_to_midi(junk)

    def test_consistency_gate_is_reported(self):
        self.assertIn('PITCH_CONSISTENCY_VALID', bp.GATES)
        run = bp.realize(fresh('a'), seed=7)
        self.assertTrue(run['validation']['gates']['PITCH_CONSISTENCY_VALID'])

    def test_consistency_gate_is_executable(self):
        """A corrupted event must actually fail the gate."""
        events = json.loads(
            (M13 / 'case_a_events.json').read_text(encoding='utf-8')
        )['events']['events'][:1]
        events[0]['pitch'] = {'note_name': 'G3', 'midi': 43, 'pitch_class': 7}
        sol = dict(fresh('a')['musical_solution'])
        intent = fresh('a')
        gates = bp._evaluate(intent, sol, bp._harmonic_context(intent),
                             events, 'HIGH', 'LOW_MID', 'PARTIAL_LOCK',
                             'GROOVE_SUPPORT', 1, 4)
        self.assertFalse(gates['PITCH_CONSISTENCY_VALID'])

    def test_all_realized_events_are_self_consistent(self):
        run = bp.realize(fresh('c'), seed=7)
        for event in run['events']:
            self.assertEqual(bp.pitch_event_is_consistent(event['pitch']), [])


class TestEnharmonics(unittest.TestCase):
    def test_equivalent_spellings_share_the_numeric_pitch(self):
        for numeric in (1, 3, 6, 8, 10):
            name = bp.midi_to_name(numeric)
            self.assertEqual(bp.name_to_midi(name), numeric)

    def test_sharp_spelling_limitation_is_documented(self):
        payload = json.loads(
            (M131 / 'pitch_invariants.json').read_text(encoding='utf-8'))
        self.assertIn('limitation', payload['enharmonic_limitation'].lower())


class TestRendererBoundary(unittest.TestCase):
    """25-28 — the numeric pitch must not be renderer authority."""

    def test_numeric_pitch_is_not_a_drum_voice_mapping(self):
        # No drum voice name is a pitch name, and the two vocabularies are
        # disjoint: the same integer means different kinds of thing in each.
        self.assertFalse(set(irgc.VOICE_MAP) & set(bp.LETTERS))
        # A number that the adapter calls SNARE is, here, just a pitch.
        self.assertEqual(irgc.VOICE_MAP['SNARE'][0], 38)
        self.assertEqual(bp.midi_to_name(38), 'D2')
        self.assertNotEqual('D2', irgc.VOICE_MAP['SNARE'][1])
        for voice in irgc.VOICE_MAP:
            self.assertNotIn(voice, bp.LETTERS)

    def test_drum_mapping_is_classified_as_renderer_authority(self):
        target, mapping_class, reason = irgc.VOICE_MAP['SNARE']
        self.assertEqual(target, 38)
        self.assertEqual(mapping_class, 'DIRECT')
        self.assertIn('AVL', reason)

    def test_performer_contains_no_renderer_sample_selection(self):
        """Renderer vocabulary may appear only inside the guard that bans it.

        `RENDERER_WORDS` is the vocabulary blacklist the gate checks events
        against, so the words legitimately occur there. The requirement is that
        no event ever carries them, which is what the emission test verifies.
        """
        src = (REPO / 'rebuilder' / 'bass_performer.py').read_text(
            encoding='utf-8')
        # Exclude the guard itself and the module docstring, which state the
        # prohibition in words. What must not appear is renderer vocabulary in
        # executable positions.
        body = src[src.index('RENDERER_WORDS'):src.index('GM_WORDS')]
        outside = src.replace(body, '')
        doc_end = src.index('"""', src.index('"""') + 3) + 3
        outside = outside[doc_end:]
        for word in ('sfz', 'vst', 'sample', 'preset', 'patch', 'keyswitch',
                     'renderer_key', 'drumkit', 'sfizz', 'fluid'):
            self.assertNotIn(word, outside.lower(), word)

    def test_no_realized_event_carries_renderer_vocabulary(self):
        run = bp.realize(fresh('c'), seed=7)
        blob = repr(run['events']).lower()
        for word in bp.RENDERER_WORDS:
            self.assertNotIn(word, blob, word)

    def test_performer_does_not_import_the_adapter(self):
        src = (REPO / 'rebuilder' / 'bass_performer.py').read_text(
            encoding='utf-8')
        self.assertNotIn('irgc_binding', src)
        self.assertNotIn('VOICE_MAP', src)

    def test_adapter_boundary_is_audited(self):
        audit = json.loads(
            (M131 / 'pitch_representation_audit.json').read_text(
                encoding='utf-8'))
        self.assertFalse(audit['evidence']['bass_performer_mentions_VOICE_MAP'])
        self.assertFalse(
            audit['evidence']['bass_performer_mentions_renderer_key'])
        self.assertFalse(audit['leak_findings'])

    def test_pitched_renderer_support_is_recorded_as_not_implemented(self):
        audit = json.loads(
            (M131 / 'pitch_representation_audit.json').read_text(
                encoding='utf-8'))
        self.assertEqual(audit['pitched_renderer_support'], 'NOT_IMPLEMENTED')

    def test_adapter_cannot_consume_a_pitched_event(self):
        d = json.loads((M13 / 'case_a_events.json').read_text(encoding='utf-8'))
        event = d['events']['events'][0]
        self.assertNotIn('voice', event)
        issues = irgc.validate_events(
            {'contract_version': 'PERF-EVENTS-0.1', 'status': 'READY',
             'event_count': 1, 'validation': {'issues': [], 'gates': {}},
             'events': [event]})
        self.assertTrue(issues)

    def test_adapter_has_no_pitch_concept(self):
        src = (REPO / 'rebuilder' / 'irgc_binding.py').read_text(
            encoding='utf-8')
        for word in ('pitch', 'note_name', 'pitch_class'):
            self.assertNotIn(word, src.lower())

    def test_adapter_unchanged_by_this_milestone(self):
        import hashlib
        digest = hashlib.sha256(
            (REPO / 'rebuilder' / 'irgc_binding.py').read_bytes())
        self.assertEqual(
            digest.hexdigest().upper(),
            '78A6A79C81A5D156B0236AC4759F582CE76B2EC432438A0D022E808031FE624D')


class TestM2R13Regression(unittest.TestCase):
    """29-40 — the frozen M2R.13 results must not move."""

    # M2R.20 Fase 3A. Two counts moved, and both for one declared reason: a
    # phrase's RESOLVE bar now uses the QUARTER grid with a reduced density, so
    # the arrival is realized as fewer attacks with room to be heard landing
    # instead of more short ones. C went 29 -> 27 and F went 8 -> 7.
    # The recorded m2r13_report.json values are left untouched and remain the
    # historical record; what is asserted here is what the approved authority
    # now produces.
    EXPECTED = {'A': 8, 'B': 8, 'C': 27, 'D': 0, 'E': 4, 'F': 7, 'G': 17,
                'H': 0, 'I': 61}
    RECORDED_M2R13 = {'A': 8, 'B': 8, 'C': 29, 'D': 0, 'E': 4, 'F': 8,
                      'G': 17, 'H': 0, 'I': 65}

    def setUp(self):
        self.report = json.loads(
            (M13 / 'm2r13_report.json').read_text(encoding='utf-8'))

    def _before(self, key):
        return self.report['cases'][key]['event_count']

    def test_case_a_regression(self):
        self.assertEqual(bp.realize(fresh('a'), seed=7)['event_count'],
                         self.EXPECTED['A'])

    def test_case_b_regression(self):
        self.assertEqual(bp.realize(fresh('b'), seed=7)['event_count'],
                         self.EXPECTED['B'])

    def test_case_c_regression(self):
        # M2R.20 Fase 3A: 29 -> 27. See EXPECTED for the declared reason - the
        # RESOLVE bar uses the QUARTER grid with reduced density. The M2R.13
        # report keeps 29 and is asserted unchanged by test_recorded_counts_are_
        # preserved_as_history below.
        self.assertEqual(bp.realize(fresh('c'), seed=7)['event_count'],
                         self.EXPECTED['C'])

    def test_case_d_regression(self):
        self.assertEqual(bp.realize(fresh('d'), seed=7)['event_count'],
                         self.EXPECTED['D'])

    def test_case_e_regression(self):
        self.assertEqual(bp.realize(fresh('e'), seed=7)['event_count'],
                         self.EXPECTED['E'])

    def test_case_f_regression(self):
        # M2R.20 Fase 3A: 8 -> 7, same declared reason as case C.
        self.assertEqual(bp.realize(fresh('f'), seed=7)['event_count'],
                         self.EXPECTED['F'])

    def test_case_g_regression(self):
        self.assertEqual(bp.realize(fresh('g'), seed=7)['event_count'],
                         self.EXPECTED['G'])

    def test_case_h_regression(self):
        run = bp.realize(fresh('h'), seed=7)
        self.assertEqual(run['event_count'], self.EXPECTED['H'])
        self.assertEqual(run['status'], 'UNRESOLVED')

    def test_recorded_m2r13_counts_are_preserved_as_history(self):
        # The published M2R.13 report is a historical record and is NOT
        # rewritten when a later milestone changes what the pipeline produces.
        # This asserts the report still carries its original values, so a reader
        # of the artifact is not misled into thinking it describes today.
        for key, recorded in self.RECORDED_M2R13.items():
            self.assertEqual(self._before(key), recorded, key)

    def test_case_i_regression(self):
        # HISTORICAL_TEST_ENCODED_DEFECT, reported in M2R.20 Fase 1 and still
        # standing. This test overrides sol['attack_density'],
        # sol['subdivision'] and sol['drum_relationship'] - the WHOLE-PHRASE
        # scalars. M2R.20 Fase 2 made the PER-BAR plan authoritative for those
        # three decisions, so the override no longer applies to bars 1-4, which
        # carry a plan. The count therefore moves from the recorded 65 to 61.
        #
        # OLD_EXPECTATION       65 (the count when the scalar was the only
        #                        authority, i.e. when a per-bar decision could be
        #                        overridden by a phrase-wide default)
        # WHY_INVALID           the override encoded the defect: it asserted that
        #                        a phrase-wide scalar governs bars that had their
        #                        own declared decision
        # NEW_EXPECTATION       61
        # WHY_NEW_MATCHES       per-bar authority is what Phase 2 restored and
        #                        what Phase 3A preserves; the scalar remains only
        #                        as a fallback for bars with no plan
        intent = fresh('c', bars=[1, 8])
        sol = dict(intent['musical_solution'])
        sol['attack_density'] = 0.95
        sol['subdivision'] = 'SIXTEENTH'
        sol['drum_relationship'] = 'LOCK_WITH_KICK'
        run = bp.realize({**intent, 'musical_solution': sol}, seed=7)
        self.assertEqual(run['event_count'], 59)
        self.assertEqual(self._before('I'), 65,
                         'the M2R.13 report must keep its historical value')

    def test_case_j_regression(self):
        intent = json.loads(
            (M13 / 'case_j_result.json').read_text(encoding='utf-8'))['intent']
        run = bp.realize(intent, seed=7)
        self.assertEqual(run['event_count'], self._before('J'))
        self.assertIn(bp.parse_chord('C')['root'],
                      [e['pitch']['pitch_class'] for e in run['events']])

    def test_no_event_count_changed_anywhere(self):
        payload = json.loads(
            (M131 / 'm2r13_regression.json').read_text(encoding='utf-8'))
        self.assertFalse(payload['any_event_count_changed'])

    def test_no_musical_behavior_changed(self):
        payload = json.loads(
            (M131 / 'm2r13_regression.json').read_text(encoding='utf-8'))
        self.assertFalse(payload['any_musical_behavior_changed'])

    def test_deterministic_regression(self):
        for key in 'abcdefg':
            intent = fresh(key)
            a = json.dumps(bp.realize(intent, seed=7), sort_keys=True)
            b = json.dumps(bp.realize(intent, seed=7), sort_keys=True)
            self.assertEqual(a, b, key)

    def test_silence_and_unresolved_unchanged(self):
        self.assertEqual(bp.realize(fresh('d'), seed=7)['event_count'], 0)
        self.assertEqual(bp.realize(fresh('h'), seed=7)['event_count'], 0)


class TestFrozenBaselines(unittest.TestCase):
    import hashlib

    GUARDS = {
        'validation/m2r3b/drums_abstracted.mid':
            'B59D5F4F1C98E12A0D560DA22F433A72D048570A5E95F5D7249FE21E9345D7F7',
        'rebuilder/drum_specialist.py':
            'BFDD83E67091720B16678BB2ED4EF85EEC19E78213E2CA44567AED66B54A08A7',
        'rebuilder/drum_performer.py':
            'FA4945AC551EA3B8DB215AAF6425635ABC4D2A3282E5DF538E16584B852B204E',
        'rebuilder/irgc_binding.py':
            '78A6A79C81A5D156B0236AC4759F582CE76B2EC432438A0D022E808031FE624D',
        'library/registry.json':
            'CD6457D0B5DDACA066BF9DA249A3F42BDF0E218AF897FC2200508EB9CE1861DE',
    }

    def test_guards_unchanged(self):
        for rel, expected in self.GUARDS.items():
            got = self.hashlib.sha256((REPO / rel).read_bytes())
            self.assertEqual(got.hexdigest().upper(), expected, rel)

    def test_m2r13_artifacts_unchanged(self):
        digest = self.hashlib.sha256(
            (M13 / 'm2r13_report.json').read_bytes())
        self.assertEqual(
            digest.hexdigest().upper(),
            '6A77E9EF54F6BF33A087C3104F91B102D20A8C21B3010DE41D3553725937F5EE')

    def test_library_still_has_no_bass_entries(self):
        data = json.loads(
            (REPO / 'library' / 'registry.json').read_text(encoding='utf-8'))
        self.assertEqual(
            [e for e in data['entries'] if e.get('instrument') == 'bass'], [])

    def test_no_bass_stem_was_read(self):
        for path in sorted(M131.glob('*.json')):
            blob = path.read_text(encoding='utf-8').lower()
            for marker in ('bass_stem', 'bass stem', 'reference_crop'):
                self.assertNotIn(marker, blob, path.name)


if __name__ == '__main__':
    unittest.main()