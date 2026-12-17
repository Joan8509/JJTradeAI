"""Off-thread references, stale generations and preserved original signals."""
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from threading import Event,current_thread
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo
import sqlite3,tempfile,time
from bollinger_reference_inputs import ReferenceInputs,ReferenceReader
from bollinger_tick_stream import TickGeometry,RealtimeBollingerWorker
from tests.test_bollinger_tick_stream import seed,trade,CANDLE
from live_market import MarketBar


def ready(pool,kind,args,revision=0):
    deadline=time.monotonic()+3
    while time.monotonic()<deadline:
        complete,value=pool.poll(kind,args,revision=revision)
        if complete:return value
        time.sleep(.005)
    raise AssertionError('REFERENCE_NOT_READY')


class ReferenceInputTests(TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.path=Path(self.directory.name)/'market.db';self.store,self.closes=seed(self.path)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("INSERT INTO minute_bars SELECT provider,feed,'QQQ',timestamp,open,high,low,close,volume,received_at FROM minute_bars WHERE symbol='AAPL'")
        self.now=CANDLE+timedelta(seconds=1)

    def pool(self,reader=None,**kwargs):
        pool=ReferenceInputs(reader or ReferenceReader(self.path,'iex','REGULAR'),**kwargs)
        self.addCleanup(pool.close);return pool

    def geometry(self,pool):
        geometry=TickGeometry(self.path,'iex',now=lambda:self.now);geometry.reference_inputs=pool
        ready(pool,'session',(CANDLE.date(),));geometry.status('CONECTADO',CANDLE-timedelta(seconds=1))
        return geometry

    def prime(self,geometry,pool,symbol='AAPL'):
        geometry.observe({**trade(100.,self.now,1),'S':symbol},self.now)
        ready(pool,'history',(symbol,CANDLE,geometry.session),revision=(geometry.reference_epoch,0))
        ready(pool,'clocks',(symbol,CANDLE),revision=geometry.reference_epoch)

    def test_reader_matches_official_history_and_releases_transaction(self):
        reader=ReferenceReader(self.path,'iex','REGULAR');self.addCleanup(reader.close)
        session=reader('session',(CANDLE.date(),));closes,periods=reader('history',('AAPL',CANDLE,session))
        self.assertEqual(list(closes),self.closes);self.assertEqual(len(periods),20)
        self.assertFalse(reader._local.db.in_transaction)
        self.assertEqual(reader._local.db.execute('PRAGMA query_only').fetchone(),(1,))
        with self.assertRaises(sqlite3.OperationalError):reader._local.db.execute('DELETE FROM minute_bars')
        reader._local.db.rollback()
        self.assertEqual(reader('clocks',('AAPL',CANDLE)),((),()))

    def test_missing_last_official_minute_cannot_substitute_an_older_close(self):
        reader=ReferenceReader(self.path,'iex','REGULAR');self.addCleanup(reader.close)
        session=reader('session',(CANDLE.date(),))
        self.assertIsNotNone(reader('history',('AAPL',CANDLE,session)))
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('DELETE FROM minute_bars WHERE symbol=? AND timestamp=?',('AAPL',(CANDLE-timedelta(minutes=1)).isoformat()))
        self.assertIsNone(reader('history',('AAPL',CANDLE,session)))
        self.assertFalse(reader._local.db.in_transaction)

    def test_new_york_candle_recovers_exact_utc_official_opening(self):
        self.store.upsert_bar(MarketBar('AAPL',CANDLE,99.5,101.,99.,100.,100),provider='ALPACA',feed='iex')
        reader=ReferenceReader(self.path,'iex','REGULAR');self.addCleanup(reader.close)
        ny_candle=CANDLE.astimezone(ZoneInfo('America/New_York'))
        self.assertNotEqual(ny_candle.isoformat(),CANDLE.isoformat())
        self.assertEqual(reader('opening',('AAPL',ny_candle)),99.5)
        self.assertEqual(reader('opening',('AAPL',CANDLE)),99.5)

    def test_async_geometry_does_no_sql_on_price_thread_and_matches_both_sides(self):
        pool=self.pool();g=self.geometry(pool);self.prime(g,pool)
        connect=sqlite3.connect
        def off_thread(*args,**kwargs):
            if current_thread().name=='MainThread':raise AssertionError('SQL_ON_PRICE_THREAD')
            return connect(*args,**kwargs)
        with patch('sqlite3.connect',side_effect=off_thread),patch.object(g.calendar,'session',side_effect=AssertionError('CALENDAR_ON_PRICE_THREAD')),patch.object(g.store,'load_frame',side_effect=AssertionError('OPENING_ON_PRICE_THREAD')):
            for index,price,side in [(2,104.,'SUPERIOR'),(3,96.,'INFERIOR')]:
                self.now=CANDLE+timedelta(seconds=index)
                snapshot,reason=g.observe(trade(price,self.now,index),self.now)
                self.assertEqual(reason,'EXIT');self.assertEqual(snapshot['signal']['side'],side)
                self.assertEqual(snapshot['signal']['first_strategy_at'],self.now.isoformat())

    def test_slow_one_symbol_does_not_hold_another_symbols_strategy(self):
        entered=Event();release=Event();reader=ReferenceReader(self.path,'iex','REGULAR')
        class Blocking:
            def __call__(self,kind,args):
                if kind=='history' and args[0]=='AAPL':entered.set();release.wait(5)
                return reader(kind,args)
            def close(self):reader.close()
        pool=self.pool(Blocking(),workers=2);self.addCleanup(release.set)
        g=self.geometry(pool)
        g.observe(trade(100.,self.now,1),self.now);self.assertTrue(entered.wait(1))
        self.prime(g,pool,'QQQ');self.now+=timedelta(seconds=1)
        snapshot,reason=g.observe({**trade(104.,self.now,2),'S':'QQQ'},self.now)
        self.assertEqual(reason,'EXIT');self.assertEqual(snapshot['signal']['side'],'SUPERIOR')
        self.assertFalse(release.is_set());release.set()

    def test_old_history_completion_cannot_overwrite_new_bar_revision(self):
        entered=Event();release=Event();reader=ReferenceReader(self.path,'iex','REGULAR');calls=[0]
        class Blocking:
            def __call__(self,kind,args):
                if kind=='history':
                    calls[0]+=1
                    if calls[0]==1:
                        old=reader(kind,args);entered.set();release.wait(5);return old
                return reader(kind,args)
            def close(self):reader.close()
        pool=self.pool(Blocking(),workers=2);self.addCleanup(release.set);g=self.geometry(pool)
        g.observe(trade(100.,self.now,1),self.now);self.assertTrue(entered.wait(1))
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('UPDATE minute_bars SET close=100.5 WHERE symbol=? AND timestamp=?',('AAPL',(CANDLE-timedelta(minutes=1)).isoformat()))
        state=g.states['AAPL'];state['reference_revision']=1
        new=ready(pool,'history',('AAPL',CANDLE,g.session),revision=(g.reference_epoch,1))
        self.assertEqual(new[0][-1],100.5);release.set()
        ready(pool,'history',('AAPL',CANDLE,g.session),revision=(g.reference_epoch,0))
        self.now+=timedelta(seconds=1);g.observe(trade(100.,self.now,2),self.now)
        self.assertEqual(state['history'][-1],100.5)

    def test_reference_wait_preserves_original_clock_without_selling_old_signal(self):
        pool=self.pool();g=self.geometry(pool)
        g.observe(trade(100.,self.now,1),self.now,references_pending=True)
        self.now=CANDLE+timedelta(seconds=2);g.observe(trade(104.,self.now,2),self.now,references_pending=True)
        ready(pool,'history',('AAPL',CANDLE,g.session),revision=(g.reference_epoch,0))
        ready(pool,'clocks',('AAPL',CANDLE),revision=g.reference_epoch)
        self.now=CANDLE+timedelta(seconds=35)
        snapshot,reason=g.observe(trade(104.1,self.now,3),self.now)
        self.assertEqual(reason,'STRATEGY_ENTRY_WINDOW_EXPIRED');self.assertIsNone(snapshot['signal'])
        self.assertEqual(snapshot['strategy_firsts']['SUPERIOR'],(CANDLE+timedelta(seconds=2)).isoformat())

    def test_pending_clock_cannot_publish_geometry_as_new_strategy(self):
        pool=self.pool();g=self.geometry(pool);self.prime(g,pool)
        original=pool.poll
        def pending(kind,args,**kwargs):return (False,None) if kind=='clocks' else original(kind,args,**kwargs)
        with patch.object(pool,'poll',side_effect=pending):
            self.now+=timedelta(seconds=1);snapshot,reason=g.observe(trade(104.,self.now,2),self.now)
        self.assertEqual(reason,'WAITING_FOR_BREAKOUT_CLOCK');self.assertIsNone(snapshot['signal'])

    def test_correction_quarantines_while_reference_read_is_pending(self):
        pool=self.pool();g=self.geometry(pool)
        g.observe(trade(100.,self.now,1),self.now,references_pending=True)
        self.assertEqual(g.observe(dict(T='c',S='AAPL'),self.now)[1],'CORRECTION_QUARANTINE')
        ready(pool,'history',('AAPL',CANDLE,g.session),revision=(g.reference_epoch,0));ready(pool,'clocks',('AAPL',CANDLE),revision=g.reference_epoch)
        self.now+=timedelta(seconds=1);snapshot,reason=g.observe(trade(104.,self.now,2),self.now)
        self.assertEqual(reason,'CORRECTION_QUARANTINE');self.assertIsNone(snapshot['signal'])

    def test_queue_and_thread_count_remain_bounded_when_reads_stall(self):
        entered=Event();release=Event()
        def blocked(kind,args):
            if kind!='session':entered.set();release.wait(5)
            return ()
        pool=self.pool(blocked,workers=1,capacity=1,cache_size=2);self.addCleanup(release.set)
        pool.poll('clocks',('AAPL',CANDLE));self.assertTrue(entered.wait(1))
        pool.poll('clocks',('QQQ',CANDLE))
        for index in range(100):self.assertEqual(pool.poll('clocks',(str(index),CANDLE)),(False,None))
        status=pool.status();self.assertEqual(status['workers'],1);self.assertEqual(status['pending'],1);self.assertEqual(status['cached'],2)
        release.set()

    def test_busy_result_lock_never_waits_on_price_thread(self):
        pool=self.pool()
        with pool._lock:self.assertEqual(pool.poll('clocks',('AAPL',CANDLE)),(False,None))

    def test_failure_in_new_revision_cannot_reuse_prior_success(self):
        class Failing:
            fail=False
            def __call__(self,kind,args):
                if self.fail:raise RuntimeError('PRIVATE_DO_NOT_LOG')
                return ()
        reader=Failing();pool=self.pool(reader)
        self.assertEqual(ready(pool,'clocks',('AAPL',CANDLE),0),())
        reader.fail=True;self.assertEqual(pool.poll('clocks',('AAPL',CANDLE),revision=1),(False,None))
        deadline=time.monotonic()+1
        while not pool.status().get('errors') and time.monotonic()<deadline:time.sleep(.005)
        self.assertEqual(pool.poll('clocks',('AAPL',CANDLE),revision=1),(False,None))
        self.assertNotIn('PRIVATE',str(pool.status()))

    def test_calendar_wait_cannot_replace_lost_opening_with_later_price(self):
        pool=self.pool();g=self.geometry(pool);original=pool.poll
        with patch.object(pool,'poll',side_effect=lambda kind,args,**kw:(False,None) if kind=='session' else original(kind,args,**kw)):
            snapshot,reason=g.observe(trade(100.,self.now,1),self.now)
        self.assertIsNone(snapshot);self.assertEqual(reason,'WAITING_FOR_SESSION_REFERENCE')
        self.assertIn(('AAPL',CANDLE),g.missed_openings)
        self.now+=timedelta(seconds=1);snapshot,reason=g.observe(trade(104.,self.now,2),self.now)
        self.assertIsNone(snapshot['opening']);self.assertIsNone(snapshot['signal'])

    def test_previous_day_warmup_prepares_next_day_before_its_first_price(self):
        pool=self.pool();g=TickGeometry(self.path,'iex',now=lambda:self.now);g.reference_inputs=pool
        # Exact-day calendar has not been requested by any trade. Warm while
        # connected the previous day, then consume the real first price.
        self.assertFalse(g.warm_session_references(CANDLE-timedelta(days=1)))
        ready(pool,'session',(CANDLE.date(),))
        g.status('CONECTADO',CANDLE-timedelta(days=1))
        g.observe(trade(100.,self.now,1),self.now)
        self.assertNotIn(('AAPL',CANDLE),g.missed_openings)
        self.assertEqual(g.states['AAPL']['opening'],100.)
        ready(pool,'history',('AAPL',CANDLE,g.session),revision=(g.reference_epoch,0))
        ready(pool,'clocks',('AAPL',CANDLE),revision=g.reference_epoch)
        self.now+=timedelta(seconds=1)
        snapshot,reason=g.observe(trade(104.,self.now,2),self.now)
        self.assertEqual(reason,'EXIT');self.assertEqual(snapshot['opening'],100.)
        self.assertEqual(snapshot['signal']['first_strategy_at'],self.now.isoformat())

    def test_calendar_warmup_never_applies_session_or_erases_lost_opening(self):
        pool=self.pool();g=self.geometry(pool)
        g.session=None;g.missed_openings.add(('AAPL',CANDLE))
        self.assertTrue(g.warm_session_references(self.now))
        self.assertIsNone(g.session)
        self.assertIn(('AAPL',CANDLE),g.missed_openings)
        self.now+=timedelta(seconds=1)
        snapshot,reason=g.observe(trade(104.,self.now,2),self.now)
        self.assertIsNone(snapshot['opening']);self.assertIsNone(snapshot['signal'])

    def test_calendar_warmup_uses_new_york_day_across_dst_and_midnight(self):
        from unittest.mock import Mock
        from datetime import datetime,timezone,date
        g=TickGeometry(self.path,'iex',now=lambda:self.now)
        pool=Mock();pool.poll.return_value=(False,None);g.reference_inputs=pool
        g.warm_session_references(datetime(2026,11,2,3,30,tzinfo=timezone.utc))
        self.assertEqual([c.args for c in pool.poll.call_args_list],
                         [('session',(date(2026,11,1),)),('session',(date(2026,11,2),))])

    def test_calendar_warmup_never_waits_for_busy_pool_or_reads_sql_inline(self):
        pool=self.pool();g=self.geometry(pool)
        with pool._lock,patch('sqlite3.connect',side_effect=AssertionError('INLINE_SQL')):
            self.assertFalse(g.warm_session_references(self.now))

    def test_worker_keeps_warming_session_without_receiving_any_trade(self):
        worker=RealtimeBollingerWorker(self.path,'iex',['AAPL'],async_references=True)
        try:
            entered=Event()
            with patch.object(worker.geometry,'warm_session_references',side_effect=lambda now:entered.set()):
                self.assertTrue(entered.wait(2),'next-day preparation waited for a price')
            self.assertFalse(worker.failed.is_set())
        finally:worker.close()

    def test_outside_opening_remains_excluded_after_async_history_arrives(self):
        pool=self.pool();g=self.geometry(pool)
        g.observe(trade(104.,self.now,1),self.now)
        ready(pool,'history',('AAPL',CANDLE,g.session),revision=(g.reference_epoch,0));ready(pool,'clocks',('AAPL',CANDLE),revision=g.reference_epoch)
        self.now+=timedelta(seconds=1);snapshot,reason=g.observe(trade(110.,self.now,2),self.now)
        self.assertIsNone(snapshot['signal']);self.assertEqual(snapshot['opening'],104.)
        self.assertGreater(snapshot['opening'],snapshot['geometry']['initial_opening_upper'])

    def test_stale_price_keeps_evidence_but_does_not_publish_or_renew_clock(self):
        pool=self.pool();g=self.geometry(pool);self.prime(g,pool)
        source=CANDLE+timedelta(seconds=2);self.now=source+timedelta(seconds=4)
        snapshot,reason=g.observe(trade(104.,source,2),source)
        self.assertEqual(reason,'STALE_EVIDENCE_ONLY');self.assertIsNone(snapshot['signal'])
        self.now+=timedelta(seconds=1);snapshot,reason=g.observe(trade(104.1,self.now,3),self.now)
        self.assertEqual(reason,'EXIT');self.assertEqual(snapshot['signal']['first_strategy_at'],source.isoformat())
        self.assertEqual(snapshot['signal']['strategy_deadline'],(source+timedelta(seconds=30)).isoformat())

    def test_actual_worker_continues_processing_qqq_while_apple_reference_is_stuck(self):
        worker=RealtimeBollingerWorker(self.path,'iex',['AAPL','QQQ'],async_references=True)
        release=Event();entered=Event();detected=Event();self.addCleanup(release.set)
        try:
            g=worker.geometry;g.now=lambda:self.now;pool=g.reference_inputs;reader=pool.reader
            class Blocking:
                def __call__(self,kind,args):
                    if kind=='history' and args[0]=='AAPL':entered.set();release.wait(5)
                    return reader(kind,args)
                def close(self):reader.close()
            pool.reader=Blocking();ready(pool,'session',(CANDLE.date(),))
            observe=g.observe;results={}
            def capture(message,*args,**kwargs):
                value=observe(message,*args,**kwargs);results[message.get('S')]=value
                if message.get('S')=='QQQ' and value[1]=='EXIT':detected.set()
                return value
            g.observe=capture
            worker.queue.put(('status','CONECTADO',CANDLE-timedelta(seconds=1),None));worker.queue.join()
            worker.queue.put(('trade',trade(100.,self.now,1),self.now,None))
            self.assertTrue(entered.wait(1))
            worker.queue.put(('trade',{**trade(100.,self.now,1),'S':'QQQ'},self.now,None));worker.queue.join()
            ready(pool,'history',('QQQ',CANDLE,g.session),revision=(g.reference_epoch,0));ready(pool,'clocks',('QQQ',CANDLE),revision=g.reference_epoch)
            self.now+=timedelta(seconds=1)
            worker.queue.put(('trade',{**trade(104.,self.now,2),'S':'QQQ'},self.now,None))
            self.assertTrue(detected.wait(1));self.assertFalse(release.is_set());self.assertFalse(worker.failed.is_set())
            self.assertEqual(results['QQQ'][0]['signal']['first_strategy_at'],self.now.isoformat())
        finally:release.set();worker.close()
