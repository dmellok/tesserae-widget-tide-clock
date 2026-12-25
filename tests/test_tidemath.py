"""The maths behind the dial: extrema of a sampled tide, the parabola that
refines them to the minute, the hand, sunrise and sunset, the Moon. All
synthetic or pinned to a known date, so fully deterministic and offline."""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import tidemath

PERIOD_H = 12.42  # a semi-diurnal tide, hours between highs


def _sine(hours: int, phase_h: float = 2.3, amp: float = 1.0) -> list[float]:
    return [
        amp * math.sin(2 * math.pi * (i - phase_h) / PERIOD_H) for i in range(hours)
    ]


# ----- extrema ---------------------------------------------------------


def test_extrema_alternate_and_land_on_the_crests():
    vals = _sine(72)
    found = tidemath.find_extrema(vals)
    kinds = [k for _, k in found]
    assert kinds[0] in ("high", "low")
    assert all(a != b for a, b in zip(kinds, kinds[1:])), (
        "highs and lows must alternate"
    )
    # Five and a bit cycles in 72 hours: eleven or twelve turns.
    assert 10 <= len(found) <= 12
    for i, kind in found:
        if kind == "high":
            assert vals[i] >= vals[i - 1] and vals[i] > vals[i + 1]
        else:
            assert vals[i] <= vals[i - 1] and vals[i] < vals[i + 1]


def test_parabola_refines_an_hourly_sample_to_a_few_minutes():
    vals = _sine(48)
    first_high = next(i for i, k in tidemath.find_extrema(vals) if k == "high")
    x, h = tidemath.refine_extremum(vals, first_high)
    true_x = 2.3 + PERIOD_H / 4  # the sine's first crest, in hours
    assert abs(x - true_x) * 60 < 3.0, "crest should be placed within three minutes"
    assert abs(h - 1.0) < 0.01


def test_a_wobble_on_the_way_down_does_not_count_as_a_turn():
    # One clean cycle with a small bump on the ebb: two highs in a row,
    # and only the real one survives.
    vals = [
        0.0,
        0.5,
        0.9,
        1.0,
        0.9,
        0.5,
        0.55,
        0.4,
        0.0,
        -0.5,
        -0.9,
        -1.0,
        -0.9,
        -0.5,
        0.0,
        0.5,
        0.9,
        1.0,
        0.9,
    ]
    found = tidemath.find_extrema(vals)
    assert found == [(3, "high"), (11, "low"), (17, "high")]


def test_flat_crest_counts_once():
    vals = [0.0, 0.5, 1.0, 1.0, 0.5, 0.0, -0.5, -1.0, -0.5, 0.0]
    found = tidemath.find_extrema(vals)
    assert [k for _, k in found] == ["high", "low"]


def test_parabola_through_three_equal_points_stays_put():
    assert tidemath.refine_extremum([1.0, 1.0, 1.0], 1) == (1.0, 1.0)


def test_smoothing_keeps_the_ends_and_most_of_the_amplitude():
    vals = _sine(48)
    out = tidemath.smooth(vals)
    assert out[0] == vals[0] and out[-1] == vals[-1]
    assert 0.9 < max(out) <= max(vals)
    assert min(vals) <= min(out) < -0.9


def test_catmull_rom_passes_through_the_samples():
    vals = _sine(24)
    for i, v in enumerate(vals):
        assert abs(tidemath.catmull_rom(vals, float(i)) - v) < 1e-9
    assert (
        abs(
            tidemath.catmull_rom(vals, 2.5)
            - math.sin(2 * math.pi * (2.5 - 2.3) / PERIOD_H)
        )
        < 0.01
    )


# ----- the hand --------------------------------------------------------


def test_hand_runs_from_high_at_the_top_through_low_at_the_bottom():
    assert tidemath.hand_angle(tidemath.hand_fraction(0, 0, 745)) == 0.0
    assert (
        tidemath.hand_angle(tidemath.hand_fraction(745, 0, 745)) == 0.0
    )  # 360 wraps to the top
    assert (
        abs(tidemath.hand_angle(tidemath.hand_fraction(372.5, 0, 745)) - 180.0) < 1e-9
    )
    assert (
        abs(tidemath.hand_angle(tidemath.hand_fraction(186.25, 0, 745)) - 90.0) < 1e-9
    )


def test_hand_points_straight_down_at_low_water_on_an_unequal_tide():
    # High at 0, low after 4 h 25 (265 min), next high at 11 h 02 (662 min),
    # as a mixed tide does: the hand still reads LOW at the low.
    assert (
        abs(tidemath.hand_angle(tidemath.hand_fraction(265, 0, 662, None, 265)) - 180.0)
        < 1e-9
    )
    # Half way through the flood it is half way back up the left side.
    assert (
        abs(
            tidemath.hand_angle(tidemath.hand_fraction(463.5, 0, 662, 265, None))
            - 270.0
        )
        < 1e-9
    )
    # Without the low it falls back to the plain fraction of the whole cycle.
    assert abs(tidemath.hand_angle(tidemath.hand_fraction(331, 0, 662)) - 180.0) < 1e-9


def test_hand_assumes_a_mean_cycle_when_an_end_is_missing():
    assert abs(tidemath.hand_fraction(0, None, 745) - (1 - 745 / 745)) < 1e-9
    assert abs(tidemath.hand_fraction(372.5, 0, None) - 0.5) < 1e-9
    assert tidemath.hand_fraction(10, None, None) == 0.0


# ----- the numerals ----------------------------------------------------


def _labels(marks: list[dict]) -> list[int]:
    return [m["n"] for m in marks if m["label"]]


def _angle_of(marks: list[dict], n: int) -> float:
    return next(m["angle"] for m in marks if m["n"] == n)


def test_an_ordinary_semi_diurnal_tide_reads_five_to_one():
    """About 6 h 12 min a side: the tide clock's 5 to 1 on both sides, each
    within six degrees of the even division it sat on before, and every
    mark carries a numeral."""
    out = tidemath.dial_numerals(0, 745, None, 372.5)
    assert _labels(out["ebb"]) == [5, 4, 3, 2, 1]
    assert _labels(out["flood"]) == [5, 4, 3, 2, 1]
    assert all(m["label"] for m in out["ebb"] + out["flood"])
    for k, m in enumerate(out["ebb"], start=1):
        assert abs(m["angle"] - 30.0 * k) < 6.0
    for k, m in enumerate(out["flood"], start=1):
        assert abs(m["angle"] - (180.0 + 30.0 * k)) < 6.0
    # Without the low between the highs each side is half the cycle.
    assert tidemath.dial_numerals(0, 745) == out


def test_six_hour_sides_land_exactly_on_the_even_divisions():
    out = tidemath.dial_numerals(0, 720, None, 360)
    assert [(m["n"], m["angle"]) for m in out["ebb"]] == [
        (5, 30.0),
        (4, 60.0),
        (3, 90.0),
        (2, 120.0),
        (1, 150.0),
    ]
    assert [(m["n"], m["angle"]) for m in out["flood"]] == [
        (5, 210.0),
        (4, 240.0),
        (3, 270.0),
        (2, 300.0),
        (1, 330.0),
    ]


def test_a_long_fall_and_a_short_rise_both_get_numerals_at_true_places():
    """issue tesserae-widgets#251: at South Padre the fall takes 14 to 16
    hours and the rise 8 to 10.5. Under the old six-division rule neither
    side was labelled. Now a 15 hour fall reads 14 down to 2 and a 10 hour
    rise 8 down to 2, each where that many hours really remain."""
    fall, rise = 15 * 60, 10 * 60
    out = tidemath.dial_numerals(0, fall + rise, None, fall)
    assert _labels(out["ebb"]) == [14, 12, 10, 8, 6, 4, 2]
    assert _labels(out["flood"]) == [8, 6, 4, 2]
    # 14 hours before low is one hour into a 15 hour fall: 1/15 of the way
    # down the right side.
    assert abs(_angle_of(out["ebb"], 14) - 180.0 / 15.0) < 0.01
    assert abs(_angle_of(out["ebb"], 2) - 180.0 * 13.0 / 15.0) < 0.01
    # 8 hours before high is two hours into a 10 hour rise.
    assert abs(_angle_of(out["flood"], 8) - (180.0 + 180.0 * 2.0 / 10.0)) < 0.01
    # The hours between the numerals are ticked but not labelled.
    assert [m["n"] for m in out["ebb"] if not m["label"]] == [13, 11, 9, 7, 5, 3, 1]


def test_every_length_in_the_reported_range_is_labelled_on_both_sides():
    for fall in range(14 * 60, 16 * 60 + 1, 5):
        for rise in range(8 * 60, 10 * 60 + 31, 5):
            out = tidemath.dial_numerals(0, fall + rise, None, fall)
            assert len(_labels(out["ebb"])) >= 6, fall
            assert len(_labels(out["flood"])) >= 3, rise
            assert all(n % 2 == 0 for n in _labels(out["ebb"] + out["flood"]))


def test_a_forecast_that_moves_ten_minutes_keeps_the_numerals():
    """The two pictures in the issue: low at 08:30 and high at 19:00, then
    the high moved to 18:50. The numerals stay, and each moves by under
    two and a half degrees."""
    before = tidemath.dial_numerals(-900, 630, None, 0)["flood"]  # 10 h 30 rise
    after = tidemath.dial_numerals(-900, 620, None, 0)["flood"]  # 10 h 20 rise
    assert _labels(before) == _labels(after) == [8, 6, 4, 2]
    for n in (8, 6, 4, 2):
        assert abs(_angle_of(before, n) - _angle_of(after, n)) < 2.5
    # And the same on the long side.
    ebb_a = tidemath.dial_numerals(0, 1530, None, 900)["ebb"]
    ebb_b = tidemath.dial_numerals(0, 1530, None, 910)["ebb"]
    assert _labels(ebb_a) == _labels(ebb_b) == [14, 12, 10, 8, 6, 4, 2]


def test_a_diurnal_tide_of_twelve_hours_a_side_counts_in_twos():
    """12 h 25 min a side: 10, 8, 6, 4, 2. The 12 would sit on the high
    mark, so it is left out."""
    out = tidemath.dial_numerals(-300, 1190, None, 445)
    assert _labels(out["ebb"]) == [10, 8, 6, 4, 2]
    assert _labels(out["flood"]) == [10, 8, 6, 4, 2]


def test_each_half_is_labelled_on_its_own():
    """A mixed tide's ebb and flood run unequal; each side of the dial is
    measured from its own half, as the hand is."""
    out = tidemath.dial_numerals(0, 1110, 370, None)
    assert _labels(out["ebb"]) == [5, 4, 3, 2, 1]
    assert _labels(out["flood"]) == [10, 8, 6, 4, 2]  # 12 h 20 min


def test_a_nine_hour_half_is_no_longer_left_bare():
    """Nine hours fitted no whole number of hours a division and used to
    get nothing; a three-hour half likewise."""
    assert _labels(tidemath.side_marks(9 * 60, "ebb")) == [8, 6, 4, 2]
    assert _labels(tidemath.side_marks(3 * 60, "flood")) == [2, 1]


def test_no_plausible_half_is_left_without_numerals_or_crowded():
    """Every half from 3 to 30 hours, minute by minute: at least two
    numerals, never more than eight, none nearer than ten degrees to the
    high or low mark, and numerals at least twenty degrees apart."""
    for side, base in (("ebb", 0.0), ("flood", 180.0)):
        for half in range(180, 1801):
            marks = tidemath.side_marks(half, side)
            labelled = [m for m in marks if m["label"]]
            assert 2 <= len(labelled) <= 8, half
            angles = [m["angle"] - base for m in labelled]
            assert all(10.0 <= a <= 170.0 for a in angles), half
            assert all(b - a >= 20.0 for a, b in zip(angles, angles[1:])), half
            assert [m["n"] for m in marks] == sorted(
                (m["n"] for m in marks), reverse=True
            )


def test_the_spacing_grows_with_the_half():
    assert tidemath.numeral_spacing(6.2 * 60) == 1
    assert tidemath.numeral_spacing(8 * 60) == 2
    assert tidemath.numeral_spacing(16 * 60) == 2
    assert tidemath.numeral_spacing(20 * 60) == 3
    assert tidemath.numeral_spacing(30 * 60) == 4
    assert tidemath.numeral_spacing(1000 * 60) == 24


def test_a_numeral_sits_where_the_hand_points_with_that_many_hours_left():
    prev_high, low, next_high = 0, 900, 1500
    out = tidemath.dial_numerals(prev_high, next_high, None, low)
    for m in out["ebb"]:
        now = low - m["n"] * 60
        hand = tidemath.hand_angle(
            tidemath.hand_fraction(now, prev_high, next_high, None, low)
        )
        assert abs(hand - m["angle"]) < 0.01
    for m in out["flood"]:
        now = next_high - m["n"] * 60
        hand = tidemath.hand_angle(
            tidemath.hand_fraction(now, prev_high, next_high, low, None)
        )
        assert abs(hand - m["angle"]) < 0.01


def test_the_numerals_keep_the_nominal_dial_without_a_tide():
    nominal = tidemath.dial_numerals(0, 720, None, 360)
    assert tidemath.dial_numerals(None, None) == nominal
    assert tidemath.dial_numerals(10, 5) == nominal


def test_a_half_of_no_length_has_no_marks_and_a_wrong_side_is_refused():
    assert tidemath.side_marks(0, "ebb") == []
    assert tidemath.side_marks(-30, "flood") == []
    try:
        tidemath.side_marks(360, "left")
    except ValueError:
        pass
    else:
        raise AssertionError("an unknown side must be refused")


# ----- sun -------------------------------------------------------------


def test_sunrise_and_sunset_for_melbourne_on_a_known_day():
    rise, sett = tidemath.sun_times(
        date(2026, 10, 28), -37.81, 144.96, ZoneInfo("Australia/Melbourne")
    )
    assert rise.strftime("%H:%M") in ("06:16", "06:17", "06:18")
    assert sett.strftime("%H:%M") in ("19:48", "19:49", "19:50")


def test_sun_never_sets_in_a_polar_summer():
    assert tidemath.sun_times(date(2026, 6, 21), 78.0, 15.0, timezone.utc) == (
        None,
        None,
    )


# ----- moon ------------------------------------------------------------


def test_moon_phase_cycles_through_the_month():
    new = tidemath.moon_phase(tidemath.NEW_MOON_REF)
    assert new["illum"] < 0.001 and new["name"] == "New moon"
    full = tidemath.moon_phase(datetime(2000, 1, 21, 4, 40, tzinfo=timezone.utc))
    assert full["illum"] > 0.99 and full["name"] == "Full moon"
    quarter = tidemath.moon_phase(datetime(2000, 1, 14, 1, 30, tzinfo=timezone.utc))
    assert abs(quarter["illum"] - 0.5) < 0.05 and quarter["waxing"]
