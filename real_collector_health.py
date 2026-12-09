"""Public stream health, sampled off the REAL execution/status threads."""
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
from threading import Event,Lock,Thread,local
import sqlite3,time

def read_stream(database):
    began=time.monotonic()
    with closing(sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro',uri=True,timeout=.05)) as db:
        db.execute('PRAGMA query_only=ON')
        db.set_progress_handler(lambda:time.monotonic()-began>.05,100)
        row=db.execute('SELECT state,heartbeat,feed FROM bollinger_tick_runtime WHERE id=1').fetchone()
    return dict(state=row[0],heartbeat=row[1],feed=row[2]) if row else {}

class CollectorHealth:
    revision=4
    def __init__(self,database,*,reader=None,clock=lambda:datetime.now(timezone.utc),monotonic=time.monotonic):
        self.database=database;self.reader=reader if reader is not None else StreamHealthReader();self.clock=clock;self.monotonic=monotonic
        self._lock=Lock();self._stop=Event();self._thread=None;self._backup_thread=None
        self._sample={};self._observed=None;self._sample_started=None
    def start(self):
        if self._thread is None:
            self._thread=Thread(target=self._run,name='JJTrade-real-collector-health',daemon=True);self._thread.start()
            # SQLite's progress/busy timeouts do not bound Windows file I/O.
            # One fixed standby uses a different thread-owned connection only
            # when the primary has stopped publishing; never spawn replacements.
            self._backup_thread=Thread(target=self._run_backup,name='JJTrade-real-collector-health-backup',daemon=True)
            self._backup_thread.start()
        return self
    def sample(self):
        began=self.monotonic()
        try:value=self.reader(self.database)
        except sqlite3.OperationalError as error:
            # Keep only the original observation, never renew it on a failed
            # read. Its existing three-second deadline still expires normally.
            code=getattr(error,'sqlite_errorcode',None)
            if isinstance(code,int) and code&255 in (5,6,9):return
            value={}
        except Exception:value={}
        if not isinstance(value,dict):value={}
        with self._lock:
            # A delayed read cannot overwrite a more recently started read,
            # including a newer disconnection/error observed by the standby.
            if self._sample_started is not None and began<self._sample_started:return
            self._sample=dict(value);self._observed=self.monotonic();self._sample_started=began
    def status(self):
        with self._lock:value=dict(self._sample);observed=self._observed
        try:
            heartbeat=datetime.fromisoformat(value['heartbeat']);now=self.clock()
            if heartbeat.tzinfo is None or now.tzinfo is None:raise ValueError('NAIVE_CLOCK')
            age=(now-heartbeat).total_seconds();sample_age=self.monotonic()-observed
            current=(value.get('state')=='CONECTADO' and value.get('feed')=='iex' and 0<=age<=3 and 0<=sample_age<=3)
            return dict(revision=self.revision,current=bool(current),state=value.get('state'),heartbeat_age=age,sample_age=sample_age)
        except (KeyError,TypeError,ValueError):return dict(revision=self.revision,current=False,state='UNAVAILABLE')
    def _run(self):
        try:
            while not self._stop.is_set():self.sample();self._stop.wait(.25)
        finally:
            close=getattr(self.reader,'close',None)
            if callable(close):close()
    def _run_backup(self):
        try:
            while not self._stop.wait(.25):
                with self._lock:observed=self._observed
                if observed is None or self.monotonic()-observed>=1:
                    self.sample()
        finally:
            close=getattr(self.reader,'close',None)
            if callable(close):close()
    def close(self):
        self._stop.set()
        if self._thread is not None:self._thread.join(.2)
        if self._backup_thread is not None:self._backup_thread.join(.2)

class StreamHealthReader:
    """Reuse a thread-owned connection, never a result or a WAL snapshot."""
    def __init__(self):self._local=local()
    def close(self):
        db=getattr(self._local,'db',None);self._local.db=None;self._local.identity=None
        if db is not None:db.close()
    def __call__(self,database):
        began=time.monotonic()
        try:
            path=Path(database).resolve();info=path.stat();identity=(str(path),info.st_dev,info.st_ino)
            db=getattr(self._local,'db',None)
            if db is not None and self._local.identity!=identity:self.close();db=None
            if db is None:
                db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.05)
                self._local.db=db;self._local.identity=identity;db.execute('PRAGMA query_only=ON')
            db.set_progress_handler(lambda:time.monotonic()-began>.05,100)
            try:
                db.execute('BEGIN')
                row=db.execute('SELECT state,heartbeat,feed FROM bollinger_tick_runtime WHERE id=1').fetchone()
                return dict(state=row[0],heartbeat=row[1],feed=row[2]) if row else {}
            finally:db.set_progress_handler(None,0);db.rollback()
        except sqlite3.OperationalError as error:
            # A rolled-back budget/lock failure is not a corrupt connection.
            # Reopening it on every interrupt repeats WAL initialisation and
            # can prevent any new heartbeat from being observed. No failed
            # read renews a sample or its original three-second deadline.
            code=getattr(error,'sqlite_errorcode',None)
            if not isinstance(code,int) or code&255 not in (5,6,9):self.close()
            raise
        except (sqlite3.Error,OSError,ValueError):
            self.close();raise
