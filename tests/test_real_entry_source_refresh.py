"""Current signal handoff and pending BUY quotes through production adapters."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from threading import Event, Thread
from unittest import TestCase
from unittest.mock import Mock

from real_order_ledger import RealOrderBlocked
from real_exit_inputs import OwnedPositionPrices
from tests import test_real_execution_service as cycle
from tests import test_real_entry_requote as requote
from tests import test_real_live_adapters as adapters
from types import SimpleNamespace
from real_execution_runtime import RealExecutionWorker,connect_live_execution


class SourceHandoffTests(TestCase):
    def setUp(self):
        self.f=cycle.RealExecutionCycleTests();self.f.setUp()
        self.first=self.f.now-timedelta(seconds=5)
        self.source=self.f.now-timedelta(seconds=4)
        self.proof=dict(first_signal_at=self.first,source_at=self.f.now,session_close=self.f.end)
        self.f.service.entry_signal_source=Mock(side_effect=lambda key:dict(self.proof))

    def enter(self):
        return self.f.enter(first_signal_at=self.first,source_at=self.source)

    def test_fresh_same_signal_reuses_prepared_contract_without_renewing_original_clock(self):
        self.f.service.signal_current=Mock(side_effect=AssertionError('REDUNDANT_SIGNAL_READ'))
        row=self.enter()
        self.assertEqual(row['state'],'ACKNOWLEDGED')
        self.assertEqual(row['entry_signal']['first_at'],self.first.isoformat())
        self.assertLessEqual(row['expires_at'],(self.first+timedelta(seconds=30)).isoformat())
        self.f.service.entry_signal_source.assert_called_once_with('AAPL:CANDLE:CALL')
        self.f.gateway.submit.assert_called_once()

    def test_original_expired_window_is_never_refreshed(self):
        self.f.now=self.first+timedelta(seconds=30)
        with self.assertRaises(RealOrderBlocked):self.enter()
        self.f.service.entry_signal_source.assert_not_called()
        self.f.gateway.submit.assert_not_called()

    def test_replaced_clock_session_stale_future_backward_or_missing_proof_never_sends(self):
        original=dict(self.proof)
        invalid=[dict(original,first_signal_at=self.first+timedelta(seconds=1)),
                 dict(original,session_close=self.f.end+timedelta(seconds=1)),
                 dict(original,source_at=self.source),
                 dict(original,source_at=self.f.now+timedelta(microseconds=1)),
                 dict(original,source_at=self.source-timedelta(microseconds=1)),None,{}]
        for proof in invalid:
            with self.subTest(proof=proof):
                self.f.service.entry_signal_source=Mock(return_value=proof)
                with self.assertRaises(RealOrderBlocked):self.enter()
                self.f.gateway.submit.assert_not_called()

    def test_expiry_during_authoritative_read_stops_dispatch(self):
        def expired(key):
            self.f.now=self.first+timedelta(seconds=30)
            return dict(self.proof,source_at=self.f.now)
        self.f.service.entry_signal_source=expired
        with self.assertRaises(RealOrderBlocked):self.enter()
        self.f.gateway.submit.assert_not_called()

    def test_current_source_does_not_override_readiness_preview_or_exact_ask(self):
        for condition in ('readiness','preview','ask'):
            with self.subTest(condition=condition):
                self.setUp()
                if condition=='readiness':self.f.ready=False
                elif condition=='preview':self.f.service.entry_admission=lambda draft:False
                else:
                    self.f.service.entry_quote_provider=lambda symbol:replace(self.f.quote(symbol),
                        snapshot=replace(self.f.quote(symbol).snapshot,ask=1.01))
                with self.assertRaises(RealOrderBlocked):self.enter()
                self.f.gateway.submit.assert_not_called()

    def test_transport_guard_still_rechecks_signal_after_handoff(self):
        self.f.service.signal_current=Mock(return_value=False)
        def dispatch(row):
            self.assertFalse(self.f.service.commit_guard(row,'SUBMIT'))
            return '101'
        self.f.gateway.submit.side_effect=dispatch
        self.enter()
        self.f.service.signal_current.assert_called_once()


class ProviderSourceTests(TestCase):
    def setUp(self):
        fixture=adapters.LiveAdapterTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        self.provider,self.f,*_=fixture.two_choices(Decimal('100000'))
        self.proposal=self.provider(self.f.rows[0]);self.assertIsNotNone(self.proposal)

    def test_same_identity_reads_latest_source_without_chain_preview_or_clock_renewal(self):
        initial=self.proposal
        chain_calls=self.provider.market.get_catalog_chain.call_count
        preview_calls=self.provider.capital.authorize.call_count
        self.f.h.f.now+=timedelta(seconds=2)
        for field in ('source_timestamp','received_at','checked_at'):
            self.f.state['tick'][field]=self.f.h.f.now.isoformat()
        self.f.state['runtime']['heartbeat']=self.f.h.f.now.isoformat()
        source=self.provider.current_entry_source(initial['signal_key'])
        self.assertEqual(source['source_at'],self.f.h.f.now)
        self.assertEqual(source['first_signal_at'],initial['first_signal_at'])
        self.assertEqual(source['session_close'],initial['session_close'])
        self.assertEqual(self.provider.market.get_catalog_chain.call_count,chain_calls)
        self.assertEqual(self.provider.capital.authorize.call_count,preview_calls)
        self.assertTrue(self.provider.signal_current(initial['signal_key']))
        self.assertIsNone(self.provider.current_entry_source('UNKNOWN'))

    def test_new_identity_cannot_rescue_original_proposal(self):
        self.f.state['detector_first_at']=(self.f.h.f.now-timedelta(seconds=1)).isoformat()
        self.assertIsNone(self.provider.current_entry_source(self.proposal['signal_key']))

    def test_withdrawn_or_stale_signal_still_fails(self):
        self.f.h.f.now+=timedelta(seconds=4)
        self.assertFalse(self.provider.signal_current(self.proposal['signal_key']))


class PendingReaderIntegrationTests(TestCase):
    def test_factory_keeps_pending_quotes_independent_when_exit_reader_is_replaced(self):
        context=SimpleNamespace(binding='a'*64,account_number='12345678',account_hash='SYNTHETIC',oauth=Mock())
        source=Mock();pending=Mock();owned=Mock()
        service=connect_live_execution(context,quote_contract=Mock(),entry_ready=Mock(),signal_current=Mock(),
            ledger=Mock(),gateway_factory=Mock(),entry_signal_source=source,pending_entry_quote_provider=pending)
        service.quote_contract=owned
        self.assertIs(service.entry_signal_source,source)
        self.assertIs(service.pending_entry_quote_provider,pending)
        source.assert_not_called();pending.assert_not_called();context.oauth.access.assert_not_called()

    def test_unfilled_buy_uses_its_own_quote_reader_and_waits_for_confirmed_cancel(self):
        f=requote.RequoteTests();f.setUp()
        prices=OwnedPositionPrices(f.f.ledger,f.f.service.binding,f.f.quote,clock=lambda:f.f.now)
        f.f.service.quote_contract=prices.current
        f.f.service.pending_entry_quote_provider=Mock(side_effect=f.f.quote)
        f.f.broker(f.buy,0);f.f.service.observe_orders()
        f.f.now+=timedelta(seconds=2);f.f.ask='1.01';f.f.bid='1.00'
        # Owned-position publication has no quote before a BUY fill.
        with self.assertRaises(Exception):prices.current(f.buy['contract'])
        f.f.service.observe_pending_entry_quotes()
        f.f.service.pending_entry_quote_provider.assert_called_once_with(f.buy['contract'])
        f.f.gateway.cancel.assert_not_called()
        f.f.service.observe_orders();f.f.gateway.cancel.assert_called_once()
        self.assertEqual(f.f.gateway.submit.call_count,1)
        f.step();self.assertEqual(f.f.gateway.submit.call_count,1)
        f.cancel();f.f.service.entry_quote_provider=f.f.quote
        f.step();self.assertEqual(f.f.gateway.submit.call_count,2)
        second=f.f.ledger.requests(f.f.service.binding)[-1]
        self.assertEqual(second['entry_retry_of'],f.buy['id'])
        self.assertEqual(second['entry_signal']['first_at'],f.first.isoformat())

    def test_slow_pending_reader_cannot_hold_fill_reconciliation(self):
        f=requote.RequoteTests();f.setUp();f.f.broker(f.buy,0)
        f.f.service.observe_orders();f.f.now+=timedelta(seconds=2)
        started=Event();release=Event();observed=Event()
        def slow(symbol):started.set();release.wait(3);return f.f.quote(symbol)
        f.f.service.pending_entry_quote_provider=slow
        watcher=Thread(target=f.f.service.observe_pending_entry_quotes)
        observer=Thread(target=lambda:(f.f.service.observe_orders(),observed.set()))
        try:
            watcher.start();self.assertTrue(started.wait(1))
            f.f.broker(f.buy,2,'FILLED');observer.start()
            self.assertTrue(observed.wait(1))
            self.assertEqual(f.f.ledger.requests(f.f.service.binding)[0]['state'],'FILLED')
        finally:release.set();watcher.join(4);observer.join(4)

    def test_status_distinguishes_loaded_adapters_from_configuration(self):
        f=cycle.RealExecutionCycleTests();f.setUp()
        worker=RealExecutionWorker(Mock(),f.service,Mock())
        self.assertEqual(worker.status()['entry_source_refresh_revision'],0)
        self.assertEqual(worker.status()['pending_entry_quote_reader_revision'],0)
        f.service.entry_signal_source=lambda key:None
        f.service.pending_entry_quote_provider=f.quote
        self.assertEqual(worker.status()['entry_source_refresh_revision'],1)
        self.assertEqual(worker.status()['pending_entry_quote_reader_revision'],1)
