"""M2R.14 — real bass stem analysis: evidence, abstraction, model gaps.

The stem is read here for the first time. These tests check that evidence and
abstraction stay apart, that uncertainty is never resolved by invention, that
the canonical harmony is read and not rewritten, and that neither the Bass
Specialist nor the Bass Performer was touched.
"""
import hashlib
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from rebuilder import bass_analysis as ba  # noqa: E402

OUT = REPO / 'validation' / 'm2r14'
ANA = REPO / 'analysis'

# Frozen baselines. No milestone may move any of them.
FROZEN = {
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
}

# The three bass modules were pinned here by M2R.14 to prove that the analysis
# milestone compared them without editing them. M2R.15 legitimately changed all
# three: it added the five capabilities the M2R.14 gaps called for. The pin has
# therefore moved to the M2R.15 suite (tests/test_bass_model_gaps.py), which is
# the milestone that owns those files. What stayed true across both milestones
# is that the analysis itself never edited them, and that the evidence it
# produced was never rewritten.
SUPERSEDED_BY_M2R15 = ('rebuilder/bass_specialist.py',
                       'rebuilder/bass_performer.py',
                       'rebuilder/specialist_core.py')

# Evidence produced by M2R.14. Evidence is never rewritten, so these are frozen
# exactly as they were written, even though the code that produced them and the
# modules it compared have since moved on.
EVIDENCE = {
    'analysis/bass_performance_observations.json':
        '4E029F654A0A91180F718BAECD94E3ACB8D61756833BEE7DC95B1969D487F3C5',
    'validation/m2r14/m2r14_report.json':
        '922E8300D0172EC29DE29698FA255DBC7D4F7AC1B8761FC2F9F63D2AD34FB08D',
}

_CACHE = {}


def analysis():
    if 'r' not in _CACHE:
        _CACHE['r'] = ba.run_full_analysis()
    return _CACHE['r']


class TestSyncGate(unittest.TestCase):
    """1, 2 — the canonical segment and grid compatibility."""

    def test_canonical_segment_is_exact(self):
        s = analysis()['sync']
        self.assertEqual(ba.CANONICAL_WINDOW_S, (145.0, 190.0))
        self.assertAlmostEqual(s['duration_seconds'], 45.0, places=6)
        self.assertEqual(s['canonical_bpm'], 116.06597)
        self.assertEqual(s['meter'], [4, 4])
        self.assertEqual(s['key'], 'D major')

    def test_sync_gate_passes(self):
        self.assertTrue(analysis()['sync']['passed'])
        self.assertEqual(analysis()['sync']['gate'], 'SYNC')

    def test_grid_tempo_is_compatible(self):
        s = analysis()['sync']
        implied = s['grid_implied_bpm']
        self.assertIsNotNone(implied)
        self.assertLess(abs(implied - 116.06597), 0.5)

    def test_stem_sample_rate_matches(self):
        checks = {c['check']: c for c in analysis()['sync']['checks']}
        self.assertTrue(checks['sample_rate']['ok'])
        self.assertEqual(checks['sample_rate']['value'], 44100)

    def test_reference_crops_share_the_timeline(self):
        checks = {c['check']: c for c in analysis()['sync']['checks']}
        self.assertTrue(checks['reference_crops_aligned']['ok'])


class TestObservation(unittest.TestCase):
    """3, 4, 5, 6 — provenance, confidence and uncertainty."""

    def test_stem_was_actually_read(self):
        obs = analysis()['observation']
        self.assertGreater(obs['observed_event_count'], 0)
        self.assertIn('REFERENCE_ONLY', obs['stem'])
        self.assertEqual(obs['stem_role'],
                         'EVIDENCE_OF_ANALYSIS_NEVER_PRODUCT_OUTPUT')

    def test_observed_provenance_on_every_event(self):
        for note in analysis()['observation']['note_events']:
            self.assertEqual(note['provenance'], 'OBSERVED')

    def test_confidence_is_retained(self):
        for note in analysis()['observation']['note_events']:
            self.assertIsInstance(note['confidence'], float)
            self.assertGreaterEqual(note['confidence'], 0.0)
            self.assertLessEqual(note['confidence'], 1.0)
            self.assertIn(note['confidence_band'], ('HIGH', 'MEDIUM', 'LOW'))

    def test_uncertain_pitch_is_not_invented(self):
        """UNKNOWN means no reading at all; AMBIGUOUS means a flagged reading.

        Both must stay out of the reliable set, so nothing downstream can
        treat a doubtful pitch as evidence.
        """
        for note in analysis()['observation']['note_events']:
            if note['pitch_status'] == 'UNKNOWN':
                self.assertIsNone(note['midi'])
                self.assertIsNone(note['pitch_class'])
                self.assertIsNone(note['note_name'])
            if note['confidence_band'] == 'LOW':
                self.assertNotEqual(note['pitch_status'], 'OK')
        classified = analysis()['harmonic']['relationships']
        reliable_ids = {n['note_id'] for n in analysis()['observation']
                        ['note_events']
                        if n['pitch_status'] == 'OK'
                        and n['confidence_band'] in ('HIGH', 'MEDIUM')}
        for r in classified:
            self.assertIn(r['note_id'], reliable_ids)

    def test_note_name_numeric_invariant(self):
        for note in analysis()['observation']['note_events']:
            if note['midi'] is None:
                continue
            self.assertEqual(ba.name_to_midi(note['note_name']), note['midi'])
            self.assertEqual(note['pitch_class'], note['midi'] % 12)

    def test_octave_convention_is_documented(self):
        self.assertEqual(ba.midi_to_name(60), 'C4')
        for name, expect in (('C2', 36), ('E2', 40), ('G2', 43), ('C3', 48),
                             ('G3', 55)):
            self.assertEqual(ba.name_to_midi(name), expect)

    def test_rejected_detector_is_documented(self):
        det = analysis()['observation']['detector']
        self.assertIn('pYIN', det['rejected'])
        self.assertEqual(det['confidence_high_threshold'], ba.CONF_HIGH)

    def test_sonic_region_limitation_is_stated(self):
        limits = ' '.join(analysis()['observation']['limitations'])
        self.assertIn('SONIC REGION', limits)
        self.assertIn('Re-articulation', limits)


class TestHarmony(unittest.TestCase):
    """7, 8, 9-14 — canonical blueprint read, never overwritten."""

    def test_harmony_read_from_canonical_blueprint(self):
        bp = ba.load_blueprint()
        self.assertEqual(bp['source'], 'analysis/timed_chord_events.json')
        self.assertEqual(bp['authority'], 'CANONICAL_HARMONIC_BLUEPRINT')
        self.assertEqual(bp['mutation'], 'NONE_THIS_MODULE_IS_READ_ONLY')
        self.assertEqual(len(bp['events']), 22)

    def test_blueprint_not_overwritten(self):
        digest = hashlib.sha256(
            (REPO / 'analysis' / 'timed_chord_events.json').read_bytes())
        self.assertEqual(
            digest.hexdigest().upper(),
            'BD9C2E949BC8C133213B85109CDAB75445C1AFCC950A88C28C025EB0A60ECD3A')

    def test_module_never_writes_the_blueprint(self):
        src = (REPO / 'rebuilder' / 'bass_analysis.py').read_text(
            encoding='utf-8')
        self.assertNotIn("BLUEPRINT_PATH.write", src)
        self.assertNotIn("BLUEPRINT_PATH.open('w'", src)

    def test_root_classification(self):
        found = [r for r in analysis()['harmonic']['relationships']
                 if r['relationship'] == 'ROOT']
        self.assertTrue(found)
        for r in found:
            chord = ba.parse_chord(r['chord_in_force'])
            self.assertEqual(r['pitch_class'], chord['root'])

    def test_chord_tone_classification(self):
        for r in analysis()['harmonic']['relationships']:
            chord = ba.parse_chord(r['chord_in_force'])
            if r['relationship'] in ('THIRD', 'FIFTH', 'OTHER_CHORD_TONE'):
                self.assertIn(r['pitch_class'], chord['chord_tones'])

    def test_classification_uses_context_not_pitch_alone(self):
        for r in analysis()['harmonic']['relationships']:
            self.assertIn('chord_in_force', r)
            self.assertIn('next_chord', r)
            self.assertTrue(r['justification'])

    def test_approach_classification_exists_or_is_not_observed(self):
        """The classifier knows approaches; absence must be reported, not faked."""
        counts = analysis()['harmonic']['counts']
        # No approach was observed in this window and nothing claims otherwise.
        self.assertFalse(counts.get('CHROMATIC_APPROACH'))
        self.assertFalse(counts.get('DIATONIC_APPROACH'))
        self.assertEqual(sum(counts.values()),
                         len(analysis()['harmonic']['relationships']))

    def test_chromatic_approach_rule_is_contextual(self):
        """A semitone from the next root must only count near the change."""
        src = (REPO / 'rebuilder' / 'bass_analysis.py').read_text(
            encoding='utf-8')
        self.assertIn('CHROMATIC_APPROACH', src)
        self.assertIn('beats_to_change <= 1.0', src)

    def test_chord_change_targeting_measured(self):
        counts = analysis()['harmonic']['counts']
        self.assertIn('TARGET', counts)
        for r in analysis()['harmonic']['relationships']:
            if r['relationship'] == 'TARGET':
                self.assertLessEqual(r['beats_to_next_chord'], 1.0)

    def test_early_tonic_is_distinguished_from_target(self):
        early = [r for r in analysis()['harmonic']['relationships']
                 if r['relationship'] == 'EARLY_TONIC_OF_NEXT']
        for r in early:
            self.assertGreater(r['beats_to_next_chord'], 1.0)
            self.assertIn('anticipation', r['justification'])

    def test_disagreement_with_blueprint_is_recorded(self):
        # A note sounding a pitch that is not in the chord in force must be
        # classified, not silently dropped or used to rewrite the harmony.
        for r in analysis()['harmonic']['relationships']:
            chord = ba.parse_chord(r['chord_in_force'])
            if chord and r['pitch_class'] not in chord['chord_tones']:
                self.assertIn(r['relationship'],
                              ('DIATONIC_PASSING', 'CHROMATIC_APPROACH',
                               'DIATONIC_APPROACH', 'TARGET', 'NON_CHORD_TONE',
                               'EARLY_TONIC_OF_NEXT'))


class TestRhythm(unittest.TestCase):
    """15-20 — density, subdivision, anchoring, anticipation, rests."""

    def test_attack_density_measured(self):
        rh = analysis()['rhythm']
        self.assertIn('mean_attacks_per_sounded_bar', rh)
        self.assertGreater(rh['note_events_sounded'], 0)

    def test_subdivision_behaviour_measured(self):
        rh = analysis()['rhythm']
        self.assertTrue(rh['subdivision_histogram_16'])
        for key in rh['subdivision_histogram_16']:
            self.assertTrue(0 <= int(key) < 16)

    def test_downbeat_anchoring_measured(self):
        rh = analysis()['rhythm']
        self.assertIsNotNone(rh['downbeat_anchor_rate'])
        self.assertTrue(0.0 <= rh['downbeat_anchor_rate'] <= 1.0)

    def test_offbeat_behaviour_measured(self):
        self.assertIsNotNone(analysis()['rhythm']['offbeat_attack_rate'])

    def test_syncopation_evidence_recorded(self):
        self.assertIn('syncopation_evidence', analysis()['rhythm'])

    def test_sustain_and_rest_measured(self):
        rh = analysis()['rhythm']
        self.assertGreater(rh['long_note_count'], 0)
        self.assertGreater(rh['max_duration_s'], 1.0)
        self.assertGreater(analysis()['observation']['silence']
                           ['silent_fraction'], 0.2)

    def test_no_literal_onset_pattern_stored(self):
        self.assertIn('no literal onset pattern is retained',
                      analysis()['rhythm']['note'])


class TestDrumRelationship(unittest.TestCase):
    """21-23 — measured semantically, against validated anchors."""

    def test_drum_relationship_measured(self):
        d = analysis()['drums']
        self.assertIn(d['verdict'], ('LOCK_WITH_KICK', 'PARTIAL_LOCK',
                                     'INDEPENDENT_SUPPORT',
                                     'SPACE_AROUND_KICK', 'NOT_OBSERVED'))

    def test_kick_alignment_rate_present(self):
        self.assertIsNotNone(analysis()['drums']['kick_alignment_rate'])

    def test_partial_lock_detected(self):
        self.assertEqual(analysis()['drums']['verdict'], 'PARTIAL_LOCK')

    def test_relationship_varies_by_groove_family(self):
        fam = analysis()['drums']['by_groove_family']
        self.assertGreater(len(fam), 1)
        rates = {k: v['alignment_rate'] for k, v in fam.items()}
        self.assertGreater(len(set(rates.values())), 1)

    def test_uses_validated_abstraction_not_raw_timestamps(self):
        self.assertIn('validated drum abstraction',
                      analysis()['drums']['evidence_source'])

    def test_independent_behaviour_detected_via_silence(self):
        self.assertTrue(
            analysis()['drums']['bars_bass_silent_while_drums_play'])


class TestVoiceLeading(unittest.TestCase):
    """24-26 — direction, interval class and target arrival."""

    def test_direction_measured(self):
        v = analysis()['voice']
        self.assertEqual(sum(v['directions'].values()), v['movement_count'])

    def test_interval_classification(self):
        v = analysis()['voice']
        self.assertEqual(sum(v['interval_classes'].values()),
                         v['movement_count'])
        for movement in v['movements']:
            self.assertIn(movement['interval_class'],
                          ('REPEAT', 'STEP', 'SMALL_LEAP', 'LARGE_LEAP'))

    def test_target_arrival_onto_chord_change(self):
        v = analysis()['voice']
        self.assertGreater(v['movements_onto_chord_change'], 0)
        for m in v['movements']:
            if m['lands_on_chord_change_to']:
                self.assertIsInstance(m['lands_on_chord_change_to'], str)

    def test_primary_behavior_reported(self):
        self.assertEqual(analysis()['voice']['primary_behavior'], 'LARGE_LEAP')

    def test_no_line_stored_as_pattern(self):
        self.assertIn('No line is stored as a pattern',
                      analysis()['voice']['note'])


class TestPhraseRegisterArticulation(unittest.TestCase):
    """27-29 — phrase, register and articulation confidence."""

    def test_phrase_position_behaviour_measured(self):
        ph = analysis()['phrases']
        self.assertTrue(ph['by_phrase_position'])
        for pos, data in ph['by_phrase_position'].items():
            self.assertIn('bars_observed', data)

    def test_phrase_differences_found(self):
        self.assertTrue(analysis()['phrases']['differences_found'])

    def test_positions_without_evidence_reported(self):
        self.assertIn('BUILD', analysis()['phrases']
                      ['positions_with_no_evidence'])

    def test_register_range_measured(self):
        rg = analysis()['register']
        self.assertEqual(rg['status'], 'OBSERVED')
        lo, hi = rg['observed_range_midi']
        self.assertLess(lo, hi)
        self.assertIsNotNone(rg['median_name'])

    def test_register_comparison_does_not_modify_performer(self):
        self.assertEqual(analysis()['register']['comparison_only'],
                         'PERFORMER_RANGES_NOT_MODIFIED')

    def test_articulation_proxy_confidence(self):
        art = analysis()['articulation']
        self.assertTrue(art['proxies'])
        for rec in art['records']:
            self.assertTrue(0.0 <= rec['confidence'] <= 1.0)
            self.assertIn('duration', rec['basis'])

    def test_technique_is_never_claimed(self):
        art = analysis()['articulation']
        for technique in ('fingerstyle', 'pick', 'palm_mute', 'slide'):
            self.assertIn(technique, art['explicitly_not_claimed'])


class TestLandmarksAndRuns(unittest.TestCase):
    """30-32 — landmark extraction and run separation."""

    def test_landmarks_extracted(self):
        counts = analysis()['landmarks']['counts']
        self.assertIn('ENTRY', counts)
        self.assertIn('STOP', counts)
        for lm in analysis()['landmarks']['landmarks']:
            self.assertEqual(lm['provenance'], 'OBSERVED')
            self.assertIn('bar', lm)

    def test_bass_run_candidate_found(self):
        self.assertTrue(analysis()['landmarks']['bass_run_candidates']
                        or analysis()['landmarks']['transition_candidates'])

    def test_literal_run_is_separated_from_abstraction(self):
        for run in (analysis()['landmarks']['bass_run_candidates']
                    + analysis()['landmarks']['transition_candidates']):
            self.assertIn('observed_sequence', run)
            self.assertIn('abstraction', run)
            self.assertEqual(run['abstraction']['pitch_content'],
                             'ABSTRACTED_NO_LITERAL_SEQUENCE')

    def test_abstraction_of_run_carries_no_literal_pitches(self):
        for run in (analysis()['landmarks']['bass_run_candidates']
                    + analysis()['landmarks']['transition_candidates']):
            blob = json.dumps(run['abstraction'])
            self.assertNotIn('note_name', blob)
            self.assertNotIn('"midi"', blob)

    def test_separation_rule_stated(self):
        self.assertIn('evidence only', analysis()['landmarks']
                      ['separation_rule'])


class TestAbstractionAndClassification(unittest.TestCase):
    """33, 34 — feature classes and generalizability."""

    def test_families_derived_not_prelisted(self):
        self.assertIn('none was pre-listed',
                      analysis()['abstraction']['family_discovery'])

    def test_every_family_classified(self):
        for fam in analysis()['abstraction']['behavior_families']:
            self.assertIn(fam['classification'],
                          ('ESSENTIAL', 'SUPPORTING', 'ORNAMENTAL', 'UNCERTAIN'))

    def test_register_family_is_uncertain(self):
        # A family that contradicts the declared ranges must not be asserted.
        for fam in analysis()['abstraction']['behavior_families']:
            if fam['family_id'] == 'BF_REGISTER_BEYOND_MODEL':
                self.assertEqual(fam['classification'], 'UNCERTAIN')

    def test_variations_produced(self):
        self.assertGreater(analysis()['abstraction']['variation_count'], 0)

    def test_generalizability_evaluated(self):
        for cand in analysis()['generalizability']['candidates']:
            self.assertIn(cand['verdict'],
                          ('GENERALIZABLE', 'NEEDS_REVIEW',
                           'NOT_GENERALIZABLE'))

    def test_no_candidate_contains_a_literal_source_sequence(self):
        for cand in analysis()['generalizability']['candidates']:
            self.assertFalse(cand['contains_literal_source_sequence'])
            self.assertTrue(cand['renderer_independent'])

    def test_no_automatic_library_ingestion(self):
        gen = analysis()['generalizability']
        self.assertFalse(gen['library_created'])
        self.assertEqual(gen['library_entries'], 0)
        for cand in gen['candidates']:
            self.assertFalse(cand['promoted_to_library'])

    def test_library_registry_untouched_and_still_empty_of_bass(self):
        data = json.loads((REPO / 'library' / 'registry.json').read_text(
            encoding='utf-8'))
        self.assertEqual(data['library_version'], 'PL-0.1')
        self.assertEqual([e for e in data['entries']
                          if e.get('instrument') == 'bass'], [])

    def test_variation_allowed_debt_recorded(self):
        payload = json.loads(
            (ANA / 'bass_performance_abstraction.json').read_text(
                encoding='utf-8'))
        debt = payload['variation_allowed_debt']
        self.assertTrue(debt['recorded'])
        self.assertFalse(debt['corrected_in_this_milestone'])
        self.assertIn('NOT treated as observed evidence', debt['detail'])


class TestModelComparison(unittest.TestCase):
    """36-40 — capability comparison and gap recording."""

    def test_comparison_covers_both_modules(self):
        against = analysis()['model_comparison']['compared_against']
        self.assertIn('v0.1', against['bass_specialist'])
        self.assertIn('v0.1', against['bass_performer'])

    def test_every_verdict_is_a_known_class(self):
        for c in analysis()['model_comparison']['comparisons']:
            self.assertIn(c['verdict'],
                          ('ALREADY_MODELED', 'PARTIALLY_MODELED',
                           'NOT_MODELED', 'CONFLICTS_WITH_CURRENT_MODEL'))

    def test_already_modeled_present(self):
        self.assertGreater(
            analysis()['model_comparison']['verdict_counts']
            .get('ALREADY_MODELED', 0), 0)

    def test_partially_modeled_present(self):
        self.assertGreater(
            analysis()['model_comparison']['verdict_counts']
            .get('PARTIALLY_MODELED', 0), 0)

    def test_not_modeled_present(self):
        self.assertGreater(
            analysis()['model_comparison']['verdict_counts']
            .get('NOT_MODELED', 0), 0)

    def test_model_gaps_recorded(self):
        gaps = analysis()['model_comparison']['model_gaps']
        self.assertTrue(gaps)
        for gap in gaps:
            self.assertIn('MODEL_GAP', gap)

    def test_silence_density_is_a_recorded_gap(self):
        gaps = ' '.join(analysis()['model_comparison']['model_gaps'])
        self.assertIn('silence', gaps.lower())

    def test_no_module_was_modified_by_the_comparison(self):
        self.assertEqual(analysis()['model_comparison']['modules_modified'],
                         'NONE')

    def test_gaps_are_not_repaired_here(self):
        for c in analysis()['model_comparison']['comparisons']:
            self.assertEqual(c['action'],
                             'RECORDED_ONLY_NOT_REPAIRED_IN_THIS_MILESTONE')


class TestFrozenBaselines(unittest.TestCase):
    """41-43 — the drum baseline, the renderer adapter and the library untouched.

    The bass modules left this list in M2R.15, which is the milestone that owns
    them. Their current pins live in the M2R.15 suite.
    """

    def test_baseline_hashes_unchanged(self):
        for rel, expected in FROZEN.items():
            digest = hashlib.sha256((REPO / rel).read_bytes())
            self.assertEqual(digest.hexdigest().upper(), expected, rel)

    def test_analysis_evidence_was_never_rewritten(self):
        for rel, expected in EVIDENCE.items():
            digest = hashlib.sha256((REPO / rel).read_bytes())
            self.assertEqual(digest.hexdigest().upper(), expected, rel)

    def test_superseded_modules_are_now_owned_by_the_m2r15_suite(self):
        guards = (REPO / 'tests' / 'test_bass_model_gaps.py').read_text(
            encoding='utf-8')
        for rel in SUPERSEDED_BY_M2R15:
            self.assertIn(rel.split('/')[-1], guards, rel)

    def test_analysis_does_not_import_the_performer_at_module_level(self):
        src = (REPO / 'rebuilder' / 'bass_analysis.py').read_text(
            encoding='utf-8')
        head = src[:src.index('def validate_sync')]
        self.assertNotIn('bass_performer', head)
        self.assertNotIn('bass_specialist', head)

    def test_analysis_is_not_mixed_into_the_performer(self):
        src = (REPO / 'rebuilder' / 'bass_performer.py').read_text(
            encoding='utf-8')
        self.assertNotIn('bass_analysis', src)


class TestDeterminism(unittest.TestCase):
    """44 — same evidence yields the same analysis."""

    def test_repeated_analysis_is_identical(self):
        a = json.dumps(analysis()['observation'], sort_keys=True)
        b = json.dumps(ba.observe_events(), sort_keys=True)
        self.assertEqual(a, b)

    def test_grid_alignment_is_stable(self):
        for note in ba.observe_events()['note_events']:
            self.assertGreaterEqual(note['subdivision_16'], 0)
            self.assertLessEqual(note['subdivision_16'], 15)
            self.assertGreaterEqual(note['bar'], 1)


class TestArtifacts(unittest.TestCase):
    def test_all_required_artifacts_exist(self):
        for name in ('sync_validation', 'pitch_confidence_report',
                     'harmonic_relationship_report',
                     'rhythmic_behavior_report', 'drum_relationship_report',
                     'voice_leading_report', 'phrase_behavior_report',
                     'register_report', 'landmarks_report',
                     'model_gap_report', 'm2r14_report'):
            self.assertTrue((OUT / f'{name}.json').is_file(), name)

    def test_analysis_layer_artifacts_exist(self):
        for name in ('bass_performance_observations',
                     'bass_performance_abstraction',
                     'bass_generalizability_candidates'):
            self.assertTrue((ANA / f'{name}.json').is_file(), name)

    def test_evidence_artifact_warns_against_reuse(self):
        payload = json.loads(
            (ANA / 'bass_performance_observations.json').read_text(
                encoding='utf-8'))
        self.assertEqual(payload['layer'], 'OBSERVED_EVIDENCE_ONLY')
        self.assertIn('may be used as a generation pattern',
                      payload['warning'])

    def test_report_records_no_library_and_no_modification(self):
        payload = json.loads((OUT / 'm2r14_report.json').read_text(
            encoding='utf-8'))
        self.assertFalse(payload['library_created'])
        self.assertEqual(payload['library_entries'], 0)
        self.assertFalse(payload['specialist_modified'])
        self.assertFalse(payload['performer_modified'])
        self.assertFalse(payload['stem_used_as_product_output'])

    def test_validation_cases_a_through_j_present(self):
        cases = json.loads((OUT / 'm2r14_report.json').read_text(
            encoding='utf-8'))['validation_cases']
        for letter in 'ABCDEFGHIJ':
            key = f'{letter}_'
            self.assertTrue(any(k.startswith(key) for k in cases), letter)


if __name__ == '__main__':
    unittest.main()