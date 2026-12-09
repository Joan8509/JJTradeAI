"""Synthetic timing, current-state races and hot queue reads; no broker access."""
from copy import deepcopy
from datetime import timedelta
from unittest import TestCase
from unittest.mock import Mock,patch

from real_entry_latency import EntryLatency,phase
from real_execution_runtime import connect_live_execution
from real_order_ledger import RealOrderBlocked
from tests import test_real_execution_service as cycle
from tests import test_real_automatic_queue as queues
from tests import test_schwab_order_gateway as transport


class EntryDispatchLatencyTests(TestCase):
    def test_busy_metrics_cannot_delay_gateway_http_or_bind_request(self):
        from threading import Event,Thread
        f=transport.OrderGatewayTests();f.setUp();metrics=EntryLatency()
        f.gateway.entry_metrics=metrics;finished=Event();result=[]
        f.opener.open.return_value=f.good_submit()
        def run():
            try:
                metrics.bind_request(f.row['id'],'SYNTHETIC_SIGNAL')
                result.append(f.gateway.submit(f.row))
            finally:finished.set()
        metrics._lock.acquire()
        worker=Thread(target=run)
        try:
            worker.start()
            self.assertTrue(finished.wait(1),'entry waited for the diagnostic mutex')
            self.assertEqual(metrics.snapshot(),{})
            f.opener.open.assert_called_once()
            self.assertEqual(result,['100'])
        finally:
            metrics._lock.release();worker.join(2)

    def test_busy_metrics_do_not_override_a_real_guard_rejection(self):
        from threading import Event,Thread
        f=transport.OrderGatewayTests();f.setUp();metrics=EntryLatency()
        f.gateway.entry_metrics=metrics;f.guard.return_value=False
        finished=Event();errors=[]
        def run():
            try:f.gateway.submit(f.row)
            except transport.OrderNotDispatched as error:errors.append(error.code)
            finally:finished.set()
        metrics._lock.acquire();worker=Thread(target=run)
        try:
            worker.start()
            self.assertTrue(finished.wait(1),'rejection waited for diagnostic metrics')
            f.opener.open.assert_not_called()
            self.assertEqual(errors,['ORDER_GATEWAY_NOT_READY'])
        finally:
            metrics._lock.release();worker.join(2)

    def test_each_transport_check_uses_one_new_snapshot_and_sees_later_hold(self):
        f=cycle.RealExecutionCycleTests();f.setUp()
        def submit(row):
            with patch.object(f.ledger,'requests',wraps=f.ledger.requests) as reads:
                self.assertTrue(f.service.commit_guard(row,'SUBMIT'))
                self.assertEqual(reads.call_count,1)
                # A concurrent writer adds a hold after the first check.
                other=dict(deepcopy(row),id='f'*32,external_close_hold=['SYNTHETIC_HOLD'])
                f.vault.data['requests'][other['id']]=other
                self.assertFalse(f.service.commit_guard(row,'SUBMIT'))
                self.assertEqual(reads.call_count,2)
            return '100'
        f.gateway.submit.side_effect=submit
        f.enter()

    def test_stored_row_change_still_blocks_transport(self):
        f=cycle.RealExecutionCycleTests();f.setUp()
        def submit(row):
            self.assertTrue(f.service.commit_guard(row,'SUBMIT'))
            f.vault.data['requests'][row['id']]['quantity']+=1
            self.assertFalse(f.service.commit_guard(row,'SUBMIT'))
            return '100'
        f.gateway.submit.side_effect=submit;f.enter()

    def test_current_queue_excludes_archives_without_mutating_or_caching_them(self):
        f=queues.RealQueueTests();f.setUp()
        plan=f.vault.data['profiles'][f.execution.binding]
        class Archival(dict):
            def __deepcopy__(self,memo):raise AssertionError('historical copy in scheduling')
        # Vault.load copies everything; use a load spy to isolate copying by
        # the production queue, just as decryption returns a new document.
        original=deepcopy(f.vault.data)
        original['profiles'][f.execution.binding]['history']=[Archival(rows=['old'])]
        with patch.object(f.vault,'load',return_value=original):
            current=f.queue.read_current(f.execution.binding)
            self.assertNotIn('history',current)
            current['rows'][0]['state']='REMOVED'
            self.assertEqual(f.queue.read_current(f.execution.binding)['rows'][0]['state'],'ARMED')
            original['profiles'][f.execution.binding]['paused']=True
            self.assertTrue(f.queue.read_current(f.execution.binding)['paused'])
        self.assertEqual(f.vault.data['profiles'][f.execution.binding],plan)

    def test_pause_or_removal_after_hot_read_still_prevents_atomic_claim(self):
        f=queues.RealQueueTests();f.setUp()
        before=deepcopy(f.vault.data)
        for action in ('pause','remove'):
            f.vault.data=deepcopy(before);f.execution.enter.reset_mock()
            plan=f.queue.read_current(f.execution.binding)
            def prepare(row):
                if action=='pause':f.queue.pause(f.execution.binding)
                else:f.queue.remove(f.execution.binding,plan['id'],row['id'])
                return f.any_company(row)
            with self.assertRaisesRegex(RealOrderBlocked,'LIVE_QUEUE_PAUSED'):
                f.queue.step(f.execution.binding,f.execution,prepare)
            f.execution.enter.assert_not_called()

    def test_timing_has_bounded_detached_snapshots_and_no_raw_failure(self):
        metrics=EntryLatency(limit=2)
        for key in ('a','b','c'):
            with phase(metrics,key,'queue_claim'):pass
        self.assertEqual(set(metrics.snapshot()),{'b','c'})
        metrics.bind_request('c','SIGNAL_C')
        with self.assertRaises(RuntimeError):
            with phase(metrics,'c','order_http'):raise RuntimeError('SYNTHETIC_PRIVATE_BODY')
        result=metrics.snapshot()
        self.assertNotIn('SYNTHETIC_PRIVATE_BODY',str(result))
        self.assertEqual(result['c']['stages']['order_http']['error'],'ENTRY_PHASE_FAILED')
        result['c']['stages'].clear()
        self.assertTrue(metrics.snapshot()['c']['stages'])
        with self.assertRaisesRegex(RealOrderBlocked,'LIVE_ENTRY_NOT_READY'):
            with phase(metrics,'c','submission_grant'):raise RealOrderBlocked('LIVE_ENTRY_NOT_READY')
        self.assertEqual(metrics.snapshot()['c']['stages']['submission_grant']['error'],'LIVE_ENTRY_NOT_READY')

    def test_broken_metrics_cannot_change_submission_or_retry_http(self):
        f=transport.OrderGatewayTests();f.setUp()
        f.gateway.entry_metrics=Mock();f.gateway.entry_metrics.record.side_effect=OSError('SYNTHETIC_SECRET')
        f.opener.open.return_value=f.good_submit()
        self.assertEqual(f.gateway.submit(f.row),'100');f.opener.open.assert_called_once()
        f.opener.open.reset_mock();f.opener.open.side_effect=TimeoutError('SYNTHETIC_SECRET')
        with self.assertRaisesRegex(transport.SchwabError,'ORDER_DELIVERY_UNCERTAIN'):
            f.gateway.submit(f.row)
        f.opener.open.assert_called_once()

    def test_actual_gateway_measures_oauth_wait_final_guard_and_http(self):
        f=transport.OrderGatewayTests();f.setUp();metrics=EntryLatency()
        f.gateway.entry_metrics=metrics;f.gateway._next_request=2.
        f.opener.open.return_value=f.good_submit()
        self.assertEqual(f.gateway.submit(f.row),'100')
        values=metrics.snapshot()[f.row['id']]['stages']
        self.assertEqual(set(values),{'transport_initial_guard','authorization','rate_wait','transport_final_guard','order_http'})
        self.assertTrue(all(v['error'] is None and v['seconds']>=0 for v in values.values()))
        self.assertEqual(f.guard.call_count,2);self.assertGreaterEqual(f.elapsed,2.)

    def test_instrumented_final_guard_still_blocks_after_oauth_changes_readiness(self):
        f=transport.OrderGatewayTests();f.setUp();metrics=EntryLatency();f.gateway.entry_metrics=metrics
        f.guard.side_effect=[True,False]
        with self.assertRaises(transport.OrderNotDispatched):f.gateway.submit(f.row)
        f.opener.open.assert_not_called()
        values=metrics.snapshot()[f.row['id']]['stages']
        self.assertEqual(values['transport_final_guard']['error'],'ORDER_GATEWAY_NOT_READY')
        self.assertNotIn('order_http',values)
