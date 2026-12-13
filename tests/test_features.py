import os
import tempfile
from pathlib import Path


def numba_cache_dir(checkout_file, temp_root=None):
    """Return a writable NUMBA_CACHE_DIR that lives outside the checkout.

    The variable exists so the JIT cache never lands inside the installed
    libraries (README: "O cache do Numba e direcionado para work/numba_cache
    na pasta da tarefa, fora das bibliotecas instaladas"). It must also stay out
    of the checkout, otherwise running the suite would dirty the working tree.

    The previous value reached that location by walking a fixed number of levels
    above this file, using an indexed parents lookup. An indexed lookup is only
    valid in a checkout of one exact depth; in a shallower checkout, and in a
    shallow clone such as C:\\IR, it raises IndexError before the suite even
    starts. The location is now derived from the system temp directory, which
    assumes nothing about where the repository sits on disk.
    """
    root = Path(temp_root) if temp_root is not None else Path(tempfile.gettempdir())
    cache = root / "instrumental-rebuilder" / "work" / "numba_cache"
    checkout = Path(checkout_file).resolve()
    if cache == checkout or checkout in cache.parents:
        raise AssertionError("NUMBA_CACHE_DIR must not resolve inside the checkout")
    cache.mkdir(parents=True, exist_ok=True)
    return cache


os.environ.setdefault('NUMBA_CACHE_DIR', str(numba_cache_dir(__file__)))
import unittest
import numpy as np
from rebuilder.features import tempo, chroma, chord_scores

class FeatureTests(unittest.TestCase):
    def test_known_120_bpm_click_grid(self):
        sr=22050
        y=np.zeros(sr*20,dtype='float32')
        click=np.random.default_rng(9).normal(0,.3,600)*np.exp(-np.arange(600)/90)
        for t in np.arange(.25,19.8,.5):
            n=round(t*sr); y[n:n+len(click)]+=click
        measured=tempo(y,sr)
        self.assertAlmostEqual(measured['bpm'],120,delta=.3)

    def test_known_d_major_triad(self):
        sr=22050; t=np.arange(sr*4)/sr
        y=sum(np.sin(2*np.pi*(440*2**((m-69)/12))*t) for m in [62,66,69])/3
        scores=chord_scores(chroma(y.astype('float32'),sr),.5,3.5,sr)
        self.assertEqual(scores[0]['chord'],'D')

    def test_silence_does_not_produce_valid_grid(self):
        with self.assertRaises(ValueError): tempo(np.zeros(22050*5,dtype='float32'),22050)

if __name__=='__main__': unittest.main()
