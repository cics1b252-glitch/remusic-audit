"""Read-only presentation adapter for SCORE-0.1. No inference or audio I/O."""
from __future__ import annotations

import copy
from fractions import Fraction
import math

from .score_time import (DIVISIONS_PER_QUARTER, MeterSegment, MusicalPosition,
                         ScoreClock, TempoSegment)


TRACKS = (('P_BASS', 'V_BASS', 'Baixo', 'Notas que sustentam a harmonia'),
          ('P_DRUMS', 'V_KICK', 'Bumbo', 'Ataques graves da bateria'),
          ('P_DRUMS', 'V_SNARE', 'Caixa', 'Marcação e acentos da bateria'),
          ('P_DRUMS', 'V_HAT', 'Chimbal', 'Pulsação e subdivisões'))


def integer(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f'{name}: inteiro >= {minimum} esperado')
    return value


def position(value):
    return MusicalPosition(integer(value['bar'], 'bar', 1),
                           integer(value['divisions'], 'divisions'))


def event_name(event):
    if event['kind'] == 'REST':
        return 'Pausa'
    pitch = event.get('pitch')
    if pitch:
        names = {'C': 'Dó', 'D': 'Ré', 'E': 'Mi', 'F': 'Fá',
                 'G': 'Sol', 'A': 'Lá', 'B': 'Si'}
        alter = pitch.get('alter', 0)
        accidental = {0: '', 1: '♯', -1: '♭', 2: '𝄪', -2: '𝄫'}.get(alter, f'({alter:+})')
        return f"{names.get(pitch['step'], pitch['step'])}{accidental}{pitch['octave']}"
    return {'KICK': 'Bumbo', 'SNARE': 'Caixa', 'HAT': 'Chimbal'}.get(
        event.get('percussion_role'), event.get('percussion_role', event['kind']))


def prepare_workspace(score):
    """Keep all original fields and expose a separate, disposable time index.

    No pattern aggregation, pitch merging, quantization or inferred duration.
    Additional voices become additional tracks rather than being discarded.
    """
    original = copy.deepcopy(score)
    if original.get('schema_version') != 'SCORE-0.1':
        raise ValueError('Somente SCORE-0.1 é suportado')
    dpq = original['musical_time']['divisions_per_quarter']
    if dpq != DIVISIONS_PER_QUARTER:
        raise ValueError('Resolução SCORE não suportada')
    excerpt = original['score_metadata']['excerpt']
    bars = integer(excerpt['bars'], 'bars', 1)
    if bars > 1000:
        raise ValueError('Limite de apresentação: 1000 compassos')
    meters = []
    for m in original['meter_map']:
        start = position(m['start'])
        if start.divisions or start.bar > bars:
            raise ValueError('Mudança de fórmula deve iniciar em um compasso existente')
        meters.append(MeterSegment(start, integer(m['numerator'], 'numerator', 1),
                                   integer(m['denominator'], 'denominator', 1), m.get('source', '')))
    tempos = []
    for t in original['tempo_map']:
        bpm = t['bpm']
        if isinstance(bpm, bool) or not isinstance(bpm, (int, float)) or not math.isfinite(bpm) or bpm <= 0:
            raise ValueError('Andamento inválido')
        tempos.append(TempoSegment(position(t['start']), bpm, t.get('source', '')))
    if not meters or min(m.position for m in meters) != MusicalPosition(1, 0):
        raise ValueError('Fórmula inicial ausente')
    if not tempos or min(t.position for t in tempos) != MusicalPosition(1, 0):
        raise ValueError('Andamento inicial ausente')
    pickup = integer(original.get('pickup', {}).get('pickup_divisions', 0), 'pickup_divisions')
    final = excerpt.get('declared_final_measure_divisions')
    if final is not None:
        integer(final, 'declared_final_measure_divisions', 1)
    clock = ScoreClock(tempos, meters, measures=bars, pickup_divisions=pickup,
                       final_measure_divisions=final)
    for t in tempos:
        if not 1 <= t.position.bar <= bars or t.position.divisions >= clock.measure_divisions(t.position.bar):
            raise ValueError('Andamento fora do trecho')
    bar_index = []
    for bar in range(1, bars + 1):
        meter = sorted((m for m in meters if m.position.bar <= bar), key=lambda m: m.position)[-1]
        start = clock.measure_start_divisions(bar)
        bar_index.append({'bar': bar, 'start': start, 'end': start + clock.measure_divisions(bar),
                          'numerator': meter.numerator, 'denominator': meter.denominator,
                          'bpm': clock.bpm_at(MusicalPosition(bar, 0))})
    tracks = []
    seen_parts, seen_voices, seen_keys = set(), set(), set()
    for part in original['parts']:
        pid = part['part_id']
        if pid in seen_parts:
            raise ValueError('Identificador de parte duplicado')
        seen_parts.add(pid)
        for voice in part['voices']:
            vid = voice['voice_id']
            if (pid, vid) in seen_voices:
                raise ValueError('Identificador de voz duplicado na parte')
            seen_voices.add((pid, vid))
            spec = next((s for s in TRACKS if s[:2] == (pid, vid)), None)
            track = {'part_id': pid, 'voice_id': vid, 'label': spec[2] if spec else f"{part['instrument']} / {vid}",
                     'description': spec[3] if spec else voice.get('description', ''),
                     'events': [], 'source': voice, 'part_source': {k: v for k, v in part.items() if k != 'voices'}}
            for event in voice['events']:
                key = [pid, vid, event['event_id']]
                if tuple(key) in seen_keys or event['voice_id'] != vid:
                    raise ValueError('Identidade de evento duplicada ou voz inconsistente')
                seen_keys.add(tuple(key))
                pos = position(event['position'])
                if pos.bar > bars or pos.divisions >= clock.measure_divisions(pos.bar):
                    raise ValueError('Evento fora do tempo musical')
                start = clock.absolute_divisions(pos)
                duration = event.get('duration') or {}
                written = duration.get('notated_divisions')
                if written is not None:
                    integer(written, 'notated_divisions', 1)
                known = written is not None and duration.get('basis') not in ('OBSERVED_UNKNOWN', 'EXPORT_FILL')
                end = start + written if known else None
                pitch = event.get('pitch')
                pitch_index = (integer(pitch['octave'], 'octave') * 7 + 'CDEFGAB'.index(pitch['step'])) if pitch else None
                track['events'].append({'key': key, 'start': start, 'end': end,
                                        'duration_quarters': str(Fraction(written, dpq)) if known else None,
                                        'pitch_index': pitch_index, 'label': event_name(event), 'source': event})
            tracks.append(track)
    order = {(s[0], s[1]): i for i, s in enumerate(TRACKS)}
    tracks.sort(key=lambda t: order.get((t['part_id'], t['voice_id']), len(order)))
    return {'version': 'SCORE-WORKSPACE-0.1', 'score': original, 'bars': bar_index,
            'divisions_per_quarter': dpq, 'tracks': tracks, 'event_count': len(seen_keys)}
