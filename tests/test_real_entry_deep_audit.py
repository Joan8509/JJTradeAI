"""Entry preflight races, advisory-lock contention and confirmed-order wakeups."""
from copy import deepcopy
from datetime import datetime,timedelta
from decimal import Decimal
from threading import Event,Thread
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch

from real_execution_runtime import connect_live_execution,RealExecutionWorker
from real_order_ledger import RealOrderBlocked
from schwab_order_gateway import SchwabOrderGateway
from position_quote_watch import PositionQuoteWatch
from tests import test_real_execution_service as cycle
from tests import test_real_live_adapters as adapters
from tests import test_schwab_order_gateway as transport
from real_automatic_queue import RealAutomaticQueue
from schwab_option_order_request import prepare_option_limit
from real_entry_requote import eligible
from tests import test_real_order_ledger as journal


class ActiveEntryGrantTests(TestCase):
    def setUp(self):
        self.f=cycle.RealExecutionCycleTests();self.f.setUp()
        self.t=transport.OrderGatewayTests();self.t.setUp()
        self.signal=Mock(return_value=True);self.admission=Mock(return_value=True)
        context=SimpleNamespace(binding=self.f.service.binding,account_number='12345678',
            account_hash=transport.ACCOUNT,oauth=self.t.oauth)
        def gateway(**kwargs):
            return SchwabOrderGateway(**kwargs,opener=self.t.opener,
                clock=lambda:0.,sleeper=lambda _:None)
        self.f.service=connect_live_execution(context,quote_contract=self.f.quote,
            entry_ready=lambda:self.f.ready,signal_current=self.signal,ledger=self.f.ledger,
            clock=lambda:self.f.now,entry_admission=self.admission,gateway_factory=gateway)
        self.t.opener.open.return_value=self.t.good_submit()

    def test_live_entry_reads_only_two_new_transport_snapshots_and_posts_once(self):
        with patch.object(self.f.ledger,'requests',wraps=self.f.ledger.requests) as reads:
            row=self.f.enter()
        self.assertEqual(reads.call_count,2)
        self.assertEqual(row['state'],'ACKNOWLEDGED');self.t.opener.open.assert_called_once()
        self.assertEqual(self.signal.call_count,4);self.assertEqual(self.admission.call_count,4)
        self.assertFalse(self.f.service._active_entry_submissions)

    def test_grant_identifies_retracted_signal_without_reading_journal_or_posting(self):
        self.signal.side_effect=[True,False]
        with patch.object(self.f.ledger,'requests',wraps=self.f.ledger.requests) as reads:
            with self.assertRaisesRegex(RealOrderBlocked,'LIVE_ENTRY_SIGNAL_NOT_CURRENT'):self.f.enter()
        reads.assert_not_called();self.t.opener.open.assert_not_called()
        self.assertEqual(next(iter(self.f.vault.data['requests'].values()))['state'],'PREPARED')

    def test_readiness_and_preview_retraction_have_distinct_preflight_causes(self):
        for kind,code in [('ready','LIVE_ENTRY_READINESS_CHANGED'),('preview','LIVE_ENTRY_PREVIEW_NOT_CURRENT')]:
            with self.subTest(kind=kind):
                self.setUp()
                if kind=='preview':self.admission.side_effect=[True,False]
                else:
                    ready=Mock(side_effect=[True,False]);self.f.service.entry_ready=ready
                with self.assertRaisesRegex(RealOrderBlocked,code):self.f.enter()
                self.t.opener.open.assert_not_called()

    def test_durable_claim_still_blocks_account_changes_uncertain_orders_and_expiry(self):
        for kind in ('uncertain','account','expired'):
            with self.subTest(kind=kind):
                self.setUp();begin=self.f.ledger.begin_submit
                def changed(binding,identity):
                    row=self.f.vault.data['requests'][identity]
                    if kind=='uncertain':
                        other=deepcopy(row);other.update(id='f'*32,state='UNCERTAIN')
                        self.f.vault.data['requests'][other['id']]=other
                    elif kind=='account':row['account']='b'*64
                    else:self.f.now+=timedelta(seconds=10)
                    return begin(binding,identity)
                self.f.ledger.begin_submit=changed
                with self.assertRaises(RealOrderBlocked):self.f.enter()
                self.t.opener.open.assert_not_called()

    def test_changed_durable_request_or_new_hold_after_grant_never_reaches_http(self):
        for kind in ('quantity','limit','hold'):
            with self.subTest(kind=kind):
                self.setUp();begin=self.f.ledger.begin_submit
                def changed(binding,identity):
                    row=begin(binding,identity)
                    if kind=='hold':self.f.vault.data['requests'][identity]['external_close_hold']=['SYNTHETIC']
                    else:self.f.vault.data['requests'][identity][kind]=3 if kind=='quantity' else '1.01'
                    return row
                self.f.ledger.begin_submit=changed
                row=self.f.enter()
                self.assertEqual(row['state'],'EXPIRED');self.assertIn('ORDER_HTTP_NOT_ATTEMPTED',row['issues'])
                self.t.opener.open.assert_not_called()

    def test_final_guard_sees_manual_hold_or_signal_retraction_during_oauth(self):
        for kind in ('signal','hold','ready','preview','expired'):
            with self.subTest(kind=kind):
                self.setUp()
                def auth(_):
                    if kind=='signal':self.signal.return_value=False
                    elif kind=='ready':self.f.ready=False
                    elif kind=='preview':self.admission.return_value=False
                    elif kind=='expired':self.f.now+=timedelta(seconds=10)
                    else:next(iter(self.f.vault.data['requests'].values()))['external_close_hold']=['SYNTHETIC']
                    return 'SYNTHETIC_ACCESS'
                self.t.oauth.access.side_effect=auth
                row=self.f.enter();self.assertEqual(row['state'],'EXPIRED')
                self.t.opener.open.assert_not_called()

    def test_finished_or_foreign_dispatch_cannot_reuse_in_memory_draft(self):
        row=self.f.enter();grant=self.f.service.coordinator.grant
        self.assertFalse(grant(self.f.service.binding,row['id'],'SUBMIT'))
        self.assertFalse(grant('b'*64,row['id'],'SUBMIT'))
        self.assertFalse(self.f.service.active_entry_grant(self.f.service.binding,'f'*32))
        self.t.opener.open.assert_called_once()

    def test_timeout_remains_uncertain_and_never_receives_automatic_second_post(self):
        self.t.opener.open.side_effect=TimeoutError('SYNTHETIC_PRIVATE')
        row=self.f.enter();self.assertEqual(row['state'],'UNCERTAIN')
        self.assertFalse(self.f.service.coordinator.grant(self.f.service.binding,row['id'],'SUBMIT'))
        self.t.opener.open.assert_called_once()


class AdvisoryIsolationTests(TestCase):
    def test_busy_preparation_diagnostics_cannot_delay_valid_selection_or_its_failure(self):
        for fail in (False,True):
            with self.subTest(fail=fail):
                fixture=adapters.LiveAdapterTests();fixture.setUp()
                self.addCleanup(fixture.doCleanups)
                provider,f,_,_,capital=fixture.two_choices(Decimal('100000'))
                if fail:capital.authorize.side_effect=ValueError('LIVE_PREVIEW_NOT_ACCEPTED')
                finished=Event();results=[];errors=[]
                def run():
                    try:results.append(provider(f.rows[0]))
                    except Exception as error:errors.append(str(error))
                    finally:finished.set()
                provider._timing_lock.acquire();worker=Thread(target=run)
                try:
                    worker.start();self.assertTrue(finished.wait(1),'proposal waited for display diagnostics')
                    self.assertEqual(provider.timing_status(),{});self.assertEqual(provider.attempt_status(),{})
                    if fail:self.assertEqual(errors,['LIVE_PREVIEW_NOT_ACCEPTED'])
                    else:self.assertIsNotNone(results[0]);self.assertTrue(provider.signal_current(results[0]['signal_key']))
                finally:provider._timing_lock.release();worker.join(2)

    def test_busy_position_display_does_not_delay_bid_or_lose_async_attempt_record(self):
        f=cycle.RealExecutionCycleTests();f.setUp();recorder=Mock()
        watch=PositionQuoteWatch(clock=lambda:f.now,monotonic=lambda:0.,recorder=recorder)
        finished=Event();watch.lock.acquire()
        def record():
            watch.event('SYNTHETIC','RESPONSE',started_at=f.now.isoformat(),started=0.,quote=Mock(quote_timestamp=f.now,bid=.8))
            finished.set()
        worker=Thread(target=record)
        try:
            worker.start();self.assertTrue(finished.wait(1),'quote waited for position display')
            self.assertTrue(watch.status()['busy']);recorder.record_watch.assert_called_once()
        finally:watch.lock.release();worker.join(2)


class ConfirmationWakeupTests(TestCase):
    def test_confirmed_cancel_fill_or_terminal_state_wakes_entry_and_exit_without_waiting(self):
        for result in (dict(state='CANCELED'),dict(state='REJECTED'),dict(state='EXPIRED'),dict(state='FILLED',fills={'synthetic':1})):
            with self.subTest(result=result):
                execution=Mock(binding='a'*64);worker=RealExecutionWorker(Mock(),execution,Mock(),separate_observation=True)
                def observe():worker._stop.set();return [result]
                execution.observe_orders.side_effect=observe
                worker._loop('orders',1.)
                self.assertTrue(worker._wake.is_set());self.assertTrue(worker._exit_wake.is_set())

    def test_pending_cancel_or_uncertain_state_is_not_a_recovery_wakeup(self):
        for state in ('PENDING_CANCEL','CANCEL_UNCERTAIN','UNCERTAIN','WORKING'):
            with self.subTest(state=state):
                execution=Mock(binding='a'*64);worker=RealExecutionWorker(Mock(),execution,Mock(),separate_observation=True)
                def observe():worker._stop.set();return [dict(state=state)]
                execution.observe_orders.side_effect=observe
                worker._loop('orders',1.)
                self.assertFalse(worker._wake.is_set());self.assertFalse(worker._exit_wake.is_set())


class ProvenUnsentRecoveryTests(TestCase):
    def setUp(self):
        self.f=cycle.RealExecutionCycleTests();self.f.setUp();self.f.service.entry_requote_enabled=True
        self.store=journal.Vault();self.queue=RealAutomaticQueue(store_factory=lambda:self.store,clock=lambda:self.f.now)
        self.queue.arm(journal.BINDING,[dict(symbol='AAPL',quantity=2,target='20'),dict(symbol='MSFT',quantity=1,target='10')],
            session_open=self.f.now,session_close=self.f.end,execution_ready=lambda:True,first_entry_only=True)
        self.f.now+=timedelta(seconds=1);self.first=self.f.now
        def proposal(row):
            if row['symbol']!='AAPL':return None
            draft=prepare_option_limit(self.f.quote(cycle.options.contract().snapshot.symbol),instruction='BUY_TO_OPEN',
                quantity=2,now=self.f.now,valid_until=min(self.first+timedelta(seconds=30),self.f.now+timedelta(seconds=10)))
            return dict(signal_key='SYNTHETIC_UNSENT',draft=draft,first_signal_at=self.first,
                source_at=self.f.now,session_close=self.f.end,target='20')
        self.provider=Mock(side_effect=proposal)

    def step(self):return self.queue.step(journal.BINDING,self.f.service,self.provider,monitor=False)

    def unsent(self):
        self.f.coordinator.grant=lambda *args:False
        self.step();self.buy=self.f.ledger.requests(journal.BINDING)[0]
        self.assertEqual(self.buy['issues'],['LOCAL_REQUEST_NOT_DISPATCHED'])
        self.assertTrue(eligible(self.buy,self.f.now));self.f.gateway.submit.assert_not_called()

    def test_failed_preflight_keeps_first_company_and_recovers_same_event_once(self):
        self.unsent();plan=self.queue.read(journal.BINDING)
        self.assertEqual(plan['entry_owner'],plan['rows'][0]['id']);self.assertEqual(plan['rows'][0]['request_id'],self.buy['id'])
        self.f.now+=timedelta(seconds=1);self.f.ask='1.01';self.f.bid='1.00'
        self.f.coordinator.grant=lambda *args:True;self.step()
        rows=self.f.ledger.requests(journal.BINDING);self.assertEqual(len(rows),2)
        retry=rows[-1];self.assertEqual(retry['entry_retry_of'],self.buy['id'])
        self.assertEqual(retry['contract'],self.buy['contract']);self.assertEqual(retry['quantity'],2)
        self.assertEqual(retry['limit'],'1.01');self.assertEqual(retry['entry_signal'],self.buy['entry_signal'])
        self.assertLessEqual(datetime.fromisoformat(retry['expires_at']),self.first+timedelta(seconds=30))
        self.assertEqual(self.provider.call_count,2);self.f.gateway.submit.assert_called_once()

    def test_gateway_proof_of_no_http_can_recover_but_unknown_delivery_cannot(self):
        from schwab_order_gateway import OrderNotDispatched
        for failure,recover in ((OrderNotDispatched('ORDER_GATEWAY_NOT_READY'),True),(TimeoutError(),False)):
            with self.subTest(recover=recover):
                self.setUp();self.f.gateway.submit.side_effect=failure;self.step()
                initial=self.f.ledger.requests(journal.BINDING)[0]
                self.assertEqual(eligible(initial,self.f.now),recover)
                self.f.gateway.submit.side_effect=None;self.f.gateway.submit.return_value='101';self.step();self.step()
                self.assertEqual(self.f.gateway.submit.call_count,2 if recover else 1)

    def test_pause_expiry_missing_signal_and_bad_preview_block_unsent_recovery(self):
        for kind in ('pause','expired','signal','preview'):
            with self.subTest(kind=kind):
                self.setUp();self.unsent();self.f.coordinator.grant=lambda *args:True
                if kind=='pause':self.queue.pause(journal.BINDING)
                elif kind=='expired':self.f.now=self.first+timedelta(seconds=30)
                elif kind=='signal':self.provider.side_effect=None;self.provider.return_value=None
                else:self.provider.side_effect=ValueError('LIVE_PREVIEW_NOT_ACCEPTED')
                self.step();self.step();self.f.gateway.submit.assert_not_called()

    def test_second_local_failure_cannot_create_third_attempt(self):
        self.unsent();self.step();self.step();self.step()
        rows=self.f.ledger.requests(journal.BINDING)
        self.assertEqual(len(rows),2);self.assertEqual(rows[-1]['entry_retry_of'],self.buy['id'])
        self.f.gateway.submit.assert_not_called()

    def test_changed_local_proof_after_recovery_prepare_blocks_the_claim(self):
        for kind in ('broker_id','fill','issue'):
            with self.subTest(kind=kind):
                self.setUp();self.unsent();self.f.coordinator.grant=lambda *args:True
                original=self.f.ledger.begin_submit
                def changed(binding,identity):
                    parent=self.f.vault.data['requests'][self.buy['id']]
                    if kind=='broker_id':parent['broker_id']='999'
                    elif kind=='fill':parent['fills']={'synthetic':dict(quantity=1,price='1',time=self.f.now.isoformat())}
                    else:parent['issues']=['UNKNOWN_HTTP_RESULT']
                    return original(binding,identity)
                self.f.ledger.begin_submit=changed;self.step();self.step();self.f.gateway.submit.assert_not_called()

    def test_expired_without_exact_proof_or_broker_expiry_never_qualifies(self):
        self.unsent()
        for change in (dict(issues=[]),dict(issues=['ORDER_HTTP_NOT_ATTEMPTED']),dict(issues=['UNKNOWN_ERROR']),
                       dict(broker_id='100'),dict(state='SUBMITTING'),dict(terminal_state=None),
                       dict(entry_signal=None),dict(entry_retry_of='f'*32),dict(instruction='SELL_TO_CLOSE')):
            with self.subTest(change=change):self.assertFalse(eligible(dict(self.buy,**change),self.f.now))

    def test_opt_out_keeps_previous_no_recovery_behavior(self):
        self.f.service.entry_requote_enabled=False;self.f.coordinator.grant=lambda *args:False
        self.step();self.step()
        self.assertEqual(len(self.f.ledger.requests(journal.BINDING)),1);self.f.gateway.submit.assert_not_called()
