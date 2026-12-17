"""One bounded read to skip idle companies; never an entry authorization."""
from pathlib import Path
import json
import sqlite3
import time
from queue import Queue
from threading import Event, Lock, Thread, local


class SignalHintReader:
    """Reuse only the thread's RO connection, never a hint or transaction."""
    revision=1
    def __init__(self):self._local=local()

    def close(self):
        db=getattr(self._local,'db',None)
        self._local.db=None;self._local.identity=None
        if db is not None:db.close()

    def __call__(self,database,symbols):
        def connect():
            path=Path(database).resolve();info=path.stat()
            identity=(str(path),info.st_dev,info.st_ino)
            if getattr(self._local,'db',None) is not None and self._local.identity!=identity:self.close()
            if getattr(self._local,'db',None) is None:
                self._local.db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.05)
                self._local.identity=identity
                self._local.db.execute('PRAGMA query_only=ON')
            return self._local.db
        return _read_signal_symbols(database,symbols,connect=connect,close=self.close)


class BoundedSignalHints:
    """A slow optional SQL read must never hold the authoritative entry loop.

    Each result belongs to exactly one call. Late results (including negative
    hints) are discarded, not cached for a later signal or a different selection.
    One daemon reader at most; timeout falls back to the existing full checks.
    """
    revision = 3

    def __init__(self, database, *, reader=None, wait_seconds=.01):
        self.database = database
        self.reader = reader or SignalHintReader()
        self.wait_seconds = min(.01, max(0., wait_seconds))
        self._lock = Lock(); self._jobs = Queue(maxsize=1)
        self._pending = None; self._thread = None

    def __call__(self, symbols):
        symbols = tuple(dict.fromkeys(symbols))
        if not symbols:return frozenset()
        if len(symbols)>100:return None
        with self._lock:
            if self._pending is not None and not self._pending['done'].is_set():
                return None
            job = dict(symbols=symbols, done=Event(), result=None)
            self._pending = job
            if self._thread is None:
                self._thread = Thread(target=self._run, name='JJTrade-real-signal-hints', daemon=True)
                self._thread.start()
            self._jobs.put_nowait(job)
        if not job['done'].wait(self.wait_seconds):return None
        return job['result']

    def _run(self):
        while True:
            job = self._jobs.get()
            try:
                value = self.reader(self.database, job['symbols'])
                if isinstance(value, (set, frozenset)):job['result'] = frozenset(value)
            except Exception:
                pass
            finally:
                job['done'].set()


def entry_signal_symbols(database,symbols):
    # Compatibility helper owns its connection. Production's bounded daemon
    # uses SignalHintReader so every turn does not reopen the live WAL.
    reader=SignalHintReader()
    try:return reader(database,symbols)
    finally:reader.close()


def _read_signal_symbols(database,symbols,*,connect,close):
    symbols=tuple(dict.fromkeys(symbols))
    if not symbols:return frozenset()
    if len(symbols)>100:return None
    started=time.monotonic()
    try:
        db=connect()
        try:
            db.set_progress_handler(lambda:time.monotonic()-started>.05,100)
            db.execute('BEGIN')
            rows=db.execute('SELECT symbol,payload_json FROM bollinger_tick_latest WHERE symbol IN ('+
                ','.join('?' for _ in symbols)+')',symbols).fetchall()
        finally:
            db.set_progress_handler(None,0);db.rollback()
        found={}
        for symbol,payload in rows:
            tick=json.loads(payload)
            if not isinstance(tick,dict):return None
            found[symbol]=tick.get('reason')=='EXIT' and bool(tick.get('signal'))
        # Missing rows and any error retain the full authoritative lookup.
        # A positive hint never substitutes geometry, freshness or dedup checks.
        return frozenset(symbol for symbol in symbols if found.get(symbol,True))
    except sqlite3.Error as error:
        code=getattr(error,'sqlite_errorcode',None)
        if not isinstance(code,int) or code&255 not in (5,6,9):close()
        return None
    except (OSError,ValueError,TypeError):
        close();return None
