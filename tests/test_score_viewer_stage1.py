"""Stage 1: visual projection, complete evidence, no mutation or overwrite."""
import copy
import hashlib
import html
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET

from rebuilder.score_viewer import generate_view, geometry, pitch_y, render_score_html, rhythm

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'validation/m3_1/score.json'


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.event_ids = []
        self.raw = []
        self.in_raw = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if tag == 'pre' and attrs.get('id') == 'score-original':
            self.in_raw = True
        if 'data-event-id' in attrs:
            self.event_ids.append(attrs['data-event-id'])

    def handle_endtag(self, tag):
        if tag == 'pre':
            self.in_raw = False

    def handle_data(self, data):
        if self.in_raw:
            self.raw.append(data)


class ScoreViewerTests(unittest.TestCase):
    def setUp(self):
        self.score = json.loads(SOURCE.read_text(encoding='utf-8'))

    def test_existing_score_every_event_once_and_complete_roundtrip(self):
        original = copy.deepcopy(self.score)
        page = render_score_html(self.score)
        parser = PageParser()
        parser.feed(page)
        expected = [e['event_id'] for p in self.score['parts'] for v in p['voices'] for e in v['events']]
        self.assertCountEqual(parser.event_ids, expected)
        self.assertEqual(len(parser.event_ids), 375)
        self.assertEqual(json.loads(''.join(parser.raw)), original)
        self.assertEqual(self.score, original)

    def test_svg_well_formed_and_one_measure_per_voice(self):
        page = render_score_html(self.score)
        svgs = re.findall(r'<svg\b.*?</svg>', page, re.S)
        self.assertEqual(len(svgs), 22 * 4)
        for svg in svgs:
            ET.fromstring(svg)

    def test_unknown_percussion_duration_is_not_export_fill(self):
        event = next(e for p in self.score['parts'] for v in p['voices'] for e in v['events'] if e['kind'] == 'PERCUSSION')
        self.assertIn('export_fill_divisions', event)
        self.assertIsNone(rhythm(event['duration'], 480))
        self.assertIn('duração ?', render_score_html(self.score))

    def test_export_fill_never_becomes_written_note_duration(self):
        self.assertIsNone(rhythm({'basis': 'EXPORT_FILL', 'notated_divisions': 480}, 480))

    def test_pickup_final_and_meter_changes_use_divisions(self):
        self.score['score_metadata']['excerpt']['bars'] = 3
        self.score['score_metadata']['excerpt']['declared_final_measure_divisions'] = 240
        self.score['pickup']['pickup_divisions'] = 480
        self.score['meter_map'] = [
            {'start': {'bar': 1, 'divisions': 0}, 'numerator': 4, 'denominator': 4},
            {'start': {'bar': 2, 'divisions': 0}, 'numerator': 6, 'denominator': 8}]
        dpq, bars = geometry(self.score)
        self.assertEqual(dpq, 480)
        self.assertEqual([b[0] for b in bars], [480, 1440, 240])

    def test_no_note_created_for_empty_voice_measure(self):
        for p in self.score['parts']:
            for v in p['voices']:
                v['events'] = []
        page = render_score_html(self.score)
        self.assertNotIn('data-event-id=', page)
        self.assertIn('nenhuma pausa foi inventada', page)

    def test_dotted_rational_and_bass_positions(self):
        self.assertEqual(rhythm({'notated_divisions': 720}, 480), ('semínima', 1, 0, 1))
        self.assertEqual(rhythm({'notated_divisions': 160}, 480)[0], 'duração racional')
        self.assertEqual(pitch_y({'pitch': {'step': 'G', 'octave': 2}}, 'bass'), 100)
        self.assertEqual(pitch_y({'pitch': {'step': 'E', 'octave': 4}}, 'treble'), 100)
        self.assertIsNone(pitch_y({'kind': 'REST'}, 'bass'))

    def test_ties_tuplets_chord_and_repeated_pitch_remain_distinct(self):
        voice = self.score['parts'][1]['voices'][0]
        base = next(e for e in voice['events'] if e['kind'] == 'NOTE')
        first = copy.deepcopy(base)
        first.update(event_id='tie<&', tie_start=True, tie_stop=True,
                     time_modification={'actual_notes': 3, 'normal_notes': 2, 'normal_type': 'eighth'})
        first['duration']['notated_divisions'] = 160
        second = copy.deepcopy(first)
        second['event_id'] = 'same-pitch'
        second['position']['divisions'] = 160
        third = copy.deepcopy(first)
        third['event_id'] = 'chord'
        third['pitch']['step'] = 'C'
        voice['events'] = [first, second, third]
        page = render_score_html(self.score)
        self.assertIn('3:2', page)
        parser = PageParser()
        parser.feed(page)
        for eid in ('tie<&', 'same-pitch', 'chord'):
            self.assertEqual(parser.event_ids.count(eid), 1)

    def test_untrusted_text_never_becomes_active_markup(self):
        attack = '</pre><script>alert(1)</script><img src="https://invalid.example">'
        self.score['score_metadata']['title'] = attack
        self.score['parts'][0]['voices'][0]['events'][0]['event_id'] = attack
        page = render_score_html(self.score, source_name=attack)
        parser = PageParser()
        parser.feed(page)
        self.assertFalse(any(tag in ('script', 'img', 'iframe', 'audio', 'input', 'button') for tag, _ in parser.tags))
        self.assertEqual(json.loads(''.join(parser.raw)), self.score)
        self.assertIn("default-src &#x27;none&#x27;", html.escape("default-src 'none'"))
        self.assertIn("default-src 'none'", page)

    def test_generator_preserves_input_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'score.json'
            destination = Path(tmp) / 'score.html'
            raw = SOURCE.read_bytes()
            source.write_bytes(raw)
            generate_view(source, destination)
            created = destination.read_bytes()
            self.assertIn(hashlib.sha256(raw).hexdigest().encode(), created)
            with self.assertRaises(FileExistsError):
                generate_view(source, destination)
            self.assertEqual(destination.read_bytes(), created)
            self.assertEqual(source.read_bytes(), raw)
            with self.assertRaises(FileExistsError):
                generate_view(source, source)
            self.assertEqual(source.read_bytes(), raw)

    def test_reject_invalid_schema_and_position(self):
        self.score['schema_version'] = 'OTHER'
        with self.assertRaises(ValueError):
            render_score_html(self.score)
        self.score['schema_version'] = 'SCORE-0.1'
        self.score['parts'][0]['voices'][0]['events'][0]['position']['bar'] = 23
        with self.assertRaises(ValueError):
            render_score_html(self.score)


if __name__ == '__main__':
    unittest.main()
