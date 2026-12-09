from datetime import datetime,timezone
from queue import Queue
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch
import sqlite3
from bollinger_tick_stream import RealtimeBollingerWorker
from live_market import MarketBar
from tests import test_bollinger_tick_stream as fixtures
from tests.test_bollinger_tick_stream import CANDLE

class BarStorageRetryTests(TestCase):
    def setUp(self):
        self.h=fixtures.TickGeometryTests();self.h.setUp();self.addCleanup(self.h.doCleanups)
        self.w=object.__new__(RealtimeBollingerWorker)
        self.w.finished=Event();self.w.failed=Event();self.w.feed='iex';self.w.persistence=Queue()
        self.w.persistence_busy_retries=0;self.w.persistence_busy_since=None;self.w.last_error=None
        self.w.repository=SimpleNamespace(database=self.h.database);self.w.geometry=SimpleNamespace(store=self.h.store)
        self.bar=MarketBar('AAPL',CANDLE,100,105,99,104,100)
        self.batch=[(1,self.bar,datetime.now(timezone.utc),None)];self.w.persistence.put(self.batch)
        self.w.offer=Mock(side_effect=lambda *a:self.w.finished.set())
    def busy(self,code=sqlite3.SQLITE_BUSY):
        error=sqlite3.OperationalError('busy');error.sqlite_errorcode=code;return error
    def test_busy_and_extended_busy_keep_batch_then_ack_only_after_actual_commit(self):
        original=self.h.store.upsert_bars
        with patch.object(self.h.store,'upsert_bars',side_effect=[self.busy(),self.busy(517),None]) as write:
            def attempt(*a,**kw):
                if write.call_count==1:raise self.busy()
                if write.call_count==2:raise self.busy(517)
                self.assertEqual(self.w.offer.call_count,0)
                return original(*a,**kw)
            write.side_effect=attempt;self.w._persist()
        self.assertEqual(self.w.persistence_busy_retries,2);self.assertFalse(self.w.failed.is_set())
        self.w.offer.assert_called_once_with('bars_committed',self.batch)
        self.assertEqual(self.h.store.load_frame(symbol='AAPL',provider='ALPACA',feed='iex',start=CANDLE,end=CANDLE).iloc[0].close,104)
        self.assertEqual(self.w.persistence.unfinished_tasks,0)
    def test_shutdown_during_busy_wait_does_not_ack_uncommitted_bars(self):
        def wait(*a,**kw):self.w.finished.set();raise self.busy()
        with patch.object(self.h.store,'upsert_bars',side_effect=wait):self.w._persist()
        self.w.offer.assert_not_called();self.assertFalse(self.w.failed.is_set())
    def test_non_busy_error_still_fails_closed_without_retry_or_ack(self):
        error=sqlite3.OperationalError('corrupt');error.sqlite_errorcode=sqlite3.SQLITE_CORRUPT
        with patch.object(self.h.store,'upsert_bars',side_effect=error) as write,patch(
            'bollinger_tick_stream.record_ingest_failure',side_effect=lambda *a:self.w.finished.set()) as record:
            self.w._persist()
        write.assert_called_once();self.assertTrue(self.w.failed.is_set());self.w.offer.assert_not_called()
        record.assert_called_once_with(self.h.database,'BAR_STORAGE_FAILED',error)
