"""The free-data experiment cannot authorize or send trading actions."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import overnight_feed_observer as o

NOW = datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)


class ReadOnlySourceTests(unittest.TestCase):
    def test_all_routes_are_data_gets_and_latest_feed_is_free(self):
        for kind in o.INTERVALS:
            url = urlsplit(o.query(kind, ['AAPL', 'QQQ'], NOW))
            self.assertEqual(url.netloc, 'data.alpaca.markets')
            self.assertNotIn('orders', url.path)
            args = parse_qs(url.query)
            self.assertEqual(args['feed'], ['boats' if kind == 'history' else 'overnight'])
            if kind == 'history':
                self.assertGreaterEqual(NOW-o.stamp(args['end'][0]), timedelta(minutes=16))
                self.assertEqual(args['timeframe'], ['1Min'])

    def test_unknown_route_or_injected_symbol_is_not_a_network_request(self):
        with self.assertRaises(ValueError):
            o.query('place_order', ['QQQ'], NOW)
        with self.assertRaises(ValueError):
            o.query('quotes', ['QQQ&feed=boats'], NOW)

    def test_credentials_are_only_headers_no_redirect(self):
        reader = o.DataReader({'ALPACA_API_KEY': 'private-key', 'ALPACA_API_SECRET': 'private-secret'})
        response = Mock(status=200)
        response.read.return_value = b'{"quotes":{}}'
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        reader.opener.open = Mock(return_value=response)
        result = reader.get('quotes', ['QQQ'], NOW)
        request = reader.opener.open.call_args.args[0]
        self.assertEqual(request.get_method(), 'GET')
        self.assertIsNone(request.data)
        self.assertNotIn('private', request.full_url)
        self.assertNotIn('private', json.dumps(result))
        self.assertIsNone(o.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://other.example'))

    def test_auth_failure_stops_calls_without_logging_body(self):
        reader = o.DataReader({'ALPACA_API_KEY': 'k', 'ALPACA_API_SECRET': 's'})
        reader.opener.open = Mock(side_effect=HTTPError('https://private', 403, 'secret-body', {}, BytesIO(b'secret')))
        result = reader.get('quotes', ['QQQ'], NOW)
        self.assertEqual(result, {'state': 'HTTP_ERROR', 'http': 403})
        self.assertEqual(reader.get('bars', ['QQQ'], NOW)['state'], 'AUTHORIZATION_STOPPED')
        self.assertEqual(reader.opener.open.call_count, 1)

    def test_rate_limit_honors_backoff_across_all_endpoints(self):
        reader = o.DataReader({'ALPACA_API_KEY': 'k', 'ALPACA_API_SECRET': 's'})
        reader.opener.open = Mock(side_effect=HTTPError('https://data', 429, '', {'Retry-After': '120'}, None))
        with patch.object(o.time, 'monotonic', return_value=10):
            self.assertEqual(reader.get('quotes', ['QQQ'], NOW)['http'], 429)
        with patch.object(o.time, 'monotonic', return_value=100):
            self.assertEqual(reader.get('bars', ['QQQ'], NOW)['state'], 'RATE_BACKOFF')
        self.assertEqual(reader.opener.open.call_count, 1)

    def test_exception_text_never_reaches_evidence(self):
        reader = o.DataReader({'ALPACA_API_KEY': 'k', 'ALPACA_API_SECRET': 's'})
        reader.opener.open = Mock(side_effect=RuntimeError('private-credential-value'))
        self.assertEqual(reader.get('trades', ['QQQ'], NOW), {'state': 'READ_FAILED', 'error_type': 'RuntimeError'})


class ObserverTests(unittest.TestCase):
    def test_invalid_naive_reversed_and_unbounded_windows(self):
        for start, end in [('2026-12-06T20:00:00', NOW), (NOW, NOW), (NOW, NOW+timedelta(hours=11))]:
            with self.assertRaises(ValueError):
                o.validate_window(start, end)

    def test_future_timestamps_do_not_turn_into_zero_latency(self):
        self.assertEqual(o.source_age({'t': (NOW+timedelta(seconds=10)).isoformat()}, NOW), -10)
        self.assertEqual(o.source_age({'t': (NOW-timedelta(minutes=15)).isoformat()}, NOW), 900)
        self.assertIsNone(o.source_age({'t': 'not-a-timestamp'}, NOW))

    def test_expired_window_never_fetches_data_or_rearms_queue(self):
        with TemporaryDirectory() as temp:
            reader = Mock()
            observer = o.Observer(temp, ['QQQ'], NOW-timedelta(hours=2), NOW-timedelta(hours=1), reader)
            with patch.object(o, 'datetime', wraps=datetime) as clock:
                clock.now.return_value = NOW
                result = observer.run()
            reader.get.assert_not_called()
            self.assertEqual(result['state'], 'COMPLETE')
            self.assertFalse(result['orders_enabled'])
            self.assertFalse(result['strategy_alerts'])
            self.assertFalse(json.loads((Path(temp)/'report.json').read_text())['strategy_validated'])

    def test_low_disk_or_size_limit_cannot_make_a_request(self):
        with TemporaryDirectory() as temp:
            reader = Mock()
            observer = o.Observer(temp, ['QQQ'], NOW, NOW+timedelta(hours=1), reader)
            with patch.object(o.shutil, 'disk_usage', return_value=Mock(free=1)):
                self.assertEqual(observer.sample('quotes', NOW), 'STORAGE_LIMIT')
            observer.size = o.MAX_BYTES
            self.assertEqual(observer.sample('quotes', NOW), 'STORAGE_LIMIT')
            reader.get.assert_not_called()

    def test_single_instance_does_not_depend_on_trading_database(self):
        with TemporaryDirectory() as temp:
            with o.singleton(Path(temp)):
                with self.assertRaises(OSError):
                    with o.singleton(Path(temp)):
                        self.fail('second observer acquired the lock')
            with o.singleton(Path(temp)):
                pass

    def test_sunday_start_and_monday_end_are_stored_in_utc(self):
        start, end = o.validate_window('2026-12-06T20:00:00-05:00', '2026-12-07T04:20:00-05:00')
        self.assertEqual(start.isoformat(), '2026-12-07T01:00:00+00:00')
        self.assertEqual(end-start, timedelta(hours=8, minutes=20))

    def test_missing_delayed_reference_is_not_counted_as_an_ohlc_match(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)/'samples.jsonl'
            def record(kind, bars):
                return dict(kind=kind, state='OK', received_at=NOW.isoformat(), data={'bars': bars})
            def bar(second, price):
                return dict(t=(NOW+timedelta(seconds=second)).isoformat(), o=price, h=price, l=price, c=price)
            first = bar(0, 100)
            corrected = bar(0, 101)
            unverified = bar(60, 102)
            # First-captured derived value must not be replaced by a later correction.
            rows = [record('bars', {'QQQ': first}), record('bars', {'QQQ': corrected}),
                    record('bars', {'QQQ': unverified}), record('history', {'QQQ': [corrected]})]
            path.write_text(''.join(json.dumps(r)+'\n' for r in rows), encoding='utf8')
            result = o.report(path, Path(temp)/'report.json')
            self.assertEqual(result['compared_bars'], 1)
            self.assertEqual(result['identical_ohlc'], 0)
            self.assertEqual(result['different_ohlc'], 1)
            self.assertEqual(result['derived_without_comparison'], 1)
            self.assertFalse(result['strategy_validated'])


if __name__ == '__main__':
    unittest.main()
