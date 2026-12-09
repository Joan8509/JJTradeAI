"""Bounded free overnight-data study. GET-only; no strategy or execution imports.

This observer measures a derived feed; it never produces BBV signals, Telegram
messages, account commands, or orders. All evidence stays in a private directory.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import shutil
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

UTC = timezone.utc
MAX_BYTES = 128 * 1024 * 1024
MIN_FREE_BYTES = 512 * 1024 * 1024
INTERVALS = {'quotes': 5, 'bars': 15, 'trades': 30, 'history': 300}
BASE = 'https://data.alpaca.markets'
ROUTES = {'quotes': '/v2/stocks/quotes/latest',
          'bars': '/v2/stocks/bars/latest',
          'trades': '/v2/stocks/trades/latest',
          'history': '/v2/stocks/bars'}


def stamp(value):
    result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError('TIMEZONE_REQUIRED')
    return result.astimezone(UTC)


def symbols(values):
    result = tuple(dict.fromkeys(str(s).strip().upper() for s in values))
    if not result or len(result) > 30 or any(not re.fullmatch(r'[A-Z][A-Z0-9.-]{0,9}', s) for s in result):
        raise ValueError('SYMBOLS_INVALID')
    return result


def validate_window(start, end):
    start, end = stamp(start), stamp(end)
    if not timedelta(0) < end-start <= timedelta(hours=10):
        raise ValueError('OBSERVATION_WINDOW_INVALID')
    return start, end


def query(kind, watched, now):
    """Fixed data-only routes. History ends 16min ago, never a paid latest feed."""
    if kind not in ROUTES:
        raise ValueError('DATA_ROUTE_INVALID')
    params = {'symbols': ','.join(symbols(watched)),
              'feed': 'boats' if kind == 'history' else 'overnight'}
    if kind == 'history':
        end = stamp(now)-timedelta(minutes=16)
        params.update(timeframe='1Min', start=(end-timedelta(minutes=10)).isoformat(),
                      end=end.isoformat(), limit=1000, sort='asc')
    return BASE+ROUTES[kind]+'?'+urlencode(params)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class DataReader:
    def __init__(self, config):
        self.headers = {'APCA-API-KEY-ID': config['ALPACA_API_KEY'],
                        'APCA-API-SECRET-KEY': config['ALPACA_API_SECRET']}
        self.opener = build_opener(NoRedirect())
        self.blocked = False
        self.resume_at = 0.0

    def get(self, kind, watched, now):
        if self.blocked:
            return {'state': 'AUTHORIZATION_STOPPED'}
        if time.monotonic() < self.resume_at:
            return {'state': 'RATE_BACKOFF'}
        request = Request(query(kind, watched, now), headers=self.headers, method='GET')
        started = time.monotonic()
        try:
            with self.opener.open(request, timeout=5) as response:
                raw = response.read(2*1024*1024+1)
                if len(raw) > 2*1024*1024:
                    raise ValueError('RESPONSE_TOO_LARGE')
                payload = json.loads(raw)
                if not isinstance(payload, dict):
                    raise ValueError('PAYLOAD_INVALID')
                return {'state': 'OK', 'http': response.status, 'data': payload,
                        'elapsed_ms': (time.monotonic()-started)*1000}
        except HTTPError as exc:
            if exc.code in (401, 403):
                self.blocked = True
            if exc.code == 429:
                try:
                    delay = float(exc.headers.get('Retry-After', '60'))
                    if not math.isfinite(delay):
                        raise ValueError
                except (TypeError, ValueError):
                    delay = 60
                self.resume_at = time.monotonic()+max(60, min(delay, 3600))
            return {'state': 'HTTP_ERROR', 'http': exc.code}
        except Exception as exc:
            # Exception bodies, headers, URLs and credentials never enter logs.
            return {'state': 'READ_FAILED', 'error_type': type(exc).__name__}


def source_rows(kind, payload):
    root = payload.get('bars' if kind == 'history' else kind, {})
    if not isinstance(root, dict):
        return
    for symbol, rows in root.items():
        if kind != 'history':
            rows = [rows]
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, dict):
                yield symbol, row


def source_age(row, received):
    try:
        return (stamp(received)-stamp(row['t'])).total_seconds()
    except (ValueError, TypeError, KeyError):
        return None


def atomic_json(path, payload):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf8')
    temporary.replace(path)


@contextmanager
def singleton(directory):
    """OS-released local file lock; independent from every trading database."""
    handle = (directory/'observer.lock').open('a+b')
    try:
        if handle.tell() == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        handle.close()


class Observer:
    def __init__(self, directory, watched, start, end, reader):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.watched = symbols(watched)
        self.start, self.end = validate_window(start, end)
        self.reader = reader
        self.samples = self.directory/'samples.jsonl'
        self.size = self.samples.stat().st_size if self.samples.exists() else 0
        self.calls = Counter()
        self.errors = Counter()
        self.age = defaultdict(lambda: deque(maxlen=500))
        self.latest = {}

    def status(self, state, now):
        ages = {k: {'samples': len(v), 'min': min(v), 'max': max(v),
                     'median': sorted(v)[len(v)//2]} for k, v in self.age.items() if v}
        value = dict(state=state, heartbeat=stamp(now).isoformat(), pid=os.getpid(),
                     starts_at=self.start.isoformat(), ends_at=self.end.isoformat(),
                     symbols=list(self.watched), source='ALPACA_OVERNIGHT_DERIVED',
                     purpose='OBSERVATION_ONLY', strategy_alerts=False, orders_enabled=False,
                     bytes_written=self.size, calls=dict(self.calls), errors=dict(self.errors),
                     source_age_seconds=ages, latest_source_times=self.latest)
        atomic_json(self.directory/'status.json', value)
        return value

    def sample(self, kind, now):
        if self.size >= MAX_BYTES or shutil.disk_usage(self.directory).free < MIN_FREE_BYTES:
            return 'STORAGE_LIMIT'
        result = self.reader.get(kind, self.watched, now)
        received = datetime.now(UTC)
        record = {'requested_at': stamp(now).isoformat(), 'received_at': received.isoformat(),
                  'kind': kind, **result}
        encoded = json.dumps(record, separators=(',', ':'), ensure_ascii=False)+'\n'
        size = len(encoded.encode('utf8'))
        if self.size+size > MAX_BYTES:
            return 'STORAGE_LIMIT'
        with self.samples.open('a', encoding='utf8', newline='\n') as handle:
            handle.write(encoded)
        self.size += size
        self.calls[kind] += 1
        if result['state'] != 'OK':
            self.errors[kind+':'+result['state']] += 1
        for symbol, row in source_rows(kind, result.get('data', {})):
            age = source_age(row, received)
            if age is not None:
                self.age[kind].append(age)
                self.latest[kind+':'+symbol] = row['t']
        return result['state']

    def run(self, *, check=False):
        due = {kind: 0.0 for kind in INTERVALS}
        if check:
            for kind in INTERVALS:
                self.sample(kind, datetime.now(UTC))
            return self.status('CHECK_ONLY', datetime.now(UTC))
        while True:
            now = datetime.now(UTC)
            if now >= self.end:
                report(self.samples, self.directory/'report.json')
                return self.status('COMPLETE', now)
            if now < self.start:
                self.status('WAITING_SESSION', now)
                time.sleep(15)
                continue
            for kind, interval in INTERVALS.items():
                if time.monotonic() < due[kind] or datetime.now(UTC) >= self.end:
                    continue
                state = self.sample(kind, datetime.now(UTC))
                due[kind] = time.monotonic()+interval
                if state in ('STORAGE_LIMIT', 'AUTHORIZATION_STOPPED') or self.reader.blocked:
                    return self.status(state if state == 'STORAGE_LIMIT' else 'AUTHORIZATION_STOPPED', datetime.now(UTC))
            self.status('COLLECTING', datetime.now(UTC))
            time.sleep(1)


def report(path, output):
    """Compare captured derived minute OHLC with later authentic delayed bars.

    An OHLC match is evidence about those bars, not proof of timely BBV signals.
    Missing matches remain explicit, and no price is filled or substituted.
    """
    derived, historical, latencies, outcomes = {}, {}, defaultdict(list), Counter()
    if path.exists():
        with path.open(encoding='utf8') as handle:
            for line in handle:
                try:
                    record = json.loads(line)
                    kind = record['kind']
                    outcomes[kind+':'+record['state']] += 1
                    if record.get('elapsed_ms') is not None:
                        latencies[kind].append(record['elapsed_ms'])
                    if kind not in ('bars', 'history'):
                        continue
                    for symbol, row in source_rows(kind, record.get('data', {})):
                        key = (symbol, stamp(row['t']).isoformat())
                        values = tuple(float(row[k]) for k in ('o', 'h', 'l', 'c'))
                        if not all(math.isfinite(v) for v in values):
                            continue
                        if kind == 'bars':
                            # First captured version; later corrections cannot improve it retrospectively.
                            derived.setdefault(key, (values, record['received_at']))
                        else:
                            historical[key] = values
                except (ValueError, KeyError, TypeError):
                    outcomes['INVALID_RECORD'] += 1
    common = derived.keys() & historical.keys()
    matched = sum(derived[k][0] == historical[k] for k in common)
    result = dict(purpose='OBSERVATION_ONLY', strategy_validated=False,
                  derived_bars=len(derived), historical_bars=len(historical),
                  compared_bars=len(common), identical_ohlc=matched,
                  different_ohlc=len(common)-matched,
                  derived_without_comparison=len(derived)-len(common),
                  requests=dict(outcomes),
                  http_latency_ms={k: {'count': len(v), 'median': sorted(v)[len(v)//2],
                                       'max': max(v)} for k, v in latencies.items() if v})
    atomic_json(output, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', required=True)
    parser.add_argument('--end', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    start, end = validate_window(args.start, args.end)
    from watchlist_config import load_watchlist
    from vps_private_runtime import load_config
    args.output.mkdir(parents=True, exist_ok=True)
    try:
        with singleton(args.output):
            observer = Observer(args.output, load_watchlist()['symbols'], start, end, DataReader(load_config()))
            value = observer.run(check=args.check)
            print(json.dumps({'state': value['state'], 'pid': os.getpid(), 'orders': 0, 'messages': 0}))
    except Exception as exc:
        # No exception text; DPAPI/API errors may contain private information.
        value = dict(state='OBSERVER_FAILED', heartbeat=datetime.now(UTC).isoformat(),
                     error_type=type(exc).__name__, orders_enabled=False, strategy_alerts=False)
        # Never overwrite another live observer's status if its lock is held.
        atomic_json(args.output/'last_failure.json', value)
        print(json.dumps(value))
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
