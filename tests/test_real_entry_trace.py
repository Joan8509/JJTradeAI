"""Private timing archive, isolation and end-to-end reporting on fixtures only."""
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch
from types import SimpleNamespace
import sqlite3,json,time
from real_entry_trace import compact_records
from option_evidence_recorder import OptionEvidenceRecorder
from scripts.report_entry_latency import read_trace,timeline
from tests import test_real_live_adapters as adapters
from tests.test_schwab_option_order_request import NOW,contract
from tests.test_real_order_ledger import Vault

SIGNAL='REAL:'+'a'*64;REQUEST='b'*32
T0='2026-12-04T14:30:00+00:00';T1='2026-12-04T14:30:01+00:00';T2='2026-12-04T14:30:02+00:00'


def sample():
    dispatch={REQUEST:dict(signal_key=SIGNAL,stages=dict(order_http=dict(started_at=T1,finished_at=T2,seconds=1.,error=None))),
        SIGNAL:dict(stages=dict(queue_claim=dict(started_at=T1,finished_at=T1,seconds=.01,error=None)))}
    attempts={SIGNAL:dict(symbol='SLV',first_signal_at=T0,started_at=T0,checked_at=T1,
        outcome='PREPARED_NOT_SENT',seconds=dict(contract_search=.2,broker_preview=.3,total=1.),
        observed_source_at=T0,observed_received_at=T0,observed_checked_at=T0,
        first_attempt=dict(started_at=T0,checked_at=T1,outcome='PREPARED_NOT_SENT',seconds=dict(total=1.)))}
    return dispatch,attempts


class TraceArchiveTests(TestCase):
    def test_dispatch_handoff_and_entry_or_exit_claim_timing_keep_only_allowed_fields(self):
        dispatch,_=sample()
        for name in ('entry_dispatch_handoff','prepared_claim_take'):
            dispatch[REQUEST]['stages'][name]=dict(started_at=T1,finished_at=T2,seconds=.2,body='PRIVATE')
        result=compact_records(dispatch,{})
        stages=next(r for r in result if r['trace_key']==REQUEST)['payload']['stages']
        self.assertEqual(stages['entry_dispatch_handoff']['seconds'],.2)
        self.assertEqual(stages['prepared_claim_take']['started_at'],T1)
        self.assertNotIn('PRIVATE',json.dumps(result))

    def test_allowlist_removes_accounts_tokens_bodies_and_unbounded_quote_details(self):
        dispatch,attempts=sample();dispatch[REQUEST].update(account='PRIVATE',token='SECRET',body={'message':'SECRET'})
        dispatch[REQUEST]['stages']['order_http'].update(headers='SECRET',body='SECRET')
        attempts[SIGNAL].update(contract_check={'token':'SECRET'},account='PRIVATE')
        attempts[SIGNAL]['first_failure']=dict(code='LIVE_PREVIEW_NOT_ACCEPTED',checked_at=T1,phase='broker_preview',response='SECRET')
        raw=json.dumps(compact_records(dispatch,attempts))
        self.assertNotIn('SECRET',raw);self.assertNotIn('PRIVATE',raw);self.assertNotIn('contract_check',raw)
        self.assertIn('LIVE_PREVIEW_NOT_ACCEPTED',raw)

    def test_bad_keys_unknown_stages_and_nonfinite_durations_do_not_enter_archive(self):
        dispatch,attempts=sample();dispatch['ACCOUNT_OR_TOKEN']=dispatch[REQUEST]
        dispatch[REQUEST]['stages']['body']=dict(started_at=T0,finished_at=T1,seconds=1.)
        dispatch[REQUEST]['stages']['order_http']['seconds']=float('nan')
        records=compact_records(dispatch,attempts);raw=json.dumps(records,allow_nan=False)
        self.assertNotIn('ACCOUNT_OR_TOKEN',raw);self.assertNotIn('body',raw);self.assertNotIn('order_http',raw)

    def test_compaction_is_bounded_and_does_not_mutate_published_snapshot(self):
        dispatch,attempts=sample();before=deepcopy((dispatch,attempts))
        compact_records(dispatch,attempts);self.assertEqual((dispatch,attempts),before)
        dispatch={format(i,'032x'):v for i,v in enumerate([dispatch[REQUEST]]*100)}
        self.assertEqual(len(compact_records(dispatch,{})),64)

    def test_archive_is_async_preserves_original_times_and_survives_recorder_restart(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'isolated.db';rec=OptionEvidenceRecorder(path,clock=lambda:NOW)
            with patch('option_evidence_recorder.sqlite3.connect',side_effect=AssertionError('PRODUCER_IO')):
                self.assertTrue(rec.record_entry_trace(*sample()))
            self.assertFalse(path.exists());rec.start();rec.stop()
            rows=read_trace(path,REQUEST);self.assertEqual(len(rows),3)
            stored=next(r for r in rows if r['trace_key']==REQUEST)['payload']
            self.assertEqual(stored['stages']['order_http']['started_at'],T1)
            rec2=OptionEvidenceRecorder(path,clock=lambda:NOW);rec2.start();rec2.stop()
            self.assertEqual(read_trace(path,REQUEST),rows)

    def test_repeated_identical_snapshots_deduplicate_but_changed_stage_is_preserved(self):
        with TemporaryDirectory() as tmp:
            rec=OptionEvidenceRecorder(Path(tmp)/'isolated.db',clock=lambda:NOW)
            for _ in range(3):self.assertTrue(rec.record_entry_trace(*sample()))
            dispatch,attempts=sample();dispatch[REQUEST]['stages']['order_http']['seconds']=.8
            self.assertTrue(rec.record_entry_trace(dispatch,attempts));rec.start();rec.stop()
            rows=read_trace(rec.path,REQUEST);self.assertEqual(len(rows),4)
            self.assertEqual({r['payload']['stages']['order_http']['seconds'] for r in rows if r['trace_key']==REQUEST},{1.,.8})

    def test_full_queue_or_locked_counter_cannot_add_producer_io(self):
        rec=OptionEvidenceRecorder(capacity=1,clock=lambda:NOW)
        with rec._lock:
            self.assertTrue(rec.record_entry_trace(*sample()))
            self.assertFalse(rec.record_entry_trace(*sample()))
        self.assertEqual(rec.queue.qsize(),1)

    def test_archive_and_quote_watch_keep_existing_evidence_tables(self):
        with TemporaryDirectory() as tmp:
            rec=OptionEvidenceRecorder(Path(tmp)/'isolated.db',clock=lambda:NOW)
            rec.record_entry_trace(*sample());rec.publish((contract(),),phase='ENTRY_CANDIDATE',symbol='AAPL')
            rec.record_watch(dict(observed_at=NOW.isoformat(),contract=contract().snapshot.symbol,phase='START'))
            rec.start();rec.stop()
            with closing(sqlite3.connect(rec.path)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM quotes').fetchone()[0],1)
                self.assertEqual(db.execute('SELECT count(*) FROM position_quote_watch').fetchone()[0],1)
                self.assertEqual(db.execute('SELECT count(*) FROM entry_timing_trace').fetchone()[0],3)

    def test_missing_archive_is_not_created_and_query_uses_key_index(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'missing.db'
            with self.assertRaises(sqlite3.Error):read_trace(path,REQUEST)
            self.assertFalse(path.exists())
            rec=OptionEvidenceRecorder(path,clock=lambda:NOW);rec.record_entry_trace(*sample());rec.start();rec.stop()
            with closing(sqlite3.connect(path)) as db:
                plan=db.execute('EXPLAIN QUERY PLAN SELECT run_id,kind,trace_key,observed_at,payload FROM entry_timing_trace WHERE trace_key=? ORDER BY observed_at DESC LIMIT 512',(REQUEST,)).fetchall()
            self.assertIn('entry_timing_key',str(plan));self.assertNotIn('SCAN entry_timing_trace',str(plan))

    def test_provider_does_not_call_archive_in_entry_thread_and_captures_true_start(self):
        h=adapters.LiveAdapterTests();h.setUp();self.addCleanup(h.doCleanups)
        p,f,*_=h.two_choices(100000);self.addCleanup(f.doCleanups);recorder=Mock();p.evidence_recorder=recorder
        self.assertIsNotNone(p(f.rows[0]));recorder.record_entry_trace.assert_not_called()
        attempt=next(iter(p.attempt_status().values()))
        self.assertEqual(attempt['started_at'],f.h.f.now.isoformat())
        self.assertEqual(attempt['first_signal_at'],f.state['detector_first_at'])

    def test_writer_failure_is_informational_and_does_not_throw_on_publication(self):
        with TemporaryDirectory() as tmp:
            rec=OptionEvidenceRecorder(Path(tmp),clock=lambda:NOW);rec.start();rec.thread.join(2)
            self.assertEqual(rec.status()['state'],'UNAVAILABLE')
            self.assertFalse(rec.record_entry_trace(*sample()))

    def host(self,recorder):
        from real_execution_host import RealExecutionHost
        host=RealExecutionHost(clock=lambda:NOW);host.binding='a'*64
        host.worker=Mock();host.worker.preparation=None;host.worker.notices=None
        host.worker.targets=None;host.worker.external_closes=None
        dispatch,attempts=sample()
        host.worker.status.return_value=dict(exits_current=True,entries_current=True,entry_dispatch_timing=dispatch)
        host.worker.execution.ledger.display_requests.return_value=[]
        host.capital=Mock();host.capital.account_ready.return_value=True;host.capital.account={}
        host.capital.authorization_status.return_value='CURRENT';host.capital.display_budget_snapshot.return_value={}
        host.entry_provider=SimpleNamespace(timing_status=lambda:{},attempt_status=lambda:attempts,
            position_quote_status=lambda:{},evidence_recorder=recorder,reader=None)
        host.protocol=True;host.deployment_hold=False
        host.collector_health=Mock();host.collector_health.status.return_value=dict(current=True)
        host._market_auth=dict(state='CURRENT',checked=time.monotonic())
        return host

    def test_host_archives_existing_status_copies_without_database_or_broker_calls(self):
        rec=OptionEvidenceRecorder(clock=lambda:NOW);host=self.host(rec);store=Vault()
        with patch('real_execution_host.RealHostStatusStore',return_value=store),patch('option_evidence_recorder.sqlite3.connect',side_effect=AssertionError('HOST_IO')):
            host._status([])
        self.assertTrue(store.load()['ready_to_arm']);self.assertEqual(store.load()['entry_timing_archive_revision'],1)
        self.assertEqual(rec.queue.qsize(),1)

    def test_archive_exception_does_not_change_host_readiness_or_original_timings(self):
        rec=Mock();rec.status.return_value={'state':'UNAVAILABLE'}
        rec.record_entry_trace.side_effect=RuntimeError('PRIVATE_TRACE_FAILURE')
        host=self.host(rec);store=Vault()
        with patch('real_execution_host.RealHostStatusStore',return_value=store):host._status([])
        result=store.load();self.assertTrue(result['ready_to_arm']);self.assertEqual(result['blockers'],[])
        self.assertEqual(result['worker']['entry_dispatch_timing'],sample()[0])
        self.assertNotIn('PRIVATE_TRACE_FAILURE',str(result))


class TimelineReportTests(TestCase):
    def records(self):
        return [dict(record,run_id='c'*32,observed_at=T2) for record in compact_records(*sample())]

    def request(self):
        return dict(id=REQUEST,state='FILLED',created_at=T1,entry_signal=dict(key=SIGNAL,first_at=T0),
            fills={'fill':dict(time=T2,price='.4',quantity=1)})

    def test_complete_join_distinguishes_first_strategy_http_fill_and_app_observation(self):
        report=timeline(self.records(),self.request(),[dict(request=REQUEST,state='FILLED',at='2026-12-04T14:30:03+00:00')])
        self.assertEqual(report['signal_to_http_seconds'],1.)
        self.assertEqual(report['approx_signal_to_first_fill_seconds'],2.)
        self.assertEqual(report['dispatch_seconds']['order_http'],1.)
        self.assertFalse(report['missing']);self.assertFalse(report['broker_fill_subsecond_accuracy_proven'])
        self.assertEqual(report['timeline'][-1]['label'],'App confirma ejecucion')

    def test_missing_archive_does_not_turn_created_at_into_http_or_invent_duration(self):
        report=timeline([],self.request())
        self.assertNotIn('signal_to_http_seconds',report)
        self.assertIn('SIGNAL_OR_HTTP_START_NOT_ARCHIVED',report['missing'])
        self.assertIn('MATCHING_PREPARATION_NOT_ARCHIVED',report['missing'])

    def test_later_preparation_is_not_attributed_to_earlier_request(self):
        rows=self.records()
        for row in rows:
            if row['kind']=='OPPORTUNITY':row['payload']['checked_at']='2026-12-04T14:30:04+00:00'
        self.assertIn('MATCHING_PREPARATION_NOT_ARCHIVED',timeline(rows,self.request())['missing'])

    def test_whole_second_broker_time_before_signal_stays_uncertain_instead_of_zero(self):
        request=self.request();request['fills']['fill']['time']='2026-12-04T14:29:59+00:00'
        report=timeline(self.records(),request)
        self.assertNotIn('approx_signal_to_first_fill_seconds',report)
        self.assertIn('BROKER_CLOCK_PRECISION_OR_ORDER',report['missing'])
