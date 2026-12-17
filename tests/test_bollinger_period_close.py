"""Verified sparse periods; receipts never authorize synthetic prices or orders."""
from contextlib import closing
from datetime import timedelta
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from alpaca_market_data import AlpacaMarketConfig
from bollinger_period_close import record_verified_periods, TABLE
from bollinger_reference_inputs import ReferenceReader
from bollinger_reference_recovery import ReferenceRecovery, missing_reference_windows
from bollinger_tick_stream import TickGeometry
from tests.test_bollinger_tick_stream import CANDLE, seed


class VerifiedPeriodTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'market.db';self.store,self.closes=seed(self.path)
        self.start=CANDLE-timedelta(minutes=15)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('DELETE FROM minute_bars WHERE timestamp=?',((CANDLE-timedelta(minutes=1)).isoformat(),))
        self.frame=self.store.load_frame(symbol='AAPL',provider='ALPACA',feed='iex',start=self.start,end=CANDLE)
        self.reader=ReferenceReader(self.path,'iex','REGULAR');self.addCleanup(self.reader.close)
        self.session=self.reader('session',(CANDLE.date(),))

    def history(self):
        return self.reader('history',('AAPL',CANDLE,self.session))

    def record(self,**kwargs):
        return record_verified_periods(self.path,kwargs.get('feed','iex'),kwargs.get('symbol','AAPL'),
            [(self.start,CANDLE)],kwargs.get('frame',self.frame),kwargs.get('at',CANDLE))

    def test_sparse_close_requires_receipt_and_preserves_all_twenty_periods(self):
        self.assertIsNone(self.history())
        self.assertEqual(self.record(),1)
        closes,periods=self.history()
        self.assertEqual(list(closes),self.closes);self.assertEqual(len(periods),20)
        geometry=TickGeometry(self.path,'iex');geometry.session=self.session
        self.assertEqual(geometry._history('AAPL',CANDLE,CANDLE),self.closes)
        self.assertEqual(missing_reference_windows(self.path,'AAPL','iex',CANDLE),[])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM minute_bars WHERE timestamp=?',
                ((CANDLE-timedelta(minutes=1)).isoformat(),)).fetchone()[0],0)
        self.assertFalse(self.reader._local.db.in_transaction)

    def test_provider_local_disagreement_does_not_grant_authority(self):
        frame=self.frame.copy();frame.loc[frame.index[-1],'close']+=.01
        self.assertEqual(self.record(frame=frame),0);self.assertIsNone(self.history())

    def test_local_correction_invalidates_receipt(self):
        self.assertEqual(self.record(),1)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('UPDATE minute_bars SET close=close+.01 WHERE timestamp=?',
                ((CANDLE-timedelta(minutes=2)).isoformat(),))
        self.assertIsNone(self.history())

    def test_removal_of_latest_canonical_minute_invalidates_receipt(self):
        self.assertEqual(self.record(),1)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('DELETE FROM minute_bars WHERE timestamp=?',((CANDLE-timedelta(minutes=2)).isoformat(),))
        self.assertIsNone(self.history())

    def test_unclosed_period_empty_response_wrong_feed_symbol_are_rejected(self):
        self.assertEqual(self.record(at=CANDLE-timedelta(microseconds=1)),0)
        self.assertEqual(self.record(frame=self.frame.iloc[:0]),0)
        self.assertEqual(self.record(feed='sip'),0)
        self.assertEqual(self.record(symbol='QQQ'),0)
        self.assertIsNone(self.history())

    def test_receipt_cannot_cover_an_empty_required_period(self):
        self.record()
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('DELETE FROM minute_bars WHERE timestamp>=? AND timestamp<?',
                ((self.start-timedelta(minutes=15)).isoformat(),self.start.isoformat()))
        self.assertIsNone(self.history())

    def test_recovery_requests_whole_period_without_filling_absent_minute(self):
        provider=Mock();provider.fetch_minute_bars.return_value=self.frame
        recovery=ReferenceRecovery(AlpacaMarketConfig('fixture','fixture','iex'),self.store,['AAPL'],provider=provider)
        with patch('bollinger_reference_recovery.record_verified_periods',wraps=record_verified_periods) as record:
            result=recovery.sweep(CANDLE)
            record.assert_called_once()
        self.assertEqual(provider.fetch_minute_bars.call_args.kwargs,
            dict(start=self.start,end=CANDLE-timedelta(minutes=1)))
        self.assertEqual(result['symbols']['AAPL']['verified_periods'],1)
        self.assertEqual(result['symbols']['AAPL']['inserted'],0)
        self.assertEqual(result['symbols']['AAPL']['status'],'REPAIRED')
        self.assertEqual(result['signals_evaluated'],0);self.assertEqual(result['messages_sent'],0)
        self.assertIsNotNone(self.history())

    def test_http_failure_never_creates_receipt(self):
        provider=Mock();provider.fetch_minute_bars.side_effect=TimeoutError()
        recovery=ReferenceRecovery(AlpacaMarketConfig('fixture','fixture','iex'),self.store,['AAPL'],provider=provider)
        self.assertEqual(recovery.sweep(CANDLE)['symbols']['AAPL']['status'],'UNAVAILABLE')
        self.assertIsNone(self.history())
        with closing(sqlite3.connect(self.path)) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(TABLE,)).fetchone())


if __name__=='__main__':unittest.main()
