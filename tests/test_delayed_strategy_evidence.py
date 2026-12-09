"""Delayed observations retain evidence, never execute or renew a clock."""
from datetime import timedelta
import json,sqlite3
from unittest import TestCase
from unittest.mock import patch
from tests import test_bollinger_tick_stream as fixtures
from tests.test_bollinger_tick_stream import CANDLE,trade
from bollinger_tick_stream import TickRepository,TickGeometry

class DelayedEvidenceTests(TestCase):
    def setUp(self):
        self.h=fixtures.TickGeometryTests();self.h.setUp();self.addCleanup(self.h.doCleanups)
        self.h.observe(100.,1,1)
    def late(self,price,offset=2,at=6,identifier=2,**kwargs):
        self.h.now=CANDLE+timedelta(seconds=at)
        stamp=CANDLE+timedelta(seconds=offset)
        return self.h.geometry.observe(trade(price,stamp,identifier),stamp+timedelta(milliseconds=10),**kwargs)
    def test_delayed_non_signal_does_not_poison_a_proven_opening(self):
        snap,reason=self.late(100.)
        self.assertEqual(reason,'STALE_EVIDENCE_ONLY');self.assertIsNone(snap['signal'])
        self.assertEqual(snap['opening'],100.)
        self.assertNotIn(('AAPL',CANDLE),self.h.geometry.missed_openings)
        fresh,reason=self.h.observe(104.,7,3)
        self.assertEqual(reason,'EXIT');self.assertEqual(fresh['signal']['first_strategy_at'],(CANDLE+timedelta(seconds=7)).isoformat())
    def test_delayed_complete_tick_records_actual_clock_but_never_a_signal(self):
        with patch.object(self.h.geometry,'_history',side_effect=AssertionError('No delayed history fetch')):
            snap,reason=self.late(104.)
        self.assertIsNone(snap['signal']);self.assertIsNone(snap['geometry']['side'])
        self.assertEqual(snap['geometry']['candidate_side'],'SUPERIOR')
        fresh,reason=self.h.observe(104.,7,3)
        self.assertEqual(reason,'EXIT');self.assertEqual(fresh['signal']['first_strategy_at'],(CANDLE+timedelta(seconds=2)).isoformat())
    def test_delayed_complete_tick_cannot_renew_an_expired_opportunity(self):
        self.late(104.,at=40)
        fresh,reason=self.h.observe(104.,41,3)
        self.assertEqual(reason,'STRATEGY_ENTRY_WINDOW_EXPIRED');self.assertIsNone(fresh['signal'])
    def test_multiple_delayed_qualifying_ticks_keep_the_first_source_time(self):
        self.late(104.);self.late(105.,offset=3,at=8,identifier=3)
        fresh,reason=self.h.observe(105.,9,4)
        self.assertEqual(reason,'EXIT');self.assertEqual(fresh['signal']['first_strategy_at'],(CANDLE+timedelta(seconds=2)).isoformat())
    def test_duplicate_late_trade_cannot_poison_a_previously_observed_opening(self):
        self.h.now=CANDLE+timedelta(seconds=8)
        snap,reason=self.h.geometry.observe(trade(100.,CANDLE+timedelta(seconds=1),1),self.h.now)
        self.assertIsNone(snap);self.assertEqual(reason,'DUPLICATE')
        snap,reason=self.h.observe(104.,9,3)
        self.assertEqual(reason,'EXIT')
    def test_unknown_opening_or_correction_cannot_create_clock(self):
        for field,value in [('opening',None),('quarantined',True)]:
            with self.subTest(field=field):
                state=self.h.geometry.states['AAPL'];old=state[field];state[field]=value
                snap,reason=self.late(104.,identifier=20 if field=='opening' else 21)
                self.assertIsNone(snap['signal']);self.assertFalse(state['strategy_firsts'])
                state[field]=old;self.h.geometry.missed_openings.clear()
    def test_pending_reference_commit_defers_clock_then_replays_original_source(self):
        snap,reason=self.late(104.,references_pending=True)
        self.assertIsNone(snap['signal']);self.assertEqual(reason,'STALE_EVIDENCE_ONLY')
        self.assertFalse(self.h.geometry.states['AAPL']['strategy_firsts'])
        snap,reason=self.h.observe(104.,7,3)
        self.assertEqual(reason,'EXIT')
        self.assertEqual(snap['signal']['first_strategy_at'],(CANDLE+timedelta(seconds=2)).isoformat())

    def test_delayed_first_open_and_pending_history_do_not_lose_the_candle(self):
        self.h.geometry.status('CONECTADO',CANDLE-timedelta(seconds=1))
        self.h.now=CANDLE+timedelta(seconds=6)
        snap,reason=self.h.geometry.observe(trade(100.,CANDLE+timedelta(seconds=1),100),self.h.now,references_pending=True)
        self.assertEqual(reason,'STALE_EVIDENCE_ONLY');self.assertEqual(snap['opening'],100.)
        self.late(104.,offset=2,at=7,identifier=101,references_pending=True)
        snap,reason=self.h.observe(104.,8,102)
        self.assertEqual(reason,'EXIT')
        self.assertEqual(snap['signal']['first_strategy_at'],(CANDLE+timedelta(seconds=2)).isoformat())

    def test_pending_replay_does_not_renew_old_opportunity(self):
        self.late(104.,references_pending=True)
        snap,reason=self.h.observe(104.,40,3)
        self.assertEqual(reason,'STRATEGY_ENTRY_WINDOW_EXPIRED');self.assertIsNone(snap['signal'])

    def test_busy_history_read_retains_observation_before_retry(self):
        self.h.geometry.states['AAPL']['history']=None
        with patch.object(self.h.geometry,'_history',side_effect=sqlite3.OperationalError('busy')):
            snap,reason=self.late(104.)
        self.assertIsNone(snap);self.assertEqual(reason,'WAITING_FOR_BREAKOUT_CLOCK')
        snap,reason=self.h.observe(104.,7,3)
        self.assertEqual(reason,'EXIT')
        self.assertEqual(snap['signal']['first_strategy_at'],(CANDLE+timedelta(seconds=2)).isoformat())

    def test_pending_buffer_overflow_fences_instead_of_resetting_clock(self):
        state=self.h.geometry.states['AAPL'];state['pending_evidence']=[(CANDLE+timedelta(seconds=1),100.)]*4096
        self.late(104.,references_pending=True)
        snap,reason=self.h.observe(104.,7,3)
        self.assertEqual(reason,'STRATEGY_CLOCK_UNAVAILABLE');self.assertIsNone(snap['signal'])
    def test_reconnect_and_unknown_opening_do_not_gain_permission(self):
        self.h.geometry.status('CONECTADO',CANDLE+timedelta(seconds=1.5))
        snap,reason=self.late(104.)
        self.assertIsNone(snap);self.assertEqual(reason,'DISCONNECTED_OR_STALE')
    def test_opening_outside_is_not_rescued_by_delayed_evidence(self):
        self.h.geometry.status('CONECTADO',CANDLE-timedelta(seconds=1))
        self.h.observe(104.,1,101);self.late(110.,identifier=102)
        snap,reason=self.h.observe(110.,7,103)
        self.assertIsNone(snap['signal']);self.assertEqual(reason,'READY_NO_EXIT')
    def test_delayed_complete_clock_survives_publisher_and_restart(self):
        snap,_=self.late(104.)
        TickRepository(self.h.database).flush({'AAPL':snap},[],state='CONECTADO',feed='iex',symbols=['AAPL'],now=self.h.now)
        self.h.geometry=TickGeometry(self.h.database,'iex',now=lambda:self.h.now)
        self.h.geometry.status('CONECTADO',CANDLE+timedelta(seconds=6))
        # Recover actual opening from completed first-minute evidence after restart.
        from live_market import MarketBar
        self.h.store.upsert_bar(MarketBar('AAPL',CANDLE,100,104,100,104,100),provider='ALPACA',feed='iex')
        snap,reason=self.h.observe(104.,62,4)
        self.assertEqual(reason,'STRATEGY_ENTRY_WINDOW_EXPIRED');self.assertIsNone(snap['signal'])

class CandleAuditTests(TestCase):
    def setUp(self):
        self.h=fixtures.TickGeometryTests();self.h.setUp();self.addCleanup(self.h.doCleanups)
    def test_summary_survives_raw_deletion_and_groups_repeated_reasons(self):
        from bollinger_candle_audit import persist
        snap,_=self.h.observe(100.,1,1)
        message=json.dumps(dict(p=100,_jjtrade=dict(connected=True,opening_uncertain=False,geometry=snap['geometry'])))
        stamp=self.h.now.isoformat();row=(stamp,'AAPL',stamp,'READY_NO_EXIT',message)
        with sqlite3.connect(self.h.database) as db:
            persist(db,[row,row],feed='iex',scope='REGULAR',version='V9')
            db.execute('DELETE FROM bollinger_tick_audit')
            saved=db.execute('SELECT observations,reason,first_json,last_json FROM bollinger_candle_audit').fetchone()
        self.assertEqual(saved[0],2);self.assertEqual(saved[1],'GEOMETRY_NOT_COMPLETE')
        self.assertEqual(saved[2],saved[3]);self.assertNotIn('i',json.loads(saved[2]))
    def test_summary_in_existing_flush_retains_delayed_reason_without_signal(self):
        self.h.observe(100.,1,1);self.h.now=CANDLE+timedelta(seconds=6)
        msg=trade(104.,CANDLE+timedelta(seconds=2),2);snap,reason=self.h.geometry.observe(msg,self.h.now)
        msg['_jjtrade']=dict(geometry=snap['geometry'],connected=True,opening_uncertain=False)
        audit=[(self.h.now.isoformat(),'AAPL',msg['t'],reason,json.dumps(msg))]
        TickRepository(self.h.database).flush({'AAPL':snap},audit,state='CONECTADO',feed='iex',symbols=['AAPL'],now=self.h.now)
        with sqlite3.connect(self.h.database) as db:
            self.assertEqual(db.execute('SELECT reason FROM bollinger_candle_audit').fetchone()[0],'STALE_EVIDENCE_ONLY')
            self.assertEqual(db.execute('SELECT first_at FROM bollinger_full_strategy_clock').fetchone()[0],msg['t'])
    def test_optional_diagnostic_failure_cannot_block_core_signal_publication(self):
        self.h.observe(100.,1,1);snap,reason=self.h.observe(104.,2,2)
        repo=TickRepository(self.h.database)
        with patch('bollinger_candle_audit.persist',side_effect=sqlite3.OperationalError('synthetic')):
            repo.flush({'AAPL':snap},[],state='CONECTADO',feed='iex',symbols=['AAPL'],now=self.h.now)
        self.assertEqual(repo.candle_audit_failures,1)
        with sqlite3.connect(self.h.database) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM bollinger_full_strategy_clock').fetchone()[0],1)
            self.assertEqual(json.loads(db.execute('SELECT payload_json FROM bollinger_tick_latest').fetchone()[0])['signal']['side'],'SUPERIOR')
