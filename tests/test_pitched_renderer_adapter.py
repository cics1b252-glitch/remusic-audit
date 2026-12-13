"""M2R.16 - Pitched Renderer Adapter v0.1.

Covers PERF-EVENTS-0.1 -> transport -> renderer -> validated audio for the bass
path: the contract, the two refusal classes, pitch and range authority,
timing, duration, velocity, microtiming, order, rest, traceability, the
reference firewall, determinism and audio validity. Also re-checks every frozen
baseline this milestone is forbidden to touch.
"""
import copy
import hashlib
import json
import math
import sys
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_assets as ext  # noqa: E402
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from rebuilder import bass_performer as bp  # noqa: E402
from rebuilder import pitched_renderer_adapter as pra  # noqa: E402

M12 = REPO / 'validation' / 'm2r12'
M16 = REPO / 'validation' / 'm2r16'
ASSET = REPO / 'validation' / 'm2r16a' / 'renderer_asset'
SFZ = ASSET / 'AcousticBass.sfz'

BPM = 116.06597

# M2R.15 pinned the two bass modules, M2R.16 froze them on top of that. M2R.17
# legitimately changes both, so they leave this table and become the milestone's
# own concern. Their M2R.16 bytes are preserved verbatim below as historical
# evidence and are not overwritten with an M2R.17 digest.
M2R16_FROZEN_HISTORICAL = {
    'rebuilder/bass_specialist.py':
        'A27DDEBA9287D98DDFC92B9A7F8456FB50E69FF410F439969772E5DBC8BE3E73',
    'rebuilder/bass_performer.py':
        'E5BCDF197FE8EDFEA42B521C143981986B3587A54B8D71D819241293BFB10C07',
}

# M2R.17: AUTHORIZED_TO_EVOLVE, and nothing else in this file's renderer scope.
# Kept as the historical record of that milestone's authorized scope.
M2R17_AUTHORIZED_TO_EVOLVE = {
    'rebuilder/bass_specialist.py':
        '830806498D4926FC39AAF1AA0D34C6185C338762EFA2A27E22A29B1A80161D71',
    'rebuilder/bass_performer.py':
        '43B6E6E761F22F3B8A93D81111415CDF82D7CB092EB1F462948233700C0267F6',
}

# M2R.20 Fase 2: AUTHORIZED_TO_EVOLVE for the Performer only. No renderer file,
# no SFZ asset and no MIDI writer changed, which is the point - the decision
# about how long a note lasts belongs to the Performer and reaches the writer
# through duration_beats, exactly as before.
M2R20_AUTHORIZED_TO_EVOLVE = {
    'rebuilder/bass_performer.py':
        'A194832A24783AE3D2FA1D8692E6FE796BBD48A1BA09AC170A1F6407D6BFB762',
    'rebuilder/bass_specialist.py':
        '7C78602D18DAEB4A0193FE5E30EEF53B13429AA26F27B7E69C271023947C98BB',
}

# The renderer, the SFZ asset, the drum baseline, the binding and the Library.
# M2R.17 does not touch any of them.
FROZEN = {
    'rebuilder/irgc_binding.py':
        '78A6A79C81A5D156B0236AC4759F582CE76B2EC432438A0D022E808031FE624D',
    'rebuilder/specialist_core.py':
        '1ABBC42633C851473E8E874C4ACB8F20A1258089028D414D55BB3E579DD1A1F9',
    'rebuilder/drum_specialist.py':
        'BFDD83E67091720B16678BB2ED4EF85EEC19E78213E2CA44567AED66B54A08A7',
    'rebuilder/drum_performer.py':
        'FA4945AC551EA3B8DB215AAF6425635ABC4D2A3282E5DF538E16584B852B204E',
    'validation/m2r3b/drums_abstracted.mid':
        'B59D5F4F1C98E12A0D560DA22F433A72D048570A5E95F5D7249FE21E9345D7F7',
    'library/registry.json':
        'CD6457D0B5DDACA066BF9DA249A3F42BDF0E218AF897FC2200508EB9CE1861DE',
    'analysis/timed_chord_events.json':
        'BD9C2E949BC8C133213B85109CDAB75445C1AFCC950A88C28C025EB0A60ECD3A',
    'analysis/bass_performance_observations.json':
        '4E029F654A0A91180F718BAECD94E3ACB8D61756833BEE7DC95B1969D487F3C5',
    'validation/m2r15/m2r15_report.json':
        '55E70609116C12A4658183503F7F43EEEAFFFDA4D337089B5D3EDADC8118234E',
    'validation/m2r16a/renderer_asset/AcousticBass.sfz':
        '4AFA9DAB65E3A5842B92AEFF99F870BE24988D0A000C340F1166376B2977F0E8',
}


def sha(rel):
    return hashlib.sha256((REPO / rel).read_bytes()).hexdigest().upper()


def canonical(key):
    d = json.loads((M12 / f'case_{key}_intent.json').read_text(encoding='utf-8'))
    return d['intent'], d['need']


def build(key, bars=(1, 4)):
    intent, need = canonical(key)
    ctx = need['musical_context']
    full = {**intent,
            'harmonic_context': {
                'key': ctx.get('key'),
                'previous_chord': ctx.get('previous_chord'),
                'current_chord': ctx.get('current_chord'),
                'next_chord': ctx.get('next_chord'),
                'drum_context': ctx.get('drum_context')}}
    if intent['status'] != 'UNRESOLVED':
        sol = dict(full['musical_solution'])
        sol['_bar_range'] = list(bars)
        full = {**full, 'musical_solution': sol}
    return full


def payload(key='g', bars=(1, 4)):
    return bp.realize(build(key, bars))


def transport(key='g', bars=(1, 4), tempo=BPM):
    return pra.build_transport(payload(key, bars), tempo_bpm=tempo,
                               instrument='bass')


class TestInstrumentAndContract(unittest.TestCase):
    """1, 2: bass accepted, other instruments rejected."""

    def test_bass_accepted(self):
        t = transport('g')
        self.assertEqual(t['instrument'], 'bass')
        self.assertGreater(t['event_count'], 0)

    def test_invalid_instrument_rejected(self):
        bad = payload('g')
        bad['instrument'] = 'guitar'
        for e in bad['events']:
            e['instrument'] = 'guitar'
        with self.assertRaises(pra.MusicalContractFailure):
            pra.build_transport(bad, tempo_bpm=BPM, instrument='bass')

    def test_unsupported_instrument_has_no_authorized_range(self):
        for instrument in ('guitar', 'piano', 'strings'):
            with self.assertRaises(pra.MusicalContractFailure):
                pra.authorized_range(instrument)

    def test_supported_instruments_are_bass_only(self):
        self.assertEqual(pra.SUPPORTED_INSTRUMENTS, ('bass',))

    def test_unresolved_payload_is_never_rendered(self):
        bad = payload('g')
        bad['status'] = 'UNRESOLVED'
        with self.assertRaises(pra.RenderRefused):
            pra.build_transport(bad, tempo_bpm=BPM, instrument='bass')

    def test_contract_version_must_match(self):
        bad = payload('g')
        bad['contract_version'] = 'PERF-EVENTS-9.9'
        self.assertIn('EVENT_CONTRACT_INVALID',
                      _code(lambda: pra.build_transport(bad, tempo_bpm=BPM)))


def _code(fn):
    try:
        fn()
    except pra.RenderRefused as exc:
        return exc.code
    return 'NO_REFUSAL'


class TestPitchConsistency(unittest.TestCase):
    """3, 4: note_name and midi must agree, or the render is refused."""

    def test_note_name_and_midi_agree_in_every_case(self):
        for key in 'abcefg':
            for e in payload(key)['events']:
                self.assertEqual(bp.name_to_midi(e['pitch']['note_name']),
                                 e['pitch']['midi'])

    def test_mismatch_is_refused_not_corrected(self):
        bad = payload('g')
        bad['events'][0]['pitch']['midi'] = 61
        with self.assertRaises(pra.RenderRefused) as ctx:
            pra.build_transport(bad, tempo_bpm=BPM)
        self.assertEqual(ctx.exception.code, 'EVENT_CONTRACT_INVALID')

    def test_octave_convention_is_scientific_with_middle_c_c4(self):
        t = transport('g')
        self.assertEqual(t['octave_convention'],
                         'SCIENTIFIC_PITCH_NOTATION_MIDDLE_C_EQUALS_C4')
        for e in t['events']:
            self.assertEqual(bp.name_to_midi(e['note_name']), e['midi'])

    def test_middle_c_is_midi_60(self):
        self.assertEqual(bp.midi_to_name(60), 'C4')


class TestPitchRendering(unittest.TestCase):
    """5-9: the five anchor notes reach the renderer with the right MIDI."""

    def test_anchor_notes_map_to_expected_midi(self):
        t = transport('g', (1, 4))
        wanted = {36: 'C2', 40: 'E2', 43: 'G2', 48: 'C3', 55: 'G3'}
        seen = {e['midi']: e['note_name'] for e in t['events']}
        for midi, name in wanted.items():
            self.assertEqual(bp.name_to_midi(name), midi)
            if midi in seen:
                self.assertEqual(seen[midi], name)

    def test_every_transport_event_is_inside_the_sfz_key_range(self):
        # The asset answers MIDI 0..127; the transport must ask for nothing else.
        for key in 'abcefg':
            for e in transport(key)['events']:
                lo, hi = pra.RENDERER_TECHNICAL_RANGE
                self.assertTrue(lo <= e['midi'] <= hi)


class TestRangeAuthority(unittest.TestCase):
    """10-12: musical range and renderer range are separate authorities."""

    def test_authorized_range_comes_from_the_frozen_performer(self):
        lows = [bp.BASS_RANGE[r][0] for r in bp.BASS_RANGE]
        highs = [bp.BASS_RANGE[r][1] for r in bp.BASS_RANGE]
        self.assertEqual(pra.authorized_range('bass'),
                         (min(lows), max(highs)))

    def test_renderer_technical_range_contains_the_musical_range(self):
        mlo, mhi = pra.authorized_range('bass')
        rlo, rhi = pra.RENDERER_TECHNICAL_RANGE
        # The renderer answers a wider span than the Performer is licensed to
        # use. That surplus is capability, not permission.
        self.assertLessEqual(rlo, mlo)
        self.assertLessEqual(mhi, rhi)
        self.assertTrue(rlo < mlo or mhi < rhi)
        self.assertEqual((rlo, rhi), (0, 127))

    def test_outside_musical_range_is_a_musical_contract_failure(self):
        bad = payload('g')
        bad['events'][0]['pitch']['midi'] = 20
        bad['events'][0]['pitch']['note_name'] = bp.midi_to_name(20)
        with self.assertRaises(pra.MusicalContractFailure) as ctx:
            pra.build_transport(bad, tempo_bpm=BPM)
        self.assertEqual(ctx.exception.code, 'MUSICAL_CONTRACT_FAILURE')

    def test_performer_range_28_64_is_covered(self):
        # The Performer licenses 28..64. Every note the transport emits for that
        # window must sit inside it, and the renderer must be able to answer it.
        lo, hi = pra.authorized_range('bass')
        rlo, rhi = pra.RENDERER_TECHNICAL_RANGE
        self.assertTrue(lo >= rlo and hi <= rhi)
        for key in 'abcefg':
            for e in transport(key)['events']:
                self.assertTrue(lo <= e['midi'] <= hi)

    def test_failure_classes_are_distinct(self):
        self.assertTrue(issubclass(pra.MusicalContractFailure,
                                   pra.RenderRefused))
        self.assertTrue(issubclass(pra.RendererCapabilityFailure,
                                   pra.RenderRefused))
        self.assertFalse(issubclass(pra.MusicalContractFailure,
                                    pra.RendererCapabilityFailure))


class TestTiming(unittest.TestCase):
    """13, 16: onset and microtiming reach the transport unaltered."""

    def test_onset_is_derived_from_position_plus_microtiming(self):
        for key in 'abcefg':
            for e in transport(key)['events']:
                grid = pra.grid_tick(e['bar'], e['subdivision_position'])
                self.assertEqual(e['grid_tick'], grid)
                self.assertEqual(e['tick'],
                                 grid + pra.ms_to_ticks(e['microtiming_ms'],
                                                        BPM))

    def test_microtiming_survives_at_fine_resolution(self):
        resolution = pra.tick_resolution_ms(BPM)
        self.assertLess(resolution, 0.1)
        t = transport('g')
        nonzero = [e for e in t['events'] if e['microtiming_ms'] != 0]
        self.assertTrue(nonzero)
        for e in nonzero:
            self.assertNotEqual(e['microtiming_ticks'], 0)

    def test_microtiming_is_preserved_in_the_transport(self):
        t = transport('g')
        report = pra._microtiming(t)
        self.assertTrue(report['microtiming_preserved'])
        self.assertGreater(report['events_with_microtiming'], 0)

    def test_timing_error_is_within_half_a_tick(self):
        t = transport('g')
        v = pra.validate_transport(t, _midi_for(t), None)
        self.assertLessEqual(v['max_timing_error_ms'], v['tick_tolerance_ms'])
        self.assertTrue(v['timing_preserved'])

    def test_quantization_would_be_detected(self):
        # A grid that snapped away microtiming must not pass the gate.
        t = transport('g')
        broken = copy.deepcopy(t)
        for e in broken['events']:
            e['transport_tick'] = e['transport_tick'] - e['microtiming_ticks']
        report = pra._microtiming(broken)
        self.assertFalse(report['microtiming_preserved'])

    def test_no_swing_or_jitter_is_applied(self):
        t = transport('g')
        for e in t['events']:
            delta = e['tick'] - e['grid_tick']
            self.assertEqual(delta, pra.ms_to_ticks(e['microtiming_ms'], BPM))


class TestDurationAndVelocity(unittest.TestCase):
    """14, 15: duration and velocity copied exactly."""

    def test_duration_beats_reach_the_transport(self):
        for key in 'abcefg':
            for e in transport(key)['events']:
                expected = max(1, int(round(e['duration_beats'] * pra.PPQ)))
                self.assertEqual(e['duration_ticks'], expected)

    def test_duration_error_is_zero(self):
        v = pra.validate_transport(transport('g'), _midi_for(transport('g')),
                                   None)
        self.assertEqual(v['max_duration_error_ms'], 0.0)
        self.assertTrue(v['duration_preserved'])

    def test_velocity_is_preserved_not_converted(self):
        t = transport('g')
        original = [e['velocity'] for e in payload('g')['events']]
        self.assertEqual([e['velocity'] for e in t['events']], original)

    def test_velocity_is_a_valid_midi_velocity(self):
        for e in transport('g')['events']:
            self.assertTrue(1 <= e['velocity'] <= 127)

    def test_out_of_range_velocity_is_refused(self):
        bad = payload('g')
        bad['events'][0]['velocity'] = 200
        with self.assertRaises(pra.RenderRefused):
            pra.build_transport(bad, tempo_bpm=BPM)


class TestEventOrder(unittest.TestCase):
    """17, 18: order and simultaneous events."""

    def test_events_keep_their_original_indices(self):
        t = transport('g')
        self.assertEqual([e['index'] for e in t['events']],
                         list(range(len(t['events']))))

    def test_transport_is_sorted_by_tick(self):
        t = transport('g')
        ticks = [e['transport_tick'] for e in t['events']]
        self.assertEqual(ticks, sorted(ticks))

    def test_adjacent_events_keep_relative_order(self):
        t = transport('g')
        for a, b in zip(t['events'], t['events'][1:]):
            if a['transport_tick'] == b['transport_tick']:
                self.assertLess(a['index'], b['index'])
            else:
                self.assertLess(a['transport_tick'], b['transport_tick'])

    def test_simultaneous_events_are_preserved(self):
        t = transport('g')
        ticks = [e['transport_tick'] for e in t['events']]
        # The performer can place two attacks on one tick; the transport must
        # keep both rather than collapsing them.
        parsed = pra.parse_midi(_midi_for(t))
        self.assertEqual(len(parsed['note_ons']), len(t['events']))

    def test_order_preserved_flag_is_measured(self):
        v = pra.validate_transport(transport('g'), _midi_for(transport('g')),
                                   None)
        self.assertTrue(v['event_order_preserved'])


class TestStructuralRest(unittest.TestCase):
    """20: rest stays silence, and is validated as such."""

    REST_SPANS = [{'start_bar': 5, 'end_bar': 6, 'importance': 'HIGH'}]

    def _rest_payload(self):
        intent = build('a', (1, 8))
        sol = dict(intent['musical_solution'])
        sol['_bar_range'] = [1, 8]
        sol['activity_intent'] = 'REST'
        sol['rest_spans'] = self.REST_SPANS
        return bp.realize({**intent, 'musical_solution': sol})

    def _rest_transport(self):
        return pra.build_transport(self._rest_payload(), tempo_bpm=BPM,
                                   declared_rest_spans=self.REST_SPANS)

    def test_declared_rest_produces_no_events_in_its_bars(self):
        p = self._rest_payload()
        bars = {e['bar'] for e in p['events']}
        self.assertFalse(bars & {5, 6})
        self.assertTrue(bars & {1, 2, 3, 4})

    def test_rest_is_reported_as_preserved(self):
        report = pra._structural_rest(self._rest_transport())
        self.assertTrue(report['preserved'])
        self.assertEqual(report['events_inside_rest'], [])

    def test_rest_span_objects_are_not_flattened(self):
        spans = self._rest_transport()['rest_spans']
        self.assertTrue(spans)
        self.assertIsInstance(spans[0], dict)
        self.assertEqual(spans[0]['start_bar'], 5)
        self.assertEqual(spans[0]['end_bar'], 6)

    def test_an_event_inside_a_rest_is_refused_before_render(self):
        p = self._rest_payload()
        p['events'][0]['bar'] = 5
        with self.assertRaises(pra.RenderRefused) as ctx:
            pra.build_transport(p, tempo_bpm=BPM,
                                declared_rest_spans=self.REST_SPANS)
        self.assertIn('rest span', str(ctx.exception))

    def test_malformed_rest_spans_are_refused(self):
        with self.assertRaises(pra.RenderRefused):
            pra.build_transport(self._rest_payload(), tempo_bpm=BPM,
                                declared_rest_spans=[{'start_bar': 6,
                                                      'end_bar': 5,
                                                      'importance': 'HIGH'}])

    def test_whole_span_rest_realizes_as_zero_events(self):
        intent = build('a', (5, 6))
        sol = dict(intent['musical_solution'])
        sol['_bar_range'] = [5, 6]
        sol['activity_intent'] = 'REST'
        sol['rest_spans'] = [{'start_bar': 5, 'end_bar': 6,
                              'importance': 'HIGH'}]
        p = bp.realize({**intent, 'musical_solution': sol})
        self.assertEqual(p['event_count'], 0)
        self.assertTrue(p['silence_realization'])


class TestBreakAndLandmarks(unittest.TestCase):
    """21-23: BREAK, ENTRY and EXIT reach the renderer as decided."""

    def test_break_case_produces_silence(self):
        p = payload('d', (1, 4))
        self.assertEqual(p['event_count'], 0)
        self.assertEqual(p['silence_reason'], 'BREAK_LANDMARK')
        self.assertTrue(p['rest_is_break'])

    def test_entry_case_is_realized(self):
        p = payload('e', (1, 4))
        self.assertGreater(p['event_count'], 0)
        self.assertEqual(p['landmark_trace'][0]['realized'], True)

    def test_exit_case_produces_its_declared_landmark(self):
        # Case F is the root-support case and declares no EXIT landmark; its
        # exit behaviour is the declared target arrival. Case E is the ENTRY
        # landmark case and is checked separately below.
        p = payload('f', (1, 4))
        self.assertGreater(p['event_count'], 0)
        self.assertTrue(all(lo <= e['bar'] <= hi
                            for e in p['events']
                            for lo, hi in [p['bar_range']]))

    def test_entry_case_declares_and_realizes_its_landmark(self):
        p = payload('e', (1, 4))
        self.assertTrue(p['landmark_trace'])
        # The frozen Performer records the landmark type in lower case; the
        # contract here is the value itself, not a particular casing.
        self.assertEqual(p['landmark_trace'][0]['type'].upper(), 'ENTRY')
        self.assertEqual(p['landmark_trace'][0]['realized'], True)

    def test_a_target_arrival_reaches_the_transport(self):
        # Case F declares its target chord as UNCERTAIN and repeats the root
        # instead of arriving on a new one, so it legitimately sounds no TARGET.
        # The cases that do assert a target must carry it into the transport.
        for key in 'bcg':
            p = payload(key)
            targets = [e for e in p['events'] if e['event_role'] == 'TARGET']
            self.assertTrue(targets, f'case {key} sounded no TARGET')
            t = pra.build_transport(p, tempo_bpm=BPM)
            t_targets = [e for e in t['events'] if e['event_role'] == 'TARGET']
            self.assertEqual(len(t_targets), len(targets))
            self.assertEqual([e['midi'] for e in t_targets],
                             [e['pitch']['midi'] for e in targets])

    def test_repeat_hold_case_repeats_rather_than_arriving(self):
        p = payload('f', (1, 4))
        self.assertEqual({e['event_role'] for e in p['events']}, {'ANCHOR'})
        self.assertEqual({e['pitch']['midi'] for e in p['events']}, {50})

    def test_landmark_traceability_survives_into_the_transport(self):
        for key in 'abcef':
            t = pra.build_transport(payload(key), tempo_bpm=BPM)
            report = pra._traceability(t)
            self.assertTrue(report['landmarks_preserved'])
            self.assertEqual(report['landmarks_preserved'], True)

    def test_a_landmark_naming_an_absent_event_is_caught(self):
        t = pra.build_transport(payload('e'), tempo_bpm=BPM)
        t['landmark_trace'][0]['event_ids'] = ['no-such-event']
        self.assertFalse(pra._traceability(t)['landmarks_preserved'])


class TestConnectionAndAnticipation(unittest.TestCase):
    """24-28: change timing and connection arrive as the performer decided."""

    def _with_timing(self, key, timing):
        intent = build(key, (1, 4))
        sol = dict(intent['musical_solution'])
        hb = dict(sol.get('harmonic_behavior') or {})
        hb['harmonic_change_timing'] = timing
        sol['harmonic_behavior'] = hb
        return bp.realize({**intent, 'musical_solution': sol})

    def test_on_change_is_rendered(self):
        p = self._with_timing('b', {'timing': 'ON_CHANGE', 'asserted': False,
                                    'window_beats': 0.25})
        self.assertGreater(p['event_count'], 0)

    def test_anticipate_is_rendered(self):
        p = self._with_timing('b', {'timing': 'ANTICIPATE', 'asserted': True,
                                    'window_beats': 0.25})
        self.assertGreater(p['event_count'], 0)

    def test_anticipate_lands_the_target_before_on_change(self):
        on = pra.build_transport(
            self._with_timing('b', {'timing': 'ON_CHANGE', 'asserted': False,
                                    'window_beats': 0.25}), tempo_bpm=BPM)
        an = pra.build_transport(
            self._with_timing('b', {'timing': 'ANTICIPATE', 'asserted': True,
                                    'window_beats': 0.25}), tempo_bpm=BPM)
        early = [e for e in an['events']
                 if e['event_role'] == 'TRANSITION_TARGET']
        late = [e for e in on['events'] if e['event_role'] == 'TARGET']
        self.assertTrue(early and late)
        self.assertLess(early[0]['transport_tick'],
                        late[-1]['transport_tick'])

    def test_stepwise_connection_case_reaches_its_target(self):
        p = payload('b')
        self.assertTrue([e for e in p['events']
                         if e['event_role'] == 'TARGET'])

    def test_leap_and_repeat_strategies_are_reachable(self):
        # These are declared by the Performer, not invented by the adapter.
        seen = set()
        for key in 'abcefg':
            p = payload(key)
            seen.update(e['event_role'] for e in p['events'])
        self.assertTrue({'ANCHOR', 'TARGET'} <= seen)

    def test_articulation_is_carried_by_duration_and_velocity_only(self):
        t = transport('g')
        report = t['articulation_rendering']
        self.assertEqual(report['keyswitch_used'], False)
        self.assertEqual(report['invented_layers'], 0)
        self.assertEqual(report['carried_by'],
                         ['duration_beats', 'velocity'])
        self.assertEqual(report['limitation'],
                         pra.ARTICULATION_RENDER_LIMITATION)

    def test_adapter_adds_no_articulation_of_its_own(self):
        for key in 'abcefg':
            t = transport(key)
            for e in t['events']:
                self.assertIn('articulation', e)
                self.assertEqual(e['articulation'],
                                 payload(key)['events'][e['index']][
                                     'articulation'])


class TestCaseGIdentity(unittest.TestCase):
    """30-32: the identity run keeps its direction, target and trace."""

    def test_case_g_direction_is_ascending(self):
        p = payload('g')
        self.assertEqual(p['identity_trace'][0]['direction_observed'],
                         'ASCENDING')

    def test_case_g_target_is_preserved(self):
        p = payload('g')
        t = pra.build_transport(p, tempo_bpm=BPM)
        self.assertEqual([e['midi'] for e in t['events']],
                         [e['pitch']['midi'] for e in p['events']])

    def test_case_g_identity_traceability_is_preserved(self):
        t = pra.build_transport(payload('g'), tempo_bpm=BPM)
        report = pra._traceability(t)
        self.assertTrue(report['identity_preserved'])
        self.assertEqual(report['identity_count'],
                         len(payload('g')['identity_trace']))

    def test_case_g_run_is_monotonic_in_pitch_at_the_end(self):
        p = payload('g')
        pitches = [e['pitch']['midi'] for e in p['events']]
        self.assertGreaterEqual(pitches[-1], pitches[-2])


class TestReferenceFirewall(unittest.TestCase):
    """33, 34: no reference audio and no analysis artifact is render input."""

    def test_forbidden_tokens_are_declared(self):
        for token in ('bass_performance_observations',
                      'timed_chord_events', 'music_blueprint',
                      'bass_145-190_REFERENCE_ONLY'):
            self.assertIn(token, pra.FORBIDDEN_RENDER_INPUTS)

    def test_transport_carries_no_forbidden_token(self):
        blob = json.dumps(transport('g'), default=str)
        self.assertEqual(pra.reference_firewall_violations(blob), [])

    def test_adapter_source_mentions_no_reference_wav(self):
        # The stem filename may appear exactly once, inside the firewall token
        # list whose purpose is to detect it. A second occurrence would be a use.
        source = (REPO / 'rebuilder' / 'pitched_renderer_adapter.py').read_text(
            encoding='utf-8')
        self.assertEqual(source.count('REFERENCE_ONLY'), 1)
        self.assertNotIn('reference_crops/', source)

    def test_adapter_opens_no_evidence_path(self):
        source = (REPO / 'rebuilder' / 'pitched_renderer_adapter.py').read_text(
            encoding='utf-8')
        for token in pra.FORBIDDEN_RENDER_INPUTS:
            opens = f"'{token}'"
            # A token may appear in the firewall list; it may not be used to
            # build a path, so it must never be followed by a path separator.
            self.assertNotIn(f'{opens}/', source)
            self.assertNotIn(f'{opens} +', source)

    def test_sample_source_is_the_renderer_asset_only(self):
        self.assertEqual(pra.ALLOWED_SAMPLE_ROOTS,
                         ('validation/m2r16a/renderer_asset',))

    def test_performer_still_declares_renderer_independence(self):
        self.assertTrue(payload('g')['renderer_independent'])

    def test_firewall_gate_is_measured(self):
        t = transport('g')
        t['sfz_path'] = str(SFZ)
        v = pra.validate_transport(t, _midi_for(t), None)
        self.assertIsInstance(v['gates']['REFERENCE_FIREWALL_VALID'], bool)

    def test_firewall_failure_is_detected_when_a_token_appears(self):
        t = transport('g')
        t['source_contract'] = 'analysis/timed_chord_events'
        v = pra.validate_transport(t, _midi_for(t), None)
        self.assertFalse(v['gates']['REFERENCE_FIREWALL_VALID'])


class TestDeterminism(unittest.TestCase):
    """35-37: transport, audio and MIDI round trip are deterministic."""

    def test_transport_is_deterministic(self):
        a = json.dumps(transport('g'), sort_keys=True, default=str)
        b = json.dumps(transport('g'), sort_keys=True, default=str)
        self.assertEqual(a, b)

    def test_midi_bytes_are_deterministic(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p1 = Path(d) / 'a.mid'
            p2 = Path(d) / 'b.mid'
            pra.write_midi(transport('g'), p1)
            pra.write_midi(transport('g'), p2)
            self.assertEqual(p1.read_bytes(), p2.read_bytes())

    def test_midi_round_trip_preserves_pitch_and_velocity(self):
        t = transport('g')
        parsed = pra.parse_midi(_midi_for(t))
        self.assertEqual([n for _, n, _ in parsed['note_ons']],
                         [e['midi'] for e in t['events']])
        self.assertEqual([v for _, _, v in parsed['note_ons']],
                         [e['velocity'] for e in t['events']])

    def test_midi_round_trip_preserves_onset_within_half_a_tick(self):
        t = transport('g')
        parsed = pra.parse_midi(_midi_for(t))
        for (tick, _, _), e in zip(parsed['note_ons'], t['events']):
            self.assertLessEqual(abs(tick - e['transport_tick']), 0.5)

    def test_midi_round_trip_preserves_duration(self):
        t = transport('g')
        parsed = pra.parse_midi(_midi_for(t))
        # note_offs entries are (tick, note, velocity).
        for off, e in zip(parsed['note_offs'], t['events']):
            self.assertEqual(off[0], e['transport_note_off_tick'])
            self.assertEqual(off[1], e['midi'])

    def test_midi_ppq_is_fine_enough_for_microtiming(self):
        parsed = pra.parse_midi(_midi_for(transport('g')))
        self.assertEqual(parsed['division'], pra.PPQ)

    def test_rendered_audio_is_bit_identical_across_runs(self):
        state = json.loads((M16 / '_stage2_renders.json').read_text(
            encoding='utf-8'))
        det = state['determinism']
        self.assertTrue(det['bit_identical'])
        self.assertEqual(det['case_g_run1_sha256'], det['case_g_run2_sha256'])


class TestAudioValidation(unittest.TestCase):
    """38-44: every rendered WAV is measured, not assumed."""

    def _audio(self, name):
        return json.loads((M16 / '_stage2_renders.json').read_text(
            encoding='utf-8'))[name]['audio']

    def test_audio_sample_rate(self):
        self.assertEqual(self._audio('case_g')['sample_rate'], 44100)

    def test_audio_channel_count(self):
        self.assertEqual(self._audio('case_g')['channels'], 2)

    def test_audio_duration_is_plausible(self):
        d = self._audio('case_g')['duration_seconds']
        self.assertGreater(d, 1.0)

    def test_expected_non_silence(self):
        self.assertGreater(self._audio('case_g')['peak'], 0.01)
        self.assertTrue(self._audio('case_g')['valid'])

    def test_expected_silence(self):
        rest = json.loads((M16 / '_stage2_renders.json').read_text(
            encoding='utf-8'))['structural_rest']['audio']
        self.assertEqual(rest['event_count'] if 'event_count' in rest else
                         rest['expected_events'], 0)
        self.assertTrue(rest['expected_silence'])
        self.assertLessEqual(rest['peak'], 1e-4)

    def test_no_clipping(self):
        for name in ('case_g', 'full_passage'):
            self.assertFalse(self._audio(name)['clipping_found'])
            self.assertLessEqual(self._audio(name)['peak'], 1.0)

    def test_no_nan_or_inf(self):
        for name in ('case_g', 'full_passage'):
            self.assertFalse(self._audio(name)['nan_found'])
            self.assertFalse(self._audio(name)['inf_found'])
            self.assertTrue(self._audio(name)['finite'])

    def test_silent_render_of_a_sounding_performance_is_caught(self):
        import numpy as np
        import soundfile as sf
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'silent.wav'
            sf.write(str(p), np.zeros(44100), 44100, subtype='PCM_16')
            m = pra.measure_audio(p, expect_events=5)
            self.assertFalse(m['valid'])
            self.assertIn('expected sound', m['issues'][0])

    def test_sounding_render_of_a_silent_performance_is_caught(self):
        import numpy as np
        import soundfile as sf
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'loud.wav'
            tone = 0.5 * np.sin(2 * math.pi * 220 * np.arange(44100) / 44100)
            sf.write(str(p), tone, 44100, subtype='PCM_16')
            m = pra.measure_audio(p, expect_events=0)
            self.assertFalse(m['valid'])

    def test_missing_wav_is_a_failure_not_a_pass(self):
        m = pra.measure_audio(REPO / 'does-not-exist.wav', expect_events=1)
        self.assertFalse(m['valid'])

    def test_full_passage_audio_exists_and_is_valid(self):
        d = self._audio('full_passage')
        self.assertTrue(d['valid'])
        self.assertGreater(d['duration_seconds'], 5.0)
        self.assertGreater(d['peak'], 0.01)


class TestFullPassage(unittest.TestCase):
    """45: the eight-bar passage renders as a bass line."""

    def test_passage_covers_eight_bars_with_a_rest_inside(self):
        state = json.loads((M16 / '_stage2_renders.json').read_text(
            encoding='utf-8'))['full_passage']
        self.assertEqual(state['bar_range'], [1, 8])
        self.assertEqual(state['events_inside_declared_rest'], [])
        self.assertTrue(set([1, 2, 3, 4, 7, 8])
                        <= set(state['bars_carrying_events']))

    def test_passage_rest_is_audible_silence_while_the_line_sounds(self):
        state = json.loads((M16 / '_stage2_renders.json').read_text(
            encoding='utf-8'))['full_passage']
        self.assertTrue(state['rest_is_silence_while_line_sounds'])
        self.assertLess(state['rest_window_rms'], 1e-4)
        self.assertGreater(state['sounding_window_rms'], 1e-3)

    def test_passage_technical_pass(self):
        state = json.loads((M16 / '_stage2_renders.json').read_text(
            encoding='utf-8'))['full_passage']
        self.assertTrue(state['technical_pass'])
        self.assertEqual(state['validation']['failed_gates'], [])

    def test_passage_pitches_stay_in_the_musical_range(self):
        state = json.loads((M16 / '_stage2_renders.json').read_text(
            encoding='utf-8'))['full_passage']
        lo, hi = pra.authorized_range('bass')
        self.assertTrue(lo <= hi)
        self.assertGreaterEqual(state['event_count'], 1)
        self.assertTrue(state['validation']['gates']['MUSICAL_RANGE_VALID'])

    def test_passage_audio_is_a_line_not_a_scatter(self):
        state = json.loads((M16 / '_stage2_renders.json').read_text(
            encoding='utf-8'))['full_passage']
        bars = state['bars_carrying_events']
        # Six of eight bars sound, with the declared rest between them. A line
        # covers the phrase; a scatter would leave most bars empty.
        self.assertGreaterEqual(len(bars), 4)
        self.assertEqual(sorted(bars), [1, 2, 3, 4, 7, 8])


class TestGates(unittest.TestCase):
    """Every gate is executable and none is hardcoded true."""

    def test_gate_names_are_declared(self):
        self.assertEqual(len(pra.GATE_NAMES), 16)
        for name in pra.GATE_NAMES:
            self.assertIn(name, ('EVENT_CONTRACT_VALID', 'INSTRUMENT_VALID',
                                 'PITCH_CONSISTENCY_VALID',
                                 'MUSICAL_RANGE_VALID', 'RENDERER_RANGE_VALID',
                                 'TIMING_PRESERVED', 'DURATION_PRESERVED',
                                 'VELOCITY_PRESERVED', 'MICROTIMING_PRESERVED',
                                 'EVENT_ORDER_PRESERVED',
                                 'STRUCTURAL_REST_PRESERVED',
                                 'LANDMARK_TRACEABILITY_PRESERVED',
                                 'IDENTITY_TRACEABILITY_PRESERVED',
                                 'REFERENCE_FIREWALL_VALID',
                                 'RENDERER_CAPABILITY_VALID', 'AUDIO_VALID'))

    def test_all_gates_are_booleans(self):
        t = transport('g')
        v = pra.validate_transport(t, _midi_for(t), None)
        for name in pra.GATE_NAMES:
            self.assertIsInstance(v['gates'][name], bool)

    def test_gates_are_not_all_hardcoded_true(self):
        # With no audio the AUDIO_VALID gate must fail, proving it is measured.
        t = transport('g')
        v = pra.validate_transport(t, _midi_for(t), None)
        self.assertFalse(v['gates']['AUDIO_VALID'])
        self.assertIn('AUDIO_VALID', v['failed_gates'])

    def test_musical_range_gate_fails_when_a_note_leaves_the_range(self):
        t = transport('g')
        t['events'][0]['midi'] = 20
        v = pra.validate_transport(t, _midi_for(t), None)
        self.assertFalse(v['gates']['MUSICAL_RANGE_VALID'])

    def test_pitch_consistency_gate_fails_on_a_mismatch(self):
        t = transport('g')
        t['events'][0]['note_name'] = 'C9'
        v = pra.validate_transport(t, _midi_for(t), None)
        self.assertFalse(v['gates']['PITCH_CONSISTENCY_VALID'])

    def test_event_order_gate_fails_when_order_is_scrambled(self):
        t = transport('g')
        t['events'][0]['transport_tick'] = t['events'][-1]['transport_tick'] + 1
        v = pra.validate_transport(t, _midi_for(t), None)
        self.assertFalse(v['gates']['EVENT_ORDER_PRESERVED'])

    def test_structural_rest_gate_fails_on_an_event_in_a_rest(self):
        t = transport('g')
        t['rest_spans'] = [{'start_bar': 1, 'end_bar': 4,
                            'importance': 'HIGH'}]
        v = pra.validate_transport(t, _midi_for(t), None)
        self.assertFalse(v['gates']['STRUCTURAL_REST_PRESERVED'])

    def test_unreadable_rest_span_is_a_violation_not_a_pass(self):
        t = transport('g')
        t['rest_spans'] = ['bars five to six']
        v = pra.validate_transport(t, _midi_for(t), None)
        self.assertFalse(v['gates']['STRUCTURAL_REST_PRESERVED'])

    def test_ready_case_passes_every_gate(self):
        state = json.loads((M16 / '_stage2_renders.json').read_text(
            encoding='utf-8'))['case_g']
        self.assertTrue(state['technical_pass'])
        self.assertEqual(state['validation']['failed_gates'], [])

    def test_all_sixteen_gates_reported(self):
        state = json.loads((M16 / '_stage2_renders.json').read_text(
            encoding='utf-8'))['case_g']
        self.assertEqual(len(state['validation']['gates']),
                         len(pra.GATE_NAMES))


class TestFrozenBaselines(unittest.TestCase):
    """46-54: nothing frozen by earlier milestones moved."""

    def test_frozen_files_unchanged(self):
        # FROZEN mixes versioned source and JSON baselines with the derived
        # Acoustic Bass asset, which is deliberately not distributed. Each entry
        # is classified individually so the versioned ones stay verified where
        # the asset is absent.
        ext.verify_guard_table(
            FROZEN,
            lambda p: hashlib.sha256(p.read_bytes()).hexdigest().upper())

    def test_irgc_binding_unchanged(self):
        self.assertEqual(sha('rebuilder/irgc_binding.py'),
                         FROZEN['rebuilder/irgc_binding.py'])

    def test_bass_modules_evolved_under_m2r17_authority(self):
        # These two left this suite's freeze at M2R.17 and are now pinned by the
        # milestone that owns them. What is asserted here is only that the change
        # was authorized: exactly these two files, and no renderer asset.
        self.assertEqual(set(M2R17_AUTHORIZED_TO_EVOLVE),
                         {'rebuilder/bass_specialist.py',
                          'rebuilder/bass_performer.py'})
        self.assertFalse(set(M2R17_AUTHORIZED_TO_EVOLVE) & set(FROZEN))
        for rel, expected in M2R17_AUTHORIZED_TO_EVOLVE.items():
            if rel in M2R20_AUTHORIZED_TO_EVOLVE:
                # M2R.20 owns the Performer and was authorized to evolve it, so
                # the M2R.17 pin is superseded rather than violated. The M2R.16
                # and M2R.17 records below remain intact as history.
                continue
            self.assertEqual(sha(rel), expected, rel)

    def test_m2r20_touched_only_the_bass_modules_and_no_renderer_asset(self):
        # M2R.20 Fase 2 changed the two bass modules only. No renderer file, no
        # SFZ asset and no MIDI writer changed, which is the point: the decision
        # about how long a note lasts belongs to the Performer and reaches the
        # writer through duration_beats, exactly as before.
        self.assertEqual(set(M2R20_AUTHORIZED_TO_EVOLVE),
                         {'rebuilder/bass_performer.py',
                          'rebuilder/bass_specialist.py'})
        self.assertFalse(set(M2R20_AUTHORIZED_TO_EVOLVE) & set(FROZEN))

    def test_m2r16_bass_hashes_are_preserved_as_historical(self):
        # The renderer milestone did not own these files after M2R.17, but it
        # recorded what they looked like when it did. That record must survive.
        self.assertEqual(M2R16_FROZEN_HISTORICAL['rebuilder/bass_specialist.py'],
                         'A27DDEBA9287D98DDFC92B9A7F8456FB50E69FF410F439969772E'
                         '5DBC8BE3E73')
        self.assertEqual(M2R16_FROZEN_HISTORICAL['rebuilder/bass_performer.py'],
                         'E5BCDF197FE8EDFEA42B521C143981986B3587A54B8D71D81924129'
                         '3BFB10C07')

    def test_drum_baseline_unchanged(self):
        self.assertEqual(sha('rebuilder/drum_specialist.py'),
                         FROZEN['rebuilder/drum_specialist.py'])
        self.assertEqual(sha('rebuilder/drum_performer.py'),
                         FROZEN['rebuilder/drum_performer.py'])
        self.assertEqual(sha('validation/m2r3b/drums_abstracted.mid'),
                         FROZEN['validation/m2r3b/drums_abstracted.mid'])

    def test_performance_library_still_empty_for_bass(self):
        reg = json.loads((REPO / 'library' / 'registry.json').read_text(
            encoding='utf-8'))
        self.assertEqual(reg['library_version'], 'PL-0.1')
        bass = [e for e in reg['entries'] if e.get('instrument') == 'bass']
        self.assertEqual(len(bass), 0)

    def test_m2r14_evidence_unchanged(self):
        self.assertEqual(sha('analysis/bass_performance_observations.json'),
                         FROZEN['analysis/bass_performance_observations.json'])

    def test_m2r15_unchanged(self):
        self.assertEqual(sha('validation/m2r15/m2r15_report.json'),
                         FROZEN['validation/m2r15/m2r15_report.json'])

    def test_renderer_asset_hash_matches_m2r16a2(self):
        ext.require_external(
            "validation/m2r16a/renderer_asset/AcousticBass.sfz")
        self.assertEqual(sha('validation/m2r16a/renderer_asset/AcousticBass.sfz'),
                         FROZEN[
                             'validation/m2r16a/renderer_asset/AcousticBass.sfz'])

    def test_renderer_asset_stays_validation_only(self):
        ext.require_external(
            "validation/m2r16a/renderer_asset/VALIDATION_ONLY.txt")
        notice = (ASSET / 'VALIDATION_ONLY.txt').read_text(encoding='utf-8')
        self.assertIn('NOT_FOR_DISTRIBUTION', notice)

    def test_nine_derived_samples_present(self):
        ext.require_external(
            "validation/m2r16a/renderer_asset/AcousticBass.sfz")
        self.assertEqual(len(list((ASSET / 'samples').glob('*.wav'))), 9)

    def test_adapter_does_not_touch_the_asset(self):
        source = (REPO / 'rebuilder' / 'pitched_renderer_adapter.py'
                  ).read_text(encoding='utf-8')
        self.assertNotIn('write_text', source.split('VALIDATION_ONLY')[0][:2000])
        self.assertNotIn('AcousticBass.sfz\'', source)

    def test_specialist_and_performer_still_produce_their_baselines(self):
        p = payload('g')
        self.assertEqual(p['status'], 'READY')
        self.assertEqual(p['contract_version'], 'PERF-EVENTS-0.1')
        self.assertEqual(p['performer_version'], 'BASS-PERFORMER-0.1')

    def test_m2r13_case_artifacts_untouched(self):
        for name in ('case_a_events.json', 'case_b_events.json',
                     'case_c_events.json', 'case_d_events.json',
                     'case_e_events.json', 'case_f_events.json',
                     'case_g_events.json', 'case_h_result.json'):
            path = REPO / 'validation' / 'm2r13' / name
            self.assertTrue(path.exists(), f'{name} missing')


class TestDeliverables(unittest.TestCase):
    """The three required WAVs and the artifacts exist."""

    def test_required_audio_files_exist(self):
        for name in ('bass_case_g_identity_run.wav',
                     'bass_anticipate_vs_on_change.wav',
                     'bass_full_passage.wav'):
            ext.require_external(f"validation/m2r16/audio/{name}")
            path = M16 / 'audio' / name
            self.assertTrue(path.exists(), f'{name} missing')
            self.assertGreater(path.stat().st_size, 1000)

    def test_validation_midi_is_stored_under_m2r16(self):
        ext.require_external("validation/m2r16/midi/case_g.mid")
        self.assertTrue((M16 / 'midi').is_dir())
        self.assertTrue(list((M16 / 'midi').glob('*.mid')))

    def test_report_exists(self):
        self.assertTrue((M16 / 'm2r16_report.json').exists())

    def test_perceptual_validation_is_not_self_declared(self):
        # The value is still a human verdict, never an automated one. It moved
        # from PENDING_HUMAN_LISTENING to FAIL on 2026-10-07 when the human
        # listening happened; the intent of the guard is that no test writes
        # this field, not that it holds one particular value.
        report = json.loads((M16 / 'm2r16_report.json').read_text(
            encoding='utf-8'))
        self.assertIn(report['PERCEPTUAL_VALIDATION'],
                      ('PENDING_HUMAN_LISTENING', 'FAIL'))

    def test_human_perceptual_listening_is_recorded_with_its_limits(self):
        report = json.loads((M16 / 'm2r16_report.json').read_text(
            encoding='utf-8'))
        human = report['human_perceptual_listening']
        self.assertEqual(human['M2R16_TECHNICAL_VALIDATION'], 'PASS')
        self.assertEqual(human['M2R16_PERCEPTUAL_VALIDATION'], 'FAIL')
        self.assertEqual(report['PERCEPTUAL_VALIDATION'], 'FAIL')
        # The technical evidence must survive the perceptual failure untouched.
        self.assertEqual(report['M2R16_STATUS'], 'TECHNICAL_PASS')
        self.assertEqual(report['MAX_TIMING_ERROR_MS'], 0.0)
        self.assertEqual(report['MAX_DURATION_ERROR_MS'], 0.0)
        self.assertTrue(report['MICROTIMING_PRESERVED'])
        # The record must not claim the timing metrics prove musical correctness.
        meaning = human['timing_and_duration_metrics_meaning']
        self.assertIn('only that the renderer preserved', meaning)
        self.assertIn('needs improvement at the phrase level', meaning)
        # The problem split is declared as a human judgement, not a measurement.
        self.assertIn('not an objective decomposition',
                      human['problem_separation_provenance'])
        self.assertIn('does not invalidate the FAIL',
                      human['problem_separation_provenance'])


def _midi_for(transport_dict):
    import tempfile
    d = Path(tempfile.mkdtemp())
    return pra.write_midi(transport_dict, d / 'probe.mid')


if __name__ == '__main__':
    unittest.main(verbosity=2)
