"""Authorized maximum exposure; actual provider revalidates without waiting."""
from decimal import Decimal
from threading import Event,Thread
from unittest import TestCase
from unittest.mock import Mock
from real_entry_quality import measure,MAXIMUM_EXPOSURE_PCT
from real_live_opportunities import RealOpportunities
from tests import test_real_trade_preparation as preparation


class EntryProximityTests(TestCase):
    def tick(self,side='SUPERIOR',price='102.1',candle='2026-12-02T15:00:00Z'):
        return dict(signal=dict(side=side,candle=candle),geometry=dict(price=price,upper='102',lower='100'))

    def fixture(self):
        f=preparation.RealPreparationTests();f.setUp();self.addCleanup(f.doCleanups)
        capital=Mock();capital.entry_ready.return_value=True;capital.funding_capacity.return_value=Decimal('100000')
        provider=RealOpportunities(f.h.f.market,capital,clock=lambda:f.h.f.now,signal_reader=f.service,
            post_opening_min_exposure_pct='.75',maximum_exposure_pct=MAXIMUM_EXPOSURE_PCT)
        self.price(f,102.6)
        return provider,f,capital

    def price(self,f,value):
        f.state['tick']['geometry']['price']=value;f.state['tick']['signal']['price']=value

    def test_inclusive_maximum_is_symmetric_for_call_and_put(self):
        for side,at,beyond in (('SUPERIOR','102.1','102.1000001'),('INFERIOR','99.9','99.8999999')):
            r=measure(self.tick(side,at),'.75',maximum='5')
            self.assertTrue(r['passes']);self.assertEqual(Decimal(r['exposure_pct']),5)
            r=measure(self.tick(side,beyond),'.75',maximum='5')
            self.assertFalse(r['passes']);self.assertEqual(r['rejection_code'],'ENTRY_BREAKOUT_TOO_EXTENDED')

    def test_authorized_first_two_candles_exempt_both_minimum_and_maximum(self):
        for candle in ('2026-12-02T14:30:00Z','2026-12-02T14:45:00Z','2026-10-30T13:30:00Z','2026-10-30T13:45:00Z'):
            self.assertTrue(measure(self.tick(price='102.001',candle=candle),'.75',maximum='5')['passes'])
            r=measure(self.tick(price='102.101',candle=candle),'.75',maximum='5')
            self.assertTrue(r['passes']);self.assertTrue(r['opening_exempt'])
            self.assertTrue(r['maximum_opening_exempt'])
            self.assertIsNone(r['maximum_pct']);self.assertEqual(r['configured_maximum_pct'],'5')

    def test_opening_cap_exception_is_symmetric_and_later_candles_keep_cap(self):
        for candle in ('2026-12-02T14:30:00Z','2026-12-02T14:45:00Z'):
            for side,price in (('SUPERIOR','102.6'),('INFERIOR','99.4')):
                self.assertTrue(measure(self.tick(side,price,candle),'.75',maximum='5')['passes'])
        for candle in ('2026-12-02T15:00:00Z','2026-12-02T20:45:00Z','2026-10-30T14:00:00Z'):
            for side,price in (('SUPERIOR','102.6'),('INFERIOR','99.4')):
                r=measure(self.tick(side,price,candle),'.75',maximum='5')
                self.assertFalse(r['passes']);self.assertFalse(r['maximum_opening_exempt'])
                self.assertEqual(r['maximum_pct'],'5')

    def test_exception_uses_official_candle_and_preserves_original_signal_objects(self):
        from datetime import datetime,timezone
        state={'detector_first_at':'2026-12-02T14:59:55+00:00'}
        tick=self.tick(price='102.6',candle='2026-12-02T14:45:00Z')
        deadline=datetime(2026,12,2,15,0,25,tzinfo=timezone.utc)
        reader=Mock();reader._signal.return_value=(state,tick,deadline)
        provider=RealOpportunities(Mock(),Mock(),signal_reader=reader,
            clock=lambda:datetime(2026,12,2,15,0,tzinfo=timezone.utc),
            post_opening_min_exposure_pct='.75',maximum_exposure_pct='5')
        got=provider._entry_signal('AAPL')
        self.assertIs(got[0],state);self.assertIs(got[1],tick);self.assertIs(got[2],deadline)
        self.assertTrue(provider.quality_status()['AAPL']['maximum_opening_exempt'])

    def test_opening_exception_never_bypasses_original_signal_failure(self):
        reader=Mock();reader._signal.side_effect=ValueError('SIGNAL_ENTRY_WINDOW_EXPIRED')
        provider=RealOpportunities(Mock(),Mock(),signal_reader=reader,
            post_opening_min_exposure_pct='.75',maximum_exposure_pct='5')
        with self.assertRaisesRegex(ValueError,'SIGNAL_ENTRY_WINDOW_EXPIRED'):provider._entry_signal('AAPL')
        self.assertEqual(provider.quality_status(),{})

    def test_weekend_cannot_gain_opening_cap_exception(self):
        r=measure(self.tick(price='102.6',candle='2026-12-12T14:30:00Z'),'.75',maximum='5')
        self.assertFalse(r['passes']);self.assertFalse(r['maximum_opening_exempt'])

    def test_geometry_uses_current_band_width(self):
        tick=self.tick(price='102.11')
        self.assertFalse(measure(tick,'.75',maximum='5')['passes'])
        tick['geometry']['lower']='98'
        self.assertTrue(measure(tick,'.75',maximum='5')['passes'])

    def test_configuration_cannot_silently_disable_cap(self):
        for value in ('NaN','Infinity',0,-1,101):
            with self.assertRaisesRegex(ValueError,'ENTRY_QUALITY_CONFIGURATION_INVALID'):
                RealOpportunities(Mock(),Mock(),signal_reader=Mock(),post_opening_min_exposure_pct='.75',maximum_exposure_pct=value)
        for minimum,maximum in ((None,'5'),('6','5')):
            with self.assertRaisesRegex(ValueError,'ENTRY_QUALITY_CONFIGURATION_INVALID'):
                RealOpportunities(Mock(),Mock(),signal_reader=Mock(),post_opening_min_exposure_pct=minimum,maximum_exposure_pct=maximum)

    def test_extended_signal_rejected_before_quote_funding_or_preview(self):
        provider,f,capital=self.fixture();self.price(f,104)
        f.service._signal('AMZN') # base strategy remains valid
        with self.assertRaisesRegex(ValueError,'ENTRY_BREAKOUT_TOO_EXTENDED'):provider(f.rows[0])
        f.factory.assert_not_called();capital.funding_capacity.assert_not_called();capital.authorize.assert_not_called()
        self.assertEqual(provider.timing_status()['AMZN']['error_code'],'ENTRY_BREAKOUT_TOO_EXTENDED')

    def test_cap_revalidated_after_preview_before_proposal(self):
        provider,f,capital=self.fixture();capital.authorize.side_effect=lambda *args:self.price(f,104)
        with self.assertRaisesRegex(ValueError,'ENTRY_BREAKOUT_TOO_EXTENDED'):provider(f.rows[0])
        capital.authorize.assert_called_once();self.assertFalse(provider._signals)

    def test_signal_guard_revalidates_cap_without_renewing_clock(self):
        provider,f,_=self.fixture();original=f.state['detector_first_at']
        result=provider(f.rows[0]);self.assertTrue(provider.signal_current(result['signal_key']))
        self.price(f,104);self.assertFalse(provider.signal_current(result['signal_key']))
        self.price(f,102.6);self.assertTrue(provider.signal_current(result['signal_key']))
        self.assertEqual(original,f.state['detector_first_at'])
        self.assertEqual(result['first_signal_at'].isoformat(),original)

    def test_busy_diagnostics_do_not_delay_or_bypass_cap(self):
        provider,f,_=self.fixture();self.price(f,104);finished=Event();errors=[]
        def read():
            try:provider._entry_signal('AMZN')
            except ValueError as e:errors.append(str(e))
            finally:finished.set()
        provider._timing_lock.acquire();thread=Thread(target=read)
        try:
            thread.start();self.assertTrue(finished.wait(1))
            self.assertEqual(errors,['ENTRY_BREAKOUT_TOO_EXTENDED'])
        finally:provider._timing_lock.release();thread.join(2)

    def test_no_cap_for_generic_provider_or_existing_minimum_only_policy(self):
        self.assertTrue(measure(self.tick(price='104'),'.75')['passes'])
        provider,f,capital=self.fixture()
        generic=RealOpportunities(f.h.f.market,capital,clock=lambda:f.h.f.now,signal_reader=f.service)
        self.price(f,104);generic._entry_signal('AMZN')
        self.assertIsNone(generic.maximum_exposure_pct)
