const api = window.remusic;
const $ = (s) => document.querySelector(s);

const PRESETS = {
  unplugged: {
    mode: 'cover',
    duration: 45,
    strength: 0.35,
    caption: 'Intimate unplugged cover: acoustic guitar and cajon, natural room, relaxed performance.',
    instruments: 'acoustic guitar, cajon',
    hint: 'Violão e cajón. O processo roda em CPU; 45 s levam alguns minutos.',
  },
  band: {
    mode: 'cover',
    duration: 45,
    strength: 0.35,
    caption: 'Small-bar cover band: acoustic and electric guitars, warm bass, live drums, piano. Natural room, tight but relaxed.',
    instruments: 'acoustic guitar, electric guitar, bass, drums, piano',
    hint: 'Banda completa. Quanto maior a duração, mais tempo de CPU.',
  },
  playback: {
    mode: 'playback',
    duration: 0,
    strength: 0,
    caption: '',
    instruments: '',
    hint: 'Processa a música inteira com Demucs e devolve o instrumental sem voz.',
  },
};

const state = { audio: null, preset: 'unplugged', jobId: null, running: false, result: null, startedAt: 0, timer: null, loading: false };
const el = {
  dropzone: $('#dropzone'), pick: $('#pick'), fileCard: $('#fileCard'), fileName: $('#fileName'),
  fileInfo: $('#fileInfo'), wave: $('#wave'), changeFile: $('#changeFile'),
  key: $('#key'), bpm: $('#bpm'), duration: $('#duration'), strength: $('#strength'),
  caption: $('#caption'), instruments: $('#instruments'), coverFields: $('#coverFields'),
  playbackNote: $('#playbackNote'), generate: $('#generate'), cancel: $('#cancel'),
  status: $('#status'), elapsed: $('#elapsed'), progress: $('#progress'), log: $('#log'),
  logbox: $('#logbox'), result: $('#result'), player: $('#player'), resultTitle: $('#resultTitle'),
  resultPath: $('#resultPath'), reveal: $('#reveal'), again: $('#again'), toast: $('#toast'),
  crumb: $('#crumb'), runHint: $('#runHint'), quick: $('#quickGenerate'),
};

function toast(message, isError = false) {
  el.toast.textContent = message;
  el.toast.className = 'toast show' + (isError ? ' error' : '');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (el.toast.className = 'toast'), 4200);
}

function fmtTime(s) {
  const m = Math.floor(s / 60), r = Math.floor(s % 60);
  return `${m}:${String(r).padStart(2, '0')}`;
}

function setStatus(text) { el.status.textContent = text; }

function renderWave() {
  el.wave.innerHTML = '';
  for (let i = 0; i < 52; i++) {
    const b = document.createElement('i');
    b.style.height = `${18 + Math.random() * 80}%`;
    b.style.opacity = String(0.35 + Math.random() * 0.65);
    el.wave.appendChild(b);
  }
}

function renderFile(info) {
  el.dropzone.classList.add('hidden');
  el.fileCard.classList.remove('hidden');
  el.fileName.textContent = info.name;
  el.fileInfo.textContent = `${fmtTime(info.duration || 0)} • WAV 48 kHz`;
  renderWave();
}

function updateGenerate() {
  const can = !!state.audio && !state.loading;
  el.generate.disabled = !can || state.running;
  if (el.quick) {
    el.quick.disabled = !can && !state.running;
    el.quick.textContent = state.running ? 'Cancelar' : 'Gerar';
    el.quick.classList.toggle('danger', state.running);
  }
}

function applyPreset(name) {
  const p = PRESETS[name];
  if (!p) return;
  state.preset = name;
  document.querySelectorAll('.preset').forEach((b) => b.classList.toggle('active', b.dataset.preset === name));
  const isPlayback = p.mode === 'playback';
  el.coverFields.classList.toggle('hidden', isPlayback);
  el.playbackNote.classList.toggle('hidden', !isPlayback);
  el.runHint.textContent = p.hint;
  if (!isPlayback) {
    el.duration.value = p.duration;
    el.strength.value = p.strength;
    el.caption.value = p.caption;
    el.instruments.value = p.instruments;
  }
  updateGenerate();
}

async function loadAudio(path) {
  if (!api) return toast('Falha ao carregar a ponte do app.', true);
  state.loading = true;
  updateGenerate();
  setStatus('Importando e convertendo o áudio…');
  try {
    const info = await api.importAudio(path);
    state.audio = info;
    renderFile(info);
    setStatus('Detectando tom e BPM…');
    try {
      const d = await api.detect(info.path);
      if (d && d.bpm) el.bpm.value = Math.round(d.bpm);
      if (d && d.key) el.key.value = d.key;
      setStatus(d && d.bpm ? `Pronto. Detectado: ${Math.round(d.bpm)} BPM · ${d.key || '—'}` : 'Pronto para gerar.');
    } catch {
      setStatus('Pronto para gerar.');
    }
  } catch (e) {
    toast(String(e.message || e), true);
    setStatus('Falha ao importar o áudio.');
  } finally {
    state.loading = false;
    updateGenerate();
  }
}

async function pick() {
  if (!api) return;
  const path = await api.pickAudio();
  if (path) loadAudio(path);
}

function appendLog(line) {
  const text = String(line || '').trim();
  if (!text) return;
  const clean = text.replace(/^\s*\[stderr\]\s*/, '').replace(/\r/g, '');
  el.log.textContent += clean.slice(0, 500) + '\n';
  const lines = el.log.textContent.split('\n');
  if (lines.length > 260) el.log.textContent = lines.slice(-260).join('\n');
  el.log.scrollTop = el.log.scrollHeight;
  const short = clean.replace(/^\d{4}-\d\d-\d\d\s+\d\d:\d\d:\d\d[^|]*\|\s*/, '');
  const skip = /^(warning|userwarning|skipping|debug|info\b)/i.test(short) || /huggingface|unauthenticated|deprecated|hf hub/i.test(short);
  if (short && !skip && !short.startsWith('{') && short.length < 140) setStatus(short);
}

function startTimer() {
  state.startedAt = Date.now();
  clearInterval(state.timer);
  state.timer = setInterval(() => {
    el.elapsed.textContent = fmtTime((Date.now() - state.startedAt) / 1000);
  }, 1000);
}
function stopTimer() { clearInterval(state.timer); state.timer = null; }

async function generate() {
  if (!state.audio || state.running) return;
  if (!api) return toast('Ponte do app indisponível.', true);
  const p = PRESETS[state.preset];
  const payload = {
    mode: p.mode,
    audioPath: state.audio.path,
    bpm: Number(el.bpm.value) || 116,
    key: el.key.value.trim(),
    duration: Number(el.duration.value) || 45,
    strength: Number(el.strength.value) || 0.35,
    caption: el.caption.value.trim() || p.caption,
    instruments: el.instruments.value.trim() || p.instruments,
    preset: state.preset,
  };
  state.running = true;
  state.jobId = null;
  el.result.classList.add('hidden');
  el.generate.classList.add('hidden');
  el.cancel.classList.remove('hidden');
  el.progress.classList.remove('hidden');
  el.log.textContent = '';
  el.logbox.open = false;
  el.elapsed.textContent = '0:00';
  setStatus(p.mode === 'playback' ? 'Separando voz e instrumental…' : 'Carregando modelo ACE-Step…');
  updateGenerate();
  startTimer();
  try {
    const res = await api.startJob(payload);
    state.jobId = res.jobId;
  } catch (e) {
    stopTimer();
    state.running = false;
    el.generate.classList.remove('hidden');
    el.cancel.classList.add('hidden');
    el.progress.classList.add('hidden');
    updateGenerate();
    toast(String(e.message || e), true);
    setStatus('Falha ao iniciar.');
  }
}

function finishJob() {
  state.running = false;
  stopTimer();
  el.generate.classList.remove('hidden');
  el.cancel.classList.add('hidden');
  el.progress.classList.add('hidden');
  updateGenerate();
}

function showResult(result) {
  state.result = result;
  el.result.classList.remove('hidden');
  el.player.src = result.audio;
  el.resultTitle.textContent = result.kind === 'playback' ? 'Playback fiel pronto' : 'Cover pronto';
  el.resultPath.textContent = result.path;
  el.result.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  toast('Versão pronta.');
}

function resetAll() {
  state.audio = null; state.result = null; state.jobId = null; state.running = false;
  el.fileCard.classList.add('hidden');
  el.dropzone.classList.remove('hidden');
  el.result.classList.add('hidden');
  el.player.removeAttribute('src');
  el.log.textContent = '';
  el.elapsed.textContent = '';
  el.progress.classList.add('hidden');
  el.generate.classList.remove('hidden');
  el.cancel.classList.add('hidden');
  el.key.value = 'D major';
  el.bpm.value = '116';
  applyPreset('unplugged');
  setStatus('Aguardando uma música.');
  updateGenerate();
}

if (api) {
  api.onProgress((data) => {
    if (!data || (state.jobId && data.jobId !== state.jobId)) return;
    if (data.type === 'start') {
      state.jobId = data.jobId;
      setStatus(data.mode === 'playback' ? 'Separando voz e instrumental…' : 'Carregando modelo ACE-Step…');
    } else if (data.type === 'log') {
      appendLog(data.line);
    } else if (data.type === 'done') {
      finishJob();
      setStatus('Concluído.');
      showResult(data.result);
    } else if (data.type === 'error') {
      finishJob();
      setStatus('Falhou.');
      toast(data.message || 'A execução falhou.', true);
      el.logbox.open = true;
    } else if (data.type === 'cancelled') {
      finishJob();
      setStatus('Cancelado.');
      toast('Execução cancelada.');
    }
  });
}

el.pick.addEventListener('click', pick);
el.changeFile.addEventListener('click', pick);
el.dropzone.addEventListener('click', (e) => { if (!e.target.closest('button')) pick(); });
el.dropzone.addEventListener('dragover', (e) => { e.preventDefault(); el.dropzone.classList.add('drag'); });
el.dropzone.addEventListener('dragleave', () => el.dropzone.classList.remove('drag'));
el.dropzone.addEventListener('drop', (e) => {
  e.preventDefault();
  el.dropzone.classList.remove('drag');
  const file = e.dataTransfer.files && e.dataTransfer.files[0];
  if (!file) return;
  try {
    const path = api.pathForFile(file);
    if (path) loadAudio(path);
    else toast('Não foi possível ler o caminho do arquivo.', true);
  } catch (err) { toast(String(err.message || err), true); }
});

document.querySelectorAll('.preset').forEach((b) => b.addEventListener('click', () => applyPreset(b.dataset.preset)));
document.querySelectorAll('.nav-item').forEach((b) => b.addEventListener('click', () => {
  document.querySelectorAll('.nav-item').forEach((x) => x.classList.remove('active'));
  b.classList.add('active');
  const view = b.dataset.view;
  if (view === 'create') { el.crumb.textContent = 'Criar versão'; window.scrollTo({ top: 0 }); }
  if (view === 'playback') { el.crumb.textContent = 'Playback fiel'; applyPreset('playback'); $('#step-style').scrollIntoView({ behavior: 'smooth' }); }
  if (view === 'library') {
    el.crumb.textContent = 'Biblioteca';
    api.info().then((info) => { api.reveal(info.outputs); toast('Abrindo a pasta de resultados.'); });
  }
  if (view === 'settings') {
    el.crumb.textContent = 'Ajustes';
    api.info().then((info) => { api.open(info.configPath); toast('Configuração aberta no editor.'); });
  }
}));

el.generate.addEventListener('click', generate);
el.quick.addEventListener('click', () => {
  if (state.running && state.jobId) api.cancelJob(state.jobId);
  else generate();
});
el.cancel.addEventListener('click', async () => { if (state.jobId) await api.cancelJob(state.jobId); });
el.reveal.addEventListener('click', () => { if (state.result) api.reveal(state.result.path); });
el.again.addEventListener('click', resetAll);

applyPreset('unplugged');
if (api) api.info().then((info) => { if (info && info.version) document.title = `REMUSIC ${info.version} — Estúdio`; });
