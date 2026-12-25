"""Pure maths for the Tide Clock widget: extrema of a sampled series, the
tide-clock hand, sunrise and sunset, and the Moon's phase.

Nothing here touches the network or the clock, so every function is
deterministic and tested on synthetic input. Loaded by server.py under a
widget-unique module name; see _sibling() there.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

SYNODIC_MONTH_DAYS = 29.530588853
# A reference new Moon: 2000-01-06 18:14 UTC.
NEW_MOON_REF = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
# Mean interval between successive high waters for a semi-diurnal tide, used
# only where the series runs out before the previous high.
MEAN_TIDAL_CYCLE_MIN = 12 * 60 + 25

MOON_PHASES = [
    (0.03, "New moon"),
    (0.22, "Waxing crescent"),
    (0.28, "First quarter"),
    (0.47, "Waxing gibbous"),
    (0.53, "Full moon"),
    (0.72, "Waning gibbous"),
    (0.78, "Last quarter"),
    (0.97, "Waning crescent"),
    (1.01, "New moon"),
]


# ----- extrema ---------------------------------------------------------


def find_extrema(
    values: list[float], min_prominence: float = 0.1
) -> list[tuple[int, str]]:
    """Indices of the local highs and lows of a sampled series.

    A high is a sample at least as big as the one before and strictly bigger
    than the one after, so a flat top counts once at its right edge; lows
    mirror that. Highs and lows then alternate: two highs in a row keep only
    the higher, two lows only the lower. Finally a low and high next to each
    other that differ by less than ``min_prominence`` of the series' range
    are a wobble on the way up or down, not a turn of the tide, and the pair
    is dropped, smallest first. Returned as (index, "high"|"low") in time
    order.
    """
    cands: list[tuple[int, str]] = []
    for i in range(1, len(values) - 1):
        a, b, c = values[i - 1], values[i], values[i + 1]
        if b >= a and b > c:
            cands.append((i, "high"))
        elif b <= a and b < c:
            cands.append((i, "low"))
    out: list[tuple[int, str]] = []
    for idx, kind in cands:
        if out and out[-1][1] == kind:
            prev_idx = out[-1][0]
            better = (
                values[idx] > values[prev_idx]
                if kind == "high"
                else values[idx] < values[prev_idx]
            )
            if better:
                out[-1] = (idx, kind)
            continue
        out.append((idx, kind))
    if len(values) > 1:
        floor = min_prominence * (max(values) - min(values))
        while len(out) >= 3:
            gaps = [
                abs(values[out[i][0]] - values[out[i + 1][0]])
                for i in range(len(out) - 1)
            ]
            k = min(range(len(gaps)), key=gaps.__getitem__)
            if gaps[k] >= floor:
                break
            del out[k : k + 2]
    return out


def refine_extremum(values: list[float], i: int) -> tuple[float, float]:
    """Fit a parabola through samples i-1, i, i+1 and return its vertex as
    (fractional index, height). Hourly samples put a high anywhere inside the
    hour; the parabola recovers the minute to within a few minutes on a tide
    curve, which is sine-shaped enough over three hours for that to hold."""
    a, b, c = values[i - 1], values[i], values[i + 1]
    denom = a - 2.0 * b + c
    if abs(denom) < 1e-12:
        return float(i), float(b)
    dx = 0.5 * (a - c) / denom
    dx = max(-1.0, min(1.0, dx))
    height = b - 0.25 * (a - c) * dx
    return i + dx, height


def extrema(values: list[float]) -> list[tuple[float, float, str]]:
    """find_extrema plus refine_extremum: (fractional index, height, kind)."""
    out = []
    for i, kind in find_extrema(values):
        x, h = refine_extremum(values, i)
        out.append((x, h, kind))
    return out


# ----- interpolation ---------------------------------------------------


def smooth(values: list[float]) -> list[float]:
    """A 1-2-1 pass over the series, ends kept. Takes the kinks out of an
    hourly model series for drawing; costs a few percent of amplitude on a
    semi-diurnal tide, which is why the extrema are not read from it."""
    n = len(values)
    if n < 3:
        return list(values)
    out = [values[0]]
    for i in range(1, n - 1):
        out.append(0.25 * values[i - 1] + 0.5 * values[i] + 0.25 * values[i + 1])
    out.append(values[-1])
    return out


def catmull_rom(values: list[float], x: float) -> float:
    """Value of the series at fractional index x, cubic through the samples.
    Catmull-Rom passes through every sample and gives the rounded crest a
    tide curve should have instead of a polyline's corners."""
    n = len(values)
    if n == 0:
        return 0.0
    if x <= 0:
        return values[0]
    if x >= n - 1:
        return values[-1]
    i = int(math.floor(x))
    t = x - i
    p0 = values[max(i - 1, 0)]
    p1 = values[i]
    p2 = values[min(i + 1, n - 1)]
    p3 = values[min(i + 2, n - 1)]
    return 0.5 * (
        2.0 * p1
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t * t
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t * t * t
    )


# ----- the hand --------------------------------------------------------


def tide_cycle(
    prev_high_min: float | None,
    next_high_min: float | None,
    prev_low_min: float | None = None,
    next_low_min: float | None = None,
) -> tuple[float, float | None, float] | None:
    """The cycle the dial shows: (previous high, the low between, next high).

    Missing an end of the cycle it assumes the mean semi-diurnal length;
    the low is None when neither known low falls between the two highs.
    None when there is no high at all or the highs are out of order. The
    hand and the numerals both read the cycle from here, so they agree."""
    if prev_high_min is None and next_high_min is None:
        return None
    if prev_high_min is None:
        prev_high_min = next_high_min - MEAN_TIDAL_CYCLE_MIN
    if next_high_min is None:
        next_high_min = prev_high_min + MEAN_TIDAL_CYCLE_MIN
    if next_high_min - prev_high_min <= 0:
        return None
    low = None
    if next_low_min is not None and prev_high_min < next_low_min < next_high_min:
        low = next_low_min
    elif prev_low_min is not None and prev_high_min < prev_low_min < next_high_min:
        low = prev_low_min
    return prev_high_min, low, next_high_min


def hand_fraction(
    now_min: float,
    prev_high_min: float | None,
    next_high_min: float | None,
    prev_low_min: float | None = None,
    next_low_min: float | None = None,
) -> float:
    """How far round the dial the hand sits: 0 at the previous high, 0.5 at
    low water, 1 at the next high.

    Each half of the cycle is scaled on its own when the low between the
    two highs is known, so the hand points straight down at the moment of
    low water even on a mixed tide whose ebb and flood run unequal. With
    only the highs it is the plain fraction of the way from one to the
    next, and missing an end of the cycle it assumes the mean semi-diurnal
    length. For a symmetric tide the two readings agree."""
    cycle = tide_cycle(prev_high_min, next_high_min, prev_low_min, next_low_min)
    if cycle is None:
        return 0.0
    prev_high_min, low, next_high_min = cycle
    if low is None:
        span = next_high_min - prev_high_min
        return max(0.0, min(1.0, (now_min - prev_high_min) / span))
    if now_min <= low:
        return max(0.0, 0.5 * (now_min - prev_high_min) / (low - prev_high_min))
    return min(1.0, 0.5 + 0.5 * (now_min - low) / (next_high_min - low))


# The numerals are whole hours left until the next turn, each at its true
# place along its side of the dial. How many hours apart they are labelled
# depends on how long the side's half cycle is, so they never crowd: a half
# of up to the first figure in a pair is labelled every second figure hours.
# An ordinary semi-diurnal half of about 6 h 12 min reads 5 to 1, a 15 hour
# fall 14, 12, 10 and so on, a 10 hour rise 8, 6, 4, 2.
NUMERAL_SPACING = [
    (7.5, 1),
    (16.5, 2),
    (24.0, 3),
    (32.0, 4),
    (48.0, 6),
    (96.0, 12),
]
NUMERAL_SPACING_BEYOND = 24
# A numeral closer than this to the top or bottom of the dial would sit on
# the high or low mark, so it is left out: the 6 of a 6 h 12 min half is.
NUMERAL_CLEAR_DEG = 10.0
# The same for the small hour ticks, which need less room.
TICK_CLEAR_DEG = 8.0
# Past this an hour tick is too fine to draw; only the numerals are ticked.
HOUR_TICKS_UP_TO_H = 48.0
# With no tide to measure, the dial is a tide clock's nominal six hours a
# side, which puts 5 to 1 on the twelve even divisions.
NOMINAL_HALF_MIN = 360.0


def numeral_spacing(half_min: float) -> int:
    """Whole hours between numerals for a half cycle of ``half_min``
    minutes: 1 on a short side, 2 from about 8 to 16 hours, coarser beyond.
    Always at least 1, so no length of half is left without numerals."""
    hours = half_min / 60.0
    for up_to, spacing in NUMERAL_SPACING:
        if hours <= up_to:
            return spacing
    return NUMERAL_SPACING_BEYOND


def side_marks(half_min: float, side: str) -> list[dict]:
    """The hour marks of one side of the dial, for a half cycle of
    ``half_min`` minutes. ``side`` is "ebb" for the right side, high water
    down to low, or "flood" for the left, low back up to high.

    Each mark is {"n": whole hours left until the turn that side runs to,
    "angle": degrees clockwise from the top, "label": whether it carries a
    numeral}. The angle is where the hand points when exactly n hours are
    left, by the same scaling as hand_fraction, so a numeral and the hand
    always agree. Marks come in the order the hand passes them. A mark too
    close to the top or bottom to be drawn clear of the high and low marks
    is left out."""
    if side not in ("ebb", "flood"):
        raise ValueError("side must be 'ebb' or 'flood'")
    hours = half_min / 60.0
    if not (hours > 0) or not math.isfinite(hours):
        return []
    spacing = numeral_spacing(half_min)
    every = 1 if hours <= HOUR_TICKS_UP_TO_H else spacing
    base = 0.0 if side == "ebb" else 180.0
    marks: list[dict] = []
    n = (int(math.ceil(hours)) - 1) // every * every
    while n >= 1:
        along = 180.0 * (1.0 - n / hours)  # degrees from the start of the side
        clear = min(along, 180.0 - along)
        label = n % spacing == 0 and clear >= NUMERAL_CLEAR_DEG
        if label or clear >= TICK_CLEAR_DEG:
            marks.append({"n": n, "angle": round(base + along, 2), "label": label})
        n -= every
    return marks


def dial_numerals(
    prev_high_min: float | None,
    next_high_min: float | None,
    prev_low_min: float | None = None,
    next_low_min: float | None = None,
) -> dict[str, list[dict]]:
    """The hour marks on each side of the dial: "ebb" for the right side,
    high water down to low, and "flood" for the left, low back up to high.
    See side_marks for what a mark is.

    Each half is measured on its own, as the hand is, so on a mixed or
    diurnal tide a long fall and a short rise each get their own real
    hours. Without a low between the highs each half is taken as half the
    cycle; without any high the dial keeps the nominal six hours a side, as
    the hand keeps the mean cycle."""
    cycle = tide_cycle(prev_high_min, next_high_min, prev_low_min, next_low_min)
    if cycle is None:
        ebb = flood = NOMINAL_HALF_MIN
    else:
        prev_high_min, low, next_high_min = cycle
        if low is None:
            low = prev_high_min + (next_high_min - prev_high_min) / 2.0
        ebb, flood = low - prev_high_min, next_high_min - low
    return {"ebb": side_marks(ebb, "ebb"), "flood": side_marks(flood, "flood")}


def hand_angle(fraction: float) -> float:
    """Degrees clockwise from the top: 0 is high tide, 180 is low."""
    return (fraction * 360.0) % 360.0


# ----- sun -------------------------------------------------------------


def _julian_day(dt_utc: datetime) -> float:
    y, m, d = dt_utc.year, dt_utc.month, dt_utc.day
    frac = (dt_utc.hour + dt_utc.minute / 60.0 + dt_utc.second / 3600.0) / 24.0
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + a // 4
    return (
        math.floor(365.25 * (y + 4716))
        + math.floor(30.6001 * (m + 1))
        + d
        + b
        - 1524.5
        + frac
    )


def _solar_terms(jd: float) -> tuple[float, float]:
    """Solar declination (degrees) and the equation of time (minutes) for a
    Julian day, from the NOAA solar calculator's formulae."""
    t = (jd - 2451545.0) / 36525.0
    l0 = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360.0
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    mr = math.radians(m)
    c = (
        math.sin(mr) * (1.914602 - t * (0.004817 + 0.000014 * t))
        + math.sin(2 * mr) * (0.019993 - 0.000101 * t)
        + math.sin(3 * mr) * 0.000289
    )
    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    eps0 = (
        23.0
        + (26.0 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60.0) / 60.0
    )
    eps = eps0 + 0.00256 * math.cos(math.radians(omega))
    decl = math.degrees(
        math.asin(math.sin(math.radians(eps)) * math.sin(math.radians(app_long)))
    )
    y = math.tan(math.radians(eps) / 2.0) ** 2
    l0r = math.radians(l0)
    eot = 4.0 * math.degrees(
        y * math.sin(2 * l0r)
        - 2 * e * math.sin(mr)
        + 4 * e * y * math.sin(mr) * math.cos(2 * l0r)
        - 0.5 * y * y * math.sin(4 * l0r)
        - 1.25 * e * e * math.sin(2 * mr)
    )
    return decl, eot


def sun_times(
    date, lat: float, lon: float, tz
) -> tuple[datetime | None, datetime | None]:
    """Sunrise and sunset on a calendar date at a place, as aware datetimes in
    tz, from the NOAA sunrise equations (zenith 90.833 degrees, so refraction
    and the solar disc are allowed for). Either is None where the Sun does
    not rise or set that day (polar summer and winter)."""
    local_noon = datetime(date.year, date.month, date.day, 12, 0, tzinfo=tz)
    offset_min = (local_noon.utcoffset() or timedelta(0)).total_seconds() / 60.0
    decl, eot = _solar_terms(_julian_day(local_noon.astimezone(timezone.utc)))
    lat_r, decl_r = math.radians(lat), math.radians(decl)
    cos_ha = math.cos(math.radians(90.833)) / (
        math.cos(lat_r) * math.cos(decl_r)
    ) - math.tan(lat_r) * math.tan(decl_r)
    if cos_ha < -1.0 or cos_ha > 1.0:
        return None, None
    ha = math.degrees(math.acos(cos_ha))
    noon_min = 720.0 - 4.0 * lon - eot + offset_min
    midnight = datetime(date.year, date.month, date.day, 0, 0, tzinfo=tz)
    rise = midnight + timedelta(minutes=noon_min - ha * 4.0)
    sett = midnight + timedelta(minutes=noon_min + ha * 4.0)
    return rise, sett


# ----- moon ------------------------------------------------------------


def moon_phase(dt_utc: datetime) -> dict:
    """The Moon's age as a fraction of the synodic month, its illuminated
    fraction and a phase name. A mean month is within half a day of the true
    one, which is as fine as a glyph can show."""
    days = (dt_utc - NEW_MOON_REF).total_seconds() / 86400.0
    phase = (days / SYNODIC_MONTH_DAYS) % 1.0
    illum = (1.0 - math.cos(2.0 * math.pi * phase)) / 2.0
    waxing = phase < 0.5
    name = "New moon"
    for edge, label in MOON_PHASES:
        if phase <= edge:
            name = label
            break
    return {"phase": phase, "illum": illum, "waxing": waxing, "name": name}
