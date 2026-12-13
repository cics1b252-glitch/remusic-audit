const { app, BrowserWindow, ipcMain, dialog, shell } = require('electron');
const path = require('node:path');
const fs = require('node:fs');
const fsp = require('node:fs/promises');
const readline = require('node:readline');
const { spawn } = require('node:child_process');
const { pathToFileURL } = require('node:url');

const APP_DIR = __dirname;
const config = JSON.parse(fs.readFileSync(path.join(APP_DIR, 'config.json'), 'utf8'));
const PROJECT = config.projectRoot;
const OUTPUTS = path.join(PROJECT, 'outputs', 'personal_app', 'desktop');
const IMPORTED = path.join(OUTPUTS, 'imported');
const JOBS = path.join(OUTPUTS, 'jobs');
const USER_DATA = path.join(OUTPUTS, 'userData');
for (const d of [OUTPUTS, IMPORTED, JOBS, USER_DATA]) fs.mkdirSync(d, { recursive: true });

// Nada de perfil/cache em C:
process.env.TEMP = 'D:\\FERRAMENTAS\\Temp';
process.env.TMP = 'D:\\FERRAMENTAS\\Temp';
fs.mkdirSync(process.env.TEMP, { recursive: true });
app.setPath('userData', USER_DATA);
app.setPath('sessionData', path.join(USER_DATA, 'sessionData'));
app.setPath('crashDumps', path.join(USER_DATA, 'crashDumps'));
app.setPath('logs', path.join(USER_DATA, 'logs'));
app.setPath('temp', process.env.TEMP);
app.commandLine.appendSwitch('disk-cache-dir', path.join(USER_DATA, 'cache'));

let win = null;
const running = new Map();
const canceled = new Set();

function send(channel, data) {
  if (win && !win.isDestroyed()) win.webContents.send(channel, data);
}

function lineStream(child, jobId) {
  const emit = (line) => {
    const text = String(line).replace(/\s+$/, '');
    if (!text) return;
    send('job:progress', { jobId, type: 'log', line: text.slice(0, 400) });
  };
  const out = readline.createInterface({ input: child.stdout });
  out.on('line', emit);
  const err = readline.createInterface({ input: child.stderr });
  err.on('line', (l) => emit(l));
}

function killTree(pid) {
  return new Promise((resolve) => {
    const killer = spawn('taskkill', ['/pid', String(pid), '/T', '/F'], { windowsHide: true });
    killer.on('close', resolve);
  });
}

function run(cmd, args, opts = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, {
      cwd: opts.cwd || PROJECT,
      env: { ...process.env, ...(opts.env || {}) },
      windowsHide: true,
    });
    let out = '';
    let err = '';
    child.stdout.on('data', (d) => (out += d.toString()));
    child.stderr.on('data', (d) => (err += d.toString()));
    child.on('error', reject);
    child.on('close', (code) => resolve({ code, out, err, child }));
  });
}

async function probe(file) {
  const { code, out } = await run(config.ffprobe, [
    '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', file,
  ]);
  if (code !== 0) return { duration: null };
  try {
    const j = JSON.parse(out);
    return { duration: Number(j.format?.duration || 0) };
  } catch {
    return { duration: null };
  }
}

async function importAudio(source) {
  const base = path.basename(source, path.extname(source)).replace(/[^\w\-]+/g, '_').slice(0, 60) || 'audio';
  const stamp = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
  const dest = path.join(IMPORTED, `${stamp}_${base}.wav`);
  const { code, err } = await run(config.ffmpeg, [
    '-y', '-hide_banner', '-loglevel', 'error', '-i', source,
    '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', dest,
  ]);
  if (code !== 0 || !fs.existsSync(dest)) throw new Error(err || 'Falha ao importar o áudio.');
  const info = await probe(dest);
  return { path: dest, name: path.basename(source), duration: info.duration };
}

function createWindow() {
  win = new BrowserWindow({
    width: 1280,
    height: 840,
    minWidth: 1080,
    minHeight: 720,
    backgroundColor: '#06090e',
    show: false,
    titleBarStyle: 'hidden',
    titleBarOverlay: { color: '#06090e', symbolColor: '#9fb3c8', height: 40 },
    icon: path.join(APP_DIR, 'assets', 'icon.ico'),
    webPreferences: {
      preload: path.join(APP_DIR, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      webSecurity: false,
    },
  });
  win.loadFile(path.join(APP_DIR, 'renderer', 'index.html'));
  win.once('ready-to-show', () => win.show());
}

app.whenReady().then(() => {
  createWindow();
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  for (const [id, job] of running) killTree(job.pid);
  if (process.platform !== 'darwin') app.quit();
});

ipcMain.handle('app:info', () => ({
  projectRoot: PROJECT,
  outputs: OUTPUTS,
  configPath: path.join(APP_DIR, 'config.json'),
  model: 'ACE-Step 1.5 Turbo',
  version: app.getVersion(),
}));

ipcMain.handle('audio:pick', async () => {
  const res = await dialog.showOpenDialog(win, {
    title: 'Escolha uma música',
    properties: ['openFile'],
    filters: [{ name: 'Áudio', extensions: ['mp3', 'm4a', 'wav', 'flac', 'ogg'] }],
  });
  if (res.canceled || !res.filePaths.length) return null;
  return res.filePaths[0];
});

ipcMain.handle('audio:import', async (_e, source) => {
  if (!source || !fs.existsSync(source)) throw new Error('Arquivo não encontrado.');
  return importAudio(source);
});

ipcMain.handle('audio:detect', async (_e, file) => {
  try {
    const { code, out } = await run(config.analysisPython, [path.join(APP_DIR, 'backend', 'detect.py'), file], {
      cwd: APP_DIR,
      env: {
        NUMBA_CACHE_DIR: 'D:\\FERRAMENTAS\\numba-cache-desktop',
        TEMP: 'D:\\FERRAMENTAS\\Temp',
        TMP: 'D:\\FERRAMENTAS\\Temp',
      },
    });
    if (code !== 0) return { bpm: null, key: null };
    const line = out.trim().split(/\r?\n/).filter(Boolean).pop();
    return JSON.parse(line);
  } catch {
    return { bpm: null, key: null };
  }
});

ipcMain.handle('job:start', async (_e, payload) => {
  const jobId = `${Date.now()}_${payload.mode}`;
  const jobRoot = path.join(JOBS, jobId);
  fs.mkdirSync(jobRoot, { recursive: true });
  const outDir = path.join(jobRoot, 'out');
  send('job:progress', { jobId, type: 'start', mode: payload.mode });

  if (payload.mode === 'playback') {
    const args = ['-m', 'demucs', '--two-stems=vocals', '-n', 'htdemucs', '-o', outDir, payload.audioPath];
    const child = spawn(config.demucsPython, args, {
      cwd: PROJECT,
      windowsHide: true,
      env: {
        ...process.env,
        TORCH_HOME: 'D:\\FERRAMENTAS\\torch-cache',
        HF_HOME: 'D:\\FERRAMENTAS\\hf-cache',
        TEMP: 'D:\\FERRAMENTAS\\Temp',
        TMP: 'D:\\FERRAMENTAS\\Temp',
      },
    });
    running.set(jobId, { pid: child.pid, child });
    lineStream(child, jobId);
    child.on('close', async (code) => {
      running.delete(jobId);
      if (canceled.has(jobId)) { canceled.delete(jobId); return; }
      if (code !== 0) {
        send('job:progress', { jobId, type: 'error', message: 'Demucs falhou. Veja o log.' });
        return;
      }
      const found = [];
      const walk = (dir) => {
        for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
          const p = path.join(dir, e.name);
          if (e.isDirectory()) walk(p);
          else if (e.name === 'no_vocals.wav') found.push(p);
        }
      };
      walk(outDir);
      if (!found.length) {
        send('job:progress', { jobId, type: 'error', message: 'Instrumental não encontrado.' });
        return;
      }
      const inst = path.join(outDir, 'instrumental.wav');
      const c = await run(config.ffmpeg, ['-y', '-hide_banner', '-loglevel', 'error', '-i', found[0], '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', inst]);
      if (c.code !== 0) {
        send('job:progress', { jobId, type: 'error', message: 'Falha ao preparar o WAV.' });
        return;
      }
      send('job:progress', {
        jobId, type: 'done',
        result: { audio: pathToFileURL(inst).href, path: inst, folder: outDir, kind: 'playback' },
      });
    });
    return { jobId };
  }

  // Cover ACE-Step
  const request = {
    task: 'cover',
    caption: payload.caption,
    instruments: payload.instruments,
    duration: Number(payload.duration) || 45,
    seed: 20261114,
    bpm: Math.round(Number(payload.bpm) || 116),
    keyscale: payload.key || '',
    timesignature: '4',
    instrumental: true,
    lyrics: '',
    vocal_language: 'unknown',
    source: payload.audioPath,
    start: 0,
    strength: Number(payload.strength) || 0.35,
    inference_steps: 8,
    shift: 1.0,
    normalization_db: -1.0,
    infer_method: 'ode',
    model: 'acestep-v15-turbo',
  };
  const reqPath = path.join(jobRoot, 'request.json');
  fs.writeFileSync(reqPath, JSON.stringify(request, null, 2));

  const child = spawn(config.pythonEmbedded, ['-B', config.runner, reqPath, '--out', outDir], {
    cwd: PROJECT,
    windowsHide: true,
    env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' },
  });
  running.set(jobId, { pid: child.pid, child });
  lineStream(child, jobId);
  child.on('close', async (code) => {
    running.delete(jobId);
    if (canceled.has(jobId)) { canceled.delete(jobId); return; }
    const resultPath = path.join(outDir, 'result.json');
    if (code !== 0 || !fs.existsSync(resultPath)) {
      send('job:progress', { jobId, type: 'error', message: 'Geração falhou. Veja o log.' });
      return;
    }
    try {
      const result = JSON.parse(fs.readFileSync(resultPath, 'utf8'));
      const out = result.outputs?.[0];
      if (!out) throw new Error('Sem saída');
      const audio = out.playback_path || out.path;
      send('job:progress', {
        jobId, type: 'done',
        result: { audio: pathToFileURL(audio).href, path: audio, folder: outDir, kind: 'cover' },
      });
    } catch (e) {
      send('job:progress', { jobId, type: 'error', message: String(e.message || e) });
    }
  });
  return { jobId };
});

ipcMain.handle('job:cancel', async (_e, jobId) => {
  const job = running.get(jobId);
  if (!job) return false;
  canceled.add(jobId);
  await killTree(job.pid);
  running.delete(jobId);
  send('job:progress', { jobId, type: 'cancelled' });
  return true;
});

ipcMain.handle('shell:reveal', (_e, p) => {
  if (p && fs.existsSync(p)) shell.showItemInFolder(p);
});

ipcMain.handle('shell:open', (_e, p) => shell.openPath(p));
