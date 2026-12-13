"""Generic note-state decoder: Viterbi over {SILENCE} u {semitone states}.

The decoder reads PITCH evidence only. It never reads onset evidence and
never reads the musical grid, which is what keeps same-pitch rearticulation
from being impossible here: this stage can only change state when the pitch
changes or voicing stops. The rearticulation question is answered later, by
the boundary union, using onset evidence that this decoder has never seen.

States
    0                 SILENCE
    1 .. N            one per semitone in the profile's F0 range

Emission
    SILENCE   log(1 - voicing_probability)
    pitch p   log(voicing_probability) + log N(midi_float ; p, sigma)

Transition (self-transitions dominate; the remainder is distributed)
    SILENCE -> SILENCE          transition_silence_self
    SILENCE -> each pitch       (1 - transition_silence_self) / N
    pitch   -> same pitch       transition_pitch_self
    pitch   -> SILENCE          transition_pitch_to_silence
    pitch   -> other pitch      (1 - self - to_silence) / (N - 1)

Short SILENCE runs shorter than `silence_frames_to_close` are closed into
the preceding pitch state, so a brief gap in voicing does not fabricate a
rest.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SILENCE_STATE = 0

DESCRIPTION = ("Viterbi decoding over one SILENCE state plus one state per "
               "semitone in the profile F0 range. Reads pitch evidence only.")


def decoder_description() -> str:
    return DESCRIPTION


@dataclass(frozen=True)
class NoteSpan:
    """A run of frames decoded to one state."""

    start_frame: int
    end_frame: int          # exclusive
    midi: int | None
    mean_pitch_confidence: float | None
    voiced_fraction: float

    @property
    def length_frames(self) -> int:
        return self.end_frame - self.start_frame


def _transition_matrix(n_pitches: int, profile) -> np.ndarray:
    n = n_pitches + 1
    p = np.zeros((n, n))
    p[SILENCE_STATE, SILENCE_STATE] = profile.transition_silence_self
    p[SILENCE_STATE, 1:] = ((1.0 - profile.transition_silence_self)
                            / n_pitches)
    p[1:, SILENCE_STATE] = profile.transition_pitch_to_silence
    others = ((1.0 - profile.transition_pitch_self
               - profile.transition_pitch_to_silence) / (n_pitches - 1))
    p[1:, 1:] = others
    np.fill_diagonal(p[1:, 1:], profile.transition_pitch_self)
    p /= p.sum(axis=1, keepdims=True)
    return np.log(np.maximum(p, 1e-12))


def _close_short_silences(path: np.ndarray, profile) -> np.ndarray:
    """Fill SILENCE runs shorter than `silence_frames_to_close` with the
    preceding pitch state (or the following one at the very start)."""
    path = np.asarray(path).copy()
    n = len(path)
    i = 0
    while i < n:
        if path[i] != SILENCE_STATE:
            i += 1
            continue
        j = i
        while j < n and path[j] == SILENCE_STATE:
            j += 1
        if (j - i) < profile.silence_frames_to_close:
            fill = path[i - 1] if i > 0 else (
                path[j] if j < n else SILENCE_STATE)
            if fill != SILENCE_STATE:
                path[i:j] = fill
        i = j
    return path


def decode_note_spans(pitch_frames, profile):
    """Return (spans, path, pitches). `path` is the per-frame state index."""
    import librosa

    n_frames = len(pitch_frames)
    pitches = list(range(profile.f0_min_midi, profile.f0_max_midi + 1))
    index_of = {p: i + 1 for i, p in enumerate(pitches)}
    n_pitches = len(pitches)
    n_states = n_pitches + 1

    # Voicing likelihood. `voiced_flag` is the pitch method's own MAP
    # decision over its candidate set, which includes a voiceless
    # candidate, so a flagged frame carries at least even odds of
    # voicing by the method's own logic. The reported voicing
    # probability is a differently-scaled confidence, not a
    # likelihood, so it is folded in symmetrically around even odds
    # rather than used raw: a flagged frame with probability p is
    # treated as P(voiced) = 0.5 + 0.5p. Unflagged frames carry no
    # voicing evidence at all.
    voicing = np.zeros(n_frames)
    for i, obs in enumerate(pitch_frames):
        if obs.voiced and obs.voicing_probability is not None:
            voicing[i] = 0.5 + 0.5 * float(obs.voicing_probability)
    log_pitch = np.log(np.maximum(voicing, 1e-12))
    log_sil = np.log(np.maximum(1.0 - voicing, 1e-12))

    sigma = profile.pitch_semitone_sigma
    emission = np.full((n_states, n_frames), -np.inf)
    emission[SILENCE_STATE] = log_sil
    for i in range(n_frames):
        obs = pitch_frames[i]
        if obs.midi_float is None:
            continue
        p_state = index_of.get(obs.midi)
        if p_state is not None:
            emission[p_state, i] = (log_pitch[i]
                                    - 0.5 * ((obs.midi_float - obs.midi)
                                             / sigma) ** 2)
        # A semitone either side also carries a small emission, so the path
        # is not forced to flicker between adjacent states.
        for neighbour in (obs.midi - 1, obs.midi + 1):
            n_state = index_of.get(neighbour)
            if n_state is not None:
                emission[n_state, i] = (log_pitch[i]
                                        - 0.5 * ((obs.midi_float - neighbour)
                                                 / sigma) ** 2 - 0.5)

    transition = _transition_matrix(n_pitches, profile)
    with np.errstate(divide="ignore"):
        path = librosa.sequence.viterbi(
            prob=np.exp(emission), transition=np.exp(transition))
    path = _close_short_silences(path, profile)

    spans = []
    start = 0
    for i in range(1, n_frames + 1):
        if i == n_frames or path[i] != path[start]:
            state = path[start]
            window = pitch_frames[start:i]
            voiced = [f for f in window if f.voiced]
            confs = [f.pitch_confidence for f in voiced
                     if f.pitch_confidence is not None]
            spans.append(NoteSpan(
                start_frame=start, end_frame=i,
                midi=(None if state == SILENCE_STATE else pitches[state - 1]),
                mean_pitch_confidence=(float(np.mean(confs)) if confs else None),
                voiced_fraction=(len(voiced) / max(1, i - start))))
            start = i
    return tuple(spans), path, pitches
