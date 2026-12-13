const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('remusic', {
  pickAudio: () => ipcRenderer.invoke('audio:pick'),
  pathForFile: (file) => webUtils.getPathForFile(file),
  importAudio: (p) => ipcRenderer.invoke('audio:import', p),
  detect: (p) => ipcRenderer.invoke('audio:detect', p),
  startJob: (payload) => ipcRenderer.invoke('job:start', payload),
  cancelJob: (id) => ipcRenderer.invoke('job:cancel', id),
  onProgress: (cb) => {
    ipcRenderer.on('job:progress', (_e, data) => cb(data));
  },
  reveal: (p) => ipcRenderer.invoke('shell:reveal', p),
  open: (p) => ipcRenderer.invoke('shell:open', p),
  info: () => ipcRenderer.invoke('app:info'),
});
