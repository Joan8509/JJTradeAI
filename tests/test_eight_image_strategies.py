import math
import unittest

from scripts.study_eight_image_strategies import (
    aggregate, first_reversal, frame, future_path, midpoint_rebound,
    projection, summarize, trend_change, FAMILIES,
)


def row(t, opened=100, high=101, low=99, close=100):
    return [t, opened, high, low, close, 1]


class EightStrategyStudyTests(unittest.TestCase):
    def test_missing_interval_is_not_filled_or_shifted(self):
        minutes = {60: row(60), 120: row(120)}
        bar = aggregate(minutes, 0, 180, .5)
        self.assertFalse(bar['valid'])
        self.assertTrue(math.isnan(bar['open']))
        self.assertEqual(bar['observed'], 2)

    def test_quality_threshold_and_strict_sensitivity(self):
        minutes = {i * 60: row(i * 60) for i in (0, 1, 3, 4)}
        self.assertTrue(aggregate(minutes, 0, 300, .8)['valid'])
        self.assertFalse(aggregate(minutes, 0, 300, 1.)['valid'])

    def test_future_minutes_do_not_change_closed_aggregate(self):
        minutes = {0: row(0), 60: row(60)}
        before = aggregate(minutes, 0, 120, 1.)
        minutes[120] = row(120, high=10000)
        self.assertEqual(before, aggregate(minutes, 0, 120, 1.))

    def test_rolling_windows_do_not_skip_missing_bars(self):
        slots = [(i * 60, (i + 1) * 60) for i in range(45)]
        minutes = {a: row(a) for a, b in slots if a != 20 * 60}
        result = frame(minutes, slots, 1.)
        self.assertEqual(result[19]['mid'], 100)
        self.assertTrue(math.isnan(result[39]['mid']))
        self.assertEqual(result[40]['mid'], 100)

    def test_0934_minute_close_is_too_late(self):
        minutes = {j * 60: row(j * 60, opened=110, close=110) for j in range(5)}
        minutes[240] = row(240, opened=110, close=105)
        self.assertFalse(first_reversal(minutes, 0, 110, 100, -1))

    def test_earliest_closed_reversal_not_end_of_15m(self):
        minutes = {j * 60: row(j * 60, opened=110, close=108) for j in range(4)}
        self.assertEqual(first_reversal(minutes, 0, 110, 100, -1)['at'], 60)

    def test_missing_opening_minute_is_unavailable(self):
        minutes = {j * 60: row(j * 60, opened=110, close=108) for j in (0, 2, 3)}
        self.assertIsNone(first_reversal(minutes, 0, 110, 100, -1))

    def test_opposite_side_symmetry(self):
        upper = {j * 60: row(j * 60, opened=110, close=108) for j in range(4)}
        lower = {j * 60: row(j * 60, opened=90, close=92) for j in range(4)}
        self.assertEqual(first_reversal(upper, 0, 110, 100, -1)['at'],
                         first_reversal(lower, 0, 90, 100, 1)['at'])

    def test_future_path_uses_next_minute_open_and_requires_all_minutes(self):
        minutes = {60: row(60, opened=100, high=104, low=99, close=103),
                   120: row(120, opened=103, high=105, low=102, close=104)}
        path = future_path(minutes, 60, 1, 2)
        self.assertAlmostEqual(path['close_pct'], 4)
        self.assertAlmostEqual(path['mfe_pct'], 5)
        self.assertFalse(future_path(minutes, 60, 1, 3)['available'])

    def test_repeated_events_count_one_symbol_day(self):
        eligible = {f: {('AAPL', '2026-11-01')} for f in set(FAMILIES.values())}
        events = [dict(strategy=1, symbol='AAPL', day='2026-11-01', path30={'available': False})] * 2
        result = summarize(events, eligible)[0]
        self.assertEqual(result['events'], 2)
        self.assertEqual(result['symbol_days'], 1)
        self.assertEqual(result['days_per100'], 100)

    def test_unavailable_denominator_is_not_zero_success_rate(self):
        result = summarize([], {f: set() for f in set(FAMILIES.values())})
        self.assertTrue(all(r['days_per100'] is None for r in result))
        self.assertTrue(all(r['favorable30_pct'] is None for r in result))

    def test_midpoint_requires_daily_history(self):
        self.assertIsNone(midpoint_rebound(dict(slope=-1, close=100), [], [100] * 22))

    def test_trend_requires_history_and_15m(self):
        self.assertIsNone(trend_change([], 0, None))

    def test_projection_is_next_bar_not_last_bar(self):
        slope, value = projection([10, 11, 12])
        self.assertEqual(slope, 1)
        self.assertEqual(value, 13)

    def trend_fixture(self):
        hourly = [dict(open=100, close=100, high=101, low=99, mid=110, end=3600)] * 20
        hourly += [dict(open=101-j, close=100-j, high=102-j, low=99-j, mid=110, end=3600) for j in range(13)]
        hourly += [dict(open=119, close=120, high=121, low=118, mid=111, end=7200)]
        fifteen = dict(close=120, mid=115, slope=1, end=7200)
        return hourly, fifteen

    def test_complete_quantified_trend_change_and_symmetry(self):
        hourly, fifteen = self.trend_fixture()
        self.assertEqual(trend_change(hourly, 33, fifteen)['strategy'], 1)
        mirror = [{k: 200-v if k in ('open', 'close', 'mid') else v for k, v in r.items()} for r in hourly]
        for r, original in zip(mirror, hourly):
            r['high'], r['low'] = 200-original['low'], 200-original['high']
        self.assertEqual(trend_change(mirror, 33, dict(close=80, mid=85, slope=-1, end=7200))['strategy'], 2)

    def test_gap_does_not_replace_directional_hourly_confirmation(self):
        hourly, fifteen = self.trend_fixture()
        hourly[-1]['open'] = 121
        self.assertFalse(trend_change(hourly, 33, fifteen))

    def test_future_15m_cannot_confirm_closed_hour(self):
        hourly, fifteen = self.trend_fixture()
        fifteen['end'] += 900
        self.assertIsNone(trend_change(hourly, 33, fifteen))

    def midpoint_fixture(self):
        hour = dict(start=0, end=3600, open=101.5, close=102, slope=-1)
        bar = dict(start=0, end=900, open=101.4, close=102, low=101.34, high=102.1)
        return hour, bar, [100]*20+[110,108,106]

    def test_midpoint_near_touch_no_cross_and_explicit_tolerance(self):
        hour, bar, daily = self.midpoint_fixture()
        self.assertEqual(midpoint_rebound(hour, [bar], daily)['strategy'], 3)
        self.assertFalse(midpoint_rebound(hour, [bar], daily, touch_tolerance=0.))
        self.assertFalse(midpoint_rebound(hour, [bar], daily, touch_tolerance=.0002))

    def test_crossing_wick_only_allowed_in_labelled_sensitivity(self):
        hour, bar, daily = self.midpoint_fixture()
        bar['low'] = 101.2
        self.assertFalse(midpoint_rebound(hour, [bar], daily))
        self.assertEqual(midpoint_rebound(hour, [bar], daily, allow_wick=True)['strategy'], 3)

    def test_future_rebound_cannot_confirm_an_earlier_hour(self):
        hour, bar, daily = self.midpoint_fixture()
        bar.update(start=3600, end=4500)
        self.assertFalse(midpoint_rebound(hour, [bar], daily))


if __name__ == '__main__':
    unittest.main()
