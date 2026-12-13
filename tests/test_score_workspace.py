"""M3.3 stage 1: preservation and time projection, no audio or mutation."""
import copy
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import tempfile
import unittest

from rebuilder.score_workspace import generate_workspace, render_workspace
from rebuilder.score_workspace_view import prepare_workspace

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'validation/m3_1/score.json'


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.target = None
        self.raw = ''
        self.data = ''
        self.scripts = []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if attrs.get('id') in ('workspace-data', 'score-original'):
            self.target = attrs['id']
        if tag == 'script':
            self.scripts.append(attrs)

    def handle_endtag(self, tag):
        if tag in ('pre', 'script'):
            self.target = None

    def handle_data(self, text):
        if self.target == 'workspace-data':
            self.data += text
        elif self.target == 'score-original':
            self.raw += text


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.score = json.loads(SOURCE.read_text(encoding='utf-8'))

    def minimal(self):
        score = copy.deepcopy(self.score)
        score['score_metadata']['excerpt'] = {'bars': 3}
        score['pickup'] = {'pickup_divisions': 480}
        score['meter_map'] = [
            {'start': {'bar': 1, 'divisions': 0}, 'numerator': 4, 'denominator': 4},
            {'start': {'bar': 2, 'divisions': 0}, 'numerator': 6, 'denominator': 8}]
        score['tempo_map'] = [
            {'start': {'bar': 1, 'divisions': 0}, 'bpm': 100},
            {'start': {'bar': 2, 'divisions': 240}, 'bpm': 120}]
        for part in score['parts']:
            for voice in part['voices']:
                voice['events'] = []
        return score

    def test_four_tracks_all_375_events_complete_and_unmutated(self):
        before = copy.deepcopy(self.score)
        view = prepare_workspace(self.score)
        self.assertEqual(self.score, before)
        self.assertEqual(view['score'], before)
        self.assertEqual([t['label'] for t in view['tracks']], ['Baixo', 'Bumbo', 'Caixa', 'Chimbal'])
        self.assertEqual([len(t['events']) for t in view['tracks']], [59, 70, 114, 132])
        expected = {(p['part_id'], v['voice_id'], e['event_id']): e for p in before['parts'] for v in p['voices'] for e in v['events']}
        actual = {tuple(e['key']): e['source'] for t in view['tracks'] for e in t['events']}
        self.assertEqual(len(actual), 375)
        self.assertEqual(actual, expected)
        view['tracks'][0]['events'][0]['source']['evidence']['provenance'] = 'changed only in copied view'
        self.assertEqual(self.score, before)

    def test_shared_absolute_clock_and_partial_final_bar(self):
        view = prepare_workspace(self.score)
        self.assertEqual(view['bars'][0]['start'], 0)
        self.assertEqual(view['bars'][21]['end'] - view['bars'][21]['start'], 1440)
        for track in view['tracks']:
            for event in track['events']:
                p = event['source']['position']
                self.assertEqual(event['start'], (p['bar'] - 1) * 1920 + p['divisions'])

    def test_unknown_and_export_fill_cannot_become_duration(self):
        view = prepare_workspace(self.score)
        percussion = [e for t in view['tracks'] for e in t['events'] if e['source']['kind'] == 'PERCUSSION']
        self.assertTrue(percussion)
        self.assertTrue(all(e['end'] is None and e['duration_quarters'] is None for e in percussion))
        source = self.score['parts'][1]['voices'][0]['events'][0]
        source['duration'] = {'basis': 'EXPORT_FILL', 'notated_divisions': 480}
        self.assertIsNone(prepare_workspace(self.score)['tracks'][0]['events'][0]['end'])

    def test_null_confidence_reason_alternatives_and_ties_preserved(self):
        view = prepare_workspace(self.score)
        records = [e['source'] for t in view['tracks'] for e in t['events']]
        self.assertTrue(any(e.get('tie_start') for e in records))
        self.assertTrue(any(e.get('tie_stop') for e in records))
        self.assertTrue(any(e['evidence'].get('confidence') is None and e['evidence'].get('confidence_unquantified_reason') for e in records))
        self.assertTrue(any(e['evidence'].get('alternatives') for e in records))

    def test_pickup_meter_tempo_and_fractional_duration(self):
        score = self.minimal()
        score['score_metadata']['excerpt']['declared_final_measure_divisions'] = 240
        view = prepare_workspace(score)
        self.assertEqual([(b['start'], b['end']) for b in view['bars']], [(0, 480), (480, 1920), (1920, 2160)])
        self.assertEqual(view['bars'][1]['denominator'], 8)
        self.assertEqual(view['bars'][2]['bpm'], 120)
        event = copy.deepcopy(self.score['parts'][1]['voices'][0]['events'][0])
        event['position'] = {'bar': 2, 'divisions': 0}
        event['duration']['notated_divisions'] = 160
        event['time_modification'] = {'actual_notes': 3, 'normal_notes': 2}
        score['parts'][1]['voices'][0]['events'] = [event]
        e = prepare_workspace(score)['tracks'][0]['events'][0]
        self.assertEqual((e['start'], e['end'], e['duration_quarters']), (480, 640, '1/3'))

    def test_cross_window_span_is_not_split_or_merged(self):
        source = self.score['parts'][1]['voices'][0]['events'][0]
        source['duration']['notated_divisions'] = 5 * 1920
        view = prepare_workspace(self.score)
        event = view['tracks'][0]['events'][0]
        self.assertEqual(event['end'], 9600)
        self.assertEqual(event['key'][2], source['event_id'])

    def test_additional_voice_remains_accessible(self):
        extra = copy.deepcopy(self.score['parts'][1]['voices'][0])
        extra['voice_id'] = 'NEW_VOICE'
        for event in extra['events']:
            event['voice_id'] = 'NEW_VOICE'
        self.score['parts'][1]['voices'].append(extra)
        view = prepare_workspace(self.score)
        self.assertEqual(len(view['tracks']), 5)
        self.assertEqual(view['event_count'], 434)

    def test_same_identifier_in_different_voices_is_distinct(self):
        one = self.score['parts'][0]['voices'][0]['events'][0]
        two = self.score['parts'][0]['voices'][1]['events'][0]
        two['event_id'] = one['event_id']
        view = prepare_workspace(self.score)
        self.assertEqual(view['event_count'], 375)

    def test_duplicate_identity_is_rejected(self):
        voice = self.score['parts'][0]['voices'][0]
        voice['events'].append(copy.deepcopy(voice['events'][0]))
        with self.assertRaises(ValueError):
            prepare_workspace(self.score)

    def test_invalid_position_schema_and_tempo_are_rejected(self):
        for change in ('schema', 'position', 'tempo', 'meter'):
            score = copy.deepcopy(self.score)
            if change == 'schema': score['schema_version'] = 'OTHER'
            if change == 'position': score['parts'][0]['voices'][0]['events'][0]['position']['divisions'] = -1
            if change == 'tempo': score['tempo_map'][0]['bpm'] = 0
            if change == 'meter': score['meter_map'][0]['start']['divisions'] = 120
            with self.subTest(change=change), self.assertRaises(ValueError):
                prepare_workspace(score)

    def test_template_injection_and_html_in_source_stay_text(self):
        attack = '</script><img src=x onerror=alert(1)>@@SCRIPT@@'
        self.score['score_metadata']['title'] = attack
        self.score['parts'][0]['voices'][0]['events'][0]['event_id'] = attack
        page = render_workspace(self.score, source_name=attack)
        parser = TextParser()
        parser.feed(page)
        self.assertEqual(len(parser.scripts), 2)
        self.assertNotIn('<img ', page)
        self.assertEqual(json.loads(parser.data)['score'], self.score)
        self.assertEqual(json.loads(parser.raw), self.score)
        script = (ROOT / 'rebuilder/ui/score_workspace.js').read_text(encoding='utf-8')
        import base64
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", page)
        self.assertNotIn('unsafe-eval', page)

    def test_source_bytes_and_existing_destinations_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / 'score.json', Path(tmp) / 'panel.html'
            raw = SOURCE.read_bytes()
            source.write_bytes(raw)
            generate_workspace(source, target)
            generated = target.read_bytes()
            self.assertIn(hashlib.sha256(raw).hexdigest().encode(), generated)
            with self.assertRaises(FileExistsError): generate_workspace(source, target)
            with self.assertRaises(FileExistsError): generate_workspace(source, source)
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(target.read_bytes(), generated)


if __name__ == '__main__':
    unittest.main()
