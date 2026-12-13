"""Research-only integration, causality, source immutability and notice safety."""
import ast
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
from unittest import TestCase

from opening_range_observer import (detect, minute, stamp, MarketReader, ResearchStore,
                                    underlying_outcome, send_one, send_activation_notice, notification, Observer,
                                    PROTOCOL, closing_transaction)
from scripts.study_complementary_entries import session_candidates

OPEN = datetime(2026,12,11,14,30,tzinfo=timezone.utc)
AT = OPEN+timedelta(minutes=6)
BEFORE = OPEN-timedelta(days=1)


def formation(down=False):
    rows = [(int(OPEN.timestamp())+i*60,100,100.5,99.5,100.2,20) for i in range(5)]
    rows += [(int(OPEN.timestamp())+300,100.3,100.8,100.2,100.7,20)]
    if down:
        rows = [(r[0],200-r[1],200-r[3],200-r[2],200-r[4],r[5]) for r in rows]
    return rows


def candidate(rows=None, *, now=AT, prior=None, started=BEFORE):
    return detect('AAPL',formation() if rows is None else rows,OPEN,
                  [50]*20 if prior is None else prior,now=now,started_at=started)


class DetectionTests(TestCase):
    def test_up_and_down_use_correct_side(self):
        for down, side in ((False,'CALL'),(True,'PUT')):
            e,q = candidate(formation(down))
            self.assertEqual(e['side'],side)
            self.assertAlmostEqual(e['relative_volume'],2)
            self.assertAlmostEqual(e['extension_width'],.2)
            self.assertTrue(e['notice_eligible'])
            self.assertFalse(e['orders_enabled'])

    def test_matches_frozen_baseline_confirmation_and_near_filter(self):
        for down in (False,True):
            rows = formation(down)
            historical = session_candidates({r[0]:r for r in rows},int(OPEN.timestamp()),int(OPEN.timestamp())+3600,[50]*20)[0]
            reference = next(e for e in historical if e['strategy']=='ORB5_RVOL')
            live,_ = candidate(rows)
            self.assertEqual(stamp(live['confirmed_at']).timestamp(),reference['confirmed_at'])
            self.assertEqual(live['sign'],reference['sign'])
            self.assertEqual(live['level'],reference['level'])

    def test_future_minute_cannot_create_or_modify_signal(self):
        self.assertIsNone(candidate(now=AT-timedelta(microseconds=1))[0])
        rows = formation()+[(int(AT.timestamp()),300,600,1,500,100000)]
        self.assertEqual(candidate()[0],candidate(rows)[0])

    def test_missing_minute_is_never_bridged(self):
        rows = formation();del rows[2]
        self.assertIsNone(candidate(rows)[0])

    def test_exactly_twenty_complete_calendar_openings_required(self):
        for prior in ([50]*19,[50]*21,[50]*19+[None],[50]*19+[0]):
            self.assertIsNone(candidate(prior=prior)[0])

    def test_low_volume_does_not_pass(self):
        e,q = candidate(prior=[100]*20)
        self.assertIsNone(e);self.assertEqual(q['state'],'VOLUME_BELOW_MINIMUM')

    def test_first_breakout_too_far_never_replaced_by_later(self):
        rows = formation();rows[-1]=(rows[-1][0],100.3,101,100.2,100.9,20)
        rows.append((int(AT.timestamp()),100.5,100.8,100.4,100.7,20))
        e,q = candidate(rows,now=AT+timedelta(minutes=1))
        self.assertIsNone(e);self.assertEqual(q['state'],'FIRST_BREAKOUT_TOO_FAR')

    def test_notice_window_does_not_renew_after_restart(self):
        self.assertTrue(candidate(now=AT+timedelta(seconds=30))[0]['notice_eligible'])
        self.assertFalse(candidate(now=AT+timedelta(seconds=31))[0]['notice_eligible'])
        self.assertFalse(candidate(started=AT+timedelta(seconds=1))[0]['notice_eligible'])

    def test_close_at_level_is_not_breakout(self):
        rows = formation();rows[-1]=(rows[-1][0],100.3,100.8,100.2,100.5,20)
        self.assertIsNone(candidate(rows)[0])

    def test_directionless_opening_has_no_signal(self):
        rows = formation();rows[4]=(rows[4][0],100,100.5,99.5,100,20)
        self.assertIsNone(candidate(rows)[0])

    def test_no_post_1030_signal(self):
        rows = formation()[:5]
        for i in range(5,61):
            rows.append((int(OPEN.timestamp())+i*60,100.1,100.8,100,100.7 if i==60 else 100.2,20))
        self.assertIsNone(candidate(rows,now=OPEN+timedelta(minutes=61))[0])

    def test_invalid_bar_and_duplicate_cannot_be_used(self):
        with self.assertRaises(ValueError):minute((0,100,101,102,100,1))
        with self.assertRaises(ValueError):minute((0,100,float('nan'),99,100,1))
        with self.assertRaises(ValueError):candidate(formation()+[formation()[0]])

    def test_notice_distinguishes_research_without_callbacks(self):
        e,_ = candidate()
        message = notification(e)
        self.assertIn('EN ESTUDIO',message)
        self.assertIn('No se ejecutó ninguna orden',message)
        self.assertNotIn('BUY',message)
        self.assertNotIn('callback',message)


def path_rows():
    return [(int(AT.timestamp())+i*60,100,100.1,99.9,100,1) for i in range(30)]


class OutcomeTests(TestCase):
    def test_missing_future_is_unknown_even_if_prior_target_touched(self):
        rows = path_rows();rows[0]=(rows[0][0],100,101,99.9,100,1);rows.pop(10)
        result = underlying_outcome(candidate()[0],rows)
        self.assertFalse(result['complete']);self.assertEqual(result['missing'],1)

    def test_same_minute_target_and_stop_are_ambiguous(self):
        rows = path_rows();rows[0]=(rows[0][0],100,101,99,100,1)
        self.assertEqual(underlying_outcome(candidate()[0],rows)['state'],'SAME_MINUTE_AMBIGUOUS')

    def test_gap_open_resolves_before_intraminute_range(self):
        rows = path_rows();rows[1]=(rows[1][0],100.4,101,99,100,1)
        result = underlying_outcome(candidate()[0],rows)
        self.assertEqual(result['state'],'TARGET_FIRST');self.assertEqual(result['minute_bin'],2)
        self.assertFalse(result['reference_is_fill'])

    def test_downside_target_is_price_fall(self):
        e = candidate(formation(True))[0]
        rows = path_rows();rows[1]=(rows[1][0],100,100.1,99.6,99.9,1)
        self.assertEqual(underlying_outcome(e,rows)['state'],'TARGET_FIRST')


class ArchiveTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = ResearchStore(self.root/'research.sqlite3',started_at=BEFORE,symbols=['AAPL'])
        self.event = candidate()[0]

    def tearDown(self):self.tmp.cleanup()

    def test_restart_keeps_first_activation_and_deduplicates(self):
        self.assertTrue(self.store.record(self.event))
        self.assertFalse(self.store.record(self.event))
        store = ResearchStore(self.store.path,started_at=AT,symbols=['AAPL'])
        self.assertEqual(stamp(store.metadata('started_at')),BEFORE)
        self.assertFalse(store.record(self.event))

    def test_protocol_or_universe_change_requires_new_cohort(self):
        with self.assertRaisesRegex(ValueError,'PROTOCOL_CHANGED'):
            ResearchStore(self.store.path,started_at=AT,symbols=['SPY'])

    def test_notice_once_and_stale_notice_suppressed(self):
        self.store.record(self.event);sent=[]
        send = lambda text: sent.append(text) or {'message_id':10}
        self.assertEqual(send_one(self.store,send,now=AT),'SENT')
        self.assertEqual(send_one(self.store,send,now=AT),'IDLE')
        self.assertEqual(len(sent),1)
        other = dict(self.event,id='OTHER')
        self.store.record(other)
        self.assertEqual(send_one(self.store,send,now=AT+timedelta(seconds=31)),'SKIPPED_STALE')
        self.assertEqual(len(sent),1)

    def test_unknown_delivery_never_blindly_resends(self):
        self.store.record(self.event)
        def fail(text):raise TimeoutError('must not be persisted')
        self.assertEqual(send_one(self.store,fail,now=AT),'DELIVERY_UNKNOWN')
        self.assertEqual(send_one(self.store,fail,now=AT),'IDLE')
        with self.store.connect() as db:
            self.assertNotIn('must not',str(db.execute('SELECT * FROM events').fetchall()))

    def test_claim_survives_crash_and_wont_be_resent(self):
        self.store.record(self.event);self.store.notice(self.event['id'],'SENDING',expected='PENDING')
        self.assertEqual(send_one(self.store,lambda text:self.fail('Unexpected send'),now=AT),'IDLE')

    def test_late_events_do_not_inflate_prospective_effectiveness(self):
        self.store.record(dict(self.event,notice_eligible=False))
        self.store.outcome(self.event['id'],dict(state='TARGET_FIRST',complete=True))
        summary=self.store.summary()
        self.assertEqual(summary['prospective_current_events'],0)
        self.assertEqual(summary['outcomes'],{})
        self.assertEqual(summary['all_detected_outcomes'],{'TARGET_FIRST':1})

    def test_activation_notice_is_distinct_and_sent_only_once(self):
        sent=[]
        send=lambda text: sent.append(text) or {'message_id':9}
        send_activation_notice(self.store,send);send_activation_notice(self.store,send)
        self.assertEqual(len(sent),1)
        self.assertIn('ESTUDIO DE APERTURA ACTIVADO',sent[0])
        self.assertEqual(self.store.metadata('activation_notice')['state'],'SENT')

    def test_uncertain_activation_notice_does_not_repeat(self):
        def fail(text):raise TimeoutError
        send_activation_notice(self.store,fail)
        self.assertEqual(self.store.metadata('activation_notice')['state'],'DELIVERY_UNKNOWN')
        send_activation_notice(self.store,lambda text:self.fail('Unexpected resend'))

    def test_observer_runs_forward_deduplicates_and_records_outcome(self):
        sessions=[(str(i), (OPEN-timedelta(days=21-i)).isoformat(),
                   (OPEN-timedelta(days=21-i)+timedelta(hours=6)).isoformat()) for i in range(1,21)]
        sessions.append(('2026-12-11',OPEN.isoformat(),(OPEN+timedelta(hours=6)).isoformat()))
        class Reader:
            def sessions(self,day):return sessions
            def prior_volumes(self,symbol,dates,now):return [50]*len(dates)
            def bars(self,symbol,start,end,now):
                rows=formation() if start==OPEN else path_rows()
                return rows
        now=[AT]
        observer=Observer(Reader(),self.store,symbols=['AAPL'],clock=lambda:now[0])
        status=observer.cycle();self.assertEqual(status['state'],'OBSERVING')
        self.assertEqual(len(self.store.events()),1)
        observer.cycle();self.assertEqual(len(self.store.events()),1)
        now[0]=AT+timedelta(minutes=30)
        observer.cycle()
        self.assertEqual(self.store.summary()['outcomes'],{'NEITHER':1})

    def test_one_unavailable_symbol_does_not_stop_others(self):
        sessions=[(str(i),(OPEN-timedelta(days=21-i)).isoformat(),'unused') for i in range(1,21)]
        sessions.append(('2026-12-11',OPEN.isoformat(),(OPEN+timedelta(hours=6)).isoformat()))
        class Reader:
            def sessions(self,day):return sessions
            def prior_volumes(self,symbol,dates,now):
                if symbol=='BROKEN':raise sqlite3.OperationalError('interrupted')
                return [50]*20
            def bars(self,symbol,start,end,now):
                if symbol=='BROKEN':raise sqlite3.OperationalError('interrupted')
                return formation()
        observer=Observer(Reader(),self.store,symbols=['BROKEN','AAPL'],clock=lambda:AT)
        observer.cycle()
        result=observer.cycle()
        self.assertEqual(result['state'],'OBSERVING')
        self.assertEqual(result['history_eligible_symbols'],1)
        self.assertEqual(result['coverage']['BROKEN']['state'],'SOURCE_READ_UNAVAILABLE')
        self.assertEqual(len(self.store.events()),1)

    def test_source_reads_are_immutable_and_skip_future_received(self):
        source = self.root/'market.sqlite3'
        with closing_transaction(sqlite3.connect(source)) as db:
            db.execute('CREATE TABLE minute_bars(provider,feed,symbol,timestamp,open,high,low,close,volume,received_at)')
            for i,row in enumerate(formation()):
                at = datetime.fromtimestamp(row[0],timezone.utc).isoformat()
                db.execute('INSERT INTO minute_bars VALUES (?,?,?,?,?,?,?,?,?,?)',
                           ('ALPACA','iex','AAPL',at,*row[1:],(AT+timedelta(seconds=10) if i==5 else AT).isoformat()))
        before = sha256(source.read_bytes()).hexdigest()
        rows = MarketReader(source).bars('AAPL',OPEN,AT,now=AT)
        self.assertEqual(len(rows),5)
        self.assertEqual(sha256(source.read_bytes()).hexdigest(),before)

    def test_passive_quote_cursor_does_not_backfill_or_modify_source(self):
        source = self.root/'options.sqlite3'
        with closing_transaction(sqlite3.connect(source)) as db:
            db.execute('CREATE TABLE quotes(id INTEGER PRIMARY KEY,observed_at,symbol,contract,quote_at,payload)')
            db.execute('INSERT INTO quotes VALUES (1,?,?,?,?,?)',(AT.isoformat(),'AAPL','ABC',AT.isoformat(),'{}'))
        self.assertEqual(self.store.copy_quotes(source,symbols=['AAPL']),0)
        with closing_transaction(sqlite3.connect(source)) as db:
            db.execute('INSERT INTO quotes VALUES (2,?,?,?,?,?)',(AT.isoformat(),'AAPL','ABC',AT.isoformat(),'{}'))
        before = sha256(source.read_bytes()).hexdigest()
        self.assertEqual(self.store.copy_quotes(source,symbols=['AAPL']),1)
        self.assertEqual(self.store.copy_quotes(source,symbols=['AAPL']),0)
        self.assertEqual(sha256(source.read_bytes()).hexdigest(),before)
        self.assertEqual(self.store.summary()['passive_option_quotes'],1)
        self.assertEqual(self.store.summary()['option_profitability'],'NOT_ESTABLISHED_NO_EXECUTIONS_OR_ADMISSION')

    def test_no_orders_or_production_writers_imported(self):
        root = Path(__file__).resolve().parents[1]
        for name in ('opening_range_observer.py','scripts/observe_opening_range.py'):
            tree = ast.parse((root/name).read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if isinstance(node,ast.ImportFrom):
                    self.assertFalse((node.module or '').startswith(('real_','schwab_','manual_trade','market_store','vps_private_runtime')))
                if isinstance(node,ast.Constant) and isinstance(node.value,str):
                    self.assertNotIn('api.schwabapi.com',node.value)
                    self.assertNotIn('callback_data',node.value)
