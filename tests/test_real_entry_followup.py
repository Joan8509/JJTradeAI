"""Optional diagnostics cannot hold entries/exits; fixtures and fake HTTP only."""
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest import TestCase
from unittest.mock import Mock, patch
from real_execution_runtime import RealExecutionWorker
from option_evidence_recorder import OptionEvidenceRecorder
from tests import test_real_next_expiration as next_expiry
from tests import test_real_live_adapters as adapters
from tests.test_schwab_option_order_request import contract, NOW


class DeferredDiagnosticTests(TestCase):
    def fixture(self, **kwargs):
        f=next_expiry.NextExpirationTests();provider,*rest=f.fixture(**kwargs)
        self.addCleanup(f.doCleanups);provider.defer_contract_diagnostics=True
        return (provider,*rest)

    def rejected(self):
        h=adapters.LiveAdapterTests();h.setUp();self.addCleanup(h.doCleanups)
        p,f,first,second,capital=h.two_choices(Decimal('100000'))
        self.addCleanup(f.doCleanups)
        market=p.market.get_catalog_chain.return_value
        bad=replace(first,snapshot=replace(first.snapshot,bid=99.97,ask=100.))
        p.market.get_catalog_chain.return_value=replace(market,chain=replace(market.chain,contracts=(bad,)))
        p.defer_contract_diagnostics=True
        return p,f,capital,bad

    def test_next_expiry_finishes_while_diagnostic_computation_is_blocked(self):
        p,f,capital,market,bad,next_contract,third=self.fixture()
        started=Event();release=Event();done=Event();result=[]
        original=p._empty_selection_report
        def blocked(**kw):started.set();release.wait(3);return original(**kw)
        p._empty_selection_report=blocked
        # Start the background consumer at the actual first rejection, before
        # the foreground continues to the second expiry.
        record=p._record_empty_selection;threads=[]
        def enqueue(*args,**kw):
            record(*args,**kw)
            t=Thread(target=p.process_diagnostic,daemon=True);threads.append(t);t.start()
            self.assertTrue(started.wait(1))
        p._record_empty_selection=enqueue
        def prepare():
            try:result.append(p(f.rows[0]))
            finally:done.set()
        t=Thread(target=prepare,daemon=True);t.start()
        try:
            self.assertTrue(done.wait(1),'next expiry waited for optional report')
            self.assertEqual(result[0]['draft'].contract,next_contract.snapshot.symbol)
            capital.authorize.assert_called_once();self.assertEqual(p.market.get_catalog_chain.call_count,2)
            self.assertEqual(result[0]['first_signal_at'],f.h.f.now)
        finally:
            release.set();t.join(2)
            for job in threads:job.join(2)

    def test_original_error_and_failure_response_survive_report_cache_eviction(self):
        p,f,capital,bad=self.rejected()
        with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE_EXPIRATION_OR_RANGE'):p(f.rows[0])
        self.assertNotIn('contract_check',next(iter(p.attempt_status().values()))['first_failure'])
        p.process_diagnostic();first=next(iter(p.attempt_status().values()))['first_failure']
        self.assertEqual(first['contract_check']['contracts'][0]['ask'],'100.0')
        self.assertEqual(first['contract_check']['contracts'][0]['quote_timestamp'],bad.snapshot.quote_timestamp.isoformat())
        for i in range(140):
            with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE_EXPIRATION_OR_RANGE'):p(f.rows[0])
            p.process_diagnostic()
        self.assertLessEqual(len(p._diagnostic_reports),128)
        self.assertEqual(next(iter(p.attempt_status().values()))['first_failure'],first)
        capital.authorize.assert_not_called()
        first['contract_check']['contracts'][0]['ask']='MUTATED'
        self.assertEqual(next(iter(p.attempt_status().values()))['first_failure']['contract_check']['contracts'][0]['ask'],'100.0')

    def test_report_uses_original_observation_not_later_signal_or_clock(self):
        p,f,capital,bad=self.rejected()
        with self.assertRaises(ValueError):p(f.rows[0])
        p.reader._signal=Mock(side_effect=AssertionError('BACKGROUND_SIGNAL_READ'))
        p.clock=Mock(side_effect=AssertionError('BACKGROUND_CLOCK_RESTAMP'))
        before_calls=p.market.get_catalog_chain.call_count
        p.process_diagnostic()
        report=next(iter(p.attempt_status().values()))['first_failure']['contract_check']
        self.assertEqual(report['checked_utc'],f.h.f.now.isoformat())
        self.assertEqual(p.market.get_catalog_chain.call_count,before_calls);capital.authorize.assert_not_called()

    def test_pending_queue_is_bounded_and_full_queue_does_not_change_rejection(self):
        p,f,capital,bad=self.rejected()
        for _ in range(30):
            with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE_EXPIRATION_OR_RANGE'):p(f.rows[0])
        self.assertEqual(len(p._diagnostic_pending),16);capital.authorize.assert_not_called()

    def test_contended_handoff_does_not_wait_or_change_rejection(self):
        p,f,capital,bad=self.rejected()
        with p._diagnostic_lock:
            with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE_EXPIRATION_OR_RANGE'):p(f.rows[0])
            p.process_diagnostic()
        self.assertEqual(len(p._diagnostic_pending),0);capital.authorize.assert_not_called()

    def test_failed_optional_report_never_changes_preview_or_adds_get(self):
        p,f,capital,market,bad,next_contract,third=self.fixture()
        with patch('entry_contract_diagnostics.contract_diagnostics',side_effect=RuntimeError('OPTIONAL')):
            result=p(f.rows[0]);p.process_diagnostic()
        self.assertEqual(result['draft'].contract,next_contract.snapshot.symbol)
        self.assertEqual(p.market.get_catalog_chain.call_count,2);capital.authorize.assert_called_once()

    def test_expired_signal_still_blocks_next_lookup_with_queued_diagnostic(self):
        p,f,capital,*_=self.fixture();read=p.reader._signal;calls=[]
        def signal(symbol):
            calls.append(symbol)
            if len(calls)>=3:raise ValueError('SIGNAL_ENTRY_WINDOW_EXPIRED')
            return read(symbol)
        p.reader._signal=signal
        with self.assertRaisesRegex(ValueError,'SIGNAL_ENTRY_WINDOW_EXPIRED'):p(f.rows[0])
        p.market.get_catalog_chain.assert_called_once();capital.authorize.assert_not_called()

    def test_broker_warning_is_not_bypassed_or_retried(self):
        p,f,capital,*_=self.fixture(primary_valid=True)
        capital.authorize.side_effect=ValueError('LIVE_PREVIEW_NOT_ACCEPTED')
        with self.assertRaisesRegex(ValueError,'LIVE_PREVIEW_NOT_ACCEPTED'):p(f.rows[0])
        self.assertEqual(len(p._diagnostic_pending),0)
        p.market.get_catalog_chain.assert_called_once();capital.authorize.assert_called_once()

    def test_background_worker_does_not_hold_entry_or_exit_and_stops_normally(self):
        queue=Mock();execution=Mock(binding='a'*64);execution.observe_orders.return_value=[]
        blocked=Event();release=Event();entries=Event();exits=Event()
        queue.step.side_effect=lambda *a,**kw:entries.set()
        execution.monitor_positions.side_effect=lambda:(exits.set(),[])[-1]
        worker=RealExecutionWorker(queue,execution,Mock(),separate_observation=True)
        worker.diagnostics=lambda:(blocked.set(),release.wait(3))
        try:
            worker.start();self.assertTrue(blocked.wait(1))
            self.assertTrue(entries.wait(1));self.assertTrue(exits.wait(1))
            self.assertEqual(worker.status()['entry_deferred_diagnostics_revision'],1)
        finally:release.set();worker.shutdown()
        self.assertFalse(any(t.is_alive() for t in worker._threads))


class EvidenceContentionTests(TestCase):
    def test_locked_counter_cannot_hold_entry_quote_or_watch_and_no_database_is_opened(self):
        with TemporaryDirectory() as tmp:
            recorder=OptionEvidenceRecorder(Path(tmp)/'isolated.db',clock=lambda:NOW)
            with recorder._lock,patch('option_evidence_recorder.sqlite3.connect',side_effect=AssertionError('ENTRY_IO')):
                self.assertTrue(recorder.publish((contract(),),phase='ENTRY_CANDIDATE',symbol='AAPL'))
                self.assertTrue(recorder.record_watch(dict(observed_at=NOW.isoformat(),contract=contract().snapshot.symbol,phase='START')))
                self.assertIn('dropped',recorder.status())
            self.assertEqual(recorder.queue.qsize(),2);self.assertFalse(recorder.path.exists())

    def test_queue_full_with_counter_locked_returns_without_waiting(self):
        recorder=OptionEvidenceRecorder(capacity=1,clock=lambda:NOW)
        self.assertTrue(recorder.publish((contract(),),phase='ENTRY_CANDIDATE',symbol='AAPL'))
        with recorder._lock:
            self.assertFalse(recorder.publish((contract(),),phase='ENTRY_CANDIDATE',symbol='AAPL'))
        self.assertEqual(recorder.queue.qsize(),1)

    def test_real_proposal_does_not_wait_for_recorder_counter(self):
        f=adapters.LiveAdapterTests();f.setUp();self.addCleanup(f.doCleanups)
        p,h,*_=f.two_choices(Decimal('100000'));self.addCleanup(h.doCleanups)
        recorder=OptionEvidenceRecorder(clock=lambda:NOW);p.evidence_recorder=recorder
        with recorder._lock:
            proposal=p(h.rows[0])
        self.assertIsNotNone(proposal);self.assertEqual(p.market.get_catalog_chain.call_count,1)

    def test_unavailable_writer_is_still_visible_and_cannot_break_entry(self):
        recorder=OptionEvidenceRecorder(clock=lambda:NOW);recorder._state['state']='UNAVAILABLE'
        with recorder._lock:
            self.assertEqual(recorder.status()['state'],'UNAVAILABLE')
            self.assertFalse(recorder.publish((contract(),),phase='ENTRY_CANDIDATE',symbol='AAPL'))
        self.assertTrue(recorder.queue.empty())
