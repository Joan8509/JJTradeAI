"""Causal signal features and honest minute-resolution outcome accounting."""
from copy import deepcopy
from datetime import datetime,timezone
from unittest import TestCase
from scripts.study_bollinger_bandwidth import feature,path,race,study,VERSION,qualifying,summarize


def event():
    return dict(version=VERSION,source_kind='TRADE',symbol='AAPL',side='SUPERIOR',price=101.2,opening=100,
        candle='2026-12-01T14:30:00+00:00',first_strategy_at='2026-12-01T14:30:15+00:00',
        band_expansion=dict(upper=101.1,lower=98.9,previous_upper=101,previous_lower=99))


class BandwidthStudyTests(TestCase):
    def test_width_and_expansion_are_distinct_percentages(self):
        f=feature(event());self.assertAlmostEqual(f['width_pct'],2.2)
        self.assertAlmostEqual(f['expansion_pct'],5);self.assertAlmostEqual(f['width_growth_pct'],10)

    def test_old_version_non_trade_and_outside_opening_are_not_accepted(self):
        for update in (dict(version='v1'),dict(source_kind='QUOTE'),dict(opening=101.01)):
            e=event();e.update(update)
            with self.assertRaises(ValueError):feature(e)

    def test_regular_session_and_real_quality_filters_preserved(self):
        e=event();e.update(candle='2026-12-01T15:00:00+00:00',first_strategy_at='2026-12-01T15:00:15+00:00',price=101.10001)
        with self.assertRaisesRegex(ValueError,'REAL_EXPOSURE_FILTER'):feature(e)
        e.update(candle='2026-12-01T13:00:00+00:00',first_strategy_at='2026-12-01T13:00:15+00:00')
        with self.assertRaisesRegex(ValueError,'NOT_REGULAR'):feature(e)

    def test_put_uses_outward_lower_exposure(self):
        e=event();e.update(side='INFERIOR',price=98.8)
        self.assertEqual(feature(e)['sign'],-1)

    def test_containing_minute_cannot_create_a_future_success(self):
        f=feature(event());t=f['next_minute'];minutes={t-60:(100,900,1,100),t:(100,100.05,99.95,100)}
        p=path(minutes,f,1,t+3600,t+3600)
        self.assertEqual(p['races']['0.25/0.25']['state'],'NO_TOUCH');self.assertEqual(p['delay_seconds'],45)

    def test_missing_minutes_session_end_and_incomplete_future_remain_unknown(self):
        f=feature(event());t=f['next_minute'];minutes={t:(100,101,99,100)}
        self.assertEqual(path(minutes,f,3,t+3600,t+3600)['reason'],'MISSING_MINUTE')
        self.assertEqual(path(minutes,f,1,t+59,t+3600)['reason'],'SESSION_END')
        self.assertEqual(path(minutes,f,1,t+3600,t+59)['reason'],'NOT_YET_COMPLETE')

    def test_same_minute_double_touch_is_ambiguous_for_both_sides(self):
        for sign in (1,-1):self.assertEqual(race([(100,101,99,100)],sign,100,.25,.25)['state'],'AMBIGUOUS')

    def test_known_gap_at_open_precedes_unknown_intraminute_path(self):
        self.assertEqual(race([(101,102,98,100)],1,100,.25,.25)['state'],'TARGET_FIRST')
        self.assertEqual(race([(99,102,98,100)],1,100,.25,.25)['state'],'STOP_FIRST')

    def test_threshold_equality_and_earliest_dedup(self):
        e=event();f=feature(e)
        self.assertEqual(len(qualifying([f],'WIDTH',f['width_pct'])),1)
        later=deepcopy(e);later['first_strategy_at']='2026-12-01T14:30:45+00:00'
        raw=dict(frozen_at='2026-12-01T16:00:00+00:00',sessions=[dict(session_date='2026-12-01',closes_at='2026-12-01T21:00:00+00:00')],
            bars={},symbols=['AAPL'],events=[later,e])
        result=study(raw);self.assertEqual(len(result['events']),1)
        self.assertEqual(result['events'][0]['first_at'],e['first_strategy_at'])
        self.assertEqual(result['baseline']['unknown'],1);self.assertEqual(result['baseline']['complete'],0)

    def test_invalid_ohlc_never_supplies_a_known_path(self):
        raw=dict(frozen_at='2026-12-01T16:00:00+00:00',sessions=[dict(session_date='2026-12-01',closes_at='2026-12-01T21:00:00+00:00')],
            bars={'AAPL':[dict(timestamp='2026-12-01T14:31:00+00:00',open=100,high=99,low=98,close=100)]},symbols=['AAPL'],events=[event()])
        result=study(raw);self.assertEqual(result['invalid_bars']['AAPL'],1)
        self.assertFalse(result['events'][0]['future']['1']['available'])

    def test_event_after_frozen_capture_is_not_included(self):
        raw=dict(frozen_at='2026-12-01T14:30:00+00:00',sessions=[],bars={},symbols=['AAPL'],events=[event()])
        result=study(raw);self.assertFalse(result['events']);self.assertEqual(result['rejected']['FUTURE_SIGNAL'],1)
