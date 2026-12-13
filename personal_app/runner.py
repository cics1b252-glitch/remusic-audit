"""Local personal ACE-Step adapter. No installation, downloads or LM loading."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import traceback
import uuid

ROOT = Path(__file__).resolve().parents[1]
PORTABLE = ROOT / '.venv-acestep15/portable'
STATE = ROOT / 'outputs/personal_app'


def setup():
    """Redirect caches before third-party imports and reject external writes/network."""
    if ROOT.drive.upper() != 'D:':
        raise RuntimeError('Este aplicativo deve permanecer em D:.')
    if STATE.resolve().drive.upper() != 'D:':
        raise RuntimeError('A pasta de resultados nao pode redirecionar para outra unidade.')
    cache = STATE / 'cache' / uuid.uuid4().hex
    cache.mkdir(parents=True, exist_ok=True)
    for key in ('TEMP', 'TMP', 'TMPDIR', 'HF_HOME', 'TORCH_HOME',
                'XDG_CACHE_HOME', 'MPLCONFIGDIR', 'NUMBA_CACHE_DIR',
                'HF_HUB_CACHE', 'HUGGINGFACE_HUB_CACHE', 'HF_ASSETS_CACHE',
                'TRANSFORMERS_CACHE', 'TORCH_EXTENSIONS_DIR', 'CUDA_CACHE_PATH',
                'TORCHINDUCTOR_CACHE_DIR', 'TRITON_CACHE_DIR'):
        target = cache / key.lower()
        if not target.resolve().is_relative_to(STATE.resolve()):
            raise RuntimeError('Cache redirecionado para fora da pasta de resultados.')
        target.mkdir(parents=True, exist_ok=True)
        os.environ[key] = str(target)
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                      HF_HUB_DISABLE_TELEMETRY='1', ACESTEP_INIT_LLM='false',
                      ACESTEP_VAE_ON_CPU='1', TOKENIZERS_PARALLELISM='false',
                      OMP_NUM_THREADS='4', MKL_NUM_THREADS='4',
                      PYTHONDONTWRITEBYTECODE='1')
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(PORTABLE))

    def audit(event, args):
        if event in ('socket.connect', 'socket.getaddrinfo', 'subprocess.Popen', 'os.system'):
            raise PermissionError('Rede e processos externos bloqueados neste adaptador.')
        paths = []
        if event == 'open':
            path, mode, flags = args
            if (mode and any(c in mode for c in 'wax+')) or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
                paths = [path]
        elif event in ('os.mkdir', 'os.remove', 'os.rmdir'):
            paths = [args[0]]
        elif event in ('os.rename', 'os.replace'):
            paths = list(args[:2])
        for path in paths:
            if isinstance(path, (str, bytes, os.PathLike)):
                resolved = Path(os.fsdecode(path)).resolve()
                if not resolved.is_relative_to(STATE.resolve()):
                    raise PermissionError(f'Escrita fora de outputs/personal_app bloqueada: {resolved}')
    sys.addaudithook(audit)
    return audit


def installed_models():
    # Explicit adapter support, not just a directory with a model-like name.
    folder = PORTABLE / 'checkpoints/acestep-v15-turbo'
    return ['acestep-v15-turbo'] if all((folder / f).is_file() for f in
        ('config.json', 'model.safetensors', 'silence_latent.pt')) else []


def validate(data):
    """Canonical independent request; inactive inputs never reach inference."""
    import math
    from acestep.constants import VALID_LANGUAGES, VALID_KEYSCALES
    allowed = {'task', 'caption', 'duration', 'seed', 'bpm', 'keyscale',
               'source', 'start', 'strength', 'lyrics', 'instrumental', 'instruments',
               'model', 'vocal_language', 'timesignature', 'inference_steps', 'shift',
               'infer_method', 'normalization_db'}
    if set(data) - allowed:
        raise ValueError('Parametros desconhecidos: ' + str(set(data) - allowed))
    q = dict(data)
    if q.get('task') not in ('cover', 'text2music'):
        raise ValueError('Escolha cover ou text2music.')
    if not isinstance(q.get('instrumental', False), bool):
        raise ValueError('Instrumental deve ser booleano.')
    q['instrumental'] = q.get('instrumental', False)
    if q['instrumental']:
        q['lyrics'] = ''
        q['vocal_language'] = 'unknown'  # neutral schema value, never a vocal target
    else:
        q.setdefault('lyrics', '')
        q.setdefault('vocal_language', 'unknown')
    if q['task'] == 'text2music':
        q['source'] = ''
        q['start'] = 0
        q['strength'] = 1.0
    q.setdefault('instruments', '')
    q.setdefault('model', 'acestep-v15-turbo')
    q.setdefault('keyscale', '')
    q.setdefault('timesignature', '')
    q.setdefault('bpm', None)
    q.setdefault('seed', 42)
    q.setdefault('inference_steps', 8)
    q.setdefault('shift', 1.0)
    q.setdefault('infer_method', 'ode')
    q.setdefault('normalization_db', -1.0)
    q.setdefault('start', 0)
    q.setdefault('strength', 0.5)
    if q['model'] not in installed_models():
        raise ValueError('Modelo nao instalado ou nao suportado pelo adaptador.')
    for name in ('caption', 'instruments', 'lyrics', 'keyscale', 'vocal_language', 'timesignature'):
        if not isinstance(q.get(name), str):
            raise ValueError(name + ' deve ser texto.')
    if not q['caption'].strip() or len(effective_caption(q)) >= 512:
        raise ValueError('Prompt efetivo (incluindo instrumentos e instrumental): 1-511 caracteres.')
    if q['instrumental']:
        # Reject obvious contradictory vocal cues (including an opted-in vocal preset).
        # This is a syntax guard, not a semantic classifier or a no-vocals guarantee.
        import re
        text = (q['caption'] + ' ' + q['instruments']).lower()
        term = r'(?:vocals?|voice|voices|singing|speech|choir|voz|vozes|canto|coro|coral)\b'
        negative = r'\b(?:no|without|sem)\s+(?:any\s+)?' + term
        negative += r'(?:\s*(?:,\s*(?:(?:or|and|e|ou)\s+)?|(?:or|and|e|ou)\s+)' + term + r')*'
        text = re.sub(negative, '', text)
        conflict = re.search(r'\b(?:vocals?|voice|voices|singing|singer|choir|voz|vozes|canto|coro|coral)\b', text)
        if conflict:
            raise ValueError('Prompt instrumental contem indicacao vocal: ' + conflict.group() +
                             '. Remova essa indicacao do prompt/instrumentos ou selecione modo vocal.')
    if len(q['lyrics']) >= 4096:
        raise ValueError('Letra deve ter menos de 4096 caracteres.')
    if not q['instrumental'] and not q['lyrics'].strip():
        raise ValueError('Modo vocal: forneca sua letra ou selecione instrumental.')
    def number(name, low, high, integer=False):
        value = q[name]
        if isinstance(value, bool):
            raise ValueError(name + ' deve ser numerico.')
        n = float(value)
        if not math.isfinite(n) or not low <= n <= high or (integer and n != int(n)):
            raise ValueError(f'{name}: intervalo {low}-{high}.')
        q[name] = int(n) if integer else n
    number('duration', 10, 600)
    number('seed', 0, 2147483647, True)
    number('inference_steps', 1, 20, True)
    number('shift', 1, 5)
    number('normalization_db', -12, 0)
    if q['bpm'] is not None:
        number('bpm', 30, 300, True)
    if q['keyscale'] and q['keyscale'] not in VALID_KEYSCALES:
        raise ValueError('Tonalidade: por exemplo D major ou F# minor; vazio = automatico.')
    if q['timesignature'] not in ('', '2', '3', '4', '6'):
        raise ValueError('Compasso: vazio, 2, 3, 4 ou 6.')
    if q['vocal_language'] not in VALID_LANGUAGES:
        raise ValueError('Idioma vocal nao suportado.')
    if q['infer_method'] not in ('ode', 'sde'):
        raise ValueError('Metodo: ode ou sde.')
    if q['task'] == 'cover':
        source = Path(q.get('source', '')).resolve()
        if not source.is_relative_to(Path('D:/PROJETOS').resolve()) or not source.is_file():
            raise ValueError('Selecione um audio existente sob D:/PROJETOS.')
        q['source'] = str(source)
        number('start', 0, 86400)
        number('strength', 0, 1)
    return q


def effective_caption(q):
    parts = [q['caption'].strip()]
    if q.get('instruments', '').strip():
        parts.append('Instruments: ' + q['instruments'].strip() + '.')
    if q.get('instrumental'):
        parts.append('Instrumental only. No vocals, singing, speech or choir.')
    return ' '.join(parts)


def build_params(data, source=None):
    from acestep.constants import TASK_INSTRUCTIONS
    # The marker is the local API's documented non-lyric control token.
    # The flag alone is not forwarded to the DiT in this installed version.
    return dict(task_type=data['task'], instruction=TASK_INSTRUCTIONS[data['task']],
        caption=effective_caption(data), duration=data['duration'], seed=data['seed'],
        bpm=data['bpm'], keyscale=data['keyscale'], timesignature=data['timesignature'],
        lyrics='[Instrumental]' if data['instrumental'] else data['lyrics'],
        instrumental=data['instrumental'],
        vocal_language='unknown' if data['instrumental'] else data['vocal_language'],
        src_audio=str(source) if source and data['task'] == 'cover' else None,
        reference_audio=None, audio_codes='',
        audio_cover_strength=data['strength'], thinking=False, use_cot_metas=False,
        use_cot_caption=False, use_cot_language=False, use_cot_lyrics=False,
        inference_steps=data['inference_steps'], shift=data['shift'],
        infer_method=data['infer_method'], normalization_db=data['normalization_db'])


def effective_payload(data, out):
    from acestep.inference import GenerationParams, GenerationConfig
    source = out / 'reference.wav' if data['task'] == 'cover' else None
    return dict(model=data['model'], device='cpu',
        params=GenerationParams(**build_params(data, source)).to_dict(),
        config=GenerationConfig(batch_size=1, use_random_seed=False,
            seeds=[data['seed']], audio_format='wav').to_dict(),
        source_crop=dict(path=data['source'], start=data['start'], duration=data['duration'])
            if source else None)


def execute(data, out):
    """Generate one instrumental proof and measure the saved audio."""
    print('Carregando numpy/soundfile/torch...', flush=True)
    import numpy as np
    import soundfile as sf
    import torch
    print('Carregando modulos ACE-Step...', flush=True)
    from acestep import model_downloader

    def forbidden(*args, **kwargs):
        raise RuntimeError('Download/sincronizacao desabilitado; requer aprovacao separada.')
    model_downloader.ensure_main_model = forbidden
    model_downloader.ensure_dit_model = forbidden
    model_downloader._sync_model_code_files = forbidden
    from acestep.handler import AceStepHandler
    from acestep.inference import GenerationParams, GenerationConfig, generate_music
    from acestep.constants import TASK_INSTRUCTIONS
    from dataclasses import fields
    print('Modulos carregados; preparando referencia...', flush=True)
    source = None
    if data['task'] == 'cover':
        info = sf.info(data['source'])
        start = round(float(data.get('start', 0)) * info.samplerate)
        frames = round(float(data['duration']) * info.samplerate)
        if start + frames > info.frames:
            raise ValueError('Trecho ultrapassa o final da referencia.')
        audio, rate = sf.read(data['source'], start=start, frames=frames, always_2d=True)
        source = out / 'reference.wav'
        sf.write(str(source), audio, rate, subtype='PCM_16')
    instrumental = data['instrumental']
    payload = effective_payload(data, out)
    params = payload['params']
    (out / 'effective_parameters.json').write_text(json.dumps(params, indent=2), encoding='utf-8')
    (out / 'effective_payload.json').write_text(json.dumps(payload, indent=2), encoding='utf-8')
    torch.set_num_threads(4)
    dit = AceStepHandler()
    print('Inicializando modelo local em CPU...', flush=True)
    status, ok = dit.initialize_service(str(PORTABLE), data['model'],
                                        device='cpu', compile_model=False, use_mlx_dit=False)
    if not ok:
        raise RuntimeError(status)
    print('Gerando audio...', flush=True)
    result = generate_music(dit, None, GenerationParams(**params),
                            GenerationConfig(batch_size=1, use_random_seed=False,
                                             seeds=[int(data['seed'])], audio_format='wav'),
                            save_dir=str(out / 'generated'))
    if not result.success:
        raise RuntimeError(str(result.error))
    measurements = []
    for path in (out / 'generated').glob('*.wav'):
        y, sr = sf.read(path, always_2d=True)
        playback = out / ('listen_' + path.name)
        sf.write(str(playback), y, sr, subtype='PCM_16')
        measurements.append(dict(path=str(path), seconds=len(y)/sr, sample_rate=sr,
                                 playback_path=str(playback),
                                 channels=y.shape[1], finite=bool(np.isfinite(y).all()),
                                 peak=float(np.abs(y).max()), rms=float(np.sqrt(np.mean(y*y))),
                                 sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    passed = bool(measurements) and all(m['finite'] and 0 < m['rms'] and
               m['peak'] <= 1 and abs(m['seconds']-float(data['duration'])) < 0.5
               for m in measurements)
    return dict(technical='PASS' if passed else 'FAIL', musical='PENDING_HUMAN',
                vocals_absent='PENDING_HUMAN' if instrumental else 'NOT_APPLICABLE',
                vocal_performance='NOT_APPLICABLE' if instrumental else 'PENDING_HUMAN',
                reference=str(source) if source else None, instrumental=instrumental,
                outputs=measurements, torch=torch.__version__, device='cpu', lm_loaded=False)


def main():
    """Save each independent attempt, including errors, without overwriting a run."""
    parser = argparse.ArgumentParser()
    parser.add_argument('request')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    setup()
    data = validate(json.loads(Path(args.request).read_text(encoding='utf-8-sig')))
    out = args.out.resolve() if args.out else STATE / (datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '_' + data['task'])
    if not out.is_relative_to(STATE.resolve()) or out == STATE.resolve():
        raise ValueError('Destino deve estar sob outputs/personal_app.')
    if args.preview:
        print(json.dumps(effective_payload(data, out), ensure_ascii=True, indent=2))
        return
    if args.check:
        print('REQUEST_VALID')
        return
    out.mkdir()
    (out / 'request.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    started = time.monotonic()
    try:
        report = execute(data, out)
    except Exception:
        report = dict(technical='ERROR', musical='PENDING_HUMAN', error=traceback.format_exc())
    report['elapsed_s'] = round(time.monotonic()-started, 3)
    (out / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(str(out), report['technical'], flush=True)
    if report['technical'] != 'PASS':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
