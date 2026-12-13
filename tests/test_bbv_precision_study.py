from copy import deepcopy
from unittest import TestCase
from scripts.study_bbv_precision import delayed_path, first_daily, minute_index, matched_delays, study
from tests.test_bollinger_bandwidth_study import event
from scripts.study_bollinger_bandwidth import feature


class BBVPrecisionTests(TestCase):
    def test_delay_preserves_original_endpoint(self):
        e=feature(event());t=e['next_minute']
        bars={t+60*i:(100,100.01,99.99,100) for i in range(15)}
        bars[t+15*60]=(100,110,99,105) # outside original endpoint
        p=delayed_path(bars,e,2,t+3600,t+3600)
        self.assertTrue(p['available'])
        self.assertEqual(p['races']['0.25/0.25']['state'],'NO_TOUCH')
        del bars[t+14*60]
        self.assertEqual(delayed_path(bars,e,2,t+3600,t+3600)['reason'],'MISSING_MINUTE')

    def test_delay_reprices_reference_and_put_direction(self):
        e=feature(event());e['sign']=-1;t=e['next_minute']
        bars={t+60*i:(102,102.01,101.5,102) for i in range(15)}
        bars[t]=(100,100.01,99.99,100)
        p=delayed_path(bars,e,1,t+3600,t+3600)
        self.assertEqual(p['reference'],102)
        self.assertEqual(p['races']['0.25/0.25']['state'],'TARGET_FIRST')

    def test_matched_cases_drop_incomplete_from_every_delay(self):
        e=feature(event());t=e['next_minute']
        bars={t+60*i:(100,100.01,99.99,100) for i in range(1,15)}
        result=matched_delays([e],{'AAPL':bars},{e['day']:t+3600},t+3600)
        self.assertEqual(result['matched'],0)
        self.assertTrue(result['paths'][0]['paths']['1']['available'])
        self.assertTrue(all(s['complete']==0 for s in result['delays_minutes'].values()))

    def test_first_observed_ignores_future_and_is_input_order_independent(self):
        e=feature(event());other=deepcopy(e);other['symbol']='QQQ'
        other['future']={'wins':999};e['future']={'wins':0}
        self.assertEqual(first_daily([other,e])[0]['symbol'],'AAPL')

    def test_conflicting_minutes_remain_missing(self):
        a=dict(timestamp='2026-12-01T14:31:00+00:00',open=100,high=101,low=99,close=100)
        b=dict(a,close=101)
        raw=dict(frozen_at='2026-12-01T16:00:00+00:00',bars={'AAPL':[a,b,a]})
        self.assertEqual(minute_index(raw)['AAPL'],{})

    def test_active_prior_width_gate_cannot_be_saved_by_new_widening(self):
        e=event();e['band_expansion'].update(previous_upper=100.2,previous_lower=99.8)
        raw=dict(frozen_at='2026-12-01T16:00:00+00:00',sessions=[],bars={},symbols=['AAPL'],events=[e])
        result=study(raw)
        self.assertEqual(result['baseline']['15']['signals'],1)
        self.assertEqual(result['active']['15']['signals'],0)
        self.assertEqual(result['strategy'],'ACTIVE_BBV_INSIDE_OUT_NOT_ORB')

    def test_first_two_are_candle_times_not_notification_times(self):
        e=event();e.update(candle='2026-12-01T14:45:00+00:00',first_strategy_at='2026-12-01T14:59:55+00:00')
        raw=dict(frozen_at='2026-12-01T16:00:00+00:00',sessions=[],bars={},symbols=['AAPL'],events=[e])
        r=study(raw)
        self.assertEqual(r['segments']['FIRST_TWO']['results']['15']['signals'],1)
        self.assertEqual(r['segments']['LATER']['results']['15']['signals'],0)
