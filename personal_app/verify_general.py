"""Independent measurement of this new general-interface proof, without model loading."""
import hashlib
import importlib.util
import json
from pathlib import Path
spec=importlib.util.spec_from_file_location('runner',Path(__file__).with_name('runner.py'))
runner=importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
runner.setup()
import numpy as np
import soundfile as sf
state=runner.STATE
meta=json.loads((state/'general_regression_run.json').read_text(encoding='utf-8-sig'))
out=Path(meta['out'])
r=json.loads((out/'result.json').read_text(encoding='utf-8'))
assert r['technical']=='PASS',r
preview=json.loads((state/'general_regression_preview.json').read_text(encoding='utf-8-sig'))
effective=json.loads((out/'effective_payload.json').read_text(encoding='utf-8'))
assert preview==effective,'Preview differed from the generated payload'
q=json.loads((out/'request.json').read_text(encoding='utf-8'))
assert runner.effective_payload(runner.validate(q),out)==effective,'Final adapter no longer matches the proof'
assert q['lyrics']=='' and q['source']=='' and q['instrumental'] is True
p=effective['params']
assert p['lyrics']=='[Instrumental]' and p['vocal_language']=='unknown'
assert p['src_audio'] is None and p['reference_audio'] is None and p['audio_codes']==''
assert not any(p[k] for k in ('thinking','use_cot_caption','use_cot_language','use_cot_lyrics','use_cot_metas'))
assert 'Vicente' not in json.dumps(effective)
log=(state/'general_regression.stderr.log').read_text(encoding='utf-8',errors='replace')
assert '# Languages\nunknown\n\n# Lyric\n[Instrumental]<|endoftext|>' in log
assert 'use_lm=False' in log
measurements=[]
for item in r['outputs']:
    path=Path(item['path']); y,sr=sf.read(path,always_2d=True)
    pcm,pr=sf.read(item['playback_path'],always_2d=True)
    assert len(y)/sr >= 60 and abs(len(y)/sr-q['duration'])<.5
    assert np.isfinite(y).all() and np.abs(y).max()<=1 and np.sqrt(np.mean(y*y))>0
    assert pcm.shape==y.shape and pr==sr and np.max(np.abs(pcm-y))<=1/32768+1e-7
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    assert sha==item['sha256']
    measurements.append(dict(path=str(path),playback_path=item['playback_path'],
        seconds=len(y)/sr,sample_rate=sr,channels=y.shape[1],sha256=sha))
assert measurements
report=dict(technical='PASS',preview_equals_inference=True,native_log_conditioning_verified=True,
    musical='PENDING_HUMAN',vocals_absent='PENDING_HUMAN',
    note='No automatic claim of voice absence; human listening required.',
    elapsed_s=r['elapsed_s'],outputs=measurements)
destination=out/'independent_verification.json'
if destination.exists():
    assert json.loads(destination.read_text(encoding='utf-8'))==report
else:
    destination.write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
