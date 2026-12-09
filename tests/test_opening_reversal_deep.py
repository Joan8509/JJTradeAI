"""Causality and minute-order bounds for research, no execution dependencies."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from unittest import TestCase
from scripts.study_opening_reversal_deep import barrier_race,barrier_summary,initial_geometry,path_stats,bootstrap,matched_controls,opening_levels,opening_side
from scripts.study_opening_confluence import periods,prior_closes


def bar(opening=100,high=100.1,low=99.9,close=100):return ['2026-12-01T14:30:00+00:00',opening,high,low,close,100]


class OpeningReversalDeepTests(TestCase):
    def test_same_minute_crossings_remain_ambiguous_even_when_close_is_favorable(self):
        for close in (99.1,100.9):
            result=barrier_race([bar(high=101,low=99,close=close)],100,'LOWER',.25,.5)
            self.assertEqual(result['state'],'SAME_MINUTE_AMBIGUOUS')
            self.assertFalse(result['resolved_by_open'])

    def test_separate_minute_order_and_put_direction_are_respected(self):
        first=bar(high=100.3,low=99.9);later=bar(high=100.1,low=99)
        self.assertEqual(barrier_race([first,later],100,'LOWER',.25,.5)['state'],'TARGET_FIRST')
        self.assertEqual(barrier_race([later,first],100,'LOWER',.25,.5)['state'],'STOP_FIRST')
        self.assertEqual(barrier_race([later,first],100,'UPPER',.25,.5)['state'],'TARGET_FIRST')

    def test_minute_open_precedes_both_extremes(self):
        result=barrier_race([bar(),bar(opening=100.4,high=101,low=99)],100,'LOWER',.25,.5)
        self.assertEqual(result,dict(state='TARGET_FIRST',minute_bin=2,resolved_by_open=True))
        result=barrier_race([bar(opening=100.6,high=101,low=99)],100,'UPPER',.25,.5)
        self.assertEqual(result['state'],'STOP_FIRST');self.assertTrue(result['resolved_by_open'])

    def test_entire_window_required_even_if_an_early_barrier_was_touched(self):
        self.assertEqual(barrier_race([bar(high=101),None],100,'LOWER',.25,.5),dict(state='UNKNOWN'))
        self.assertEqual(path_stats([bar(),None],100,'LOWER'),dict(available=False))

    def test_inclusive_decimal_price_threshold_is_not_lost_to_float_rounding(self):
        self.assertEqual(barrier_race([bar(high=100.1)],100,'LOWER',.1,.5)['state'],'TARGET_FIRST')
        self.assertEqual(barrier_race([bar(low=99.9)],100,'UPPER',.1,.5)['state'],'TARGET_FIRST')

    def test_delay_reference_cannot_use_extremes_before_entry(self):
        rows=[bar(high=102,low=99.9),bar(opening=101,high=101.1,low=100.9,close=101)]
        self.assertEqual(barrier_race(rows,100,'LOWER',.25,.5)['state'],'TARGET_FIRST')
        self.assertEqual(barrier_race(rows[1:],101,'LOWER',.25,.5)['state'],'NEITHER')
        self.assertLess(path_stats(rows[1:],101,'LOWER')['mfe_pct'],.1)

    def test_initial_exposure_does_not_silently_require_previous_band_exposure(self):
        previous=[110]+[100+(.5 if i%2 else -.5) for i in range(19)]
        g=initial_geometry(previous,103)
        self.assertEqual(g['side'],'UPPER');self.assertIsNone(g['previous_side'])

    def test_initial_formula_uses_current_open_not_future_close(self):
        refs=[100+(.5 if i%2 else -.5) for i in range(20)]
        initial=initial_geometry(refs,104)
        future_close=1
        self.assertEqual(initial_geometry(refs,104),initial)
        self.assertNotEqual(initial_geometry(refs,future_close)['upper'],initial['upper'])
        with self.assertRaises(ValueError):initial_geometry(refs[:-1],104)

    def test_daily_history_cannot_read_current_day_final_minute(self):
        calendar=[];minutes={}
        for i in range(21):
            start=datetime(2026,10,1,13,30,tzinfo=timezone.utc)+timedelta(days=i);end=start+timedelta(hours=6,minutes=30)
            calendar.append((start.date().isoformat(),start.isoformat(),end.isoformat()))
            minutes[int(end.timestamp())-60]=bar(close=100+i)
        slots,indices=periods(calendar,'DAY');before=prior_closes(minutes,slots,20)
        minutes[slots[20][1]-60]=bar(close=999999)
        self.assertEqual(prior_closes(minutes,slots,20),before)
        self.assertEqual(len(before),20)
        del minutes[slots[0][1]-60];self.assertIsNone(prior_closes(minutes,slots,20))

    def test_clock_hour_and_open_anchored_hour_are_distinct(self):
        calendar=[('2026-11-27','2026-11-27T14:30:00+00:00','2026-11-27T18:00:00+00:00')]
        clock,_=periods(calendar,'HOUR_CLOCK');anchored,_=periods(calendar,'HOUR')
        self.assertEqual(clock[0][1]-clock[0][0],1800)
        self.assertEqual(anchored[0][1]-anchored[0][0],3600)
        self.assertEqual(clock[-1][1],anchored[-1][1])

    def test_summary_separates_ambiguous_unknown_and_no_hit(self):
        result=barrier_summary([dict(state=s) for s in ('SAME_MINUTE_AMBIGUOUS','UNKNOWN','NEITHER')]+[dict(state='TARGET_FIRST',minute_bin=1)])
        self.assertEqual((result['n'],result['unknown'],result['neither']),(3,1,1))
        self.assertAlmostEqual(result['target_first_observed_lower_pct'],100/3)
        self.assertAlmostEqual(result['target_first_observed_upper_pct'],200/3)

    def test_matched_control_selection_does_not_depend_on_outcome(self):
        base=dict(symbol='SYNTH',day='2026-11-20',side='UPPER',exposure_width=.3,gap_pct=1,
            future={'15':dict(available=True,favorable_close=True)})
        rows=[dict(deepcopy(base),triple=True)]+[dict(deepcopy(base),symbol=str(i),triple=False,exposure_width=.31+i*.01) for i in range(4)]
        before=matched_controls(rows)
        for row in rows[1:]:row['future']['15']['favorable_close']=False
        after=matched_controls(rows)
        self.assertEqual(before['pairs'][0]['controls'],after['pairs'][0]['controls'])
        self.assertNotEqual(before['controls_pct'],after['controls_pct'])

    def test_bootstrap_is_reproducible_and_clusters_by_date(self):
        rows=[]
        for date in ('2026-11-19','2026-11-20','2026-11-23'):
            for triple in (False,True):
                rows.extend(dict(day=date,triple=triple,future={'15':dict(available=True,favorable_close=triple)}) for _ in range(3))
        result=bootstrap(rows,100)
        self.assertEqual(result,bootstrap(rows,100));self.assertEqual(result['dates'],3)
        self.assertEqual(result['interval_pp'],[100.,100.])

    def test_precomputed_levels_equal_all_three_initial_band_calculations(self):
        import random
        rng=random.Random(20261202)
        for _ in range(500):
            histories={frame:[100+rng.uniform(-4,4) for _ in range(20)] for frame in ('15M','HOUR','DAY')}
            levels=opening_levels(histories)
            for price in (90,95,100,105,110):
                sides=[initial_geometry(values,price)['side'] for values in histories.values()]
                expected=sides[0] if sides[0] and all(s==sides[0] for s in sides) else None
                self.assertEqual(opening_side(levels,price),expected)

    def test_precomputed_levels_reject_missing_frame_and_never_include_current_close(self):
        refs=[100+(.5 if i%2 else -.5) for i in range(20)]
        histories={frame:list(refs) for frame in ('15M','HOUR','DAY')}
        before=opening_levels(histories);unknown_current_close=99999
        self.assertEqual(opening_levels(histories),before)
        self.assertEqual(opening_side(before,unknown_current_close),'UPPER')
        with self.assertRaises(ValueError):opening_levels({'15M':refs,'DAY':refs})
