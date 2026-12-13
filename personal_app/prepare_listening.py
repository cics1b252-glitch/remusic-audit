"""Add a PCM listening copy to an earlier proof, preserving its original report."""
import importlib.util
import json
from pathlib import Path
import sys

spec = importlib.util.spec_from_file_location('adapter', Path(__file__).with_name('runner.py'))
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)
adapter.setup()
import soundfile as sf

folder = Path(sys.argv[1]).resolve()
if not folder.is_relative_to(adapter.STATE.resolve()):
    raise ValueError('Expected a proof inside outputs/personal_app')
result_path = folder / 'result.json'
report = json.loads(result_path.read_text(encoding='utf-8'))
original = folder / 'generation_result.json'
if not original.exists():
    original.write_bytes(result_path.read_bytes())
for item in report['outputs']:
    audio, sr = sf.read(item['path'], always_2d=True)
    playback = folder / ('listen_' + Path(item['path']).name)
    sf.write(str(playback), audio, sr, subtype='PCM_16')
    item['playback_path'] = str(playback)
result_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print('LISTENING_COPY_READY')
