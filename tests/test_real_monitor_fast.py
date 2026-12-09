"""Actual fresh publication checks, bounded contention and early fill wakeups."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from threading import Event,Thread
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch
import json,tempfile,time

import real_live_storage as storage
from real_live_storage import RealEncryptedStore
from schwab_connection import SchwabError
from tests import test_real_execution_service as cycle
from tests import test_real_order_ledger as journal


class PublicationTests(TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.store=RealEncryptedStore.__new__(RealEncryptedStore)
        self.store.path=Path(self.directory.name)/'journal.dpapi'
        self.store.reuse_identical_publication=True
        self.store._owner=Mock(return_value='S-1-test-500')
        def decrypt(value,*,decrypt):
            if not value.startswith(b'!'):raise ValueError('BAD_CIPHERTEXT')
            return value[1:]
        self.decrypt=Mock(side_effect=decrypt)
        self.patch=patch('telegram_alerts._protect',self.decrypt);self.patch.start();self.addCleanup(self.patch.stop)
        with storage._decoded_lock:storage._decoded_publications.clear()
        self.publish(value=1)

    def publish(self,**changes):
        doc=dict(owner_sid='S-1-test-500',format=1,rows=[dict(hold=False)],value=1);doc.update(changes)
        self.store.path.write_bytes(b'!'+json.dumps(doc).encode());return doc

    def test_unchanged_ciphertext_still_reads_file_and_current_owner_each_time(self):
        original=Path.read_bytes
        calls=[]
        def read(path):calls.append(path);return original(path)
        with patch.object(Path,'read_bytes',read):
            first=self.store.load();first['rows'][0]['hold']=True
            second=self.store.load()
        self.assertFalse(second['rows'][0]['hold'])
        self.assertEqual(len(calls),2);self.assertEqual(self.store._owner.call_count,2)
        self.assertEqual(self.decrypt.call_count,1)

    def test_same_size_replacement_is_seen_next_read_no_ttl(self):
        self.store.load();length=self.store.path.stat().st_size
        self.publish(value=2);self.assertEqual(self.store.path.stat().st_size,length)
        self.assertEqual(self.store.load()['value'],2);self.assertEqual(self.decrypt.call_count,2)

    def test_new_manual_hold_publication_cannot_inherit_decoded_old_state(self):
        self.assertFalse(self.store.load()['rows'][0]['hold'])
        self.publish(rows=[dict(hold=True)])
        with self.store.locked():self.assertTrue(self.store.load()['rows'][0]['hold'])
        self.assertEqual(self.decrypt.call_count,2)

    def test_corrupt_replacement_never_returns_previous_document(self):
        self.store.load();self.store.path.write_bytes(b'BROKEN')
        with self.assertRaisesRegex(ValueError,'BAD_CIPHERTEXT'):self.store.load()
        self.publish(value=2);self.assertEqual(self.store.load()['value'],2)

    def test_current_identity_change_is_not_a_cache_hit(self):
        self.store.load();self.store._owner.return_value='S-1-other-500'
        with self.assertRaisesRegex(SchwabError,'VAULT_IDENTITY_MISMATCH'):self.store.load()

    def test_read_failure_has_no_cached_fallback(self):
        self.store.load()
        with patch.object(Path,'read_bytes',side_effect=PermissionError('DENIED')):
            with self.assertRaises(PermissionError):self.store.load()

    def test_no_opt_in_credentials_always_use_original_decryption(self):
        self.store.reuse_identical_publication=False
        self.store.load();self.store.load();self.assertEqual(self.decrypt.call_count,2)

    def test_busy_optional_cache_does_not_delay_current_decryption(self):
        self.store.load()
        with storage._decoded_lock:
            self.assertEqual(self.store.load()['value'],1)
        self.assertEqual(self.decrypt.call_count,2)

    def test_wait_for_in_process_writer_is_bounded_and_no_body_replayed(self):
        held=Event();release=Event()
        def owner():
            with self.store.locked():held.set();release.wait(2)
        thread=Thread(target=owner);thread.start();self.assertTrue(held.wait(1))
        started=time.monotonic()
        try:
            with patch.object(storage,'LOCK_WAIT_SECONDS',.03):
                with self.assertRaisesRegex(SchwabError,'LIVE_STORAGE_LOCK_UNAVAILABLE'):
                    with self.store.locked():self.fail('transaction entered without lock')
            self.assertLess(time.monotonic()-started,1)
        finally:release.set();thread.join(2)
        with self.store.locked():self.assertEqual(self.store.load()['value'],1)

    def test_transaction_exception_releases_mutex_and_file_lock(self):
        with self.assertRaisesRegex(RuntimeError,'SYNTHETIC'):
            with self.store.locked():raise RuntimeError('SYNTHETIC')
        with self.store.locked():self.assertEqual(self.store.load()['value'],1)


class ConfirmationTests(TestCase):
    def setUp(self):
        self.f=cycle.RealExecutionCycleTests();self.f.setUp()

    def test_observer_reuses_its_one_snapshot_and_durably_confirms_fill(self):
        buy=self.f.enter();self.f.broker(buy,2,'FILLED')
        callback=Mock();self.f.service.order_observation_observer=callback
        with patch.object(self.f.ledger,'requests',wraps=self.f.ledger.requests) as reads:
            result=self.f.service.observe_orders()
        reads.assert_called_once();self.assertEqual(result[0]['state'],'FILLED')
        callback.assert_called_once();self.assertEqual(callback.call_args.args[0]['state'],'FILLED')
        self.assertEqual(self.f.ledger.available_to_close(journal.BINDING,buy['contract']),2)

    def test_fill_wakes_exit_and_notice_before_slow_next_get_returns(self):
        from real_execution_runtime import RealExecutionWorker
        buy=self.f.enter();self.f.broker(buy,2,'FILLED')
        second=self.f.ledger.prepare(journal.BINDING,intent='SECOND',contract='MSFT  261102C00350000',
            instruction='BUY_TO_OPEN',quantity=2,limit='1',price_increment='.01',expires_at=self.f.now+timedelta(seconds=30))
        second=self.f.coordinator.submit(journal.BINDING,second['id']);self.f.broker(second,0)
        blocked=Event();release=Event();errors=[]
        def read(identity):
            if identity==second['broker_id']:blocked.set();release.wait(2)
            return self.f.responses[identity]
        self.f.service.read_order=read
        worker=RealExecutionWorker(Mock(),self.f.service,Mock(),separate_observation=True,notices=Mock())
        def observe():
            try:self.f.service.observe_orders()
            except Exception as error:errors.append(error)
        thread=Thread(target=observe);thread.start()
        try:
            self.assertTrue(blocked.wait(1))
            self.assertTrue(worker._exit_wake.is_set());self.assertTrue(worker._notice_wake.is_set())
            self.assertTrue(worker._target_wake.is_set());self.assertTrue(worker._wake.is_set())
        finally:release.set();thread.join(2)
        self.assertFalse(errors)

    def test_acknowledgement_without_fill_does_not_start_exit_or_announce_purchase(self):
        from real_execution_runtime import RealExecutionWorker
        buy=self.f.enter();self.f.broker(buy,0)
        worker=RealExecutionWorker(Mock(),self.f.service,Mock(),separate_observation=True,notices=Mock())
        self.f.service.observe_orders()
        self.assertFalse(worker._exit_wake.is_set());self.assertFalse(worker._notice_wake.is_set())

    def test_invalid_snapshot_cannot_wake_fill_observers(self):
        buy=self.f.enter();self.f.responses[buy['broker_id']]={}
        observer=Mock();self.f.service.order_observation_observer=observer
        self.assertEqual(self.f.service.observe_orders()[0]['state'],'LIVE_ORDER_READ_UNAVAILABLE')
        observer.assert_not_called()

    def test_long_monitor_sample_survives_later_fast_cycles_and_is_archivable(self):
        from real_entry_latency import EntryLatency
        from real_entry_trace import compact_records
        metrics=EntryLatency(clock=lambda:self.f.now);key='a'*32
        metrics.record(key,'exit_check',self.f.now.isoformat(),45.8,None)
        metrics.record(key,'exit_check',self.f.now.isoformat(),.1,None)
        result=compact_records(metrics.snapshot(),{})[0]['payload']['stages']
        self.assertEqual(result['exit_check_max']['seconds'],45.8)
        self.assertEqual(result['exit_check']['seconds'],.1)

    def test_exit_error_archives_safe_code_and_type_without_exception_message(self):
        from real_trade_notices import RealTradeNotices
        buy=self.f.own(target='STEP10');self.f.service.quote_contract=Mock(side_effect=TypeError('private exception body'))
        self.f.service.monitor_positions()
        status=self.f.service.exit_observations[buy['contract']]
        self.assertEqual(status['error_type'],'TypeError')
        vault=journal.Vault();notices=RealTradeNotices(journal.BINDING,self.f.ledger,
            store_factory=lambda:vault,sender=Mock(return_value=dict(message_id=77)),clock=lambda:self.f.now)
        notices.exit_status_provider=lambda:self.f.service.exit_observations
        notices.initialize();notices.step()
        saved=[r['event'] for r in vault.data['profiles'][journal.BINDING]['events'].values() if r['event'].get('kind')=='EXIT_REVIEW']
        self.assertEqual(saved[0]['code'],'LIVE_EXIT_CHECK_FAILED');self.assertEqual(saved[0]['error_type'],'TypeError')
        self.assertNotIn('private exception body',json.dumps(vault.data))

    def notice_history(self,pending=False):
        from real_trade_notices import RealTradeNotices,execution_event
        buy=self.f.own(target='STEP10');base=self.f.ledger.requests(journal.BINDING)[0]
        rows=[dict(deepcopy(base),id=format(i+1,'032x')) for i in range(48+int(pending))]
        ledger=Mock();ledger.requests.return_value=rows;vault=journal.Vault()
        sender=Mock(return_value=dict(message_id=77))
        notices=RealTradeNotices(journal.BINDING,ledger,store_factory=lambda:vault,sender=sender,clock=lambda:self.f.now)
        notices.initialize();profile=vault.data['profiles'][journal.BINDING]
        for row in rows[:48]:
            event=execution_event(journal.BINDING,row)
            profile['events'][event['key']]=dict(state='TELEGRAM_ACCEPTED',at=self.f.now.isoformat(),event=event)
        return notices,vault,sender

    def test_delivered_history_requires_two_current_reads_not_one_per_old_trade(self):
        notices,vault,sender=self.notice_history()
        with patch.object(vault,'load',wraps=vault.load) as load:
            notices.step()
        self.assertEqual(load.call_count,2);sender.assert_not_called()

    def test_new_fill_does_not_wait_for_repeated_reads_of_48_delivered_events(self):
        notices,vault,sender=self.notice_history(pending=True)
        with patch.object(vault,'load',wraps=vault.load) as load:
            notices.step()
        self.assertEqual(load.call_count,4);sender.assert_called_once()

    def test_delivery_completion_timestamp_is_separate_from_claim_time(self):
        notices,vault,sender=self.notice_history(pending=True)
        start=self.f.now
        def send(text):self.f.now+=timedelta(seconds=2);return dict(message_id=77)
        notices.sender=send;notices.step()
        saved=list(vault.data['profiles'][journal.BINDING]['events'].values())[-1]
        self.assertEqual(saved['at'],start.isoformat())
        self.assertEqual(saved['delivery_finished_at'],(start+timedelta(seconds=2)).isoformat())
