import unittest
import tempfile
from pathlib import Path
import numpy as np
import soundfile as sf
from rebuilder.audio import extract, alignment, discover, ROLES

class AudioTests(unittest.TestCase):
    def test_crop_preserves_exact_sample_origin(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'test.wav'
            rng = np.random.default_rng(10)
            y = rng.normal(0,.1,(30000,2)).astype('float32')
            sf.write(path,y,1000,subtype='FLOAT')
            result = extract(path,2.25,7.25,1000)
            np.testing.assert_array_equal(result,y[2250:7250])

    def test_resampled_crop_duration_and_stereo(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'test.wav'
            y = np.zeros((48000*3,2),dtype='float32'); y[48000+4800,:]=.8
            sf.write(path,y,48000,subtype='FLOAT')
            result = extract(path,1,2,44100)
            self.assertEqual(result.shape,(44100,2))
            self.assertEqual(int(np.argmax(result[:,0])),4410)

    def test_known_delay_detected(self):
        rng=np.random.default_rng(12)
        y=rng.normal(0,.1,(45*4000,2)).astype('float32')
        late=np.zeros_like(y); late[200:]=y[:-200]
        result=alignment(y,late,4000)
        self.assertEqual(result['median_offset_ms'],50)
        self.assertEqual(result['drift_range_ms'],0)

    def test_roles_and_missing_input(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for role in ROLES:
                suffix=' (original)' if role=='original' else '_mixed' if role=='mixed' else f'_{role}_mixed'
                (root/f'song{suffix}.mp3').touch()
            result=discover(root)
            self.assertEqual(len(set(result.values())),9)
            self.assertEqual(result['vocals'].name,'song_vocals_mixed.mp3')
            result['vocals'].unlink()
            with self.assertRaises(ValueError): discover(root)

if __name__=='__main__': unittest.main()
