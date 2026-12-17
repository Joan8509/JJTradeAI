"""Bounded off-thread official references. No prices, orders or notifications.

Every load uses a fresh read transaction. Results identify an exact candle and
revision; the trade thread alone applies them and owns all opening/clock state.
"""
from collections import OrderedDict
from datetime import datetime,timedelta,timezone
from pathlib import Path
from queue import Queue,Empty,Full
from threading import Event,Lock,Thread,local
from zoneinfo import ZoneInfo
import sqlite3,time
from market_calendar import MarketSession
from bollinger_reference_scope import REGULAR,required_periods
from bollinger_period_close import confirmed_period_close

REVISION=3
UTC=timezone.utc
NY=ZoneInfo('America/New_York')


class ReferenceReader:
    def __init__(self,database,feed,scope):
        self.database=database;self.feed=feed;self.scope=scope;self._local=local()

    def close(self):
        db=getattr(self._local,'db',None);self._local.db=None;self._local.identity=None
        if db is not None:db.close()

    def __call__(self,kind,args):
        try:
            path=Path(self.database).resolve();info=path.stat();identity=(str(path),info.st_dev,info.st_ino)
            db=getattr(self._local,'db',None)
            if db is not None and self._local.identity!=identity:self.close();db=None
            if db is None:
                db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.05)
                self._local.db=db;self._local.identity=identity;db.execute('PRAGMA query_only=ON')
            deadline=time.monotonic()+2
            db.set_progress_handler(lambda:int(time.monotonic()>=deadline),1000)
            try:
                db.execute('BEGIN')
                return self._read(db,kind,args)
            finally:db.set_progress_handler(None,0);db.rollback()
        except sqlite3.OperationalError as error:
            code=getattr(error,'sqlite_errorcode',None)
            if not isinstance(code,int) or code&255 not in (5,6,9):self.close()
            raise
        except Exception:self.close();raise

    def _read(self,db,kind,args):
        if kind=='session':
            row=db.execute('SELECT session_date,opens_at,closes_at FROM market_sessions WHERE session_date=?',(args[0].isoformat(),)).fetchone()
            if row is None:return None
            return MarketSession(args[0],datetime.fromisoformat(row[1]),datetime.fromisoformat(row[2]))
        symbol,candle=args[:2]
        key=(self.feed,self.scope,symbol,candle.astimezone(UTC).isoformat())
        if kind=='clocks':
            first=db.execute('SELECT side,first_at FROM bollinger_breakout_clock WHERE feed=? AND scope=? AND symbol=? AND candle=?',key).fetchall()
            full=db.execute('SELECT side,first_at FROM bollinger_full_strategy_clock WHERE feed=? AND scope=? AND symbol=? AND candle=?',key).fetchall()
            return tuple(first),tuple(full)
        if kind=='opening':
            row=db.execute('SELECT open FROM minute_bars WHERE provider=? AND feed=? AND symbol=? AND timestamp=?',('ALPACA',self.feed,symbol,candle.astimezone(UTC).isoformat())).fetchone()
            return float(row[0]) if row is not None else None
        if kind!='history':raise ValueError('UNKNOWN_REFERENCE_INPUT')
        session=args[2]
        sessions=db.execute('SELECT opens_at,closes_at FROM market_sessions WHERE session_date>=? AND session_date<=? ORDER BY session_date',
            ((candle.astimezone(NY).date()-timedelta(days=7)).isoformat(),candle.astimezone(NY).date().isoformat())).fetchall()
        required=required_periods(sessions,candle,scope=self.scope)
        if not required:return None
        previous=required[-1][0]
        if candle>session.opens_at and previous!=candle-timedelta(minutes=15):return None
        if self.scope==REGULAR and candle==session.opens_at:
            row=db.execute('SELECT MAX(session_date) FROM market_sessions WHERE session_date<?',(candle.astimezone(NY).date().isoformat(),)).fetchone()
            if not row or row[0]!=previous.astimezone(NY).date().isoformat():return None
        closes=[]
        for start,end in required:
            last=end-timedelta(minutes=1)
            row=db.execute('SELECT timestamp,close FROM minute_bars WHERE provider=? AND feed=? AND symbol=? AND timestamp>=? AND timestamp<=? ORDER BY timestamp DESC LIMIT 1',
                ('ALPACA',self.feed,symbol,start.isoformat(),last.isoformat())).fetchone()
            if row is None:return None
            if (start==previous and datetime.fromisoformat(row[0])!=last
                and not confirmed_period_close(db,self.feed,symbol,start,end,row)):return None
            closes.append(float(row[1]))
        return tuple(closes),tuple(required)


class ReferenceInputs:
    revision=REVISION
    def __init__(self,reader,*,workers=4,capacity=128,cache_size=512,monotonic=time.monotonic):
        self.reader=reader;self.monotonic=monotonic;self.cache_size=cache_size
        self._lock=Lock();self._stop=Event();self._queue=Queue(maxsize=capacity)
        self._values=OrderedDict();self._threads=[];self._done=0;self._errors=0
        for index in range(workers):
            thread=Thread(target=self._run,name='bollinger-reference-'+str(index),daemon=True)
            self._threads.append(thread);thread.start()

    def poll(self,kind,args,*,revision=0):
        # A result publication never blocks the price thread; pending means no
        # authority to calculate this symbol yet. Never run a read inline.
        if not self._lock.acquire(blocking=False):return False,None
        try:
            key=(kind,tuple(args),revision);entry=self._values.get(key);now=self.monotonic()
            if entry is not None:
                self._values.move_to_end(key)
                if entry['value'] is not None:return True,entry['value']
                if entry['pending'] or now<entry['retry_at']:return False,None
            else:
                if len(self._values)>=self.cache_size:
                    old=next((k for k,v in self._values.items() if not v['pending']),None)
                    if old is None:return False,None
                    self._values.pop(old)
                entry=dict(value=None,pending=False,retry_at=0.);self._values[key]=entry
            try:self._queue.put_nowait(key);entry['pending']=True
            except Full:entry['retry_at']=now+.25
            return False,None
        finally:self._lock.release()

    def _run(self):
        try:
            # Warm each thread's independent SQLite handle before it is needed
            # during a price move. No result is granted from this warm-up.
            try:self.reader('session',(datetime.now(NY).date(),))
            except Exception:pass
            while not self._stop.is_set():
                try:key=self._queue.get(timeout=.1)
                except Empty:continue
                value=None;failed=False
                try:value=self.reader(key[0],key[1])
                except Exception:failed=True
                with self._lock:
                    entry=self._values.get(key)
                    if entry is not None:
                        entry.update(value=value,pending=False,retry_at=self.monotonic()+.25)
                    self._done+=1;self._errors+=int(failed)
                self._queue.task_done()
        finally:
            close=getattr(self.reader,'close',None)
            if callable(close):close()

    def status(self):
        if not self._lock.acquire(blocking=False):return dict(revision=REVISION,busy=True)
        try:return dict(revision=REVISION,workers=len(self._threads),alive=sum(t.is_alive() for t in self._threads),
            pending=self._queue.qsize(),cached=len(self._values),done=self._done,errors=self._errors)
        finally:self._lock.release()

    def close(self):
        self._stop.set()
        for thread in self._threads:thread.join(.2)
