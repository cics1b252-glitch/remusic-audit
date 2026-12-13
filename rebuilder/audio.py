"""Sample-indexed decoding and resampling; never feed these arrays to synthesis."""
from pathlib import Path
from math import gcd
import hashlib
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly, correlate, correlation_lags

ROLES = ['original', 'backing_vocals', 'bass', 'drums', 'guitars', 'mixed', 'other', 'piano', 'vocals']

def discover(directory):
    files = list(Path(directory).glob('*.mp3'))
    result = {}
    for role in ROLES:
        suffix = ' (original).mp3' if role == 'original' else f'_{role}_mixed.mp3' if role != 'mixed' else '_mixed.mp3'
        candidates = [f for f in files if f.name.endswith(suffix)]
        if role == 'vocals':
            candidates = [f for f in candidates if not f.name.endswith('_backing_vocals_mixed.mp3')]
        if role == 'mixed':
            candidates = [f for f in candidates if not any(f.name.endswith(f'_{r}_mixed.mp3') for r in ROLES if r not in ('original', 'mixed'))]
        if len(candidates) != 1:
            raise ValueError(f'STOP: expected exactly one {role} file; found {len(candidates)}')
        result[role] = candidates[0]
    return result

def metadata(path):
    i = sf.info(path)
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return dict(path=str(path), sample_rate=i.samplerate, channels=i.channels, frames=i.frames,
                duration_seconds=i.duration, format=i.format, subtype=i.subtype, sha256=h.hexdigest())

def resample(y, source_sr, target_sr):
    d = gcd(source_sr, target_sr)
    return resample_poly(y, target_sr // d, source_sr // d, axis=0).astype(np.float32)

def extract(path, start, end, sr):
    with sf.SoundFile(path) as f:
        if f.frames < round(end * f.samplerate):
            raise ValueError(f'STOP: source too short: {path}')
        f.seek(round(start * f.samplerate))
        y = f.read(round((end-start)*f.samplerate), dtype='float32', always_2d=True)
        y = resample(y, f.samplerate, sr) if f.samplerate != sr else y
    n = round((end-start)*sr)
    if len(y) != n or not np.isfinite(y).all():
        raise ValueError('STOP: invalid sample count or non-finite samples')
    return y

def alignment(original, reference, sr):
    """Positive offset means reference is late. Three independent 10 s windows."""
    target = 4000
    a = resample(original.mean(axis=1), sr, target)
    b = resample(reference.mean(axis=1), sr, target)
    windows = []
    for start in (2, 17, 32):
        x = a[start*target:(start+10)*target].astype(float)
        y = b[start*target:(start+10)*target].astype(float)
        x -= x.mean(); y -= y.mean()
        c = correlate(y, x, method='fft')
        lags = correlation_lags(len(y), len(x))
        keep = np.abs(lags) <= target
        values = c[keep] / max(np.linalg.norm(x)*np.linalg.norm(y), 1e-12)
        k = int(np.argmax(np.abs(values)))
        windows.append(dict(start_relative_seconds=start, offset_ms=float(lags[keep][k]/target*1000),
                            correlation=float(values[k]), reliable=bool(abs(values[k]) >= 0.1)))
    offsets = [w['offset_ms'] for w in windows]
    return dict(windows=windows, median_offset_ms=float(np.median(offsets)), drift_range_ms=float(np.ptp(offsets)),
                resolution_ms=1000/target, interpretation='Offsets in windows with |correlation| < 0.1 are inconclusive, not evidence of drift.')
