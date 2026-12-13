from copy import deepcopy
from unittest import TestCase
from scripts.study_bollinger_band_sequence import prior_features, select, compare
from tests.test_bollinger_bandwidth_study import event


class TemporalBandSequenceTests(TestCase):
    def test_prior_width_does_not_use_new_candle_expansion_or_price(self):
        e=event();before=prior_features(e)
        e['price']=110;e['band_expansion'].update(upper=105,lower=95)
        after=prior_features(e)
        self.assertEqual(before['prior_width_pct'],after['prior_width_pct'])
        self.assertAlmostEqual(after['prior_width_pct'],2)
        self.assertGreater(after['upper_opening_pct'],before['upper_opening_pct'])

    def test_both_individual_bands_have_to_open_outward(self):
        e=event();e['band_expansion'].update(upper=102,lower=99.5)
        f=prior_features(e)
        self.assertGreater(f['upper_opening_pct'],0)
        self.assertLess(f['lower_opening_pct'],0)

    def test_prior_and_signal_selection_can_disagree(self):
        rows=[dict(prior_width_pct=.6,width_pct=.9)]
        self.assertEqual(select(rows,.75),[])
        self.assertEqual(select(rows,.75,'width_pct'),rows)
        self.assertEqual(select(rows,.6),rows)

    def test_invalid_prior_geometry_cannot_pass(self):
        for upper,lower in ((99,101),(0,0),(float('nan'),99)):
            e=event();e['band_expansion'].update(previous_upper=upper,previous_lower=lower)
            with self.assertRaises(ValueError):prior_features(e)

    def test_sequence_keeps_causal_baseline_and_unknown_futures(self):
        e=event()
        raw=dict(frozen_at='2026-12-01T16:00:00+00:00',symbols=['AAPL'],events=[e],bars={},
            sessions=[dict(session_date='2026-12-01',closes_at='2026-12-01T21:00:00+00:00')])
        original=deepcopy(raw);result=compare(raw)
        self.assertEqual(raw,original)
        self.assertEqual(result['baseline']['signals'],1)
        self.assertEqual(result['baseline']['complete'],0)
        self.assertFalse(result['protocol']['new_live_filter'])
        # A later duplicate with a different width must not replace first signal.
        later=deepcopy(e);later['first_strategy_at']='2026-12-01T14:31:00+00:00'
        later['band_expansion'].update(previous_upper=100.9,previous_lower=99.1)
        raw['events'].append(later)
        self.assertAlmostEqual(compare(raw)['events'][0]['prior_width_pct'],2)
