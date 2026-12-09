"""Research rules cannot renew clocks or apply a later-candle opening exemption."""
from copy import deepcopy
from datetime import timedelta
from unittest import TestCase
from scripts.study_entry_exposure import evaluate,exposure,opening_candle,study,timestamp


class ExposureStudyTests(TestCase):
    def event(self,candle='2026-12-02T16:00:00+00:00',side='SUPERIOR'):
        first=timestamp(candle)+timedelta(seconds=1)
        return dict(symbol='SYNTHETIC',candle=candle,first_at=first.isoformat(),side=side,
            observations=[dict(at=first.isoformat(),valid_base=True,price=102.01 if side=='SUPERIOR' else 99.99,upper=102,lower=100)])

    def test_only_first_two_official_candles_are_exempt_in_both_dst_seasons(self):
        for candle in ('2026-12-02T14:30:00Z','2026-12-02T14:45:00Z','2026-10-30T13:30:00Z','2026-10-30T13:45:00Z'):
            self.assertTrue(opening_candle(candle))
            self.assertEqual(evaluate(self.event(candle),1)['minimum'],0)
        for candle in ('2026-12-02T15:00:00Z','2026-10-30T14:00:00Z','2026-12-02T14:15:00Z','2026-12-05T14:30:00Z'):
            self.assertFalse(opening_candle(candle))
            self.assertEqual(evaluate(self.event(candle),1)['minimum'],1)

    def test_exemption_depends_on_candle_not_when_a_review_runs(self):
        event=self.event('2026-12-02T14:45:00Z');event['first_at']='2026-12-02T14:59:59Z'
        event['observations'][0]['at']=event['first_at']
        self.assertEqual(evaluate(event,1)['extra_seconds'],0)
        next_event=self.event('2026-12-02T15:00:00Z')
        self.assertEqual(evaluate(next_event,1)['state'],'NO_RECORDED_PASS')

    def test_both_sides_use_current_bandwidth_and_threshold_is_inclusive(self):
        self.assertEqual(exposure(dict(price=103,upper=102,lower=2),'SUPERIOR'),1)
        self.assertEqual(exposure(dict(price=1,upper=102,lower=2),'INFERIOR'),1)
        for side in ('SUPERIOR','INFERIOR'):
            event=self.event(side=side);event['observations'][0].update(price=103 if side=='SUPERIOR' else 1,upper=102,lower=2)
            self.assertEqual(evaluate(event,1)['extra_seconds'],0)

    def test_reaching_threshold_later_keeps_original_clock_and_adds_no_fixed_wait(self):
        event=self.event();later=deepcopy(event['observations'][0]);later.update(at=(timestamp(event['first_at'])+timedelta(seconds=2)).isoformat(),price=102.1)
        event['observations'].append(later)
        self.assertEqual(evaluate(event,1)['extra_seconds'],2)
        later['at']=(timestamp(event['first_at'])+timedelta(seconds=30)).isoformat()
        self.assertEqual(evaluate(event,1)['state'],'NO_RECORDED_PASS')

    def test_no_closed_candle_lookahead_or_clock_reset_on_reentry(self):
        event=self.event();event['final_high']=110
        self.assertEqual(evaluate(event,1)['state'],'NO_RECORDED_PASS')
        event['observations'].append(dict(at=(timestamp(event['first_at'])+timedelta(seconds=31)).isoformat(),valid_base=True,price=110,upper=102,lower=100))
        self.assertEqual(evaluate(event,1)['state'],'NO_RECORDED_PASS')

    def test_source_geometry_must_be_valid_and_missing_first_sample_is_excluded(self):
        event=self.event();event['observations'][0]['at']=(timestamp(event['first_at'])+timedelta(seconds=2)).isoformat()
        event['observations'][0]['price']=110
        result=evaluate(event,1)
        self.assertEqual(result['state'],'MISSING_FIRST_OBSERVATION');self.assertIsNone(result['extra_seconds'])
        event=self.event();event['observations'][0]['valid_base']=False
        self.assertEqual(evaluate(event,1)['state'],'MISSING_FIRST_OBSERVATION')

    def test_invalid_numbers_and_naive_clocks_are_rejected(self):
        for price in (float('nan'),float('inf')):
            with self.assertRaises(ValueError):exposure(dict(price=price,upper=102,lower=100),'SUPERIOR')
        with self.assertRaises(ValueError):timestamp('2026-12-02T09:30:00')
        for minimum in (-1,float('nan'),float('inf')):
            with self.assertRaises(ValueError):evaluate(self.event(),minimum)

    def test_summary_separates_opening_exemption_and_unknown_from_observed_failure(self):
        opening=self.event('2026-12-02T14:30:00Z');late=self.event();missing=self.event();missing['observations']=[]
        result=study([opening,late,missing])
        row=next(r for r in result['summary'] if r['policy']=='EXEMPT_FIRST_TWO' and r['threshold']==1)
        self.assertEqual((row['all']['immediate'],row['all']['no_recorded_pass'],row['all']['missing']),(1,1,1))
        self.assertEqual(row['opening']['immediate'],1)
        self.assertFalse(result['production_enabled'])
