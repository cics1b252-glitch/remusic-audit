"""Regression checks of mode isolation and effective native ACE-Step payload."""
import json
import unittest
from pathlib import Path
import importlib.util
spec=importlib.util.spec_from_file_location('runner',Path(__file__).with_name('runner.py'))
runner=importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
runner.setup()

class ContractTests(unittest.TestCase):
    def request(self, **updates):
        q=dict(task='text2music', caption='Quiet acoustic melody.', instruments='guitar, bass, piano',
               duration=60, seed=42, instrumental=True, lyrics='', source='')
        q.update(updates)
        return q

    def payload(self, q):
        return runner.effective_payload(runner.validate(q), runner.STATE / 'unit_not_created')

    def test_new_minute_instrumental(self):
        p=self.payload(self.request())
        self.assertEqual(p['params']['duration'],60)
        self.assertEqual(p['params']['lyrics'],'[Instrumental]')
        self.assertEqual(p['params']['vocal_language'],'unknown')
        self.assertIsNone(p['params']['src_audio'])
        self.assertIsNone(p['params']['reference_audio'])
        self.assertEqual(p['params']['audio_codes'],'')
        for k in ('thinking','use_cot_caption','use_cot_lyrics','use_cot_language','use_cot_metas'):
            self.assertFalse(p['params'][k])

    def test_stale_vocal_and_cover_values_are_removed(self):
        # Must work even for an old serialized frontend, not just disabled controls.
        p=self.payload(self.request(lyrics='Vicente residual lyrics',vocal_language='pt',
            source='C:/FORBIDDEN_NOT_OPENED.wav', start='invalid stale',strength='invalid stale'))
        text=json.dumps(p)
        self.assertNotIn('Vicente',text)
        self.assertNotIn('FORBIDDEN',text)
        self.assertEqual(p['params']['vocal_language'],'unknown')
        self.assertIsNone(p['source_crop'])

    def test_vocal_is_general_and_requires_explicit_lyrics(self):
        p=self.payload(self.request(instrumental=False,lyrics='My own lyric',vocal_language='en'))
        self.assertEqual(p['params']['lyrics'],'My own lyric')
        self.assertEqual(p['params']['vocal_language'],'en')
        with self.assertRaises(ValueError): self.payload(self.request(instrumental=False))

    def test_editable_parameters_reach_native_payload(self):
        p=self.payload(self.request(duration=75, bpm=91, keyscale='F# minor',timesignature='3',
            inference_steps=12,shift=2.5,infer_method='sde',normalization_db=-3,seed=123))
        for k,v in dict(duration=75,bpm=91,keyscale='F# minor',timesignature='3',
            inference_steps=12,shift=2.5,infer_method='sde',normalization_db=-3,seed=123).items():
            self.assertEqual(p['params'][k],v)
        self.assertIn('guitar, bass, piano',p['params']['caption'])
        self.assertEqual(p['config']['seeds'],[123])

    def test_cover_separate_and_instrumental_explicit(self):
        q=self.request(task='cover',source=str(Path(__file__).resolve()),start=2,strength=.7)
        p=self.payload(q)
        self.assertEqual(p['source_crop']['start'],2)
        self.assertTrue(p['params']['src_audio'].endswith('reference.wav'))
        self.assertEqual(p['params']['audio_cover_strength'],.7)
        self.assertEqual(p['params']['lyrics'],'[Instrumental]')
        p=self.payload(dict(q,instrumental=False,lyrics='Authored cover lyric',vocal_language='pt'))
        self.assertFalse(p['params']['instrumental'])
        self.assertEqual(p['params']['lyrics'],'Authored cover lyric')

    def test_invalid_ranges_and_unsupported_features(self):
        for change in [dict(duration=601),dict(duration=float('nan')),dict(seed=1.5),dict(bpm=29),
            dict(inference_steps=21),dict(shift=0),dict(infer_method='invented'),
            dict(keyscale='invalid'),dict(model='not-installed'),dict(guidance_scale=9),
            dict(task='cover',source='C:/NEVER_OPENED.wav')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.payload(self.request(**change))

    def test_effective_caption_limit_and_no_mutation(self):
        q=self.request(caption='x'*500)
        with self.assertRaises(ValueError):self.payload(q)
        q=self.request(lyrics='stale',source='stale')
        self.payload(q)
        self.assertEqual(q['lyrics'],'stale')
        self.assertEqual(q['source'],'stale')

    def test_installed_native_api_forwards_clean_conditioning(self):
        from acestep.inference import GenerationParams, GenerationConfig, generate_music
        class CaptureHandler:
            def prepare_seeds(self, size, seeds, random):
                return [int(seeds)], None
            def generate_music(self, **kwargs):
                self.received = kwargs
                return {'success': False, 'error': 'CAPTURE_ONLY_NO_MODEL'}
        handler=CaptureHandler()
        p=self.payload(self.request(lyrics='Residual forbidden lyric',vocal_language='pt',
            source='stale.wav',bpm=95,inference_steps=11,shift=2,infer_method='sde'))
        result=generate_music(handler,None,GenerationParams(**p['params']),GenerationConfig(**p['config']))
        self.assertEqual(result.error,'CAPTURE_ONLY_NO_MODEL')
        call=handler.received
        self.assertEqual(call['lyrics'],'[Instrumental]')
        self.assertEqual(call['vocal_language'],'unknown')
        self.assertIsNone(call['src_audio'])
        self.assertIsNone(call['reference_audio'])
        self.assertEqual(call['audio_code_string'],'')
        self.assertEqual(call['captions'],p['params']['caption'])
        for k,v in dict(bpm=95,inference_steps=11,shift=2,infer_method='sde',audio_duration=60).items():
            self.assertEqual(call[k],v)

    def test_instrumental_blocks_vocal_preset_caption(self):
        for caption in ('Mature expressive male vocals in Brazilian Portuguese.',
                        'Voz masculina madura', 'A choir with piano'):
            with self.subTest(caption=caption), self.assertRaises(ValueError):
                self.payload(self.request(caption=caption))
        self.payload(self.request(caption='Acoustic guitar. No vocals. Sem voz.'))
        self.payload(self.request(caption='Piano. No vocals, singing, speech or choir.'))
        self.payload(self.request(caption='Piano. Sem voz, canto ou coro.'))

    def test_mode_round_trip_has_no_backend_memory(self):
        first=self.payload(self.request())
        self.payload(self.request(instrumental=False,lyrics='Vocal project',vocal_language='pt'))
        last=self.payload(self.request())
        self.assertEqual(first,last)

class GuardTests(unittest.TestCase):
    def test_write_guard(self):
        # No actual write or access to these paths occurs.
        guard=runner.setup()
        for path in ('C:/not_created.txt',str(runner.PORTABLE/'checkpoints/not_created.txt')):
            with self.assertRaises(PermissionError):guard('open',(path,'w',0))
        guard('open',(str(runner.STATE/'not_created.json'),'w',0))
        with self.assertRaises(PermissionError):guard('socket.connect',())

if __name__=='__main__':unittest.main(verbosity=2)
