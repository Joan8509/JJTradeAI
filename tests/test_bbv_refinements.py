from copy import deepcopy
from unittest import TestCase
from scripts.study_bbv_refinements import impulse_pct, qualifies, study
from tests.test_bollinger_bandwidth_study import event


class BBVRefinementsTests(TestCase):
    def test_impulse_is_directional_and_normalized_to_prior_width(self):
        e=event();self.assertAlmostEqual(impulse_pct(e),60)
        e.update(side='INFERIOR',price=98.8)
        self.assertAlmostEqual(impulse_pct(e),60)

    def test_current_widening_cannot_change_opening_impulse(self):
        e=event();before=impulse_pct(e)
        e['band_expansion'].update(upper=110,lower=90)
        self.assertEqual(impulse_pct(e),before)

    def test_fixed_thresholds_are_inclusive_and_independent(self):
        e=dict(exposure_pct=5,impulse_pct=25,expansion_pct=5)
        for name in ('BASE','EXPOSURE_MAX5','IMPULSE_MIN25','BOTH_ALREADY5'):
            self.assertTrue(qualifies(e,name))
        e.update(exposure_pct=5.01,impulse_pct=24.99,expansion_pct=4.99)
        for name in ('EXPOSURE_MAX5','IMPULSE_MIN25','BOTH_ALREADY5'):
            self.assertFalse(qualifies(e,name))

    def test_no_future_field_is_read_for_admission(self):
        e=dict(exposure_pct=4,impulse_pct=30,expansion_pct=6,future={'profit':100})
        for name in ('EXPOSURE_MAX5','IMPULSE_MIN25','BOTH_ALREADY5'):
            before=qualifies(e,name);e['future']={'profit':-100}
            self.assertEqual(qualifies(e,name),before)

    def test_first_daily_does_not_fallback_from_unknown_to_later_winner(self):
        e=event();later=deepcopy(e)
        later.update(symbol='QQQ',first_strategy_at='2026-12-01T14:31:00+00:00')
        raw=dict(frozen_at='2026-12-01T16:00:00+00:00',events=[later,e],bars={},
                 sessions=[],symbols=['AAPL','QQQ'])
        r=study(raw)
        for group in r['policies'].values():
            self.assertEqual(group['first_observed_daily']['15']['signals'],1)
            self.assertEqual(group['first_observed_daily']['15']['complete'],0)
