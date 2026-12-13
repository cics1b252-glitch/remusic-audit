"""SCORE-0.1 musical time model: rational, renderer-independent musical time.

Canonical musical time is INTEGER DIVISIONS (480 per quarter note by
default). Seconds are a derived *reference anchor* used only to keep the
reference-audio correspondence available on every event; they are never
authoritative for onset or duration.

Supported from day one, whether or not the current excerpt exercises them:

  - pickup / anacrusis (measure 1 may be shorter than the meter implies)
  - tempo map (a tempo change is a new segment, not a scalar rewrite)
  - meter map (a meter change is a new segment)
  - tuplets / any rational duration (integer divisions are exact for
    triplets, quintuplets, and any other ratio)
  - polyphonic voices (this module has no polyphony limit)

No audio I/O. No renderer vocabulary. No sound-engine concepts.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

SCORE_SCHEMA_VERSION = "SCORE-0.1"

DIVISIONS_PER_QUARTER = 480
DIVISIONS_PER_SIXTEENTH = DIVISIONS_PER_QUARTER // 4      # 120
SUBGRID_PER_BAR = 16

# Written note values. Integer divisions make every value exactly writable,
# so a notated duration never needs a float.
NOTE_VALUES: dict[int, tuple[str, int]] = {
    3840: ("breve", 0),
    2880: ("whole", 1),
    1920: ("whole", 0),
    1440: ("half", 1),
    960: ("half", 0),
    720: ("quarter", 1),
    480: ("quarter", 0),
    360: ("eighth", 1),
    240: ("eighth", 0),
    180: ("16th", 1),
    120: ("16th", 0),
    90: ("32nd", 1),
    60: ("32nd", 0),
}
NOTE_VALUES_DESC = tuple(sorted(NOTE_VALUES, reverse=True))
SMALLEST_NOTE_DIVISIONS = min(NOTE_VALUES)

BARLINE = "barline"
EPS = 1e-9


@dataclass(frozen=True, order=True)
class MusicalPosition:
    """A position in musical time. `divisions` counts from the start of `bar`."""

    bar: int
    divisions: int

    @property
    def offset_beats(self) -> Fraction:
        return Fraction(self.divisions, DIVISIONS_PER_QUARTER)

    @property
    def subdivision_16(self) -> int | None:
        if self.divisions % DIVISIONS_PER_SIXTEENTH:
            return None
        return self.divisions // DIVISIONS_PER_SIXTEENTH

    def advance(self, divisions: int) -> "MusicalPosition":
        return MusicalPosition(self.bar, self.divisions + divisions)

    def to_dict(self) -> dict:
        out = {"bar": self.bar, "divisions": self.divisions,
               "offset_beats": str(self.offset_beats)}
        sub = self.subdivision_16
        if sub is not None:
            out["subdivision_16"] = sub
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "MusicalPosition":
        return cls(int(d["bar"]), int(d["divisions"]))


def frac_text(value: Fraction) -> str:
    return str(Fraction(value))


@dataclass(frozen=True)
class TempoSegment:
    position: MusicalPosition
    bpm: float
    source: str = ""


@dataclass(frozen=True)
class MeterSegment:
    position: MusicalPosition
    numerator: int
    denominator: int
    source: str = ""


class ScoreClock:
    """Bidirectional map between musical time and reference absolute seconds.

    `origin_seconds` is the reference-audio time of bar 1 beat 1. It exists
    so every score position can be traced back to the audio; changing the
    tempo map never changes a musical position, and changing `origin_seconds`
    never changes a musical duration.
    """

    def __init__(self, tempo_segments, meter_segments, *,
                 measures: int, pickup_divisions: int = 0,
                 final_measure_divisions: int | None = None,
                 origin_seconds: float = 0.0):
        if measures < 1:
            raise ValueError("measures must be >= 1")
        self.measures = int(measures)
        self.pickup_divisions = int(pickup_divisions or 0)
        self.final_measure_divisions = (
            int(final_measure_divisions) if final_measure_divisions else None)
        self.origin_seconds = float(origin_seconds)
        self.tempo_segments = sorted(
            tempo_segments, key=lambda s: (s.position.bar, s.position.divisions))
        if not self.tempo_segments:
            raise ValueError("at least one tempo segment is required")
        self.meter_segments = sorted(
            meter_segments, key=lambda s: (s.position.bar, s.position.divisions))
        if not self.meter_segments:
            raise ValueError("at least one meter segment is required")
        self._build()

    # ------------------------------------------------------------ geometry

    def _meter_at(self, bar: int) -> MeterSegment:
        chosen = self.meter_segments[0]
        for seg in self.meter_segments:
            if seg.position.bar <= bar:
                chosen = seg
            else:
                break
        return chosen

    def _measure_divisions(self, bar: int) -> int:
        if bar == 1 and self.pickup_divisions:
            return self.pickup_divisions
        if bar == self.measures and self.final_measure_divisions:
            return self.final_measure_divisions
        meter = self._meter_at(bar)
        numerator, denominator = meter.numerator, meter.denominator
        if denominator <= 0 or numerator <= 0:
            raise ValueError(f"invalid meter at bar {bar}")
        divisions = numerator * 4 * DIVISIONS_PER_QUARTER // denominator
        if numerator * 4 * DIVISIONS_PER_QUARTER % denominator:
            raise ValueError(f"meter {numerator}/{denominator} is not exact in "
                             f"{DIVISIONS_PER_QUARTER} divisions per quarter")
        return divisions

    def _build(self) -> None:
        self.lengths: list[int] = []
        self.beats_at_bar: list[Fraction] = [Fraction(0)]
        beats = Fraction(0)
        for bar in range(1, self.measures + 1):
            divisions = self._measure_divisions(bar)
            self.lengths.append(divisions)
            beats += Fraction(divisions, DIVISIONS_PER_QUARTER)
            self.beats_at_bar.append(beats)
        self.total_divisions = sum(self.lengths)

        breaks: list[tuple[Fraction, float]] = [(Fraction(0),
                                                 float(self.tempo_segments[0].bpm))]
        for seg in self.tempo_segments:
            breaks.append((self.absolute_beats(seg.position), float(seg.bpm)))
        breaks.sort(key=lambda t: t[0])
        collapsed: list[tuple[Fraction, float]] = []
        for abs_beats, bpm in breaks:
            if collapsed and abs_beats == collapsed[-1][0]:
                collapsed[-1] = (abs_beats, bpm)
            else:
                collapsed.append((abs_beats, bpm))
        if collapsed[0][0] != Fraction(0):
            collapsed.insert(0, (Fraction(0), collapsed[0][1]))
        self.tempo_breaks = collapsed

        self.seconds_at_bar: list[float] = [self.origin_seconds]
        for bar in range(1, self.measures + 1):
            start_beats = self.beats_at_bar[bar - 1]
            span = Fraction(self.lengths[bar - 1], DIVISIONS_PER_QUARTER)
            self.seconds_at_bar.append(
                self.seconds_at_bar[-1] + self._seconds_for_beats(start_beats, span))

    def _seconds_for_beats(self, start: Fraction, span: Fraction) -> float:
        end = start + span
        total = 0.0
        for i, (at, bpm) in enumerate(self.tempo_breaks):
            seg_start = max(start, at)
            seg_end = min(end, self.tempo_breaks[i + 1][0]
                          if i + 1 < len(self.tempo_breaks) else end)
            if seg_end > seg_start:
                total += float(seg_end - seg_start) * 60.0 / bpm
        return total

    def _beats_for_seconds(self, start: Fraction, seconds: float) -> Fraction:
        remaining = float(seconds)
        beats = start
        for i, (at, bpm) in enumerate(self.tempo_breaks):
            seg_end = self.tempo_breaks[i + 1][0] if i + 1 < len(self.tempo_breaks) \
                else None
            if seg_end is not None and seg_end <= start:
                continue
            seg_start = max(start, at)
            if seg_end is None:
                if remaining <= 0:
                    break
                beats += Fraction(remaining * bpm / 60.0).limit_denominator(10 ** 6)
                remaining = 0.0
                break
            available = float(seg_end - seg_start) * 60.0 / bpm
            if available <= remaining:
                remaining -= available
                beats = seg_end
            else:
                beats += Fraction(remaining * bpm / 60.0).limit_denominator(10 ** 6)
                remaining = 0.0
        return beats

    # -------------------------------------------------------------- queries

    def measure_divisions(self, bar: int) -> int:
        return self._measure_divisions(bar)

    def measure_start_divisions(self, bar: int) -> int:
        return sum(self.lengths[:bar - 1])

    def measure_start_seconds(self, bar: int) -> float:
        return self.seconds_at_bar[bar - 1]

    def measure_end_seconds(self, bar: int) -> float:
        return self.seconds_at_bar[bar]

    def absolute_beats(self, position: MusicalPosition) -> Fraction:
        return self.beats_at_bar[position.bar - 1] + position.offset_beats

    def absolute_divisions(self, position: MusicalPosition) -> int:
        return self.measure_start_divisions(position.bar) + position.divisions

    def bpm_at(self, position: MusicalPosition) -> float:
        beats = self.absolute_beats(position)
        bpm = self.tempo_breaks[0][1]
        for at, value in self.tempo_breaks:
            if at <= beats:
                bpm = value
            else:
                break
        return bpm

    def position_to_seconds(self, position: MusicalPosition) -> float:
        bar = position.bar
        if not (1 <= bar <= self.measures):
            raise ValueError(f"bar {bar} outside score 1..{self.measures}")
        start_beats = self.beats_at_bar[bar - 1]
        return self.seconds_at_bar[bar - 1] + self._seconds_for_beats(
            start_beats, position.offset_beats)

    def seconds_to_offset(self, seconds: float) -> tuple[int, Fraction]:
        """Return (bar, offset_in_divisions_as_Fraction) for an absolute time."""
        bar = self.measures
        for i in range(1, self.measures + 1):
            if seconds < self.seconds_at_bar[i] - EPS:
                bar = i
                break
        start_beats = self.beats_at_bar[bar - 1]
        beats = self._beats_for_seconds(
            start_beats, seconds - self.seconds_at_bar[bar - 1])
        offset = beats - start_beats
        divisions = offset * DIVISIONS_PER_QUARTER
        return bar, divisions

    def seconds_to_position(self, seconds: float) -> MusicalPosition:
        bar, divisions = self.seconds_to_offset(seconds)
        limit = self.lengths[bar - 1]
        return MusicalPosition(bar, int(round(min(max(divisions, Fraction(0)),
                                                  Fraction(limit)))))

    # ------------------------------------------------------------ snapping

    def snap_divisions(self, divisions: Fraction | float,
                       grid: int = DIVISIONS_PER_SIXTEENTH) -> int:
        value = Fraction(divisions) if isinstance(divisions, Fraction) \
            else Fraction(divisions)
        snapped = int(round(value / grid)) * grid
        return max(snapped, grid)

    def snap_time(self, seconds: float,
                  grid: int = DIVISIONS_PER_SIXTEENTH) -> MusicalPosition:
        bar, divisions = self.seconds_to_offset(seconds)
        offset = int(round(divisions / grid)) * grid
        return MusicalPosition(bar, max(0, min(offset, self.lengths[bar - 1])))

    # ------------------------------------------------------------- spans

    def split_at_barlines(self, start: MusicalPosition,
                          divisions: int) -> list[tuple[MusicalPosition, int]]:
        """Split a duration into per-measure pieces that never cross a barline."""
        pieces: list[tuple[MusicalPosition, int]] = []
        cursor = start
        remaining = int(divisions)
        while remaining > 0:
            limit = self.lengths[cursor.bar - 1]
            available = limit - cursor.divisions
            take = min(available, remaining)
            if take <= 0:
                raise ValueError(
                    f"cannot place event at bar {cursor.bar} "
                    f"division {cursor.divisions}")
            pieces.append((cursor, take))
            remaining -= take
            if remaining > 0:
                cursor = MusicalPosition(cursor.bar + 1, 0)
        return pieces

    def advance(self, position: MusicalPosition, divisions: int) -> MusicalPosition:
        """The position reached after `divisions` of musical time."""
        total = self.absolute_divisions(position) + int(divisions)
        bar = position.bar
        while bar < self.measures and total >= \
                self.measure_start_divisions(bar) + self.lengths[bar - 1]:
            bar += 1
        score_end = self.measure_start_divisions(self.measures) + self.lengths[-1]
        if total >= score_end:
            return MusicalPosition(self.measures, self.lengths[-1])
        return MusicalPosition(bar, total - self.measure_start_divisions(bar))


def decompose_duration(available: int, remaining: int) -> int | None:
    """Largest writable note value that fits in `available` and `remaining`."""
    for value in NOTE_VALUES_DESC:
        if value <= available and value <= remaining:
            return value
    return None


def legal_fill(available: int, desired: int) -> int:
    """The largest writable note value that fits `desired` inside `available`."""
    value = decompose_duration(available, desired)
    if value is None:
        value = SMALLEST_NOTE_DIVISIONS if available >= SMALLEST_NOTE_DIVISIONS \
            else available
    return int(value)


def split_into_legal_notes(clock: ScoreClock, start: MusicalPosition,
                           duration_divisions: int
                           ) -> list[tuple[MusicalPosition, int]]:
    """Cover a duration with writable note values, never crossing a barline."""
    written: list[tuple[MusicalPosition, int]] = []
    cursor = start
    remaining = int(duration_divisions)
    guard = 0
    while remaining > 0:
        guard += 1
        if guard > 4096:
            raise ValueError("duration did not converge")
        limit = clock.lengths[cursor.bar - 1]
        if cursor.divisions >= limit:
            cursor = MusicalPosition(cursor.bar + 1, 0)
            continue
        value = legal_fill(limit - cursor.divisions, remaining)
        written.append((cursor, value))
        remaining -= value
        cursor = clock.advance(cursor, value)
    return written


def notate_duration(clock: ScoreClock, start: MusicalPosition,
                    duration_divisions: int) -> list[tuple[MusicalPosition, int]]:
    """Write a duration as one or more note values, tied across barlines.

    Each returned piece is a single legal written note value that fits inside
    its measure. The caller marks all but the last with tie_start and all but
    the first with tie_stop.
    """
    written: list[tuple[MusicalPosition, int]] = []
    cursor = start
    remaining = int(duration_divisions)
    guard = 0
    while remaining > 0:
        guard += 1
        if guard > 4096:
            raise ValueError("duration did not converge")
        limit = clock.lengths[cursor.bar - 1]
        if cursor.divisions >= limit:
            cursor = MusicalPosition(cursor.bar + 1, 0)
            continue
        available = limit - cursor.divisions
        value = decompose_duration(available, remaining)
        if value is None:
            if available >= SMALLEST_NOTE_DIVISIONS:
                value = SMALLEST_NOTE_DIVISIONS
            else:
                cursor = MusicalPosition(cursor.bar + 1, 0)
                continue
        written.append((cursor, value))
        remaining -= value
        cursor = clock.advance(cursor, value)
    return written