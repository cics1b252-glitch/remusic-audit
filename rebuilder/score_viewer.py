"""Offline, read-only SCORE-0.1 viewer. No audio, inference or SCORE writes.

Harmonix-inspired staff layout, implemented against the existing SCORE JSON.
The complete input is retained as escaped text: notation is a projection,
never a replacement for evidence, unknown durations or unsupported symbols.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import textwrap
from fractions import Fraction
from pathlib import Path


def esc(value):
    return html.escape(str(value), quote=True)


def details(label, value):
    return '<details><summary>' + esc(label) + '</summary><pre>' + esc(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)) + '</pre></details>'


def geometry(score):
    """Use written divisions, including pickup and partial final measure."""
    if score.get('schema_version') != 'SCORE-0.1':
        raise ValueError('Somente SCORE-0.1 é suportado.')
    dpq = score['musical_time']['divisions_per_quarter']
    if not isinstance(dpq, int) or dpq <= 0:
        raise ValueError('divisions_per_quarter inválido')
    bars = score['score_metadata']['excerpt']['bars']
    if not isinstance(bars, int) or not 1 <= bars <= 1000:
        raise ValueError('Quantidade de compassos inválida (1–1000).')
    meters = sorted(score['meter_map'], key=lambda x: (
        x['start']['bar'], x['start']['divisions']))
    if not meters or (meters[0]['start']['bar'], meters[0]['start']['divisions']) != (1, 0):
        raise ValueError('Compasso inicial ausente.')
    if any(m['start']['divisions'] != 0 for m in meters):
        raise ValueError('Mudança de fórmula dentro do compasso não suportada pelo visualizador.')
    result = []
    for bar in range(1, bars + 1):
        meter = [m for m in meters if m['start']['bar'] <= bar][-1]
        n, d = meter['numerator'], meter['denominator']
        if not isinstance(n, int) or not isinstance(d, int) or n <= 0 or d <= 0:
            raise ValueError('Fórmula de compasso inválida.')
        length = Fraction(n * 4 * dpq, d)
        pickup = score.get('pickup', {}).get('pickup_divisions', 0)
        final = score['score_metadata']['excerpt'].get('declared_final_measure_divisions')
        if bar == 1 and pickup:
            length = Fraction(pickup)
        if bar == bars and final:
            length = Fraction(final)
        if length <= 0:
            raise ValueError('Comprimento de compasso inválido.')
        result.append((length, n, d))
    return dpq, result


def rhythm(duration, dpq):
    """Return written glyph parameters; never use export fills as duration."""
    written = (duration or {}).get('notated_divisions')
    if written is None or (duration or {}).get('basis') in ('OBSERVED_UNKNOWN', 'EXPORT_FILL'):
        return None
    q = Fraction(written, dpq)
    for base, name, flags in [(8, 'breve', 0), (4, 'semibreve', 0),
                               (2, 'mínima', 0), (1, 'semínima', 0),
                               (Fraction(1, 2), 'colcheia', 1),
                               (Fraction(1, 4), 'semicolcheia', 2),
                               (Fraction(1, 8), 'fusa', 3)]:
        for dots, factor in [(0, 1), (1, Fraction(3, 2)), (2, Fraction(7, 4))]:
            if q == base * factor:
                return name, base, flags, dots
    return ('duração racional', None, 0, 0)


def pitch_y(event, clef):
    pitch = event.get('pitch') or {}
    step = pitch.get('step') or event.get('display_step')
    octave = pitch.get('octave', event.get('display_octave'))
    if step not in ('C', 'D', 'E', 'F', 'G', 'A', 'B') or octave is None:
        return None
    # y=100 is the bottom staff line: G2 for bass, E4 for treble.
    bottom = 2 * 7 + 4 if clef == 'bass' else 4 * 7 + 2
    return 100 - (int(octave) * 7 + 'CDEFGAB'.index(step) - bottom) * 5


def event_label(event):
    pitch = event.get('pitch')
    if pitch:
        alter = pitch.get('alter', 0)
        accidental = '#' * max(0, alter) + 'b' * max(0, -alter)
        return f"{pitch['step']}{accidental}{pitch['octave']}"
    if event['kind'] == 'REST':
        return 'pausa'
    return event.get('percussion_role', event['kind'])


def staff(events, length, dpq, clef, bar, meter):
    # Width grows for dense onsets; the SVG remains horizontally scrollable.
    offsets = sorted({e['position']['divisions'] for e in events})
    width = max(560, 110 + 75 * len(offsets), 110 + float(length / dpq) * 110)
    if len(offsets) > 1:
        gap = min(b-a for a, b in zip(offsets, offsets[1:]))
        width = max(width, 110 + float(length / gap) * 90)
    def x_at(offset):
        return 65 + float(Fraction(offset) / length) * (width - 110)
    ys = [pitch_y(e, clef) for e in events if e['kind'] in ('NOTE', 'PERCUSSION')]
    ys = [y for y in ys if y is not None]
    top = min([0] + [y - 50 for y in ys])
    label_start = max([180] + [y + 45 for y in ys])
    max_lanes = max([1] + [sum(e['position']['divisions'] == offset for e in events) for offset in offsets])
    bottom = label_start + max_lanes * 80
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Compasso {bar}, {esc(clef)}" '
           f'width="{width:g}" height="{bottom-top:g}" viewBox="0 {top:g} {width:g} {bottom-top:g}">']
    for y in range(60, 101, 10):
        svg.append(f'<path d="M40 {y} H{width-25:g}" class="staff"/>')
    svg.append(f'<text x="8" y="90" font-size="30">{ {"bass": "𝄢", "treble": "𝄞", "percussion": "Ⅱ"}[clef]}</text>')
    svg.append(f'<path d="M{width-25:g} 60 V100" class="staff"/>')
    for offset in range(0, int(length), dpq):
        x = x_at(offset)
        svg.append(f'<path d="M{x:g} 40 V130" class="grid"/><text x="{x:g}" y="155" class="beat">{esc(Fraction(offset, dpq)+1)}</text>')
    for index, event in enumerate(events):
        x = x_at(event['position']['divisions'])
        label = event_label(event)
        evidence = event.get('evidence', {}).get('evidence_type', 'UNKNOWN')
        duration = event.get('duration') or {}
        r = rhythm(duration, dpq)
        # Tuplets retain their exact duration and display a ratio, no false flag.
        modification = event.get('time_modification')
        if modification and duration.get('notated_divisions') is not None and r is not None:
            r = ('tuplet', None, 0, 0)
        title = f"{event['event_id']} · {label} · {evidence} · divisão {event['position']['divisions']}"
        svg.append(f'<g class="event {esc(evidence)}" data-event-id="{esc(event["event_id"])}"><title>{esc(title)}</title>')
        y = pitch_y(event, clef)
        if event['kind'] == 'REST':
            svg.append(f'<text x="{x:g}" y="88" text-anchor="middle" font-size="20">𝄽</text>')
        elif y is not None and event['kind'] in ('NOTE', 'PERCUSSION'):
            for ledger in range(50, int(y)-1, -10) if y < 60 else range(110, int(y)+1, 10):
                svg.append(f'<path d="M{x-12:g} {ledger} h24" class="ledger"/>')
            if event['kind'] == 'PERCUSSION' or r is None:
                # An x marks an attack with unknown duration, not a quarter note.
                svg.append(f'<path d="M{x-5:g} {y-5:g} l10 10 m-10 0 l10 -10" class="symbol"/>')
            else:
                hollow = r[1] is not None and r[1] >= 2
                svg.append(f'<ellipse cx="{x:g}" cy="{y:g}" rx="6" ry="4" transform="rotate(-18 {x:g} {y:g})" class="head {"hollow" if hollow else ""}"/>')
                if r[1] is not None and r[1] < 4:
                    svg.append(f'<path d="M{x+5:g} {y:g} v-30" class="symbol"/>')
                    for flag in range(r[2]):
                        svg.append(f'<path d="M{x+5:g} {y-30+flag*6:g} q15 5 7 15" class="symbol"/>')
                for dot in range(r[3]):
                    svg.append(f'<circle cx="{x+12+dot*6:g}" cy="{y-2:g}" r="2"/>')
            alter = (event.get('pitch') or {}).get('alter', 0)
            accidental = {0: '♮', 1: '♯', -1: '♭', 2: '𝄪', -2: '𝄫'}.get(alter, str(alter))
            if event['kind'] == 'NOTE':
                svg.append(f'<text x="{x-23:g}" y="{y+4:g}" font-size="15">{esc(accidental)}</text>')
            if event.get('tie_start'):
                svg.append(f'<path d="M{x+8:g} {y+10:g} q14 12 28 0" class="symbol"/>')
            if event.get('tie_stop'):
                svg.append(f'<path d="M{x-36:g} {y+10:g} q14 12 28 0" class="symbol"/>')
        else:
            svg.append(f'<text x="{x:g}" y="85" text-anchor="middle">?</text>')
        # Multiple simultaneous events get separate text rows (no hidden IDs).
        lane = sum(e['position']['divisions'] == event['position']['divisions'] for e in events[:index])
        annotation_y = label_start + lane * 80
        text = label + (' · duração ?' if r is None else ' · ' + str(Fraction(duration['notated_divisions'], dpq)) + ' semín.')
        if duration.get('basis') == 'EXPORT_FILL':
            text += ' · somente preenchimento'
        if modification:
            text += f" · {modification['actual_notes']}:{modification['normal_notes']}"
        if event.get('is_grace'):
            text += ' · ornamento'
        lines = textwrap.wrap(text, width=14)
        if len(lines) > 4:
            lines = lines[:3] + ['… ver detalhes']
        spans = ''.join(f'<tspan x="{x-15:g}" dy="{0 if i == 0 else 14}">{esc(line)}</tspan>' for i, line in enumerate(lines))
        svg.append(f'<text x="{x-15:g}" y="{annotation_y:g}" class="event-label">{spans}</text></g>')
    return ''.join(svg) + '</svg>'


CSS = '''
:root{color-scheme:dark;font:15px system-ui,sans-serif;background:#0d1220;color:#e5eaf5}
*{box-sizing:border-box}body{max-width:1480px;margin:auto;padding:28px;overflow-wrap:anywhere}h1{font-size:27px}h2{color:#c4b5fd}
a{color:#a5c9ff}header,.part,.maps{padding:20px;background:#151e30;border:1px solid #34415b;border-radius:14px;margin-bottom:20px}
.notice{color:#cbd5e1;line-height:1.7}.voice{border-top:1px solid #34415b;margin-top:20px}
.bar{background:#fff;color:#111827;padding:14px;margin:12px 0;border-radius:8px}
.scroll{overflow-x:auto}svg{display:block}.staff,.ledger{fill:none;stroke:#667085;stroke-width:1}
.grid{stroke:#d9dfea;stroke-dasharray:2 5}.symbol{stroke:currentColor;stroke-width:1.5;fill:none}
.head{fill:currentColor;stroke:currentColor}.hollow{fill:white}.beat{font:11px system-ui;fill:#667085}
.event-label{font:10px system-ui}.OBSERVED{color:#172554;fill:#172554}.INFERRED{color:#92400e;fill:#92400e}.UNCERTAIN{color:#9f1239;fill:#9f1239}
details{margin:10px 0}summary{cursor:pointer;padding:6px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:12px ui-monospace,monospace;max-height:430px;overflow:auto}
.bar details{border-top:1px solid #ddd}.badge{font-size:12px;color:#cbd5e1}.event-list{font-size:13px}
@media print{:root{color-scheme:light;background:white;color:black}body{padding:0}header,.part,.maps{background:white;color:black;border-color:#999}.scroll{overflow:visible}svg{max-width:100%;height:auto}.bar{break-inside:avoid}h2{color:black}}
'''


def render_score_html(score, *, source_name='SCORE', source_sha256=''):
    """Project a JSON dictionary without mutation or lossy reserialisation."""
    dpq, bars = geometry(score)
    title = score['score_metadata'].get('title', 'Partitura SCORE')
    out = ['<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
           f'<title>{esc(title)}</title><style>{CSS}</style></head><body><header>',
           '<p class="badge">Instrumental Rebuilder · SCORE-FIRST · visualização</p>',
           f'<h1>{esc(title)}</h1><p>{len(bars)} compassos · {len(score["parts"])} partes · {dpq} divisões por semínima</p>',
           '<p>Tonalidade declarada: ' + esc(score.get('tonality_map', {}).get('key', 'não informada')) + '</p>',
           '<p class="notice">Somente leitura. Pautas separadas por voz; posição horizontal proporcional ao tempo musical. '
           'Azul: observado · âmbar: inferido · vermelho: incerto. × e “duração ?”: ataque sem duração notada; '
           'preenchimentos de exportação não são durações observadas. Pausas usam um símbolo genérico; '
           'a duração exata está escrita abaixo. Ligaduras são indicadas nos extremos. '
           'Valores racionais, ornamentos e tuplets têm rótulo explícito. '
           'Os detalhes mantêm todos os campos originais, inclusive evidência e proveniência.</p>',
           f'<p class="badge">Fonte: {esc(source_name)} · SHA-256: {esc(source_sha256)}</p></header>']
    navigation = []
    for pi, part in enumerate(score['parts']):
        for vi, voice in enumerate(part['voices']):
            navigation.append(f'<a href="#voice-{pi}-{vi}">{esc(part["instrument"])} / {esc(voice["voice_id"])}</a>')
    out.append('<nav aria-label="Vozes da partitura">' + ' · '.join(navigation) + '</nav>')
    for pi, part in enumerate(score['parts']):
        clef = 'percussion' if part['family'] == 'PERCUSSION' else 'bass' if any(
            (e.get('pitch') or {}).get('octave', 4) < 4 for v in part['voices'] for e in v['events']) else 'treble'
        out += [f'<section class="part"><h2>{esc(part["instrument"])} · {esc(part["part_id"])}</h2>',
                '<p class="badge">Clave de apresentação: ' + esc(clef) + ' · escolha visual, sem alteração do SCORE</p>',
                details('Identificação e evidência da parte', {k: v for k, v in part.items() if k != 'voices'})]
        for vi, voice in enumerate(part['voices']):
            events = voice['events']
            for event in events:
                bar, offset = event['position']['bar'], event['position']['divisions']
                if not isinstance(bar, int) or not 1 <= bar <= len(bars) or not isinstance(offset, int) or not 0 <= offset < bars[bar-1][0]:
                    raise ValueError('Evento fora do tempo musical: ' + str(event.get('event_id')))
            out += [f'<div class="voice" id="voice-{pi}-{vi}"><h3>{esc(voice["voice_id"])} · {esc(voice.get("role", ""))} · {len(events)} eventos</h3>',
                    details('Identificação da voz', {k: v for k, v in voice.items() if k != 'events'})]
            for bar, (length, n, d) in enumerate(bars, 1):
                selected = [e for e in events if e['position']['bar'] == bar]
                maps = {key: [item for item in score.get(key, []) if (item.get('position') or item.get('start') or {}).get('bar') == bar]
                        for key in ('tempo_map', 'meter_map', 'harmonic_map', 'structure_map', 'phrase_map', 'dynamic_map', 'landmarks')}
                out += [f'<article class="bar"><strong>Compasso {bar} · {n}/{d} · {esc(length)} divisões</strong>',
                        '<p>Harmonia: ' + esc(' · '.join(str(h.get('chord', '?')) + ' @' + str(h['start']['divisions']) for h in maps['harmonic_map']) or 'sem início de acorde registrado') + '</p>',
                        '<p>Andamento: ' + esc(' · '.join(str(t['bpm']) + ' BPM @' + str(t['start']['divisions']) for t in maps['tempo_map']) or 'mantém o segmento anterior') + '</p>',
                        '<div class="scroll">' + staff(selected, length, dpq, clef, bar, (n, d)) + '</div>']
                if not selected:
                    out.append('<p>Sem eventos registrados nesta voz; nenhuma pausa foi inventada.</p>')
                out.append(details('Contexto musical deste compasso', maps))
                for event in selected:
                    out.append(details(f"{event['event_id']} · {event_label(event)} · divisão {event['position']['divisions']} · {event.get('evidence', {}).get('evidence_type', 'UNKNOWN')}", event))
                out.append('</article>')
            out.append('</div>')
        out.append('</section>')
    out += ['<section class="maps"><h2>Contexto e evidências completos</h2>']
    for key, value in score.items():
        if key != 'parts':
            out.append(details(key, value))
    out += ['<details><summary>SCORE original completo (sem conversão)</summary><pre id="score-original">',
            esc(json.dumps(score, ensure_ascii=False, indent=2, allow_nan=False)),
            '</pre></details></section></body></html>']
    return ''.join(out)


def generate_view(source, destination):
    """Create a new HTML file; fail rather than overwrite any existing file."""
    source, destination = Path(source), Path(destination)
    raw = source.read_bytes()
    score = json.loads(raw.decode('utf-8-sig'))
    page = render_score_html(score, source_name=source.name,
                             source_sha256=hashlib.sha256(raw).hexdigest())
    with destination.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(page)
    return destination


def main():
    parser = argparse.ArgumentParser(description='Visualizar SCORE-0.1 existente, sem áudio nem edição.')
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    print(generate_view(args.source, args.destination))


if __name__ == '__main__':
    main()
