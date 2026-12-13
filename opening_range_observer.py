"""Independent opening-range research. Production sources are SQLite READ ONLY.

No execution, accounts, OAuth, market HTTP, production signals or queue access.
Notifications are research text only and never contain trading callbacks.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
from statistics import median
import time
from zoneinfo import ZoneInfo

UTC = timezone.utc
ET = ZoneInfo('America/New_York')
MODEL = 'ORB5_RVOL_NEAR_OBSERVATION_V1'
PROTOCOL = dict(model=MODEL, authority='OBSERVATION_ONLY', orders_enabled=False,
                provider='ALPACA', feed='iex', opening_minutes=5,
                prior_sessions=20, minimum_relative_volume=1.5,
                maximum_extension_opening_width=.25, last_confirmation_minutes=60,
                early_comparison_minutes=15, horizon_minutes=30,
                maximum_notice_age_seconds=30, underlying_barrier_pct=.25,
                options_source='PASSIVE_EXISTING_SCHWAB_ARCHIVE_ONLY',
                option_admission='UNKNOWN', option_quote_max_age_seconds=3,
                missing_data='UNKNOWN_NEVER_A_WIN_OR_LOSS')


def stamp(value):
    value = datetime.fromisoformat(value.replace('Z', '+00:00')) if isinstance(value, str) else value
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError('AWARE_TIMESTAMP_REQUIRED')
    return value.astimezone(UTC)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def minute(row):
    """Canonical tuple: epoch start, O,H,L,C,V. Reject corrupt or future-shaped data."""
    if len(row) < 6:
        raise ValueError('BAR_INVALID')
    at = stamp(row[0]).timestamp() if isinstance(row[0], (str, datetime)) else float(row[0])
    values = tuple(float(v) for v in row[1:6])
    o, h, l, c, v = values
    if (at % 60 or not math.isfinite(at) or not all(math.isfinite(x) for x in values)
            or min(o, h, l, c) <= 0 or v < 0 or not l <= min(o, c) <= max(o, c) <= h):
        raise ValueError('BAR_INVALID')
    return (int(at), *values)


def detect(symbol, rows, opened, prior_volumes, *, now, started_at):
    """First closing breakout only. Missing/late minutes never become fresh alerts."""
    start = stamp(opened).timestamp()
    current = stamp(now).timestamp()
    bars = {}
    for raw in rows:
        row = minute(raw)
        if start <= row[0] < start + 3600 and row[0] + 60 <= current:
            if row[0] in bars:
                raise ValueError('DUPLICATE_MINUTE')
            bars[row[0]] = row
    prefix = []
    for at in range(int(start), int(start) + 3600, 60):
        if at not in bars:
            break
        prefix.append(bars[at])
    quality = dict(prefix_minutes=len(prefix), history_complete=False, state='WAITING_OPENING')
    if len(prefix) < 5:
        return None, quality
    opening = prefix[:5]
    high = max(r[2] for r in opening)
    low = min(r[3] for r in opening)
    width = high - low
    volume = sum(r[5] for r in opening)
    known = (len(prior_volumes) == 20 and all(v is not None and math.isfinite(v) and v > 0 for v in prior_volumes))
    relative = volume / median(prior_volumes) if known else None
    quality.update(history_complete=known, relative_volume=relative, state='WAITING_BREAKOUT')
    direction = 1 if opening[4][4] > opening[0][1] else -1 if opening[4][4] < opening[0][1] else 0
    if not direction or width <= 0:
        return None, dict(quality, state='NO_DIRECTION')
    level = high if direction > 0 else low
    for row in prefix[5:60]:
        extension = direction * (row[4] - level) / width
        if extension <= 0:
            continue
        # A later attractive breakout must not replace the first, even if this
        # first breakout is too far from the level or lacks volume coverage.
        state = ('HISTORY_INCOMPLETE' if not known else 'VOLUME_BELOW_MINIMUM' if relative < 1.5
                 else 'FIRST_BREAKOUT_TOO_FAR' if extension > .25 else 'DETECTED')
        confirmed = row[0] + 60
        quality.update(state=state, first_breakout_at=datetime.fromtimestamp(confirmed, UTC).isoformat())
        if state != 'DETECTED':
            return None, quality
        at = datetime.fromtimestamp(confirmed, UTC)
        event = dict(id=MODEL + '|' + at.astimezone(ET).date().isoformat() + '|' + symbol,
                     model=MODEL, symbol=symbol, side='CALL' if direction > 0 else 'PUT', sign=direction,
                     confirmed_at=at.isoformat(), detected_at=stamp(now).isoformat(),
                     reference_close=row[4], level=level, opening_high=high, opening_low=low,
                     relative_volume=relative, extension_width=extension,
                     early_comparison=confirmed <= start + 900,
                     opening_volumes=list(prior_volumes), formation=prefix[:prefix.index(row)+1],
                     authority='OBSERVATION_ONLY', orders_enabled=False)
        age = current - confirmed
        event['notice_eligible'] = (confirmed >= stamp(started_at).timestamp() and 0 <= age <= 30)
        event['notice_exclusion'] = None if event['notice_eligible'] else 'HISTORICAL_OR_LATE'
        return event, quality
    return None, quality


def underlying_outcome(event, rows):
    start = int(stamp(event['confirmed_at']).timestamp())
    bars = {r[0]: r for r in map(minute, rows)}
    path = [bars.get(start + 60*i) for i in range(30)]
    if any(row is None for row in path):
        return dict(state='UNKNOWN_MISSING_MINUTES', complete=False,
                    missing=sum(row is None for row in path))
    price = path[0][1]
    sign = event['sign']
    first = 'NEITHER'
    touched = None
    for i, row in enumerate(path):
        opening = sign * (row[1]/price-1)*100
        favorable = max(sign*(row[2]/price-1)*100, sign*(row[3]/price-1)*100)
        adverse = min(sign*(row[2]/price-1)*100, sign*(row[3]/price-1)*100)
        if opening >= .25:
            first = 'TARGET_FIRST'
        elif opening <= -.25:
            first = 'STOP_FIRST'
        elif favorable >= .25 and adverse <= -.25:
            first = 'SAME_MINUTE_AMBIGUOUS'
        elif favorable >= .25:
            first = 'TARGET_FIRST'
        elif adverse <= -.25:
            first = 'STOP_FIRST'
        if first != 'NEITHER':
            touched = i+1
            break
    return dict(state=first, complete=True, minute_bin=touched,
                reference_open=price, reference_is_fill=False, barrier_underlying_pct=.25,
                directional_close_pct=sign*(path[-1][4]/price-1)*100,
                bars=path, price_basis='OBSERVED_NEXT_MINUTE_OPEN_NOT_OPTION_EXECUTION')


def notification(event):
    at = stamp(event['confirmed_at']).astimezone(ET)
    direction = 'ALCISTA' if event['side'] == 'CALL' else 'BAJISTA'
    return (f'JJTrade · EN ESTUDIO · {event["symbol"]}\n'
            f'Ruptura {direction} del rango de apertura · {at:%H:%M} ET\n'
            f'Precio al confirmar: ${event["reference_close"]:.2f}\n'
            f'Volumen inicial: {event["relative_volume"]:.2f} veces el habitual.\n'
            'Confirmación cerca del nivel de ruptura.\n'
            'Solo observación. No se ejecutó ninguna orden.')


@contextmanager
def read_only(path, *, seconds=.5):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro', uri=True, timeout=.02)) as db:
        db.execute('PRAGMA query_only=ON')
        deadline = time.monotonic() + seconds
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 100)
        try:
            yield db
        finally:
            db.rollback()


class MarketReader:
    def __init__(self, path):
        self.path = Path(path)

    def sessions(self, day):
        with read_only(self.path) as db:
            return db.execute('SELECT session_date,opens_at,closes_at FROM market_sessions '
                              'WHERE session_date<=? ORDER BY session_date DESC LIMIT 21', (day,)).fetchall()[::-1]

    def bars(self, symbol, start, end, *, now):
        with read_only(self.path) as db:
            rows = db.execute('SELECT timestamp,open,high,low,close,volume,received_at FROM minute_bars '
                              'WHERE provider=? AND feed=? AND symbol=? AND timestamp>=? AND timestamp<? '
                              'ORDER BY timestamp LIMIT 96', ('ALPACA','iex',symbol,
                              stamp(start).isoformat(),stamp(end).isoformat())).fetchall()
        current = stamp(now)
        return [tuple(row[:6]) for row in rows if stamp(row[0])+timedelta(minutes=1) <= current
                and stamp(row[6]) <= current]

    def prior_volumes(self, symbol, sessions, *, now):
        values = []
        # Short, indexed snapshots, closed after each opening. Never retain a
        # long source transaction during computations or private archive writes.
        for _, opening, _ in sessions:
            rows = self.bars(symbol, opening, stamp(opening)+timedelta(minutes=5), now=now)
            points = {r[0]: r for r in map(minute, rows)}
            first = int(stamp(opening).timestamp())
            opening_rows = [points.get(first+60*i) for i in range(5)]
            values.append(sum(r[5] for r in opening_rows) if all(r is not None for r in opening_rows) else None)
        return values


class ResearchStore:
    """Separate private archive. Never opens the production database writable."""
    def __init__(self, path, *, started_at, symbols):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,confirmed_at TEXT,symbol TEXT,payload TEXT,
                    outcome TEXT,notice_state TEXT,notice_result TEXT);
                CREATE TABLE IF NOT EXISTS coverage(day TEXT,symbol TEXT,payload TEXT,PRIMARY KEY(day,symbol));
                CREATE TABLE IF NOT EXISTS option_observations(id INTEGER PRIMARY KEY,observed_at TEXT,symbol TEXT,
                    contract TEXT,quote_at TEXT,payload TEXT);
                CREATE INDEX IF NOT EXISTS option_symbol_at ON option_observations(symbol,observed_at);
            ''')
            protocol = dict(PROTOCOL, symbols=list(symbols))
            frozen = db.execute("SELECT value FROM metadata WHERE key='protocol'").fetchone()
            if frozen and frozen[0] != encoded(protocol):
                raise ValueError('RESEARCH_PROTOCOL_CHANGED_NEW_COHORT_REQUIRED')
            for key, value in [('protocol',protocol),('started_at',stamp(started_at).isoformat())]:
                db.execute('INSERT OR IGNORE INTO metadata VALUES (?,?)', (key, encoded(value)))

    def connect(self):
        db = sqlite3.connect(self.path, timeout=.2)
        db.execute('PRAGMA journal_mode=WAL')
        return closing_transaction(db)

    def metadata(self, key, default=None):
        with self.connect() as db:
            row = db.execute('SELECT value FROM metadata WHERE key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_metadata(self, key, value):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO metadata VALUES (?,?)', (key,encoded(value)))

    def record(self, event):
        state = 'PENDING' if event['notice_eligible'] else 'SKIPPED_HISTORICAL_OR_LATE'
        with self.connect() as db:
            result = db.execute('INSERT OR IGNORE INTO events VALUES (?,?,?,?,NULL,?,NULL)',
                                (event['id'],event['confirmed_at'],event['symbol'],encoded(event),state))
            return result.rowcount == 1

    def coverage(self, day, symbol, value):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO coverage VALUES (?,?,?)', (day,symbol,encoded(value)))

    def events(self, *, unfinished=False):
        with self.connect() as db:
            rows = db.execute('SELECT payload FROM events '+('WHERE outcome IS NULL ' if unfinished else '')+
                              'ORDER BY confirmed_at,id LIMIT 5000').fetchall()
        return [json.loads(row[0]) for row in rows]

    def outcome(self, key, value):
        with self.connect() as db:
            db.execute('UPDATE events SET outcome=? WHERE id=?', (encoded(value),key))

    def pending(self):
        with self.connect() as db:
            row = db.execute("SELECT id,payload FROM events WHERE notice_state='PENDING' ORDER BY confirmed_at,id LIMIT 1").fetchone()
        return (row[0],json.loads(row[1])) if row else None

    def notice(self, key, state, result=None, *, expected=None):
        with self.connect() as db:
            query = 'UPDATE events SET notice_state=?,notice_result=? WHERE id=?'
            args = [state,encoded(result),key]
            if expected is not None:
                query += ' AND notice_state=?'
                args.append(expected)
            return db.execute(query,args).rowcount == 1

    def copy_quotes(self, source, *, symbols):
        """Passive cursor only. Missing option evidence remains explicitly unknown."""
        cursor = self.metadata('option_cursor')
        with read_only(source) as incoming:
            if cursor is None:
                initial_cursor = incoming.execute('SELECT COALESCE(MAX(id),0) FROM quotes').fetchone()[0]
                rows = []
            else:
                rows = incoming.execute('SELECT id,observed_at,symbol,contract,quote_at,payload FROM quotes '
                                        'WHERE id>? ORDER BY id LIMIT 500', (cursor,)).fetchall()
        if cursor is None:
            self.set_metadata('option_cursor',initial_cursor)
            return 0
        if not rows:
            return 0
        with self.connect() as db:
            selected = [row for row in rows if row[2] in symbols]
            db.executemany('INSERT OR IGNORE INTO option_observations VALUES (?,?,?,?,?,?)', selected)
            db.execute('INSERT OR REPLACE INTO metadata VALUES (?,?)', ('option_cursor',encoded(rows[-1][0])))
        return len(selected)

    def summary(self):
        with self.connect() as db:
            rows = db.execute('SELECT payload,outcome,notice_state FROM events LIMIT 5000').fetchall()
            quotes = db.execute('SELECT COUNT(*) FROM option_observations').fetchone()[0]
        outcome_state = lambda row: json.loads(row[1])['state'] if row[1] else 'PENDING'
        outcomes = Counter(outcome_state(row) for row in rows if json.loads(row[0])['notice_eligible'])
        notices = Counter(row[2] for row in rows)
        current = [json.loads(row[0]) for row in rows if json.loads(row[0])['notice_eligible']]
        return dict(events=len(rows),prospective_current_events=len(current),outcomes=dict(outcomes),notices=dict(notices),
                    all_detected_outcomes=dict(Counter(outcome_state(row) for row in rows)),
                    passive_option_quotes=quotes,option_profitability='NOT_ESTABLISHED_NO_EXECUTIONS_OR_ADMISSION',
                    signal_dates=len({stamp(e['confirmed_at']).astimezone(ET).date().isoformat() for e in current}))


@contextmanager
def closing_transaction(db):
    try:
        with db:
            yield db
    finally:
        db.close()


class Observer:
    def __init__(self, reader, store, *, symbols, clock):
        self.reader, self.store = reader, store
        self.symbols, self.clock = tuple(symbols), clock
        self.priors = {}
        self.day = None
        self.started_at = self.store.metadata('started_at')
        self.seen = {e['id'] for e in self.store.events()}
        self.coverage_signatures = {}
        self.last_prior_refresh = None
        self.history_status = {}
        self.history_rotation = 0

    def refresh_history(self, symbol, sessions, now):
        try:
            values = self.reader.prior_volumes(symbol,sessions,now=now)
            self.history_status[symbol] = dict(state='READ_OK',complete_openings=sum(v is not None and v>0 for v in values))
        except (sqlite3.Error,OSError,ValueError,TypeError):
            # One sparse/slow symbol cannot stop research for all the others.
            values = [None]*len(sessions)
            self.history_status[symbol] = dict(state='READ_UNAVAILABLE',complete_openings=0)
        self.priors[symbol] = values

    def cycle(self):
        now = stamp(self.clock())
        day = now.astimezone(ET).date().isoformat()
        sessions = self.reader.sessions(day)
        today = next((s for s in sessions if s[0] == day), None)
        if day != self.day:
            self.day, self.priors, self.coverage_signatures = day, {}, {}
            self.last_prior_refresh = None
            self.history_status = {}
            self.history_rotation = 0
        status = dict(model=MODEL,authority='OBSERVATION_ONLY',orders_enabled=False,
                      checked_at=now.isoformat(),day=day,symbols=list(self.symbols))
        if today is None:
            return dict(status,state='NO_OFFICIAL_SESSION')
        opening, closing = stamp(today[1]), stamp(today[2])
        status.update(opens_at=opening.isoformat(),closes_at=closing.isoformat())
        # At most one symbol's historical reference per cycle, away from the
        # production writer; missing sessions occupy slots, never substitute older.
        missing = next((s for s in self.symbols if s not in self.priors), None)
        if missing is not None:
            self.refresh_history(missing,sessions[:-1][-20:],now)
        elif now < opening+timedelta(minutes=5) and (self.last_prior_refresh is None or
                (now-self.last_prior_refresh).total_seconds() >= 30):
            # Collector backfill may repair a missing reference before 09:35.
            # Never replace a missing day with an older one, or change a frozen
            # reference after a signal has become possible.
            incomplete = [s for s,values in self.priors.items()
                          if len(values)!=20 or any(v is None or v<=0 for v in values)]
            if incomplete:
                selected = incomplete[self.history_rotation % len(incomplete)]
                self.refresh_history(selected,sessions[:-1][-20:],now)
                self.history_rotation += 1
            self.last_prior_refresh = now
        status.update(history_cached_symbols=len(self.priors),history_coverage=dict(self.history_status),
                      history_eligible_symbols=sum(len(v)==20 and all(x is not None and x>0 for x in v) for v in self.priors.values()))
        if now < opening:
            return dict(status,state='BEFORE_OPEN')
        if now >= closing:
            return dict(status,state='AFTER_CLOSE')
        coverage = {}
        if now <= opening+timedelta(minutes=61):
            for symbol in self.symbols:
                try:
                    rows = self.reader.bars(symbol,opening,min(now,opening+timedelta(minutes=60)),now=now)
                    event, quality = detect(symbol,rows,opening,self.priors.get(symbol,[]),now=stamp(self.clock()),
                                            started_at=self.started_at)
                except (sqlite3.Error,OSError,ValueError,TypeError):
                    event,quality = None,dict(state='SOURCE_READ_UNAVAILABLE')
                coverage[symbol] = quality
                signature = encoded(quality)
                if self.coverage_signatures.get(symbol) != signature:
                    self.store.coverage(day,symbol,dict(quality,checked_at=now.isoformat()))
                    self.coverage_signatures[symbol] = signature
                if event is not None and event['id'] not in self.seen:
                    self.store.record(event)
                    self.seen.add(event['id'])
        for event in self.store.events(unfinished=True):
            at = stamp(event['confirmed_at'])
            if now < at+timedelta(minutes=30):
                continue
            try:
                rows = self.reader.bars(event['symbol'],at,at+timedelta(minutes=30),now=now)
                outcome = underlying_outcome(event,rows)
            except (sqlite3.Error,OSError,ValueError,TypeError):
                outcome = dict(state='UNKNOWN_SOURCE_READ',complete=False)
            if outcome['complete'] or now >= at+timedelta(minutes=35):
                self.store.outcome(event['id'],dict(outcome,evaluated_at=now.isoformat()))
        return dict(status,state='OBSERVING',coverage=coverage)


def send_one(store, send, *, now):
    """No order buttons; durable claim prevents duplicate retry after uncertainty."""
    pending = store.pending()
    if pending is None:
        return 'IDLE'
    key, event = pending
    age = (stamp(now)-stamp(event['confirmed_at'])).total_seconds()
    if not 0 <= age <= 30:
        store.notice(key,'SKIPPED_STALE',expected='PENDING')
        return 'SKIPPED_STALE'
    if not store.notice(key,'SENDING',expected='PENDING'):
        return 'ALREADY_CLAIMED'
    try:
        result = send(notification(event))
        store.notice(key,'SENT',dict(message_id=result.get('message_id')))
        return 'SENT'
    except Exception:
        store.notice(key,'DELIVERY_UNKNOWN')
        return 'DELIVERY_UNKNOWN'


def send_activation_notice(store, send):
    """One labelled activation check, recorded before external delivery."""
    if store.metadata('activation_notice') is not None:
        return
    store.set_metadata('activation_notice',dict(state='SENDING'))
    try:
        result=send('JJTrade · ESTUDIO DE APERTURA ACTIVADO\n'
                    'Comprobación de avisos del nuevo observador.\n'
                    'Analizará la ruptura del rango inicial con volumen y enviará avisos EN ESTUDIO.\n'
                    'Esta estrategia no compra ni vende. La operativa habitual conserva sus reglas.')
        store.set_metadata('activation_notice',dict(state='SENT',message_id=result.get('message_id')))
    except Exception:
        store.set_metadata('activation_notice',dict(state='DELIVERY_UNKNOWN'))
