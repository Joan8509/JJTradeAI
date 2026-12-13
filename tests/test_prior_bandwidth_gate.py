"""Authorized prior separation must precede widening, alerts and REAL admission."""
from unittest import TestCase
from bollinger_expansion import (prior_bandwidth_pct, expansion_evidence,
    MINIMUM_PRIOR_BANDWIDTH_PCT)
from bollinger_phone_worker import detect_values
from real_trade_preparation import RealPreparationSession
from tests.test_strategy_diagnostics import snapshot, NOW
from strategy_diagnostics import describe


class PriorBandwidthGateTests(TestCase):
    def detect(self, width, side='SUPERIOR', widening=.1):
        pu,pl=100+width/2,100-width/2
        u,l=pu+widening,pl-widening
        return detect_values(100,pu,pl,100,u+.05 if side=='SUPERIOR' else l-.05,
            u,l,100.01 if side=='SUPERIOR' else 99.99,
            opening=100,opening_upper=pu,opening_lower=pl)

    def test_inclusive_minimum_in_both_directions(self):
        self.assertEqual(MINIMUM_PRIOR_BANDWIDTH_PCT,.75)
        for side in ('SUPERIOR','INFERIOR'):
            self.assertEqual(self.detect(.75,side),side)
            self.assertIsNone(self.detect(.749,side))
            self.assertEqual(self.detect(.751,side),side)

    def test_current_widening_cannot_rescue_insufficient_prior_separation(self):
        self.assertIsNone(self.detect(.5,widening=10))
        self.assertAlmostEqual(prior_bandwidth_pct(100.25,99.75),.5)

    def test_separation_never_replaces_each_band_opening_or_inside_open(self):
        self.assertIsNone(detect_values(100,101,99,100,102,101.1,99.01,100.1,
            opening=100,opening_upper=101,opening_lower=99))
        self.assertIsNone(detect_values(100,101,99,100,103,102,98,100.1,
            opening=101.01,opening_upper=102,opening_lower=98))

    def test_scale_invariant_and_uses_midpoint_not_signal_price(self):
        self.assertEqual(prior_bandwidth_pct(100.375,99.625),.75)
        self.assertEqual(prior_bandwidth_pct(1003.75,996.25),.75)
        evidence=expansion_evidence(110,90,100.25,99.75)
        self.assertEqual(evidence['prior_bandwidth_pct'],.5)
        self.assertEqual(evidence['minimum_prior_bandwidth_pct'],.75)
        self.assertEqual(evidence['prior_bandwidth_revision'],1)

    def test_invalid_prior_geometry_rejected(self):
        for u,l in ((float('nan'),99),(100,float('inf')),(100,100),(100,101),(1,-1)):
            with self.assertRaises(ValueError):prior_bandwidth_pct(u,l)

    def test_dashboard_explains_narrow_reference_even_if_new_width_is_large(self):
        s=snapshot();g=s['ticks']['QQQ']['geometry']
        g.update(previous_upper=150.3,previous_lower=149.7)
        r=describe(s,'QQQ',NOW)
        self.assertIn('prior_bandwidth',r['missing'])
        self.assertIsNone(r['geometry_side'])

    def test_real_revalidation_rejects_old_claim_of_signal_with_narrow_reference(self):
        # Test the authoritative preparation guard after normal state validation.
        from unittest.mock import patch
        s=snapshot();tick=s['ticks']['QQQ']
        tick.update(opening=150)
        tick['signal'].update(price=204,candle=NOW.isoformat())
        tick['geometry'].update(previous_upper=150.3,previous_lower=149.7)
        session=RealPreparationSession(clock=lambda:NOW,read_state=lambda symbol:s)
        with patch('manual_trade_service.current_manual_signal',return_value=tick):
            with self.assertRaisesRegex(ValueError,'SIGNAL_GEOMETRY_NOT_VALID'):
                session._signal('QQQ')
