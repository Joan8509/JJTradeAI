"""Independent price acquisition and bounded calendar evidence for owned exits.

These snapshots carry no order authority. The service/ledger/transport still
check ownership, available size, manual holds, quote age, stop and exact claim.
"""
from datetime import datetime,timezone,timedelta
from threading import Lock,local
from pathlib import Path
from zoneinfo import ZoneInfo
import time,re,sqlite3
from real_order_ledger import RealOrderBlocked
from schwab_connection import aware
from real_entry_latency import phase

REVISION=1


class OfficialExitSessionReader:
    """Thread-owned read-only connection; a new transaction on every call.

    Reusing a connection avoids repeatedly opening the live database/WAL. No
    session result or read transaction survives a call, including failures.
    """
    revision=1
    def __init__(self,database=None):
        self.database=database;self._local=local()

    def close(self):
        db=getattr(self._local,'db',None)
        self._local.db=None;self._local.identity=None
        if db is not None:db.close()

    def __call__(self,now):
        from market_store import DEFAULT_MARKET_DATABASE
        try:
            path=Path(self.database or DEFAULT_MARKET_DATABASE).resolve()
            info=path.stat();identity=(str(path),info.st_dev,info.st_ino)
            db=getattr(self._local,'db',None)
            if db is not None and self._local.identity!=identity:self.close();db=None
            if db is None:
                db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.05)
                self._local.db=db;self._local.identity=identity
                db.execute('PRAGMA query_only=ON')
            today=aware(now).astimezone(ZoneInfo('America/New_York')).date().isoformat()
            deadline=time.monotonic()+.05
            db.set_progress_handler(lambda:int(time.monotonic()>=deadline),100)
            try:
                db.execute('BEGIN')
                rows=db.execute('SELECT opens_at,closes_at FROM market_sessions WHERE session_date>=? ORDER BY session_date LIMIT 10',(today,)).fetchall()
            finally:
                db.set_progress_handler(None,0);db.rollback()
            for start,end in rows:
                start,end=aware(datetime.fromisoformat(start)),aware(datetime.fromisoformat(end))
                if start<end and end>aware(now):return start,end
            raise ValueError('OFFICIAL_SESSION_UNAVAILABLE')
        except sqlite3.OperationalError as error:
            # Busy/locked/interrupted reads have already rolled back. Keep
            # their connection, never their result: reopening on each short
            # budget interruption repeats the expensive WAL initialisation.
            code=getattr(error,'sqlite_errorcode',None)
            if not isinstance(code,int) or code&255 not in (5,6,9):self.close()
            raise
        except Exception:
            self.close();raise


class ExitCalendar:
    def __init__(self,reader,*,clock=lambda:datetime.now(timezone.utc),monotonic=time.monotonic):
        self.reader=reader;self.clock=clock;self.monotonic=monotonic
        self._lock=Lock();self._value=None;self._started=None

    def close(self):
        close=getattr(self.reader,'close',None)
        if callable(close):close()

    def step(self):
        began=self.monotonic();now=aware(self.clock())
        try:
            start,end=self.reader(now);start,end=aware(start),aware(end)
            if start>=end or not 0<=self.monotonic()-began<3:raise ValueError('CALENDAR_SAMPLE_NOT_CURRENT')
        except Exception:
            with self._lock:self._value=None;self._started=None
            raise RealOrderBlocked('LIVE_EXIT_CALENDAR_NOT_CURRENT') from None
        with self._lock:self._value=(start,end);self._started=began

    def session(self,now):
        # Never wait behind an I/O reader: it only locks to publish two values.
        if not self._lock.acquire(blocking=False):raise RealOrderBlocked('LIVE_EXIT_CALENDAR_NOT_CURRENT')
        try:value=self._value;began=self._started
        finally:self._lock.release()
        if value is None or began is None or not 0<=self.monotonic()-began<3:
            raise RealOrderBlocked('LIVE_EXIT_CALENDAR_NOT_CURRENT')
        now=aware(now);start,end=value
        # Session membership is checked by the service using the current clock.
        # No previous day's dates or delayed read extend a session or its end.
        return start,end


class OwnedPositionPrices:
    def __init__(self,ledger,binding,quote,*,clock=lambda:datetime.now(timezone.utc),monotonic=time.monotonic):
        self.ledger=ledger;self.binding=binding;self.quote=quote;self.clock=clock;self.monotonic=monotonic
        self._lock=Lock();self._latest={};self._pending={};self._errors={};self.notify=lambda:None
        self.metrics=None

    def step(self):
        # Quote scheduling is advisory, never order authority. Read the current
        # atomic publication without waiting behind a journal writer. The exit
        # service and both dispatch guards still lock/read ownership afresh.
        rows=self.ledger.display_requests(self.binding)
        active=[]
        for buy in rows:
            if buy['instruction']!='BUY_TO_OPEN' or not buy.get('fills') or buy.get('external_close_hold'):continue
            bought=sum(f['quantity'] for f in buy['fills'].values())
            sold=sum(f['quantity'] for child in rows if child.get('parent_id')==buy['id'] for f in child['fills'].values())
            if sold<bought:active.append(buy['contract'])
        with self._lock:
            for mapping in (self._latest,self._pending,self._errors):
                for key in tuple(mapping):
                    if key not in active:mapping.pop(key,None)
        for contract in dict.fromkeys(active):
            try:
                identity=next(r['id'] for r in rows if r['instruction']=='BUY_TO_OPEN' and r['contract']==contract and r.get('fills'))
                with phase(self.metrics,identity,'position_quote'):
                    value=self.quote(contract);value.validate_identity()
                if value.snapshot.symbol!=contract:raise RealOrderBlocked('LIVE_EXIT_QUOTE_MISMATCH')
            except Exception as error:
                code=getattr(error,'cause_code',None) or getattr(error,'code',None)
                if code is None and isinstance(error,RealOrderBlocked):code=str(error)
                if not isinstance(code,str) or not re.fullmatch('[A-Z_]{1,100}',code):code='LIVE_POSITION_QUOTE_FAILED'
                with self._lock:self._errors[contract]=code
                # Other owned contracts still receive quotes. No order is sent.
                continue
            with self._lock:
                previous=self._latest.get(contract)
                old_stamp=previous.snapshot.quote_timestamp if previous is not None else None
                new_stamp=value.snapshot.quote_timestamp
                if old_stamp is None or new_stamp is not None and aware(new_stamp)>=aware(old_stamp):
                    self._latest[contract]=value
                self._errors.pop(contract,None);self._pending.pop(contract,None)
            self.notify()

    def current(self,contract):
        if not self._lock.acquire(blocking=False):raise RealOrderBlocked('LIVE_EXIT_QUOTE_NOT_CURRENT')
        try:
            value=self._latest.get(contract)
            if value is None:
                began=self._pending.setdefault(contract,self.monotonic())
                code=('LIVE_EXIT_QUOTE_PENDING' if 0<=self.monotonic()-began<3 else 'LIVE_EXIT_QUOTE_NOT_CURRENT')
                if contract in self._errors:code=self._errors[contract]
                raise RealOrderBlocked(code)
        finally:self._lock.release()
        # Freshness remains the service's existing 3s STEP / 30s other gate.
        # Keeping a price here never renews its provider timestamp.
        return value

    def status(self):
        if not self._lock.acquire(blocking=False):return dict(revision=REVISION,busy=True)
        try:return dict(revision=REVISION,contracts=len(self._latest),errors=dict(self._errors))
        finally:self._lock.release()
