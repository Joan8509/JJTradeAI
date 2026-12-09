from datetime import datetime,timezone,timedelta
from unittest import TestCase
from unittest.mock import Mock
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from threading import Thread,Event,Lock,current_thread
import time
from real_collector_health import StreamHealthReader
from real_collector_health import CollectorHealth

class CollectorHealthTests(TestCase):
    def setUp(self):
        self.now=datetime(2026,11,25,15,tzinfo=timezone.utc);self.mono=10.
        self.reader=Mock(return_value=dict(state='CONECTADO',heartbeat=self.now.isoformat(),feed='iex'))
        self.health=CollectorHealth('unused',reader=self.reader,clock=lambda:self.now,monotonic=lambda:self.mono)
    def test_constructor_and_status_do_not_read_or_open_connections(self):
        self.assertFalse(self.health.status()['current']);self.reader.assert_not_called()
        self.health.sample();self.assertTrue(self.health.status()['current'])
    def test_connection_reuse_still_observes_each_new_committed_state(self):
        with TemporaryDirectory() as directory:
            path=Path(directory)/'state.db';reader=StreamHealthReader()
            try:
                with closing(sqlite3.connect(path)) as db,db:
                    db.execute('CREATE TABLE bollinger_tick_runtime(id PRIMARY KEY,state,heartbeat,feed)')
                    db.execute('INSERT INTO bollinger_tick_runtime VALUES(1,?,?,?)',('CONECTADO',self.now.isoformat(),'iex'))
                self.assertEqual(reader(path)['state'],'CONECTADO');first=reader._local.db
                self.assertFalse(first.in_transaction)
                with closing(sqlite3.connect(path)) as db,db:db.execute("UPDATE bollinger_tick_runtime SET state='ERROR'")
                self.assertEqual(reader(path)['state'],'ERROR');self.assertIs(reader._local.db,first)
                self.assertFalse(first.in_transaction)
            finally:reader.close()
    def test_stale_sample_cannot_reuse_an_old_connected_state(self):
        self.health.sample();self.mono+=3.001
        self.assertFalse(self.health.status()['current'])
    def test_busy_read_keeps_original_deadline_without_renewal(self):
        self.health.sample();error=sqlite3.OperationalError('busy');error.sqlite_errorcode=5
        self.reader.side_effect=error;self.mono+=1;self.health.sample()
        self.assertTrue(self.health.status()['current'])
        self.assertEqual(self.health.status()['sample_age'],1)
        self.mono+=2.001;self.health.sample();self.assertFalse(self.health.status()['current'])
    def test_future_stale_disconnected_or_wrong_feed_cannot_show_ready(self):
        for changes in (dict(heartbeat=(self.now+timedelta(seconds=1)).isoformat()),
            dict(heartbeat=(self.now-timedelta(seconds=4)).isoformat()),dict(state='ERROR'),dict(feed='sip')):
            self.reader.return_value=dict(state='CONECTADO',heartbeat=self.now.isoformat(),feed='iex')|changes
            self.health.sample();self.assertFalse(self.health.status()['current'])
    def test_read_failure_and_bad_payload_remove_previous_readiness(self):
        self.health.sample();self.reader.side_effect=RuntimeError('private detail')
        self.health.sample();self.assertFalse(self.health.status()['current']);self.assertNotIn('private',str(self.health.status()))
        self.reader.side_effect=None;self.reader.return_value=None
        self.health.sample();self.assertFalse(self.health.status()['current'])

    def test_stuck_primary_uses_independent_standby_without_relaxing_freshness(self):
        entered=Event();release=Event();backup=Event()
        def reader(database):
            if current_thread().name=='JJTrade-real-collector-health':
                entered.set();release.wait(5)
            else:backup.set()
            return dict(state='CONECTADO',heartbeat=self.now.isoformat(),feed='iex')
        health=CollectorHealth('unused',reader=reader,clock=lambda:self.now)
        try:
            health.start();self.assertTrue(entered.wait(2));self.assertTrue(backup.wait(2))
            deadline=time.monotonic()+1
            while not health.status()['current'] and time.monotonic()<deadline:time.sleep(.01)
            self.assertTrue(health.status()['current']);self.assertEqual(health.status()['revision'],3)
            self.now+=timedelta(seconds=4)
            self.assertFalse(health.status()['current'])  # No new source heartbeat was invented.
        finally:release.set();health.close()

    def test_delayed_old_read_cannot_overwrite_new_connection_state(self):
        for newer_state in ('CONECTADO','ERROR'):
            with self.subTest(newer_state=newer_state):
                entered=Event();release=Event()
                def reader(database):
                    if current_thread().name=='blocked-old-read':
                        entered.set();release.wait(3)
                        return dict(state='OLD',heartbeat=(self.now-timedelta(seconds=4)).isoformat(),feed='iex')
                    return dict(state=newer_state,heartbeat=self.now.isoformat(),feed='iex')
                health=CollectorHealth('unused',reader=reader,clock=lambda:self.now)
                old=Thread(target=health.sample,name='blocked-old-read')
                try:
                    old.start();self.assertTrue(entered.wait(1));health.sample()
                finally:release.set();old.join(2)
                self.assertFalse(old.is_alive());self.assertEqual(health.status()['state'],newer_state)
                self.assertEqual(health.status()['current'],newer_state=='CONECTADO')

    def test_two_stuck_reads_do_not_spawn_unbounded_workers_or_show_ready(self):
        release=Event();both=Event();seen=set();lock=Lock()
        def reader(database):
            with lock:
                seen.add(current_thread().ident)
                if len(seen)==2:both.set()
            release.wait(5)
            return {}
        health=CollectorHealth('unused',reader=reader,clock=lambda:self.now)
        try:
            health.start();health.start()  # Idempotent; only two fixed workers.
            self.assertTrue(both.wait(2));self.assertFalse(health.status()['current'])
            self.assertEqual(len(seen),2)
        finally:release.set();health.close()
