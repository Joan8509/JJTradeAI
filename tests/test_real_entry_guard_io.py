"""Entry/exit I/O reductions with concurrent holds and stale capital evidence."""
from copy import deepcopy
from datetime import timedelta
from threading import Event,Thread
from unittest import TestCase
from unittest.mock import patch

from real_order_ledger import RealOrderBlocked
from tests import test_real_execution_service as cycle
from tests import test_real_live_adapters as capital


class EntryGuardIOTests(TestCase):
    def test_entry_reserves_without_a_separate_journal_read(self):
        f=cycle.RealExecutionCycleTests();f.setUp()
        with patch.object(f.ledger,'requests',wraps=f.ledger.requests) as reads:
            row=f.enter()
        reads.assert_not_called()
        self.assertEqual(row['state'],'ACKNOWLEDGED')
        f.gateway.submit.assert_called_once()

    def test_hold_added_during_quote_blocks_atomic_reservation_and_http(self):
        f=cycle.RealExecutionCycleTests();f.setUp()
        old=f.enter();f.broker(old,0,'CANCELED');f.service.observe_orders()
        quote=f.service.quote_contract
        def insert_hold(symbol):
            f.vault.data['requests'][old['id']]['external_close_hold']=['SYNTHETIC']
            return quote(symbol)
        # Only the execution quote: the caller already has its validated draft.
        f.service.entry_quote_provider=insert_hold
        f.gateway.submit.reset_mock();before=deepcopy(f.vault.data)
        with self.assertRaisesRegex(RealOrderBlocked,'LIVE_EXTERNAL_CLOSE_REQUIRES_RECONCILIATION'):
            f.enter(signal_key='AAPL:NEXT:CALL')
        self.assertEqual(set(f.vault.data['requests']),set(before['requests']))
        f.gateway.submit.assert_not_called()

    def test_new_hold_after_reservation_still_blocks_fresh_transport_guard(self):
        f=cycle.RealExecutionCycleTests();f.setUp()
        def submit(row):
            self.assertTrue(f.service.commit_guard(row,'SUBMIT'))
            other=dict(deepcopy(row),id='f'*32,external_close_hold=['SYNTHETIC'])
            f.vault.data['requests'][other['id']]=other
            self.assertFalse(f.service.commit_guard(row,'SUBMIT'))
            return '100'
        f.gateway.submit.side_effect=submit;f.enter()

    def test_stop_guard_reads_parent_once_but_rechecks_new_manual_hold(self):
        f=cycle.RealExecutionCycleTests();f.setUp();buy=f.own()
        def submit(row):
            with patch.object(f.ledger,'requests',wraps=f.ledger.requests) as reads:
                self.assertTrue(f.service.commit_guard(row,'SUBMIT'))
                self.assertEqual(reads.call_count,1)
                f.vault.data['requests'][buy['id']]['external_close_hold']=['SYNTHETIC']
                self.assertFalse(f.service.commit_guard(row,'SUBMIT'))
                self.assertEqual(reads.call_count,2)
            return '101'
        f.gateway.submit.side_effect=submit;f.bid='.80';f.ask='.82'
        self.assertEqual(f.service.monitor_positions()[-1]['instruction'],'SELL_TO_CLOSE')

    def test_authoritative_budget_io_does_not_block_exact_preview_admission(self):
        f=capital.LiveAdapterTests();f.setUp();f.guard.refresh()
        f.preview.preview.return_value=f.report();f.guard.authorize(f.draft,'AAPL')
        started=Event();release=Event();done=Event();results=[];errors=[]
        def slow(binding):started.set();release.wait(3);return []
        def budget():
            try:results.append(f.guard.budget_snapshot())
            except Exception as error:errors.append(error)
            finally:done.set()
        f.ledger.requests.side_effect=slow
        thread=Thread(target=budget);thread.start()
        try:
            self.assertTrue(started.wait(1))
            acquired=f.guard._lock.acquire(timeout=.3)
            self.assertTrue(acquired,'journal I/O blocked exact entry admission')
            if acquired:
                try:self.assertTrue(f.guard.permits(f.draft))
                finally:f.guard._lock.release()
            self.assertFalse(done.is_set())
        finally:release.set();thread.join(2)
        self.assertFalse(errors);self.assertTrue(done.is_set())
        self.assertEqual(results[0]['available'],'400')
        f.ledger.display_requests.assert_not_called()

    def test_authoritative_budget_revalidates_account_after_journal_io(self):
        for invalidate in ('expired','restricted','reduced'):
            with self.subTest(invalidate=invalidate):
                f=capital.LiveAdapterTests();f.setUp();f.guard.refresh()
                def changed(binding):
                    if invalidate=='expired':f.now+=timedelta(seconds=31)
                    elif invalidate=='restricted':f.guard.blocker='LIVE_EXTERNAL_WORKING_ORDER'
                    else:f.guard.capacity=capital.Decimal('25')
                    return []
                f.ledger.requests.side_effect=changed
                if invalidate=='reduced':self.assertEqual(f.guard.budget_snapshot()['available'],'25')
                else:
                    with self.assertRaisesRegex(ValueError,'LIVE_ACCOUNT_NOT_CURRENT'):f.guard.budget_snapshot()
                self.assertIsNone(f.guard.permit)

    def test_authoritative_budget_keeps_reservations_and_uncertainties(self):
        f=capital.LiveAdapterTests();f.setUp();f.guard.refresh()
        f.ledger.requests.return_value=[dict(instruction='BUY_TO_OPEN',state='WORKING',limit='1',
            quantity=2,created_at=f.now.isoformat(),estimated_cost='201.30',fills={})]
        self.assertEqual(f.guard.budget_snapshot()['available'],'198.70')
        f.ledger.requests.return_value=[dict(state='UNCERTAIN')]
        with self.assertRaisesRegex(ValueError,'LIVE_ORDER_REQUIRES_RECONCILIATION'):f.guard.budget_snapshot()
        f.ledger.display_requests.assert_not_called();self.assertIsNone(f.guard.permit)
