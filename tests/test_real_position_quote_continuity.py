"""Owned quote continuity: isolated failures, provider backoff and nonblocking evidence."""
from datetime import timedelta
from unittest import TestCase
from unittest.mock import Mock,patch
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import sqlite3,json
from manual_trade_service import ManualDataError
from schwab_connection import SchwabError,SchwabTransport,SchwabReadOnlyClient
from tests import test_position_quote_refresh as position_fixtures
from tests.test_manual_trade_service import NOW
from position_quote_watch import PositionQuoteWatch
from option_evidence_recorder import OptionEvidenceRecorder

class OwnedRetryTests(TestCase):
    def test_real_entry_transient_failure_is_scoped_to_failed_instrument(self):
        for error in (TimeoutError(),ConnectionError(),SchwabError('TRANSPORT_FAILURE'),
                SchwabError('HTTP_FAILURE',http_status=503)):
            with self.subTest(error=type(error).__name__):
                _,_,data=self.fixture();data.entry_symbol_isolation=True
                scope=('catalog','SPY','CALL');data._record_retry(NOW,error,scope)
                with data.lock:
                    with self.assertRaisesRegex(ManualDataError,'COOLDOWN'):data._retry_locked(NOW,scope)
                    for other in (('catalog','QQQ','CALL'),('catalog','SPY','PUT'),
                            ('position','AMZN','CALL','owned')):data._retry_locked(NOW,other)
                    data._retry_locked(NOW+timedelta(seconds=15),scope)
                self.assertIsNone(data.entry_retry_at);self.assertIsNone(data.retry_at)

    def test_real_entry_isolation_keeps_provider_backoff_and_unknown_errors_shared(self):
        for error,seconds in ((SchwabError('RATE_LIMITED',http_status=429,retry_after_seconds=60),60),
                (SchwabError('REAUTHORIZATION_REQUIRED'),15),(SchwabError('HTTP_FAILURE',http_status=403),15),
                (RuntimeError(),15),(SchwabError('HTTP_FAILURE',http_status=503,retry_after_seconds=60),60)):
            with self.subTest(error=type(error).__name__,seconds=seconds):
                _,_,data=self.fixture();data.entry_symbol_isolation=True
                data._record_retry(NOW,error,('catalog','SPY','CALL'))
                with data.lock:
                    with self.assertRaisesRegex(ManualDataError,'COOLDOWN'):
                        data._retry_locked(NOW+timedelta(seconds=seconds-1),('catalog','QQQ','CALL'))
                    data._retry_locked(NOW+timedelta(seconds=seconds),('catalog','QQQ','CALL'))

    def fixture(self):
        h,client,data=position_fixtures.PositionQuoteRefreshTests().fixture()
        data.position_quote_isolation=True;data.position_quote_timeout=3.
        return h,client,data

    def test_catalog_transport_failure_keeps_entry_backoff_but_not_owned_quotes(self):
        for error in (TimeoutError('private'),SchwabError('TRANSPORT_FAILURE'),SchwabError('HTTP_FAILURE',http_status=503)):
            with self.subTest(error=type(error).__name__):
                h,client,data=self.fixture();later=NOW+timedelta(minutes=5)
                client.full_chain.side_effect=error
                with self.assertRaises(ManualDataError):data.prepare_calendar('SPY','CALL',later)
                self.assertIsNone(data.retry_at)
                with self.assertRaisesRegex(ManualDataError,'COOLDOWN'):data.prepare_calendar('SPY','CALL',later+timedelta(seconds=1))
                data.get_position_chain('AMZN','CALL',h.code,later)
                client.quotes.assert_called_once_with(['AMZN',h.code],later,request_timeout=3.)

    def test_owned_transport_failure_has_one_second_local_retry_not_fifteen(self):
        h,client,data=self.fixture();client.quotes.side_effect=SchwabError('TRANSPORT_FAILURE')
        with self.assertRaises(ManualDataError):data.get_position_chain('AMZN','CALL',h.code,NOW)
        with self.assertRaisesRegex(ManualDataError,'COOLDOWN'):data.get_position_chain('AMZN','CALL',h.code,NOW+timedelta(seconds=.5))
        client.quotes.side_effect=None
        data.get_position_chain('AMZN','CALL',h.code,NOW+timedelta(seconds=1))
        self.assertEqual(client.quotes.call_count,2);self.assertIsNone(data.retry_at)

    def test_global_auth_forbidden_and_retry_after_still_protect_every_scope(self):
        for error,seconds in ((SchwabError('REAUTHORIZATION_REQUIRED',http_status=401),15),
                (SchwabError('HTTP_FAILURE',http_status=403),15),
                (SchwabError('RATE_LIMITED',http_status=429,retry_after_seconds=60),60)):
            with self.subTest(code=error.code):
                h,client,data=self.fixture();client.full_chain.side_effect=error;later=NOW+timedelta(minutes=5)
                with self.assertRaises(ManualDataError):data.prepare_calendar('SPY','CALL',later)
                with self.assertRaisesRegex(ManualDataError,'COOLDOWN'):data.get_position_chain('AMZN','CALL',h.code,later+timedelta(seconds=seconds-1))
                client.quotes.assert_not_called()
                data.get_position_chain('AMZN','CALL',h.code,later+timedelta(seconds=seconds))

    def test_default_manual_behavior_and_timeout_are_unchanged(self):
        h,client,data=position_fixtures.PositionQuoteRefreshTests().fixture();client.full_chain.side_effect=SchwabError('TRANSPORT_FAILURE')
        later=NOW+timedelta(minutes=5)
        with self.assertRaises(ManualDataError):data.prepare_calendar('SPY','CALL',later)
        with self.assertRaisesRegex(ManualDataError,'COOLDOWN'):data.get_position_chain('AMZN','CALL',h.code,later)

class QuoteTimeoutTests(TestCase):
    def test_short_timeout_only_quotes_and_no_provider_parameter(self):
        oauth=Mock();oauth.access.return_value='SYNTHETIC';transport=Mock()
        client=SchwabReadOnlyClient(oauth,transport=transport)
        client.quotes(['AAPL'],NOW,request_timeout=3.)
        self.assertEqual(transport.request.call_args.kwargs['request_timeout'],3.)
        self.assertEqual(transport.request.call_args.kwargs['params'],{'symbols':'AAPL'})
        transport=SchwabTransport(opener=Mock())
        for path,timeout in (('/trader/v1/accounts/accountNumbers',3),('/marketdata/v1/quotes',0),('/marketdata/v1/quotes',True),('/marketdata/v1/quotes',float('nan'))):
            with self.assertRaises(SchwabError):transport.request('GET',path,request_timeout=timeout)
        transport.opener.open.assert_not_called()

    def test_transport_uses_three_seconds_with_same_rate_spacing(self):
        from io import BytesIO
        opener=Mock();opener.open.side_effect=lambda *a,**k:BytesIO(b'{}')
        timer=[0.];sleeps=[]
        def sleep(s):sleeps.append(s);timer[0]+=s
        transport=SchwabTransport(opener=opener,clock=lambda:timer[0],sleeper=sleep)
        for _ in range(2):transport.request('GET','/marketdata/v1/quotes',request_timeout=3.)
        self.assertEqual(opener.open.call_args.kwargs['timeout'],3.)
        self.assertEqual(sleeps,[1.])

class WatchTests(TestCase):
    contract='AAPL  261125C00360000'
    def test_same_quote_attempts_and_failures_survive_background_dedup(self):
        with TemporaryDirectory() as folder:
            rec=OptionEvidenceRecorder(Path(folder)/'quotes.db',clock=lambda:NOW)
            watch=PositionQuoteWatch(clock=lambda:NOW,monotonic=lambda:0.,recorder=rec)
            quote=Mock(quote_timestamp=NOW,bid=.58)
            with patch('option_evidence_recorder.sqlite3.connect',side_effect=AssertionError('HOT_DISK')):
                for _ in range(2):
                    watch.event(self.contract,'START',started_at=NOW.isoformat(),started=0.)
                    watch.event(self.contract,'RESPONSE',started_at=NOW.isoformat(),started=0.,quote=quote)
                watch.event(self.contract,'ERROR',started_at=NOW.isoformat(),started=0.,error=TimeoutError('private token'))
            rec.start();rec.stop()
            with closing(sqlite3.connect(rec.path)) as db:
                rows=db.execute('SELECT phase,payload FROM position_quote_watch').fetchall()
            self.assertEqual(len(rows),5);self.assertEqual(rec.status()['watch_written'],5)
            self.assertNotIn('private token',str(rows));self.assertEqual(watch.status()['contracts'][self.contract]['failures'],1)

    def test_inflight_age_exposes_blocked_request_without_waiting_for_http(self):
        clock=[NOW];watch=PositionQuoteWatch(clock=lambda:clock[0],monotonic=lambda:0.)
        watch.event(self.contract,'START',started_at=NOW.isoformat(),started=0.)
        clock[0]+=timedelta(seconds=20)
        self.assertEqual(watch.status()['contracts'][self.contract]['active_seconds'],20)

    def test_full_queue_or_bad_recorder_cannot_block_quote_watch(self):
        rec=Mock();rec.record_watch.side_effect=OSError('private')
        watch=PositionQuoteWatch(clock=lambda:NOW,monotonic=lambda:0.,recorder=rec)
        watch.event(self.contract,'ERROR',started_at=NOW.isoformat(),started=0.,error=ValueError('private'))
        self.assertEqual(watch.status()['contracts'][self.contract]['error_code'],'POSITION_QUOTE_FAILED')
        with TemporaryDirectory() as folder:
            rec=OptionEvidenceRecorder(Path(folder)/'q.db',capacity=1,clock=lambda:NOW)
            event=dict(contract=self.contract,phase='START',observed_at=NOW.isoformat())
            self.assertTrue(rec.record_watch(event));self.assertFalse(rec.record_watch(event));self.assertEqual(rec.status()['dropped'],1)

    def test_quote_provider_records_cached_and_failed_attempts_without_extra_http(self):
        from real_live_opportunities import RealOpportunities
        from tests.test_schwab_option_order_request import contract
        provider=RealOpportunities(Mock(),Mock(),clock=lambda:NOW,signal_reader=Mock())
        q=contract();provider._quotes[q.snapshot.symbol]=q
        # Use the quote's real fixture timestamp, not a fabricated refreshed one.
        provider.clock=lambda:q.snapshot.quote_timestamp
        provider.position_watch.clock=provider.clock
        self.assertIs(provider.quote_contract(q.snapshot.symbol),q)
        provider.market.get_position_chain.assert_not_called()
        provider.clock=lambda:q.snapshot.quote_timestamp+timedelta(seconds=2)
        provider.position_watch.clock=provider.clock
        provider.market.get_position_chain.side_effect=TimeoutError('private')
        with self.assertRaises(TimeoutError):provider.quote_contract(q.snapshot.symbol)
        row=provider.position_watch.status()['contracts'][q.snapshot.symbol]
        self.assertEqual(row['attempts'],2);self.assertEqual(row['phase'],'ERROR')
        provider.market.get_position_chain.assert_called_once()

    def test_optional_watch_failure_does_not_veto_quote_or_status(self):
        from real_live_opportunities import RealOpportunities
        from tests.test_schwab_option_order_request import contract
        q=contract();provider=RealOpportunities(Mock(),Mock(),clock=lambda:q.snapshot.quote_timestamp,signal_reader=Mock())
        provider._quotes[q.snapshot.symbol]=q
        provider.position_watch.event=Mock(side_effect=RuntimeError('observer'))
        self.assertIs(provider.quote_contract(q.snapshot.symbol),q)
        self.assertEqual(provider.position_quote_status()['instrumentation_errors'],2)
        provider.market.get_position_chain.assert_not_called()
