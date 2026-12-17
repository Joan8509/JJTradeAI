"""Independent exit inputs, stale data, atomic scheduling and exact guard reasons."""
from datetime import timedelta
from dataclasses import replace
from copy import deepcopy
from threading import Event,Thread
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch
from pathlib import Path
import sqlite3,tempfile,time
from real_exit_inputs import ExitCalendar,OwnedPositionPrices,OfficialExitSessionReader
from real_execution_runtime import RealExecutionWorker,connect_live_execution
from real_order_ledger import RealOrderBlocked
from real_live_commands import CommandExecution
from tests import test_real_execution_service as cycle
from tests import test_real_automatic_queue as queues
from tests import test_schwab_order_gateway as transport
from tests import test_real_live_adapters as capital
from tests import test_real_entry_requote as requotes


class OfficialExitSessionReaderTests(TestCase):
    def setUp(self):
        self.fixture=cycle.RealExecutionCycleTests();self.fixture.setUp()
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.path=Path(self.directory.name)/'calendar.db'
        self.writer=sqlite3.connect(self.path);self.addCleanup(self.writer.close)
        self.writer.execute('CREATE TABLE market_sessions(session_date TEXT PRIMARY KEY,opens_at TEXT,closes_at TEXT)')
        self.writer.execute('INSERT INTO market_sessions VALUES (?,?,?)',
            (self.fixture.now.date().isoformat(),self.fixture.now.isoformat(),self.fixture.end.isoformat()))
        self.writer.commit();self.reader=OfficialExitSessionReader(self.path);self.addCleanup(self.reader.close)

    def test_connection_reuse_still_reads_every_commit_and_releases_snapshot(self):
        connect=sqlite3.connect
        with patch('real_exit_inputs.sqlite3.connect',wraps=connect) as opened:
            self.assertEqual(self.reader(self.fixture.now)[1],self.fixture.end)
            revised=self.fixture.end-timedelta(hours=1)
            self.writer.execute('UPDATE market_sessions SET closes_at=?',(revised.isoformat(),));self.writer.commit()
            self.assertEqual(self.reader(self.fixture.now)[1],revised)
            self.assertEqual(opened.call_count,1)
        self.assertFalse(self.reader._local.db.in_transaction)
        self.assertEqual(self.reader._local.db.execute('PRAGMA query_only').fetchone(),(1,))
        with self.assertRaises(sqlite3.OperationalError):self.reader._local.db.execute('DELETE FROM market_sessions')

    def test_lock_failure_invalidates_calendar_and_recovers_only_after_fresh_read(self):
        calendar=ExitCalendar(self.reader,clock=lambda:self.fixture.now)
        calendar.step();self.writer.execute('BEGIN EXCLUSIVE')
        try:
            with self.assertRaises(RealOrderBlocked):calendar.step()
            with self.assertRaises(RealOrderBlocked):calendar.session(self.fixture.now)
            self.assertFalse(self.reader._local.db.in_transaction)
        finally:self.writer.rollback()
        calendar.step();self.assertEqual(calendar.session(self.fixture.now)[1],self.fixture.end)

    def test_changed_database_does_not_reuse_old_connection_or_success(self):
        self.reader(self.fixture.now);self.reader.database=Path(self.directory.name)/'missing.db'
        with self.assertRaises(FileNotFoundError):self.reader(self.fixture.now)
        self.assertFalse(self.reader.database.exists());self.assertIsNone(self.reader._local.db)
        self.reader.database=self.path;self.assertEqual(self.reader(self.fixture.now)[1],self.fixture.end)

    def test_removed_session_invalidates_previous_success_without_leaving_transaction(self):
        calendar=ExitCalendar(self.reader,clock=lambda:self.fixture.now);calendar.step()
        self.writer.execute('DELETE FROM market_sessions');self.writer.commit()
        with self.assertRaises(RealOrderBlocked):calendar.step()
        with self.assertRaises(RealOrderBlocked):calendar.session(self.fixture.now)
        self.assertIsNone(self.reader._local.db)


class ExitCalendarTests(TestCase):
    def setUp(self):
        f=cycle.RealExecutionCycleTests();f.setUp();self.f=f;self.tick=0.
        self.reader=Mock(return_value=(f.now,f.end))
        self.calendar=ExitCalendar(self.reader,clock=lambda:f.now,monotonic=lambda:self.tick)

    def test_current_sample_never_calls_sql_on_exit_thread(self):
        self.calendar.step();self.reader.reset_mock()
        self.assertEqual(self.calendar.session(self.f.now),(self.f.now,self.f.end))
        self.reader.assert_not_called()
        self.tick=3
        with self.assertRaisesRegex(RealOrderBlocked,'CALENDAR_NOT_CURRENT'):self.calendar.session(self.f.now)

    def test_failed_refresh_clears_prior_success(self):
        self.calendar.step();self.reader.side_effect=OSError('PRIVATE')
        with self.assertRaises(RealOrderBlocked):self.calendar.step()
        with self.assertRaises(RealOrderBlocked):self.calendar.session(self.f.now)

    def test_late_sample_cannot_get_new_lifetime_on_return(self):
        def late(now):self.tick=4.;return now,self.f.end
        self.reader.side_effect=late
        with self.assertRaises(RealOrderBlocked):self.calendar.step()
        with self.assertRaises(RealOrderBlocked):self.calendar.session(self.f.now)

    def test_calendar_never_extends_end_of_session(self):
        self.calendar.step();self.f.now=self.f.end
        start,end=self.calendar.session(self.f.now)
        self.assertFalse(start<=self.f.now<end)

    def test_busy_publication_does_not_hold_exit(self):
        self.calendar.step()
        with self.calendar._lock:
            with self.assertRaises(RealOrderBlocked):self.calendar.session(self.f.now)


class OwnedPricesTests(TestCase):
    def setUp(self):
        self.f=cycle.RealExecutionCycleTests();self.f.setUp();self.tick=0.
        self.quote=Mock(side_effect=self.f.quote)
        self.prices=OwnedPositionPrices(self.f.ledger,self.f.service.binding,self.quote,
            clock=lambda:self.f.now,monotonic=lambda:self.tick)

    def test_only_confirmed_owned_quantity_is_queried_no_order_sent(self):
        buy=self.f.enter();self.quote.reset_mock();self.prices.step();self.quote.assert_not_called()
        self.f.broker(buy,2,'FILLED');self.f.service.observe_orders();self.prices.step()
        self.quote.assert_called_once_with(buy['contract'])
        self.f.gateway.submit.assert_called_once() # only the existing test buy

    def test_quote_getter_has_no_http_and_pending_is_bounded(self):
        with self.assertRaisesRegex(RealOrderBlocked,'QUOTE_PENDING'):self.prices.current('SYNTHETIC')
        self.tick=3
        with self.assertRaisesRegex(RealOrderBlocked,'QUOTE_NOT_CURRENT'):self.prices.current('SYNTHETIC')
        self.quote.assert_not_called()

    def test_old_quote_is_not_restamped_or_accepted_by_step_exit(self):
        buy=self.f.own(target='STEP10');self.prices.step();stamp=self.prices.current(buy['contract']).snapshot.quote_timestamp
        self.f.now+=timedelta(seconds=4);self.f.service.quote_contract=self.prices.current
        self.f.gateway.submit.reset_mock()
        result=self.f.service.monitor_positions()
        self.assertEqual(result[-1]['code'],'LIVE_EXIT_QUOTE_NOT_CURRENT')
        self.assertEqual(self.prices.current(buy['contract']).snapshot.quote_timestamp,stamp)
        self.f.gateway.submit.assert_not_called()

    def test_failed_new_quote_does_not_roll_back_or_authorize_new_price(self):
        buy=self.f.own(target='STEP10');self.prices.step();old=self.prices.current(buy['contract'])
        self.quote.side_effect=OSError('PRIVATE_RESPONSE');self.prices.step()
        self.assertIs(self.prices.current(buy['contract']),old)
        self.assertEqual(self.prices.status()['errors'][buy['contract']],'LIVE_POSITION_QUOTE_FAILED')
        self.assertNotIn('PRIVATE_RESPONSE',str(self.prices.status()))

    def test_manual_hold_or_closed_quantity_stops_quote_queries(self):
        buy=self.f.own();self.prices.step();self.quote.reset_mock()
        self.f.vault.data['requests'][buy['id']]['external_close_hold']=['SYNTHETIC']
        self.prices.step();self.quote.assert_not_called();self.assertEqual(self.prices.status()['contracts'],0)

    def test_wrong_contract_never_replaces_latest(self):
        buy=self.f.own();self.prices.step();old=self.prices.current(buy['contract'])
        c=self.f.quote(buy['contract']);self.quote.side_effect=None
        self.quote.return_value=replace(c,snapshot=replace(c.snapshot,symbol='OTHER'))
        self.prices.step();self.assertIs(self.prices.current(buy['contract']),old)
        self.assertIn(buy['contract'],self.prices.status()['errors'])

    def test_ready_quote_wakes_exit_without_sending_an_order(self):
        buy=self.f.own();notify=Mock();self.prices.notify=notify
        self.prices.step();notify.assert_called_once();self.assertEqual(self.prices.current(buy['contract']).snapshot.symbol,buy['contract'])

    def test_quote_scheduling_does_not_wait_behind_journal_writer(self):
        buy=self.f.own()
        with patch.object(self.f.ledger,'requests',side_effect=AssertionError('QUOTE_WAITED_FOR_WRITER')):
            self.prices.step()
        self.assertEqual(self.prices.current(buy['contract']).snapshot.symbol,buy['contract'])

    def test_price_pump_and_calendar_preserve_automatic_stop_and_step_sale(self):
        for bid,reason in (('.8','STOP'),('1.10','STEP')):
            with self.subTest(reason=reason):
                f=cycle.RealExecutionCycleTests();f.setUp();self.addCleanup(f.doCleanups)
                buy=f.own(target='STEP10')
                f.now+=timedelta(seconds=1)
                if reason=='STEP':f.ledger.observe_step_profit(f.service.binding,buy['id'],bid='1.25',quote_at=f.now.isoformat(),increment='.01')
                f.now+=timedelta(seconds=1);f.bid=bid;f.ask=str(float(bid)+.02)
                prices=OwnedPositionPrices(f.ledger,f.service.binding,f.quote,clock=lambda:f.now)
                calendar=ExitCalendar(lambda now:(now-timedelta(hours=1),f.end),clock=lambda:f.now)
                calendar.step();f.service.exit_session_provider=calendar.session;f.service.quote_contract=prices.current
                f.gateway.submit.reset_mock()
                self.assertEqual(f.service.monitor_positions(),[])
                self.assertEqual(f.service.exit_observations[buy['contract']]['state'],'WAITING_FOR_POSITION_QUOTE')
                prices.step();result=f.service.monitor_positions()[-1]
                self.assertEqual(result['instruction'],'SELL_TO_CLOSE');self.assertEqual(result['quantity'],2)
                self.assertEqual(f.ledger.requests(f.service.binding)[0]['exit_trigger'],reason)
                f.service.monitor_positions();self.assertEqual(f.gateway.submit.call_count,1)

    def test_prices_continue_while_exit_and_calendar_roles_are_blocked(self):
        release=Event();entered=Event();calendar_entered=Event();price_ready=Event()
        execution=Mock(binding='a'*64);execution.observe_orders.return_value=[]
        execution.monitor_positions.side_effect=lambda:(entered.set(),release.wait(5),[])[-1]
        worker=RealExecutionWorker(Mock(),execution,Mock(),separate_observation=True)
        worker.exit_calendar=SimpleNamespace(step=lambda:(calendar_entered.set(),release.wait(5)))
        worker.position_prices=SimpleNamespace(step=price_ready.set)
        try:
            worker.start();self.assertTrue(entered.wait(1));self.assertTrue(calendar_entered.wait(1))
            self.assertTrue(price_ready.wait(1))
            # The callback signals before the worker publishes its completed
            # heartbeat. Observe that completion, not a race with Event.set.
            deadline=time.monotonic()+1
            while not worker.status()['position_quotes_current'] and time.monotonic()<deadline:time.sleep(.001)
            self.assertTrue(worker.status()['position_quotes_current']);self.assertFalse(release.is_set())
        finally:release.set();worker.shutdown()

    def test_production_command_wrapper_forwards_confirmed_fill_wakeup(self):
        wrapped=CommandExecution(self.f.service,independent_commands=True)
        worker=RealExecutionWorker(Mock(),wrapped,Mock(),separate_observation=True)
        self.assertIs(self.f.service.order_observation_observer.__self__,worker)
        self.f.service.order_observation_observer(dict(fills={'x':{}},state='FILLED'))
        self.assertTrue(worker._price_wake.is_set());self.assertTrue(worker._exit_wake.is_set())


class ScheduleAndGuardTests(TestCase):
    def test_stale_signal_does_not_spend_recovery_preview_or_release_first_company(self):
        f=requotes.RequoteTests();f.setUp();self.addCleanup(f.doCleanups);f.cancel()
        f.f.service.signal_current=Mock(return_value=False);f.provider.reset_mock()
        f.step();f.step()
        plan=f.queue.read(f.f.service.binding);row=plan['rows'][0]
        self.assertEqual(row['state'],'ORDER_SENT');self.assertEqual(plan['entry_owner'],row['id'])
        self.assertFalse(row.get('requotes_used'));f.provider.assert_not_called()
        self.assertEqual(f.f.gateway.submit.call_count,1)
        f.f.service.signal_current.return_value=True;f.step()
        self.assertEqual(f.f.gateway.submit.call_count,2);self.assertEqual(f.provider.call_count,1)
        retried=f.f.ledger.requests(f.f.service.binding)[-1]
        self.assertEqual(retried['entry_signal']['first_at'],f.first.isoformat())

    def test_waiting_recovery_never_renews_original_deadline(self):
        f=requotes.RequoteTests();f.setUp();self.addCleanup(f.doCleanups);f.cancel()
        f.f.service.signal_current=Mock(return_value=False);f.provider.reset_mock();f.step()
        f.f.now=f.first+timedelta(seconds=30);f.step()
        self.assertEqual(f.f.gateway.submit.call_count,1);f.provider.assert_not_called()
        plan=f.queue.read(f.f.service.binding);self.assertIsNone(plan['entry_owner'])

    def test_scheduler_does_not_wait_for_writer_but_atomic_pause_still_blocks_claim(self):
        f=queues.RealQueueTests();f.setUp()
        with patch.object(f.vault,'locked',side_effect=AssertionError('SCHEDULER_TOOK_WRITER_LOCK')):
            self.assertTrue(f.queue.read_for_scheduling(f.execution.binding))
        plan=f.queue.read_for_scheduling(f.execution.binding)
        def prepare(row):f.queue.pause(f.execution.binding);return f.any_company(row)
        with self.assertRaisesRegex(RealOrderBlocked,'LIVE_QUEUE_PAUSED'):
            f.queue.step(f.execution.binding,f.execution,prepare)
        f.execution.enter.assert_not_called()

    def test_exit_conflicts_use_current_supplied_snapshot_without_another_read(self):
        f=capital.LiveAdapterTests();f.setUp();f.guard.refresh();f.ledger.requests.reset_mock()
        self.assertTrue(f.guard.exit_permitted('SYNTHETIC',rows=[]));f.ledger.requests.assert_not_called()
        f.guard._broker_orders=[dict(orderId='900',status='WORKING',orderLegCollection=[dict(instruction='SELL_TO_CLOSE',instrument=dict(symbol='SYNTHETIC'))])]
        rows=[dict(instruction='BUY_TO_OPEN',contract='SYNTHETIC',fills={'x':{'quantity':1}})]
        self.assertFalse(f.guard.exit_permitted('SYNTHETIC',rows=rows));f.ledger.requests.assert_not_called()

    def test_final_guard_persists_exact_reason_without_new_post_or_retry(self):
        f=cycle.RealExecutionCycleTests();f.setUp();t=transport.OrderGatewayTests();t.setUp()
        def gateway(**kw):return transport.SchwabOrderGateway(**kw,opener=t.opener,clock=lambda:0.,sleeper=lambda _:None)
        context=SimpleNamespace(binding=f.service.binding,account_number='12345678',account_hash=transport.ACCOUNT,oauth=t.oauth)
        f.service=connect_live_execution(context,quote_contract=f.quote,entry_ready=lambda:f.ready,
            signal_current=lambda key:True,ledger=f.ledger,clock=lambda:f.now,gateway_factory=gateway)
        def revoke(*args):f.ready=False;return 'SYNTHETIC_TOKEN'
        t.oauth.access.side_effect=revoke
        result=f.enter()
        self.assertEqual(result['state'],'EXPIRED');self.assertEqual(result['issues'],['ORDER_HTTP_NOT_ATTEMPTED','ORDER_GATEWAY_NOT_READY'])
        self.assertEqual(result['guard_failure'],'LIVE_ENTRY_READINESS_CHANGED');t.opener.open.assert_not_called()
        trace=f.service.entry_metrics.snapshot()[result['id']]['stages']
        self.assertEqual(trace['transport_final_guard']['error'],'LIVE_ENTRY_READINESS_CHANGED')
        self.assertNotIn('order_http',trace)
