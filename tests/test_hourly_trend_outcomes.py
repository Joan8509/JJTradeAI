from copy import deepcopy
from unittest import TestCase

from scripts.study_hourly_trend_outcomes import (
    HORIZONS, analyze_path, collect, delayed_paths, previous_controls,
    nonoverlap, summary, clustered_rate, match_summary,
    first_target_touch,
)


def bar(opened=100, high=100.1, low=99.9, close=100):
    return ['2026-11-01T14:00:00+00:00',opened,high,low,close,10]


def event(symbol='AAPL', at=0, day='2026-11-01', sign=1):
    return dict(symbol=symbol,at=at,day=day,clock='10:00',session_index=20,sign=sign,
                future={str(h):analyze_path([bar(close=100.1)],sign) for h in HORIZONS})


def control(day_index, **kwargs):
    return dict(symbol='AAPL',clock='10:00',session_index=day_index,at=day_index*86400,
                detected=False,candle_sign=1,path30=analyze_path([bar(close=100.1)],1),**kwargs)


class HourlyTrendOutcomeTests(TestCase):
    def test_decimal_target_touch_and_short_symmetry(self):
        self.assertEqual(first_target_touch([bar(high=100.1)],1,.1),dict(hit=True,minute_bin=1))
        self.assertEqual(first_target_touch([bar(low=99.9)],-1,.1),dict(hit=True,minute_bin=1))

    def test_late_target_touch_does_not_override_earlier_adverse_barrier(self):
        rows=[bar(high=100.1,low=99.5),bar(high=101,low=99.8)]
        p=analyze_path(rows,1)
        self.assertEqual(p['races']['0.25/0.25']['state'],'STOP_FIRST')
        self.assertTrue(p['target_touches']['0.25']['hit'])
        self.assertEqual(p['target_touches']['0.25']['minute_bin'],2)

    def test_missing_minute_is_unknown_even_after_early_target(self):
        rows,reason=collect({0:bar(high=101)},0,2,1000)
        self.assertIsNone(rows)
        self.assertEqual(reason,'MISSING_MINUTE')

    def test_session_end_is_distinct_from_transport_hole(self):
        rows,reason=collect({0:bar()},0,2,60)
        self.assertIsNone(rows)
        self.assertEqual(reason,'SESSION_END')

    def test_exact_official_close_is_allowed(self):
        rows,reason=collect({0:bar(),60:bar()},0,2,120)
        self.assertEqual(len(rows),2)
        self.assertIsNone(reason)

    def test_delayed_entry_never_uses_extremes_before_entry(self):
        rows=[bar(high=110),bar(opened=101,high=101.1,low=100.9,close=101)]
        result=delayed_paths(rows,1)
        self.assertGreater(result['0']['mfe_pct'],9)
        self.assertLess(result['1']['mfe_pct'],.2)
        self.assertAlmostEqual(result['1']['close_pct'],0)

    def test_delay_preserves_original_endpoint(self):
        rows=[bar(close=100+i/10) for i in range(7)]
        result=delayed_paths(rows,1)
        for delay in ('0','1','3','5'):
            self.assertAlmostEqual(result[delay]['close_pct'],.6)

    def test_call_and_put_directions_are_mirrored(self):
        up=analyze_path([bar(high=100.4,low=99.9,close=100.3)],1)
        down=analyze_path([bar(high=100.1,low=99.6,close=99.7)],-1)
        self.assertAlmostEqual(up['close_pct'],down['close_pct'])
        self.assertEqual(up['races']['0.25/0.25']['state'],'TARGET_FIRST')
        self.assertEqual(down['races']['0.25/0.25']['state'],'TARGET_FIRST')

    def test_touching_both_barriers_does_not_invent_sequence(self):
        path=analyze_path([bar(high=101,low=99)],1)
        self.assertEqual(path['races']['0.25/0.25']['state'],'SAME_MINUTE_AMBIGUOUS')

    def test_positive_peak_is_not_positive_terminal_close(self):
        path=analyze_path([bar(high=101,low=99,close=99.5)],1)
        self.assertGreater(path['mfe_pct'],0)
        self.assertFalse(path['favorable_close'])

    def test_previous_control_selection_rejects_future_and_current_date(self):
        values=[control(i) for i in range(25)]
        chosen=previous_controls(values,event())
        self.assertEqual([c['session_index'] for c in chosen],[19,18,17,16,15])

    def test_controls_require_same_clock_symbol_and_color(self):
        values=[control(i) for i in range(5,10)]
        values[0]['clock']='11:00';values[1]['symbol']='NVDA';values[2]['candle_sign']=-1
        self.assertEqual(previous_controls(values,event()),[])

    def test_controls_are_not_chosen_for_their_future_profit(self):
        values=[control(i) for i in range(5,20)]
        before=[c['session_index'] for c in previous_controls(values,event())]
        for c in values:
            c['path30']['close_pct']=-999 if c['session_index']%2 else 999
            c['path30']['favorable_close']=False
        self.assertEqual(before,[c['session_index'] for c in previous_controls(values,event())])

    def test_controls_require_history_without_strategy_and_complete_path(self):
        values=[control(i) for i in range(16,20)]
        values[0]['detected']=True;values[1]['path30']['available']=False
        self.assertEqual(previous_controls(values,event()),[])

    def test_no_overlap_is_per_company_and_allows_exact_next_boundary(self):
        values=[event(at=0),event(at=1800),event('NVDA',at=1800),event(at=3600)]
        chosen=nonoverlap(values)
        self.assertEqual([(e['symbol'],e['at']) for e in chosen],[('AAPL',0),('NVDA',1800),('AAPL',3600)])

    def test_empty_summary_does_not_create_zero_success_rate(self):
        result=summary([])
        self.assertIsNone(result['horizons']['30']['favorable_pct'])
        self.assertEqual(result['events'],0)

    def test_positive_rate_and_unavailable_cases_have_distinct_denominators(self):
        a,b=event(),event(day='2026-11-02')
        b['future']['30']=dict(available=False,reason='MISSING_MINUTE')
        result=summary([a,b])['horizons']['30']
        self.assertEqual((result['n'],result['missing'],result['favorable']),(1,1,1))
        self.assertEqual(result['missing_reasons'],{'MISSING_MINUTE':1})

    def test_date_bootstrap_is_deterministic(self):
        values=[event(day='2026-11-01'),event(day='2026-11-02',sign=-1)]
        self.assertEqual(clustered_rate(values,30,200),clustered_rate(deepcopy(values),30,200))

    def test_matched_comparison_keeps_percentage_points_separate(self):
        pairs=[dict(day='2026-11-01',treated_positive=True,control_positive_mean=.5,treated_return=.1,control_return_mean=.05),
               dict(day='2026-11-02',treated_positive=False,control_positive_mean=.5,treated_return=-.1,control_return_mean=.05)]
        result=match_summary(pairs)
        self.assertEqual(result['difference_pp'],0)
        self.assertEqual(result['n'],2)
        self.assertIsNone(clustered_rate([],30))
