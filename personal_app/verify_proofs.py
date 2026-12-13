"""Independently verify both saved proofs and preserve original generation reports."""
import importlib.util
import hashlib
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location('adapter', Path(__file__).with_name('runner.py'))
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)
adapter.setup()
import numpy as np
import soundfile as sf

checks = []
for name, duration, task in [('20261025_102548_109106_cover', 10.3389, 'cover'),
                              ('20261025_104729_685183_text2music', 30, 'text2music')]:
    folder = adapter.STATE / name
    path = folder / 'result.json'
    report = json.loads(path.read_text(encoding='utf-8'))
    original = folder / 'generation_result.json'
    if not original.exists():
        original.write_bytes(path.read_bytes())
    for item in report['outputs']:
        audio, sr = sf.read(item['path'], always_2d=True)
        assert sr == 48000 and audio.shape[1] == 2
        assert np.isfinite(audio).all() and 0 < np.max(np.abs(audio)) < 1
        assert abs(len(audio)/sr-duration) < 0.5
        assert hashlib.sha256(Path(item['path']).read_bytes()).hexdigest() == item['sha256']
        info = sf.info(item['playback_path'])
        assert info.subtype == 'PCM_16' and info.frames == len(audio)
        checks.append(dict(task=task, duration=len(audio)/sr, sample_rate=sr,
                           channels=audio.shape[1], sha256=item['sha256'],
                           integrity='PASS', pcm_listening_copy='PASS'))
    report['vocals_absent'] = 'PENDING_HUMAN' if task == 'cover' else 'NOT_APPLICABLE'
    report['vocal_performance'] = 'NOT_APPLICABLE' if task == 'cover' else 'PENDING_HUMAN'
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
(adapter.STATE / 'verification.json').write_text(json.dumps(checks, indent=2), encoding='utf-8')
print('TWO_PROOFS_VERIFIED')
