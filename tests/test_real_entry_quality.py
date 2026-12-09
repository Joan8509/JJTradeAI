"""Conditional REAL entry quality; no live clients, messages or private state."""
from copy import deepcopy
from decimal import Decimal
from threading import Event,Thread
from unittest import TestCase
from unittest.mock import Mock

from real_entry_quality import measure,minimum_pct,POST_OPENING_MINIMUM_PCT
from real_live_opportunities import RealOpportunities
from tests import test_real_trade_preparation as preparation


class RealEntryQualityTests(TestCase):
    def tick(self,candle='2026-12-02T15:00:00Z',*,side='SUPERIOR',price='102.015'):
        return dict(signal=dict(candle=candle,side=side),geometry=dict(price=price,upper='102',lower='100'))

    def fixture(self):
        f=preparation.RealPreparationTests();f.setUp();self.addCleanup(f.doCleanups)
        capital=Mock();capital.entry_ready.return_value=True;capital.funding_capacity.return_value=Decimal('100000')
        provider=RealOpportunities(f.h.f.market,capital,clock=lambda:f.h.f.now,signal_reader=f.service,
            post_opening_min_exposure_pct=POST_OPENING_MINIMUM_PCT)
        return provider,f,capital

    def weaken(self,f):
        f.state['tick']['geometry']['price']=102.501
        f.state['tick']['signal']['price']=102.501

    def test_only_first_two_candles_are_exempt_in_both_dst_seasons(self):
        for candle in ('2026-12-02T14:30:00Z','2026-12-02T14:45:00Z','2026-10-30T13:30:00Z','2026-10-30T13:45:00Z'):
            result=measure(self.tick(candle,price='102.001'),'.75')
            self.assertTrue(result['passes']);self.assertTrue(result['opening_exempt'])
        for candle in ('2026-12-02T15:00:00Z','2026-10-30T14:00:00Z','2026-12-02T14:15:00Z'):
            self.assertFalse(measure(self.tick(candle,price='102.001'),'.75')['passes'])

    def test_inclusive_threshold_on_each_side_uses_current_width(self):
        for side,price in (('SUPERIOR','102.015'),('INFERIOR','99.985')):
            r=measure(self.tick(side=side,price=price),'.75')
            self.assertTrue(r['passes']);self.assertEqual(Decimal(r['exposure_pct']),Decimal('.75'))
        self.assertFalse(measure(self.tick(price='102.014999'),'.75')['passes'])
        tick=self.tick(price='102.015');tick['geometry']['lower']='98'
        self.assertFalse(measure(tick,'.75')['passes'])

    def test_invalid_geometry_cannot_gain_an_opening_exemption(self):
        for changes in (dict(price='NaN'),dict(price='Infinity'),dict(price='101'),dict(lower='102')):
            tick=self.tick('2026-12-02T14:30:00Z');tick['geometry'].update(changes)
            with self.assertRaisesRegex(ValueError,'ENTRY_QUALITY_GEOMETRY_INVALID'):measure(tick,'.75')
        for candle in ('2026-12-02T09:30:00','2026-12-02T14:31:00Z'):
            with self.assertRaisesRegex(ValueError,'ENTRY_QUALITY_GEOMETRY_INVALID'):measure(self.tick(candle),'.75')

    def test_configuration_is_validated(self):
        self.assertEqual(minimum_pct('.75'),Decimal('.75'))
        for value in ('NaN','Infinity',0,-1,101,None):
            with self.assertRaisesRegex(ValueError,'ENTRY_QUALITY_CONFIGURATION_INVALID'):minimum_pct(value)

    def test_post_opening_weak_signal_is_rejected_before_quotes_or_preview(self):
        provider,f,capital=self.fixture();self.weaken(f)
        # The original strategy is valid; only the new REAL admission fails.
        f.service._signal('AMZN')
        with self.assertRaisesRegex(ValueError,'ENTRY_BREAKOUT_TOO_SMALL'):provider(f.rows[0])
        f.factory.assert_not_called();capital.funding_capacity.assert_not_called();capital.authorize.assert_not_called()
        self.assertEqual(provider.timing_status()['AMZN']['error_code'],'ENTRY_BREAKOUT_TOO_SMALL')
        self.assertFalse(provider.quality_status()['AMZN']['passes'])

    def test_price_can_qualify_later_without_renewing_first_signal_or_identity(self):
        provider,f,capital=self.fixture();original=f.state['detector_first_at'];self.weaken(f)
        with self.assertRaisesRegex(ValueError,'ENTRY_BREAKOUT_TOO_SMALL'):provider(f.rows[0])
        f.state['tick']['geometry']['price']=104;f.state['tick']['signal']['price']=104
        result=provider(f.rows[0]);self.assertIsNotNone(result)
        self.assertEqual(result['first_signal_at'].isoformat(),original)
        self.assertTrue(provider.signal_current(result['signal_key']))
        self.weaken(f);self.assertFalse(provider.signal_current(result['signal_key']))
        self.assertEqual(f.state['detector_first_at'],original)

    def test_quality_is_revalidated_after_preview(self):
        provider,f,capital=self.fixture();capital.authorize.side_effect=lambda *args:self.weaken(f)
        with self.assertRaisesRegex(ValueError,'ENTRY_BREAKOUT_TOO_SMALL'):provider(f.rows[0])
        capital.authorize.assert_called_once();self.assertFalse(provider._signals)

    def test_default_provider_does_not_apply_the_new_real_policy(self):
        provider,f,capital=self.fixture();self.weaken(f)
        generic=RealOpportunities(f.h.f.market,capital,clock=lambda:f.h.f.now,signal_reader=f.service)
        self.assertIsNone(generic.post_opening_min_exposure_pct)
        self.assertEqual(generic._entry_signal('AMZN')[0]['detector_first_at'],f.state['detector_first_at'])
        self.assertEqual(generic.quality_status(),{})

    def test_busy_quality_diagnostics_never_delay_or_bypass_admission(self):
        provider,f,capital=self.fixture();result=[];finished=Event()
        def read():
            try:result.append(provider._entry_signal('AMZN'))
            finally:finished.set()
        provider._timing_lock.acquire();thread=Thread(target=read)
        try:
            thread.start();self.assertTrue(finished.wait(1),'quality check waited on diagnostics')
            self.assertEqual(len(result),1)
        finally:provider._timing_lock.release();thread.join(2)

    def test_snapshot_mutation_cannot_change_future_admission(self):
        provider,f,capital=self.fixture();provider._entry_signal('AMZN')
        sample=provider.quality_status();sample['AMZN']['passes']=False
        self.assertTrue(provider.quality_status()['AMZN']['passes'])
        before=deepcopy(f.state);self.assertEqual(provider._entry_signal('AMZN')[0]['detector_first_at'],before['detector_first_at'])

    def test_opening_exemption_cannot_bypass_original_strategy_validation(self):
        reader=Mock();reader._signal.side_effect=ValueError('SIGNAL_GEOMETRY_NOT_VALID')
        provider=RealOpportunities(Mock(),Mock(),signal_reader=reader,post_opening_min_exposure_pct='.75')
        with self.assertRaisesRegex(ValueError,'SIGNAL_GEOMETRY_NOT_VALID'):provider._entry_signal('SYNTHETIC')
        self.assertEqual(provider.quality_status(),{})

    def test_busy_quality_diagnostics_cannot_allow_a_weak_entry(self):
        provider,f,capital=self.fixture();self.weaken(f);finished=Event();errors=[]
        def read():
            try:provider._entry_signal('AMZN')
            except ValueError as error:errors.append(str(error))
            finally:finished.set()
        provider._timing_lock.acquire();thread=Thread(target=read)
        try:
            thread.start();self.assertTrue(finished.wait(1))
            self.assertEqual(errors,['ENTRY_BREAKOUT_TOO_SMALL'])
        finally:provider._timing_lock.release();thread.join(2)
