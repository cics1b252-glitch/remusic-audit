"""Independent checks of the two instrumental free-arrangement proofs."""
import json, hashlib
from pathlib import Path
import importlib.util
spec=importlib.util.spec_from_file_location('free_runner',Path(__file__).with_name('runner.py'))
runner=importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
setup=runner.setup
setup()
import numpy as np
import soundfile as sf
state=Path('outputs/personal_app')
results=[]
for folder in sorted(state.glob('*_text2music')):
    request=folder/'request.json'
    report=folder/'result.json'
    if not request.exists() or not report.exists(): continue
    q=json.loads(request.read_text(encoding='utf-8'))
    if q.get('instrumental') is not True: continue
    r=json.loads(report.read_text(encoding='utf-8'))
    if r.get('technical') != 'PASS': continue
    params=json.loads((folder/'effective_parameters.json').read_text())
    assert params['src_audio'] is None and params['lyrics']=='[Instrumental]'
    assert params['instrumental'] is True and not params['thinking']
    for item in r['outputs']:
        y,sr=sf.read(item['path'],always_2d=True)
        pcm,pr=sf.read(item['playback_path'],always_2d=True)
        assert len(y)/sr == q['duration']
        assert sr==48000 and y.shape[1]==2 and np.isfinite(y).all()
        assert 0 < np.sqrt(np.mean(y*y)) and np.abs(y).max() <= 1
        assert pcm.shape==y.shape and pr==sr
        assert np.max(np.abs(pcm-y)) <= 1/32768+1e-7
        assert hashlib.sha256(Path(item['path']).read_bytes()).hexdigest()==item['sha256']
        results.append(dict(folder=str(folder.resolve()),duration=len(y)/sr,technical='PASS',musical='PENDING_HUMAN',playback=item['playback_path'],elapsed_s=r['elapsed_s']))
assert {x['duration'] for x in results} >= {10,60}, 'Both completed proofs required'
p=state/'free_instrumental_verification.json'
if p.exists(): raise RuntimeError('Verification file already exists; preserve it')
p.write_text(json.dumps(results,indent=2),encoding='utf-8')
print(json.dumps(results,indent=2))
