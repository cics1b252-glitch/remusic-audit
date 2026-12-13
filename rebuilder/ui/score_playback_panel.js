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
  if (!ws || !pb) { showError("Dados incompletos."); return; }

  const score = ws.score;
  const tracks = ws.tracks || [];
  const bars = ws.bars || [];
  const dpq = ws.divisions_per_quarter || 480;
  const schedule = pb.schedule || [];
  const totalTicks = pb.total_ticks || 0;
  const tempoBpm = pb.tempo_bpm || 120.0;

  // --- State ---
  let state = "STOPPED"; // STOPPED | PLAYING | PAUSED
  let playhead = 0; // absolute divisions
  let speed = 1.0;
  let rafId = null;
  let lastFrameTime = null;
  let muted = {}; // part_id -> bool
  let soloed = {}; // part_id -> bool

  // Index schedule by tick for fast lookup
  const scheduleByTick = new Map();
  for (const a of schedule) {
    if (!scheduleByTick.has(a.tick)) scheduleByTick.set(a.tick, []);
    scheduleByTick.get(a.tick).push(a);
  }

  // Track last fired tick to avoid off-by-one and double-firing
  let lastFiredTick = -1;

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
  projectTitle.textContent = "SCORE (R4 transporte visual)";
  projectMeta.textContent = totalTicks + " divisões · " + pb.event_count + " eventos · " + tempoBpm.toFixed(2) + " BPM";
  totalEvents.textContent = pb.event_count;
  transportTempo.textContent = tempoBpm.toFixed(2) + " BPM";

  // --- Window/zoom state ---
  let windowStart = 0; // bar index (0-based)
  let windowSize = 4; // bars
  let zoom = 1.0;

  function totalBars() { return bars.length; }

  function renderTimeline() {
    if (!timeline) return;
    timeline.innerHTML = "";
    // Render bar ruler
    const ruler = document.createElement("div");
    ruler.className = "ruler";
    ruler.style.position = "relative";
    ruler.style.height = "20px";
    ruler.style.marginBottom = "4px";
    // Simple: show bar numbers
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

    // Render tracks
    for (const t of tracks) {
      const row = document.createElement("div");
      row.className = "track-row";
      const label = document.createElement("div");
      label.className = "track-label";
      label.textContent = t.label || t.part_id;
      // Mute/solo buttons
      const muteBtn = document.createElement("button");
      muteBtn.textContent = "M";
      muteBtn.style.fontSize = "9px";
      muteBtn.style.marginLeft = "4px";
      muteBtn.style.cursor = "pointer";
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

      // Render events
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
        // Color by source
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
          btn.textContent = "◇ " + btn.textContent;
        }
        eventsDiv.appendChild(btn);
      }

      // Playhead cursor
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
      const row = timeline.querySelector('[data-part="' + t.part_id + '"][data-voice="' + t.voice_id + '"]');
      if (!row) continue;
      const eventsDiv = row;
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
    // Update transport position text
    const barIdx = findBarForTick(playhead);
    transportPosition.textContent = "Compasso " + (barIdx + 1) + " · " + playhead + " div";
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

  // --- Transport logic ---
  function divisionsPerSecond() {
    // BPM -> divisions per second: (BPM/60) * (dpq/4) ... simplified: use tempo
    const beatsPerSec = tempoBpm / 60.0;
    const divsPerBeat = dpq / 4; // quarter note = 4 divisions? No, quarter = dpq divisions
    // Actually: 1 quarter note = dpq divisions. BPM = beats(quarters)/min.
    // divisions/sec = BPM/60 * dpq
    return (tempoBpm / 60.0) * dpq * speed;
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

  function stepFrame(ts) {
    if (state !== "PLAYING") return;
    if (lastFrameTime === null) lastFrameTime = ts;
    const dt = (ts - lastFrameTime) / 1000.0;
    lastFrameTime = ts;
    const dps = divisionsPerSecond();
    const oldPlayhead = playhead;
    playhead += dt * dps;
    if (playhead > totalTicks) playhead = totalTicks;

    // Fire events in (lastFiredTick, floor(playhead)]
    const endTick = Math.floor(playhead);
    for (let t = lastFiredTick + 1; t <= endTick && t < totalTicks; t++) {
      fireEventsAtTick(t);
    }
    lastFiredTick = Math.min(endTick, totalTicks - 1);

    updatePlayhead();

    if (playhead >= totalTicks) {
      state = "STOPPED";
      playhead = 0;
      activeEvents.clear();
      updatePlayhead();
      updateActiveHighlight();
      transportState.textContent = "PARADO";
      if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
      lastFrameTime = null;
      return;
    }

    rafId = requestAnimationFrame(stepFrame);
  }

  function play() {
    if (state === "PLAYING") return; // guard against re-entry
    if (state === "STOPPED") {
      playhead = 0;
      lastFiredTick = -1;
      activeEvents.clear();
      updateActiveHighlight();
    }
    state = "PLAYING";
    transportState.textContent = "REPRODUZINDO";
    lastFrameTime = null;
    rafId = requestAnimationFrame(stepFrame);
  }

  function pause() {
    if (state === "PLAYING") {
      state = "PAUSED";
      transportState.textContent = "PAUSADO";
      if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
      lastFrameTime = null;
    }
  }

  function stop() {
    state = "STOPPED";
    playhead = 0;
    lastFiredTick = -1;
    activeEvents.clear();
    updatePlayhead();
    updateActiveHighlight();
    transportState.textContent = "PARADO";
    if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
    lastFrameTime = null;
  }

  function seekToTick(tick) {
    // Terminate all active (operational termination, not recorded)
    activeEvents.clear();
    // Fire all events up to tick to rebuild active set
    playhead = Math.max(0, Math.min(tick, totalTicks));
    // Rebuild active set by replaying schedule up to playhead
    activeEvents.clear();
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
    updatePlayhead();
    updateActiveHighlight();
    updateActiveHighlight();
  }

  // --- Event listeners ---
  btnPlay.addEventListener("click", play);
  btnPause.addEventListener("click", pause);
  btnStop.addEventListener("click", stop);
  seekGo.addEventListener("click", function () {
    const bar = parseInt(seekBar.value, 10) || 1;
    const idx = Math.max(0, Math.min(bar - 1, bars.length - 1));
    seekToTick(bars[idx].start);
    if (state === "STOPPED") {
      transportState.textContent = "PARADO";
    }
  });
  speedSel.addEventListener("change", function () {
    speed = parseFloat(speedSel.value) || 1.0;
  });

  // Reuse navigation from stage-1 (simplified)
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
