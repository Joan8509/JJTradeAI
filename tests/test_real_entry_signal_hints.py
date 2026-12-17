"""Bounded hints from isolated SQLite; no production database or broker."""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import sqlite3
import tempfile
from unittest import TestCase
from unittest.mock import patch
from real_entry_signal_hints import entry_signal_symbols
from real_entry_signal_hints import BoundedSignalHints, SignalHintReader
from threading import Event
from unittest.mock import Mock


class EntrySignalHintsTests(TestCase):
    def test_slow_read_falls_back_without_duplicating_jobs_or_reusing_late_negative(self):
        started=Event();release=Event()
        def slow(database,symbols):
            started.set();release.wait(2);return frozenset()
        reader=Mock(side_effect=slow)
        hints=BoundedSignalHints('unused',reader=reader)
        try:
            self.assertIsNone(hints(['SLV']))
            self.assertTrue(started.wait(.5))
            self.assertIsNone(hints(['IWM']))
            reader.assert_called_once()
        finally:release.set()
        self.assertTrue(hints._pending['done'].wait(.5))
        reader.side_effect=lambda database,symbols:frozenset(symbols)
        self.assertEqual(hints(['IWM']),{'IWM'})
        self.assertEqual(reader.call_count,2)

    def test_reader_failure_uses_authoritative_fallback(self):
        hints=BoundedSignalHints('unused',reader=Mock(side_effect=OSError()))
        self.assertIsNone(hints(['IWM']))

    def test_every_completed_call_reads_again_instead_of_caching_empty_hint(self):
        reader=Mock(side_effect=[frozenset(),frozenset({'SLV'})])
        hints=BoundedSignalHints('unused',reader=reader)
        self.assertEqual(hints(['SLV']),frozenset())
        self.assertEqual(hints(['SLV']),{'SLV'})
        self.assertEqual(reader.call_count,2)

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'isolated.db'
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('CREATE TABLE bollinger_tick_latest(symbol TEXT PRIMARY KEY,payload_json TEXT)')
            db.executemany('INSERT INTO bollinger_tick_latest VALUES(?,?)',[
                ('SLV',json.dumps(dict(reason='EXIT',signal={'side':'INFERIOR'}))),
                ('AAPL',json.dumps(dict(reason='INSIDE',signal=None)))])

    def test_one_indexed_read_selects_signal_and_retains_missing_symbols(self):
        before=hashlib.sha256(self.path.read_bytes()).digest()
        with patch('real_entry_signal_hints.sqlite3.connect',wraps=sqlite3.connect) as connect:
            self.assertEqual(entry_signal_symbols(self.path,['AAPL','SLV','MISSING']),{'SLV','MISSING'})
            connect.assert_called_once()
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).digest(),before)

    def test_missing_database_falls_back_and_is_never_created(self):
        missing=self.path.with_name('missing.db')
        self.assertIsNone(entry_signal_symbols(missing,['SLV']))
        self.assertFalse(missing.exists())

    def test_corrupt_payload_requests_full_validation_instead_of_empty_result(self):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("UPDATE bollinger_tick_latest SET payload_json='INVALID' WHERE symbol='SLV'")
        self.assertIsNone(entry_signal_symbols(self.path,['AAPL','SLV']))

    def test_empty_and_oversized_requests_do_not_query_database(self):
        self.assertEqual(entry_signal_symbols(self.path,[]),set())
        self.assertIsNone(entry_signal_symbols(self.path,[str(i) for i in range(101)]))

    def test_locked_database_falls_back_without_a_multi_second_wait(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('BEGIN EXCLUSIVE')
            self.assertIsNone(entry_signal_symbols(self.path,['SLV']))
            db.rollback()

    def test_reused_connection_reads_new_commit_and_keeps_no_transaction(self):
        reader=SignalHintReader();self.addCleanup(reader.close)
        with patch('real_entry_signal_hints.sqlite3.connect',wraps=sqlite3.connect) as connect:
            self.assertEqual(reader(self.path,['AAPL']),set())
            with closing(sqlite3.connect(self.path)) as writer,writer:
                writer.execute('UPDATE bollinger_tick_latest SET payload_json=? WHERE symbol=?',
                    (json.dumps(dict(reason='EXIT',signal={'side':'SUPERIOR'})),'AAPL'))
            self.assertEqual(reader(self.path,['AAPL']),{'AAPL'})
            self.assertEqual(connect.call_count,2) # one reader and one writer
        self.assertFalse(reader._local.db.in_transaction)
        with self.assertRaises(sqlite3.OperationalError):reader._local.db.execute('DELETE FROM bollinger_tick_latest')

    def test_reused_connection_lock_failure_returns_no_stale_hint_then_recovers(self):
        reader=SignalHintReader();self.addCleanup(reader.close)
        self.assertEqual(reader(self.path,['SLV']),{'SLV'})
        original=reader._local.db
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute('BEGIN EXCLUSIVE')
            try:self.assertIsNone(reader(self.path,['SLV']))
            finally:writer.rollback()
        self.assertIs(reader._local.db,original)
        self.assertFalse(original.in_transaction)
        self.assertEqual(reader(self.path,['SLV']),{'SLV'})

    def test_changed_database_cannot_reuse_previous_negative_hint(self):
        reader=SignalHintReader();self.addCleanup(reader.close)
        self.assertEqual(reader(self.path,['AAPL']),set())
        other=self.path.with_name('other.db')
        with closing(sqlite3.connect(other)) as db,db:
            db.execute('CREATE TABLE bollinger_tick_latest(symbol TEXT PRIMARY KEY,payload_json TEXT)')
            db.execute('INSERT INTO bollinger_tick_latest VALUES (?,?)',
                ('AAPL',json.dumps(dict(reason='EXIT',signal={'side':'SUPERIOR'}))))
        self.assertEqual(reader(other,['AAPL']),{'AAPL'})
        self.assertIsNone(reader(other.with_name('missing.db'),['AAPL']))
        self.assertIsNone(reader._local.db)

    def test_reader_does_not_reuse_a_transaction_after_corrupt_payload(self):
        reader=SignalHintReader();self.addCleanup(reader.close)
        self.assertEqual(reader(self.path,['SLV']),{'SLV'})
        with closing(sqlite3.connect(self.path)) as writer,writer:
            writer.execute("UPDATE bollinger_tick_latest SET payload_json='bad' WHERE symbol='SLV'")
        self.assertIsNone(reader(self.path,['SLV']))
        self.assertIsNone(reader._local.db)
