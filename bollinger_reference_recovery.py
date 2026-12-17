"""Repair only missing official Bollinger references; never evaluate signals."""
from contextlib import closing
from datetime import datetime,timedelta,timezone
from email.utils import parsedate_to_datetime
import json,sqlite3,time
from pathlib import Path
from threading import Event,Thread,Lock
from urllib.request import urlopen
from urllib.error import HTTPError
from zoneinfo import ZoneInfo
from alpaca_market_data import AlpacaMarketDataProvider
from bollinger_reference_scope import active_reference_scope,required_periods
from bollinger_period_close import confirmed_period_close,record_verified_periods

UTC=timezone.utc;NY=ZoneInfo('America/New_York')

def missing_reference_windows(database,symbol,feed,now,*,reference_scope=None,include_opening=False):
    scope=reference_scope or active_reference_scope()
    """Twenty official periods, plus the exact final preceding minute."""
    began=time.monotonic()
    with closing(sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro',uri=True,timeout=.25)) as db:
        db.set_progress_handler(lambda:time.monotonic()-began>.25,1000)
        rows=db.execute(
            'SELECT opens_at,closes_at FROM market_sessions WHERE session_date>=? AND session_date<=? ORDER BY session_date',
            ((now.astimezone(NY).date()-timedelta(days=7)).isoformat(),now.astimezone(NY).date().isoformat())).fetchall()
        if not rows:raise ValueError('REFERENCE_CALENDAR_UNAVAILABLE')
        opened,closed=(datetime.fromisoformat(v).astimezone(UTC) for v in rows[-1])
        anchor=opened if now<opened else min(closed,opened+timedelta(minutes=15*int((now-opened).total_seconds()//900)))
        required=required_periods(rows,anchor,scope=scope)
        if not required:raise ValueError('REFERENCE_PERIODS_UNAVAILABLE')
        missing=[]
        for a,b in required:
            row=db.execute('SELECT timestamp,close FROM minute_bars WHERE provider=? AND feed=? AND symbol=? AND timestamp>=? AND timestamp<=? ORDER BY timestamp DESC LIMIT 1',
                ('ALPACA',feed,symbol,a.isoformat(),(b-timedelta(minutes=1)).isoformat())).fetchone()
            if row is None:missing.append((a,b))
            elif ((a,b)==required[-1] and datetime.fromisoformat(row[0])!=b-timedelta(minutes=1)
                and not confirmed_period_close(db,feed,symbol,a,b,row)):
                # Ask for the WHOLE closed period, not just its empty last minute.
                missing.append((a,b))
        # Only a completed first minute may recover an unknown opening. Never
        # request a developing minute or borrow a later minute's opening.
        if include_opening and opened<=anchor<closed and now>=anchor+timedelta(minutes=1):
            row=db.execute('SELECT 1 FROM minute_bars WHERE provider=? AND feed=? AND symbol=? AND timestamp=?',
                ('ALPACA',feed,symbol,anchor.isoformat())).fetchone()
            if row is None:missing.append((anchor,anchor+timedelta(minutes=1)))
        return missing

class ReferenceRecovery:
    """One REST request/sec, cold sweeps300sec, coalesced urgent gap recovery.

    Runs separately from trades and bar analysis. Uses the collector's existing
    provider/feed and store; no additional WebSocket, claims or notifications.
    """
    revision=3

    def __init__(self,config,store,symbols,*,provider=None,monotonic=time.monotonic):
        self.config,self.store,self.symbols=config,store,tuple(symbols)
        self.stop=Event();self.last_request=0;self.cursor=0;self.retry_after=300
        self.provider=provider or AlpacaMarketDataProvider(config,transport=self.transport)
        self.thread=None
        self._monotonic=monotonic;self._wake=Event();self._lock=Lock()
        self._requested={};self._last_urgent={};self._next_sweep=0.;self._not_before=0.

    def request(self,symbol,*,include_opening=False):
        """Constant, bounded memory only; called by the detector, no SQL/HTTP."""
        if symbol not in self.symbols or self.stop.is_set():return False
        now=self._monotonic()
        with self._lock:
            if symbol in self._requested:
                self._requested[symbol] |= bool(include_opening)
                return False
            if now-self._last_urgent.get(symbol,float('-inf'))<15:return False
            self._requested[symbol]=bool(include_opening);self._last_urgent[symbol]=now
            self._wake.set()
        return True

    def service_once(self,now=None):
        """Only the recovery thread calls this; wakeups cannot bypass backoff."""
        clock=self._monotonic()
        if self.stop.is_set() or clock<self._not_before:return None
        with self._lock:
            chosen=list(self._requested)[:4]
            openings={s for s in chosen if self._requested.pop(s)}
            if not self._requested:self._wake.clear()
        if chosen:
            result=self.sweep(now,symbols=chosen,opening_symbols=openings)
            result['trigger']='DETECTOR_REFERENCE_GAP'
        elif clock>=self._next_sweep:
            result=self.sweep(now);self._next_sweep=self._monotonic()+300
            result['trigger']='PERIODIC'
        else:return None
        if any(v.get('status')=='HTTP_ERROR' for v in result['symbols'].values()):
            self._not_before=self._monotonic()+self.retry_after
        return result

    def transport(self,request):
        if self.stop.wait(max(0,1-(time.monotonic()-self.last_request))):raise InterruptedError()
        self.last_request=time.monotonic()
        with urlopen(request,timeout=15) as response:return json.load(response)

    def sweep(self,now=None,*,symbols=None,opening_symbols=()):
        now=now or datetime.now(UTC);results={};requests=0;self.retry_after=300
        selected=self.symbols if symbols is None else tuple(symbols)
        for offset in range(len(selected)):
            index=(self.cursor+offset)%len(selected) if symbols is None else offset
            symbol=selected[index]
            if self.stop.is_set():break
            try:
                windows=missing_reference_windows(self.store.database_path,symbol,self.config.feed,now,
                    include_opening=symbol in opening_symbols)
                if not windows:
                    results[symbol]=dict(status='NO_REQUIRED_GAPS');continue
                if requests>=4:
                    self.cursor=index;break
                requests+=1
                frame=self.provider.fetch_minute_bars(symbol,start=min(a for a,b in windows),end=max(b for a,b in windows)-timedelta(minutes=1))
                mask=frame.date.map(lambda t:any(a<=t<b for a,b in windows))
                frame=frame.loc[mask]
                if self.stop.is_set():break
                inserted=self.store.upsert_frame(frame,symbol=symbol,provider='ALPACA',feed=self.config.feed,only_missing=True) if not frame.empty else 0
                verified=record_verified_periods(self.store.database_path,self.config.feed,symbol,windows,frame,now)
                remaining=missing_reference_windows(self.store.database_path,symbol,self.config.feed,now,
                    include_opening=symbol in opening_symbols)
                results[symbol]=dict(status='REPAIRED' if not remaining else 'PROVIDER_GAPS_REMAIN',inserted=inserted,verified_periods=verified,remaining_periods=len(remaining))
            except HTTPError as error:
                retry=error.headers.get('Retry-After','')
                try:self.retry_after=max(300,int(retry))
                except (TypeError,ValueError):
                    try:self.retry_after=max(300,(parsedate_to_datetime(retry)-datetime.now(UTC)).total_seconds())
                    except (TypeError,ValueError,OverflowError):pass
                results[symbol]=dict(status='HTTP_ERROR',http_status=error.code)
                self.cursor=index
                if error.code==429:break
            except Exception as error:
                results[symbol]=dict(status='UNAVAILABLE',error_type=type(error).__name__)
        return dict(revision=self.revision,checked_utc=now.isoformat(),feed=self.config.feed,requests=requests,symbols=results,signals_evaluated=0,messages_sent=0)

    def run(self):
        path=Path(self.store.database_path).resolve().parent/'trade_review/ingest_runtime/reference_recovery.json'
        while not self.stop.is_set():
            result=self.service_once()
            if result is None:
                if self._monotonic()<self._not_before:
                    self.stop.wait(min(1,self._not_before-self._monotonic()))
                else:self._wake.wait(max(.05,min(300,self._next_sweep-self._monotonic())))
                continue
            try:
                path.parent.mkdir(parents=True,exist_ok=True)
                temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(result),encoding='utf-8');temporary.replace(path)
            except OSError:pass

    def start(self):
        self.thread=Thread(target=self.run,name='reference-recovery',daemon=True);self.thread.start()

    def close(self):
        self.stop.set();self._wake.set()
        if self.thread:self.thread.join(timeout=5)
