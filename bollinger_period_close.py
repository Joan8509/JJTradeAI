"""Same-feed closed-period evidence. Never creates a missing minute or signal."""
from datetime import datetime, timedelta
import math
import sqlite3

TABLE = 'bollinger_verified_period_close'


def confirmed_period_close(db, feed, symbol, start, end, latest):
    """The current canonical last row must still match the provider receipt."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        return False
    row = db.execute(f'SELECT last_timestamp,close,checked_at FROM {TABLE} '
        'WHERE provider=? AND feed=? AND symbol=? AND period_start=? AND period_end=?',
        ('ALPACA', feed, symbol, start.isoformat(), end.isoformat())).fetchone()
    return bool(row and row[0] == latest[0] and float(row[1]) == float(latest[1])
        and datetime.fromisoformat(row[2]) >= end)


def record_verified_periods(database, feed, symbol, windows, frame, checked_at):
    """Called only after a complete successful historical fetch, off price thread.

    Local rows are rechecked inside the write transaction after HTTP completes.
    A provider/local disagreement grants no reference authority.
    """
    candidates = []
    for start, end in windows:
        if end-start != timedelta(minutes=15) or end > checked_at:
            continue
        part = frame.loc[(frame.date >= start) & (frame.date < end)]
        if part.empty:
            continue
        last = part.sort_values('date').iloc[-1]
        stamp = last.date.to_pydatetime()
        close = float(last.close)
        if stamp.second or stamp.microsecond or not math.isfinite(close) or close <= 0:
            continue
        candidates.append((start, end, stamp.isoformat(), close))
    if not candidates:
        return 0
    db = sqlite3.connect(database, timeout=.25)
    try:
        with db:
            db.execute('BEGIN IMMEDIATE')
            db.execute(f'CREATE TABLE IF NOT EXISTS {TABLE} ('
                'provider TEXT NOT NULL,feed TEXT NOT NULL,symbol TEXT NOT NULL,'
                'period_start TEXT NOT NULL,period_end TEXT NOT NULL,'
                'last_timestamp TEXT NOT NULL,close REAL NOT NULL,checked_at TEXT NOT NULL,'
                'PRIMARY KEY(provider,feed,symbol,period_start,period_end))')
            verified = 0
            for start, end, stamp, close in candidates:
                local = db.execute('SELECT timestamp,close FROM minute_bars WHERE '
                    'provider=? AND feed=? AND symbol=? AND timestamp>=? AND timestamp<? '
                    'ORDER BY timestamp DESC LIMIT 1',
                    ('ALPACA',feed,symbol,start.isoformat(),end.isoformat())).fetchone()
                if local != (stamp, close):
                    continue
                db.execute(f'INSERT OR REPLACE INTO {TABLE} VALUES (?,?,?,?,?,?,?,?)',
                    ('ALPACA',feed,symbol,start.isoformat(),end.isoformat(),stamp,close,checked_at.isoformat()))
                verified += 1
        return verified
    finally:
        db.close()
