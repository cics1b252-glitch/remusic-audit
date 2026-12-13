/* Presentation only: no audio, edits, external requests or persistence. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const node = (tag, className, text) => {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = String(text);
    return element;
  };
  const freeze = object => {
    if (object && typeof object === 'object' && !Object.isFrozen(object)) {
      Object.values(object).forEach(freeze);
      Object.freeze(object);
    }
    return object;
  };
  try {
    const data = freeze(JSON.parse($('workspace-data').textContent));
    const score = data.score;
    const state = {first: 1, count: 4, zoom: 1, selected: null};
    const entries = data.tracks.flatMap(track => track.events.map(event => ({track, event})));
    const lookup = new Map(entries.map(entry => [JSON.stringify(entry.event.key), entry]));
    const evidenceNames = {OBSERVED: 'Observado', INFERRED: 'Inferido', UNCERTAIN: 'Incerto'};
    const durationNames = {OBSERVED_NOTATED: 'Observada e notada', NOTATED_FROM_OBSERVED: 'Notação derivada da observação', OBSERVED_UNKNOWN: 'Duração não medida', STRUCTURAL: 'Pausa / estrutura registrada', EXPORT_FILL: 'Preenchimento só para exportação'};
    const evidenceClass = source => ({OBSERVED: 'observed', INFERRED: 'inferred', UNCERTAIN: 'uncertain'}[source.evidence?.evidence_type] || 'unknown');
    const identity = event => JSON.stringify(event.key);
    const pretty = value => JSON.stringify(value, null, 2);
    const fmt = value => Number(value).toLocaleString('pt-BR', {maximumFractionDigits: 4});
    const location = event => {
      const p = event.source.position;
      return `Compasso ${p.bar} · tempo ${fmt(1 + p.divisions / data.divisions_per_quarter)}`;
    };
    const isPoint = event => event.end === null || event.source.is_grace;
    const overlaps = (event, start, end) => isPoint(event)
      ? event.start >= start && event.start < end
      : event.start < end && event.end > start;
    const barsInView = () => data.bars.slice(state.first - 1, state.first - 1 + state.count);

    function select(key, navigate = false, focusInspector = false) {
      const entry = lookup.get(key);
      if (!entry) return;
      state.selected = key;
      const {track, event} = entry;
      const source = event.source;
      if (navigate && !overlaps(event, barsInView()[0].start, barsInView().at(-1).end)) {
        state.first = Math.min(source.position.bar, Math.max(1, data.bars.length - state.count + 1));
        render();
      }
      document.querySelectorAll('.musical-event').forEach(button => {
        const selected = button.dataset.key === key;
        button.classList.toggle('selected', selected);
        button.setAttribute('aria-pressed', String(selected));
      });
      $('selection-empty').hidden = true;
      $('selection-content').hidden = false;
      $('event-title').textContent = `${track.label} · ${event.label}`;
      $('event-location').textContent = location(event);
      const evidence = source.evidence || {};
      const duration = source.duration || {};
      const facts = [
        ['Evidência', evidenceNames[evidence.evidence_type] || evidence.evidence_type || 'Não informada'],
        ['Confiança', evidence.confidence === null || evidence.confidence === undefined ? 'Não quantificada' : fmt(evidence.confidence) + ' (valor registrado)'],
        ['Duração notada', event.end === null ? 'Desconhecida / não afirmada' : `${event.duration_quarters} semínima(s)`],
        ['Base da duração', durationNames[duration.basis] || duration.basis || 'Não informada'],
        ['Duração observada', duration.observed_seconds === null || duration.observed_seconds === undefined ? 'Não informada' : `${fmt(duration.observed_seconds)} s`],
        ['Identificador', source.event_id], ['Parte / voz', `${track.part_id} / ${track.voice_id}`],
      ];
      if (source.articulation) facts.push(['Articulação', source.articulation]);
      if (source.technique) facts.push(['Técnica', source.technique]);
      if (source.time_modification) facts.push(['Tuplet', `${source.time_modification.actual_notes}:${source.time_modification.normal_notes}`]);
      if (source.is_grace) facts.push(['Ornamento', 'Registrado no SCORE; símbolo pontual']);
      const dl = $('event-facts');
      dl.replaceChildren();
      facts.forEach(([term, value]) => dl.append(node('dt', '', term), node('dd', '', value)));
      $('continuity').textContent = [source.tie_stop ? '↤ Continuação de nota ligada.' : '', source.tie_start ? '↦ Ligadura continua no próximo segmento.' : ''].filter(Boolean).join(' ');
      $('uncertainty-note').textContent = [
        event.end === null ? 'O símbolo indica apenas a posição do evento. Sua largura não representa duração sonora.' : 'O comprimento representa a duração notada, não uma nova medição do áudio.',
        evidence.confidence_unquantified_reason || '',
        evidence.evidence_type !== 'OBSERVED' ? 'Esta informação não está confirmada como observação direta.' : '',
        source.rest_reason || '', duration.unknown_reason || '',
        duration.basis === 'EXPORT_FILL' ? 'Preenchimento de exportação; não é duração musical observada.' : '',
      ].filter(Boolean).join(' ');
      $('evidence-text').textContent = pretty({evidence, reference_time: source.reference_time ?? null, duration: source.duration ?? null, duration_proxy: source.duration_proxy ?? null});
      $('event-text').textContent = pretty(source);
      $('part-text').textContent = pretty({part: track.part_source, voice: Object.fromEntries(Object.entries(track.source).filter(([key]) => key !== 'events'))});
      if (focusInspector) {
        $('event-title').tabIndex = -1;
        $('event-title').focus({preventScroll: true});
        $('event-title').scrollIntoView({block: 'nearest', behavior: 'auto'});
      }
    }

    function render() {
      const bars = barsInView();
      const left = bars[0].start, right = bars.at(-1).end;
      const labelWidth = window.innerWidth <= 850 ? 95 : 116;
      const available = Math.max(420, $('timeline-scroll').clientWidth - labelWidth - 1);
      const quarterCount = (right - left) / data.divisions_per_quarter;
      const pxPerDivision = Math.max(available / quarterCount, 56) * state.zoom / data.divisions_per_quarter;
      const width = (right - left) * pxPerDivision;
      const x = absolute => (absolute - left) * pxPerDivision;
      const timeline = node('div', 'timeline');
      timeline.style.width = `${width + labelWidth}px`;
      timeline.dataset.windowStart = left;
      timeline.dataset.windowEnd = right;
      timeline.dataset.scale = pxPerDivision;
      function row(className, title, subtitle, height) {
        const wrapper = node('div', className);
        const label = node('div', 'track-label');
        label.append(node('strong', '', title));
        if (subtitle) label.append(node('small', '', subtitle));
        const canvas = node('div', className === 'ruler-row' ? 'ruler-canvas' : className === 'harmony-row' ? 'harmony-canvas' : 'track-canvas');
        canvas.style.width = `${width}px`;
        canvas.style.height = `${height}px`;
        wrapper.append(label, canvas);
        timeline.append(wrapper);
        return {wrapper, canvas};
      }
      function grids(canvas) {
        bars.forEach(bar => {
          for (let offset = 0; offset < bar.end - bar.start; offset += data.divisions_per_quarter) {
            const line = node('span', `grid-line ${offset === 0 ? 'bar-line' : ''}`);
            line.style.left = `${x(bar.start + offset)}px`;
            canvas.append(line);
          }
        });
      }
      const ruler = row('ruler-row', 'Compasso', 'Tempo musical', 58).canvas;
      grids(ruler);
      bars.forEach(bar => {
        const label = node('span', 'bar-label', String(bar.bar));
        label.style.left = `${x(bar.start) + 7}px`;
        label.append(node('span', 'meter-label', `  ${bar.numerator}/${bar.denominator}`));
        const nominal = bar.numerator * 4 * data.divisions_per_quarter / bar.denominator;
        if (bar.end - bar.start !== nominal) label.append(node('span', 'meter-label', ' · parcial'));
        ruler.append(label);
        for (let offset = 0; offset < bar.end - bar.start; offset += data.divisions_per_quarter) {
          const beat = node('span', 'beat-label', String(1 + offset / data.divisions_per_quarter));
          beat.style.left = `${x(bar.start + offset) + 7}px`;
          ruler.append(beat);
        }
      });
      const harmony = row('harmony-row', 'Harmonia', '', 35).canvas;
      grids(harmony);
      (score.harmonic_map || []).forEach(span => {
        const bar = data.bars[span.start.bar - 1];
        if (!bar) return;
        const start = bar.start + span.start.divisions;
        // Find active spans using exact rational text, not rounded measures.
        const ratio = String(span.duration_divisions).split('/').map(Number);
        const duration = ratio[0] / (ratio[1] || 1);
        if (start >= right || start + duration <= left) return;
        const label = node('span', 'chord-label', `${start < left ? '↤ ' : ''}${span.chord || '?'}${span.evidence?.evidence_type !== 'OBSERVED' ? ' ?' : ''}`);
        label.style.left = `${x(Math.max(start, left)) + 7}px`;
        label.title = pretty(span);
        harmony.append(label);
      });
      const tempos = score.tempo_map.filter(t => {
        const b = data.bars[t.start.bar - 1];
        return b && b.start + t.start.divisions >= left && b.start + t.start.divisions < right;
      });
      $('window-info').textContent = `${fmt(bars[0].bpm)} BPM · régua em semínimas${tempos.length > 1 || tempos.some(t => t.start.divisions > 0) ? ' · mudanças de andamento registradas' : ''}`;
      data.tracks.forEach((track, ti) => {
        const visible = track.events.filter(event => overlaps(event, left, right));
        const laneEnd = new Map();
        const placed = [];
        let height = 86;
        visible.sort((a, b) => a.start - b.start).forEach(event => {
          const point = isPoint(event);
          const start = Math.max(event.start, left);
          const end = point ? event.start : Math.min(event.end, right);
          const renderWidth = point ? 22 : Math.max(2, x(end) - x(start));
          // Resolve overlapping targets vertically; x always remains musical time.
          // Lanes separate events, not pitch: note names identify the height.
          let y = 26;
          while ([...laneEnd.entries()].some(([otherY, lastX]) => Math.abs(otherY - y) < 26 && lastX > x(start))) y += 28;
          laneEnd.set(y, x(start) + Math.max(renderWidth, 14) + 2);
          height = Math.max(height, y + 40);
          placed.push({event, point, start, renderWidth, y});
        });
        const {wrapper, canvas} = row('track-row', track.label, `${track.events.length} eventos · ${visible.length} neste trecho`, height);
        wrapper.classList.add(`track-${ti === 0 ? 'bass' : 'percussion'}`);
        wrapper.dataset.track = JSON.stringify([track.part_id, track.voice_id]);
        grids(canvas);
        placed.forEach(({event, point, start, renderWidth, y}) => {
          const source = event.source;
          const fromLeft = event.start < left;
          const toRight = !point && event.end > right;
          const key = identity(event);
          const button = node('button', `musical-event ${evidenceClass(source)}${point ? ' point' : ''}${source.kind === 'REST' ? ' rest' : ''}${source.is_grace ? ' grace' : ''}${fromLeft || source.tie_stop ? ' continues-left' : ''}${toRight || source.tie_start ? ' continues-right' : ''}`);
          button.type = 'button';
          button.dataset.key = key;
          button.dataset.start = event.start;
          button.dataset.end = event.end === null ? '' : event.end;
          button.dataset.unknownDuration = String(event.end === null);
          button.style.left = `${x(start)}px`;
          button.style.top = `${y}px`;
          button.style.width = `${renderWidth}px`;
          const short = point ? (source.is_grace ? '♪' : '◇') : `${fromLeft || source.tie_stop ? '↤ ' : ''}${source.kind === 'REST' ? '▱ ' : ''}${event.label}${toRight || source.tie_start ? ' ↦' : ''}`;
          button.append(node('span', 'event-symbol', short));
          const description = `${track.label} · ${event.label} · ${location(event)} · ${evidenceNames[source.evidence?.evidence_type] || 'Evidência não informada'} · ${event.end === null ? 'duração desconhecida' : event.duration_quarters + ' semínima(s)'}${source.tie_stop ? ' · continuação ligada' : ''}${source.tie_start ? ' · ligadura continua' : ''}${fromLeft ? ' · começa antes da janela' : ''}${toRight ? ' · termina após a janela' : ''}`;
          button.title = description;
          button.setAttribute('aria-label', description);
          button.setAttribute('aria-pressed', String(state.selected === key));
          button.classList.toggle('selected', state.selected === key);
          button.addEventListener('click', () => select(key));
          canvas.append(button);
        });
      });
      $('timeline').replaceChildren(timeline);
      $('range').textContent = `Compassos ${bars[0].bar}–${bars.at(-1).bar} de ${data.bars.length}`;
      $('go-bar').value = state.first;
      $('previous').disabled = state.first === 1;
      $('next').disabled = bars.at(-1).bar === data.bars.length;
      $('zoom-value').textContent = `${Math.round(state.zoom * 100)}%`;
      $('zoom-out').disabled = state.zoom <= 0.75;
      $('zoom-in').disabled = state.zoom >= 2;
    }

    function navigate(first) {
      if (!Number.isInteger(first) || first < 1 || first > data.bars.length) {
        $('navigation-message').textContent = `Escolha um compasso entre 1 e ${data.bars.length}.`;
        return;
      }
      $('navigation-message').textContent = '';
      state.first = Math.min(first, Math.max(1, data.bars.length - state.count + 1));
      if (state.selected) {
        const selected = lookup.get(state.selected).event;
        const bars = barsInView();
        if (!overlaps(selected, bars[0].start, bars.at(-1).end)) {
          state.selected = null;
          $('selection-empty').hidden = false;
          $('selection-content').hidden = true;
        }
      }
      render();
      $('timeline-scroll').scrollLeft = 0;
    }
    function catalog() {
      const filter = $('catalog-track').value;
      const query = $('catalog-query').value.toLocaleLowerCase('pt-BR');
      const selected = entries.filter(({track, event}) =>
        (filter === 'all' || filter === JSON.stringify([track.part_id, track.voice_id])) &&
        `${track.label} ${event.label} ${event.source.event_id}`.toLocaleLowerCase('pt-BR').includes(query));
      $('catalog-count').textContent = `${selected.length} de ${data.event_count} eventos`;
      const fragment = document.createDocumentFragment();
      selected.forEach(({track, event}) => {
        const button = node('button', 'catalog-event', `${track.label} · ${event.label}`);
        button.type = 'button';
        button.dataset.key = identity(event);
        button.append(node('span', '', `${location(event)} · ${event.source.event_id}`));
        button.addEventListener('click', () => select(identity(event), true, true));
        fragment.append(button);
      });
      $('event-catalog').replaceChildren(fragment);
    }

    $('project-title').textContent = score.score_metadata.title || 'Partitura do projeto';
    $('project-meta').textContent = `${data.bars.length} compassos · ${data.tracks.length} trilhas · tonalidade declarada: ${score.tonality_map?.key || 'não informada'}`;
    $('total-events').textContent = data.event_count;
    $('event-browser-title').textContent = `Consultar todos os ${data.event_count} eventos`;
    $('go-bar').max = data.bars.length;
    $('source-info').textContent = `Fonte: ${data.source_name} · SHA-256: ${data.source_sha256}`;
    $('score-gaps').textContent = (score.score_metadata.known_gaps || []).join('\n');
    $('maps-text').textContent = pretty(Object.fromEntries(Object.entries(score).filter(([key]) => key !== 'parts')));
    data.tracks.forEach(track => {
      const option = node('option', '', track.label);
      option.value = JSON.stringify([track.part_id, track.voice_id]);
      $('catalog-track').append(option);
    });
    $('previous').addEventListener('click', () => navigate(Math.max(1, state.first - state.count)));
    $('next').addEventListener('click', () => navigate(Math.min(data.bars.length, state.first + state.count)));
    $('go').addEventListener('click', () => navigate(Number($('go-bar').value)));
    $('go-bar').addEventListener('keydown', event => {if (event.key === 'Enter') navigate(Number($('go-bar').value));});
    $('bar-count').addEventListener('change', () => {state.count = Number($('bar-count').value); navigate(state.first);});
    $('zoom-out').addEventListener('click', () => {state.zoom = Math.max(0.75, state.zoom - 0.25); render();});
    $('zoom-in').addEventListener('click', () => {state.zoom = Math.min(2, state.zoom + 0.25); render();});
    $('catalog-track').addEventListener('change', catalog);
    $('catalog-query').addEventListener('input', catalog);
    let resizeTimer;
    window.addEventListener('resize', () => {clearTimeout(resizeTimer); resizeTimer = setTimeout(render, 100);});
    catalog();
    render();
  } catch (error) {
    $('app-error').hidden = false;
    $('app-error').textContent = 'Não foi possível apresentar esta partitura: ' + error.message;
  }
})();
