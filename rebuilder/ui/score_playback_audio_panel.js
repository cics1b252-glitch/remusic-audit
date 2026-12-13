(function () {
  "use strict";

  const root = document;
  const dataEl = root.getElementById("workspace-data");
  if (!dataEl) { showError("Dados não encontrados."); return; }

  let combined;
  try { combined = JSON.parse(dataEl.textContent); }
  catch (e) { showError("JSON inválido: " + e.message); return; }

  const ws = combined.workspace;
  const pb = combined.playback;
  const audioInfo = combined.audio || {};
  if (!ws || !pb) { showError("Dados incompletos."); return; }

  const score = ws.score;
  const tracks = ws.tracks || [];
  const bars = ws.bars || [];
  const dpq = ws.divisions_per_quarter || 480;
  const schedule = pb.schedule || [];
  const totalTicks = pb.total_ticks || 0;
  const tempoBpm = pb.tempo_bpm || 120.0;
  const audioDuration = audioInfo.duration || 0;

  // --- State ---
  let state = "STOPPED";
  let playhead = 0;
  let speed = 1.0;
  let rafId = null;
  let lastFrameTime = null;
  let lastFiredTick = -1;
  let muted = {};
  let soloed = {};
  let currentSource = "combined";
  let audioEnabled = true;

  const activeEvents = new Set();

  // Schedule index
  const scheduleByTick = new Map();
  for (const a of schedule) {
    if (!scheduleByTick.has(a.tick)) scheduleByTick.set(a.tick, []);
    scheduleByTick.get(a.tick).push(a);
  }

  // Audio elements
  const audioBass = root.getElementById("audio-bass");
  const audioDrums = root.getElementById("audio-drums");
  const audioCombined = root.getElementById("audio-combined");

  // Set src from data URLs
  if (audioInfo.bass) audioBass.src = audioInfo.bass;
  if (audioInfo.drums) audioDrums.src = audioInfo.drums;
  if (audioInfo.combined) audioCombined.src = audioInfo.combined;

  function currentAudio() {
    if (currentSource === "bass") return audioBass;
    if (currentSource === "drums") return audioDrums;
    return audioCombined;
  }

  // --- DOM refs ---
  const timeline = root.getElementById("timeline");
  const timelineScroll = root.getElementById("timeline-scroll");
  const transportState = root.getElementById("transport-state");
  const transportPosition = root.getElementById("transport-position");
  const transportTempo = root.getElementById("transport-tempo");
  const btnPlay = root.getElementById("btn-play");
  const btnPause = root.getElementById("btn-pause");
  const btnStop = root.getElementById("btn-stop");
  const seekBar = root.getElementById("seek-bar");
  const seekGo = root.getElementById("seek-go");
  const speedSel = root.getElementById("speed");
  const sourceSelect = root.getElementById("source-select");
  const projectTitle = root.getElementById("project-title");
  const projectMeta = root.getElementById("project-meta");
  const totalEvents = root.getElementById("total-events");
  const rangeEl = root.getElementById("range");
  const windowInfo = root.getElementById("window-info");
  const prevBtn = root.getElementById("previous");
  const nextBtn = root.getElementById("next");
  const goBar = root.getElementById("go-bar");
  const goBtn = root.getElementById("go");
  const barCountSel = root.getElementById("bar-count");
  const zoomOut = root.getElementById("zoom-out");
  const zoomIn = root.getElementById("zoom-in");
  const zoomValue = root.getElementById("zoom-value");

  // --- Init ---
  projectTitle.textContent = "SCORE (R5-B áudio experimental)";
  projectMeta.textContent = totalTicks + " divisões · " + pb.event_count + " eventos · " + tempoBpm.toFixed(2) + " BPM · áudio: " + audioDuration.toFixed(2) + "s (4 compassos)";
  totalEvents.textContent = pb.event_count;
  transportTempo.textContent = tempoBpm.toFixed(2) + " BPM";

  let windowStart = 0;
  let windowSize = 4;
  let zoom = 1.0;

  function totalBars() { return bars.length; }

  // --- Time mapping: audio seconds <-> musical divisions ---
  function ticksPerSecond() {
    // Tempo-based: audio is a preview of the first N bars, but the
    // playhead must advance at the correct musical speed.
    return (tempoBpm / 60.0) * dpq;
  }

  function tickToTime(tick) {
    return tick / ticksPerSecond();
  }

  function timeToTick(time) {
    return time * ticksPerSecond();
  }

  // --- Rendering (same as R4) ---
  function renderTimeline() {
    if (!timeline) return;
    timeline.innerHTML = "";
    const ruler = document.createElement("div");
    ruler.className = "ruler";
    ruler.style.position = "relative";
    ruler.style.height = "20px";
    ruler.style.marginBottom = "4px";
    for (let i = 0; i < bars.length; i++) {
      const b = bars[i];
      const span = document.createElement("span");
      span.textContent = "C" + (i + 1);
      span.style.position = "absolute";
      span.style.left = (b.start / totalTicks * 100 * zoom) + "%";
      span.style.fontSize = "10px";
      span.style.color = "var(--muted)";
      ruler.appendChild(span);
    }
    timeline.appendChild(ruler);

    for (const t of tracks) {
      const row = document.createElement("div");
      row.className = "track-row";
      const label = document.createElement("div");
      label.className = "track-label";
      label.textContent = t.label || t.part_id;
      const muteBtn = document.createElement("button");
      muteBtn.textContent = "M";
      muteBtn.style.fontSize = "9px";
      muteBtn.style.marginLeft = "4px";
      muteBtn.style.cursor = "pointer";
      muteBtn.style.background = muted[t.part_id] ? "var(--bad)" : "var(--bg)";
      muteBtn.addEventListener("click", function () {
        muted[t.part_id] = !muted[t.part_id];
        muteBtn.style.background = muted[t.part_id] ? "var(--bad)" : "var(--bg)";
        updateTrackVisibility();
      });
      const soloBtn = document.createElement("button");
      soloBtn.textContent = "S";
      soloBtn.style.fontSize = "9px";
      soloBtn.style.marginLeft = "2px";
      soloBtn.style.cursor = "pointer";
      soloBtn.style.background = soloed[t.part_id] ? "var(--warn)" : "var(--bg)";
      soloBtn.addEventListener("click", function () {
        soloed[t.part_id] = !soloed[t.part_id];
        soloBtn.style.background = soloed[t.part_id] ? "var(--warn)" : "var(--bg)";
        updateTrackVisibility();
      });
      label.appendChild(muteBtn);
      label.appendChild(soloBtn);
      row.appendChild(label);

      const eventsDiv = document.createElement("div");
      eventsDiv.className = "track-events";
      eventsDiv.dataset.part = t.part_id;
      eventsDiv.dataset.voice = t.voice_id;

      const evs = t.events || [];
      for (const ev of evs) {
        const btn = document.createElement("button");
        btn.className = "event-btn";
        btn.textContent = ev.label || ev.key;
        btn.dataset.key = ev.key;
        const startPct = totalTicks > 0 ? (ev.start / totalTicks * 100) : 0;
        const dur = (ev.end !== null && ev.end !== undefined) ? (ev.end - ev.start) : 0;
        const widthPct = totalTicks > 0 ? (dur / totalTicks * 100) : 0.5;
        btn.style.left = startPct + "%";
        btn.style.width = Math.max(widthPct, 0.3) + "%";
        const src = ev.source || {};
        const basis = (src.duration || {}).basis || "";
        if (basis === "OBSERVED" || basis === "NOTATED_FROM_OBSERVED") {
          btn.style.background = "var(--ok)";
        } else if (basis === "STRUCTURAL") {
          btn.style.background = "var(--warn)";
        } else {
          btn.style.background = "var(--muted)";
        }
        if (ev.end === null || ev.end === undefined) {
          btn.textContent = "\u25C7 " + btn.textContent;
        }
        eventsDiv.appendChild(btn);
      }

      const playhead = document.createElement("div");
      playhead.className = "playhead";
      playhead.id = "playhead-" + t.part_id + "-" + t.voice_id;
      playhead.style.left = "0%";
      eventsDiv.appendChild(playhead);

      row.appendChild(eventsDiv);
      timeline.appendChild(row);
    }

    updateTrackVisibility();
    updatePlayhead();
  }

  function updateTrackVisibility() {
    const anySolo = Object.values(soloed).some(v => v);
    for (const t of tracks) {
      const eventsDiv = timeline.querySelector('[data-part="' + t.part_id + '"][data-voice="' + t.voice_id + '"]');
      if (!eventsDiv) continue;
      let visible = true;
      if (anySolo) {
        visible = !!soloed[t.part_id];
      } else if (muted[t.part_id]) {
        visible = false;
      }
      eventsDiv.style.opacity = visible ? "1" : "0.2";
    }
  }

  function updatePlayhead() {
    const pct = totalTicks > 0 ? (playhead / totalTicks * 100) : 0;
    const playheads = timeline.querySelectorAll(".playhead");
    playheads.forEach(function (ph) { ph.style.left = pct + "%"; });
    const barIdx = findBarForTick(playhead);
    transportPosition.textContent = "Compasso " + (barIdx + 1) + " \u00B7 " + Math.round(playhead) + " div";
  }

  function findBarForTick(tick) {
    for (let i = bars.length - 1; i >= 0; i--) {
      if (tick >= bars[i].start) return i;
    }
    return 0;
  }

  function showError(msg) {
    const el = root.getElementById("app-error");
    if (el) { el.textContent = msg; el.hidden = false; }
  }

  function fireEventsAtTick(tick) {
    const actions = scheduleByTick.get(tick);
    if (!actions) return;
    for (const a of actions) {
      const key = (a.event_key || []).join("|");
      if (a.action === "note_on") {
        if (a.kind === "NOTE" || a.kind === "PERCUSSION") {
          activeEvents.add(key);
        }
      } else {
        activeEvents.delete(key);
      }
    }
    updateActiveHighlight();
  }

  function updateActiveHighlight() {
    const btns = timeline.querySelectorAll(".event-btn");
    btns.forEach(function (btn) {
      const key = btn.dataset.key;
      if (activeEvents.has(key)) {
        btn.classList.add("active");
      } else {
        btn.classList.remove("active");
      }
    });
  }

  // --- Transport (audio-synced) ---
  function play() {
    if (state === "PLAYING") return;
    const aud = currentAudio();
    if (state === "STOPPED") {
      playhead = 0;
      lastFiredTick = -1;
      activeEvents.clear();
      updateActiveHighlight();
      aud.currentTime = 0;
    }
    // Sync audio position to playhead
    aud.currentTime = tickToTime(playhead);
    aud.playbackRate = speed;
    state = "PLAYING";
    transportState.textContent = "REPRODUZINDO";
    aud.play().catch(function (e) { showError("Áudio: " + e.message); });
    lastFrameTime = null;
    rafId = requestAnimationFrame(stepFrame);
  }

  function pause() {
    if (state !== "PLAYING") return;
    state = "PAUSED";
    transportState.textContent = "PAUSADO";
    const aud = currentAudio();
    aud.pause();
    if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
    lastFrameTime = null;
  }

  function stop() {
    state = "STOPPED";
    playhead = 0;
    lastFiredTick = -1;
    activeEvents.clear();
    updatePlayhead();
    updateActiveHighlight();
    transportState.textContent = "PARADO";
    const aud = currentAudio();
    aud.pause();
    aud.currentTime = 0;
    if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
    lastFrameTime = null;
  }

  function stepFrame(ts) {
    if (state !== "PLAYING") return;
    const aud = currentAudio();

    // Sync playhead to audio time (audio is the clock)
    if (!aud.paused && audioDuration > 0) {
      playhead = timeToTick(aud.currentTime);
      if (playhead > totalTicks) playhead = totalTicks;
    }

    // Fire events up to current playhead
    const endTick = Math.floor(playhead);
    for (let t = lastFiredTick + 1; t <= endTick && t < totalTicks; t++) {
      fireEventsAtTick(t);
    }
    lastFiredTick = Math.min(endTick, totalTicks - 1);

    updatePlayhead();

    // End of track
    if (aud.ended || playhead >= totalTicks) {
      state = "STOPPED";
      playhead = 0;
      lastFiredTick = -1;
      activeEvents.clear();
      updatePlayhead();
      updateActiveHighlight();
      transportState.textContent = "PARADO";
      aud.pause();
      aud.currentTime = 0;
      if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
      lastFrameTime = null;
      return;
    }

    rafId = requestAnimationFrame(stepFrame);
  }

  function seekToTick(tick) {
    const aud = currentAudio();
    const wasPlaying = state === "PLAYING";
    if (wasPlaying) {
      aud.pause();
      if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
    }

    playhead = Math.max(0, Math.min(tick, totalTicks));
    lastFiredTick = -1;
    activeEvents.clear();

    // Rebuild active set
    for (let t = 0; t < playhead && t < totalTicks; t++) {
      const actions = scheduleByTick.get(t);
      if (!actions) continue;
      for (const a of actions) {
        const key = (a.event_key || []).join("|");
        if (a.action === "note_on") {
          if (a.kind === "NOTE" || a.kind === "PERCUSSION") activeEvents.add(key);
        } else {
          activeEvents.delete(key);
        }
      }
    }
    lastFiredTick = Math.floor(playhead) - 1;
    if (lastFiredTick < -1) lastFiredTick = -1;

    // Sync audio
    aud.currentTime = tickToTime(playhead);
    aud.playbackRate = speed;

    updatePlayhead();
    updateActiveHighlight();

    if (wasPlaying) {
      state = "PLAYING";
      transportState.textContent = "REPRODUZINDO";
      aud.play().catch(function (e) { showError("Áudio: " + e.message); });
      rafId = requestAnimationFrame(stepFrame);
    }
  }

  // --- Event listeners ---
  btnPlay.addEventListener("click", play);
  btnPause.addEventListener("click", pause);
  btnStop.addEventListener("click", stop);

  seekGo.addEventListener("click", function () {
    const bar = parseInt(seekBar.value, 10) || 1;
    const idx = Math.max(0, Math.min(bar - 1, bars.length - 1));
    seekToTick(bars[idx].start);
  });

  speedSel.addEventListener("change", function () {
    speed = parseFloat(speedSel.value) || 1.0;
    const aud = currentAudio();
    aud.playbackRate = speed;
  });

  sourceSelect.addEventListener("change", function () {
    // Stop current, switch source, seek to same position
    const pos = playhead;
    const aud = currentAudio();
    aud.pause();
    if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
    currentSource = sourceSelect.value;
    const newAud = currentAudio();
    newAud.currentTime = tickToTime(pos);
    newAud.playbackRate = speed;
    if (state === "PLAYING") {
      newAud.play().catch(function (e) { showError("Áudio: " + e.message); });
      rafId = requestAnimationFrame(stepFrame);
    }
  });

  prevBtn.addEventListener("click", function () { /* placeholder */ });
  nextBtn.addEventListener("click", function () { /* placeholder */ });
  goBtn.addEventListener("click", function () {
    const bar = parseInt(goBar.value, 10) || 1;
    const idx = Math.max(0, Math.min(bar - 1, bars.length - 1));
    timelineScroll.scrollLeft = 0;
  });
  zoomOut.addEventListener("click", function () { zoom = Math.max(0.5, zoom - 0.25); zoomValue.textContent = Math.round(zoom * 100) + "%"; renderTimeline(); });
  zoomIn.addEventListener("click", function () { zoom = Math.min(3, zoom + 0.25); zoomValue.textContent = Math.round(zoom * 100) + "%"; renderTimeline(); });

  // --- Initial render ---
  renderTimeline();
  updatePlayhead();
  transportState.textContent = "PARADO";
})();
