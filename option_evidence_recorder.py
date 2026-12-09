"""Bounded asynchronous evidence from existing quotes; no broker interface or authority."""
from collections import OrderedDict
from datetime import datetime,timezone
from pathlib import Path
from queue import Queue,Empty
from threading import Event,Thread,Lock
import json,sqlite3,math
from hashlib import sha256
from uuid import uuid4

REVISION=1
NONBLOCKING_REVISION=1
def finite(value):
    if isinstance(value,bool):return None
    try:
        value=float(value)
        return value if math.isfinite(value) else None
    except (ValueError,TypeError):return None

DEFAULT_PATH=Path(__file__).resolve().parent/'exports/trade_review/option_evidence/quotes.sqlite3'

class OptionEvidenceRecorder:
    def __init__(self,path=DEFAULT_PATH,*,capacity=128,clock=lambda:datetime.now(timezone.utc)):
        self.path=Path(path);self.clock=clock;self.queue=Queue(maxsize=capacity)
        self.stop_event=Event();self.thread=None;self._lock=Lock()
        self._run_id=uuid4().hex
        self._state=dict(revision=REVISION,state='NOT_STARTED',counter_scope='CURRENT_PROCESS',accepted=0,written=0,dropped=0,duplicates=0,
            watch_revision=1,watch_written=0,entry_trace_revision=1,entry_trace_written=0)

    def status(self):
        # Fixed scalar keys only: an unsynchronised informational copy may miss
        # a concurrent counter update, but must retain the full status shape.
        if not self._lock.acquire(blocking=False):return dict(self._state,queued=None)
        try:return dict(self._state,queued=self.queue.qsize())
        finally:self._lock.release()

    def _count(self,key,n=1):
        # Optional counters must not hold a purchase or a position quote. A
        # skipped metric is preferable to waiting for the background writer.
        if not self._lock.acquire(blocking=False):return
        try:self._state[key]+=n
        finally:self._lock.release()

    def start(self):
        if self.thread is not None:return
        self.thread=Thread(target=self._run,name='JJTrade-option-evidence',daemon=True);self.thread.start()

    def publish(self,contracts,*,phase,symbol,signal_key=None,spot=None):
        """Memory queue only. Failures never affect trading or launch an HTTP request."""
        try:
            if self.status()['state']=='UNAVAILABLE':raise ValueError('UNAVAILABLE')
            if phase not in ('ENTRY_CANDIDATE','ENTRY_REJECTED','POSITION_QUOTE'):raise ValueError('PHASE')
            packet=(self.clock().isoformat(),phase,symbol,signal_key,spot,tuple(c.snapshot for c in contracts))
            self.queue.put_nowait(packet);self._count('accepted');return True
        except Exception:
            self._count('dropped');return False

    def record_watch(self,event):
        """Attempt events are not deduplicated: unchanged quotes remain visible."""
        try:
            from position_quote_watch import FIELDS
            import re
            if self.status()['state']=='UNAVAILABLE':raise ValueError('UNAVAILABLE')
            value={key:item for key,item in event.items() if key in FIELDS}
            if (not re.fullmatch(r'[A-Z0-9.]{1,8} *\d{6}[CP]\d{8}',value['contract']) or
                    value['phase'] not in ('START','CACHED','RESPONSE','ERROR')):raise ValueError('WATCH_INVALID')
            datetime.fromisoformat(value['observed_at'])
            for key in ('seconds','bid','quote_age_seconds'):
                if key in value:value[key]=finite(value[key])
            packet=('WATCH',value)
            self.queue.put_nowait(packet);self._count('accepted');return True
        except Exception:
            self._count('dropped');return False

    def record_entry_trace(self,dispatch,attempts):
        """Called only by the host's status thread; existing async writer owns I/O."""
        try:
            from real_entry_trace import compact_records
            if self.status()['state']=='UNAVAILABLE':return False
            records=compact_records(dispatch,attempts)
            if not records:return True
            self.queue.put_nowait(('ENTRY_TRACE',self.clock().isoformat(),records))
            self._count('accepted');return True
        except Exception:
            self._count('dropped');return False

    def _run(self):
        seen=OrderedDict();trace_seen=OrderedDict();reported_drops=0;db=None
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            db=sqlite3.connect(self.path,timeout=.05)
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS quotes(id INTEGER PRIMARY KEY,observed_at TEXT NOT NULL,phase TEXT NOT NULL,symbol TEXT NOT NULL,contract TEXT NOT NULL,quote_at TEXT,payload TEXT NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS contract_quote_time ON quotes(contract,quote_at)')
            db.execute('CREATE TABLE IF NOT EXISTS position_quote_watch(id INTEGER PRIMARY KEY,observed_at TEXT NOT NULL,contract TEXT NOT NULL,phase TEXT NOT NULL,payload TEXT NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS position_watch_contract_time ON position_quote_watch(contract,observed_at)')
            db.execute('CREATE TABLE IF NOT EXISTS entry_timing_trace(run_id TEXT NOT NULL,kind TEXT NOT NULL,trace_key TEXT NOT NULL,fingerprint TEXT NOT NULL,observed_at TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(run_id,kind,trace_key,fingerprint))')
            db.execute('CREATE INDEX IF NOT EXISTS entry_timing_key ON entry_timing_trace(trace_key,observed_at)')
            db.execute('CREATE TABLE IF NOT EXISTS gaps(at TEXT,packets INTEGER,reason TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS observer_status(id INTEGER PRIMARY KEY,heartbeat TEXT,payload TEXT)');db.commit()
            with self._lock:self._state['state']='CURRENT'
            while not self.stop_event.is_set() or not self.queue.empty():
                try:packet=self.queue.get(timeout=.2)
                except Empty:continue
                packets=[packet]
                while len(packets)<16:
                    try:packets.append(self.queue.get_nowait())
                    except Empty:break
                records=[];watch=[];traces=[]
                for packet in packets:
                    if len(packet)==3 and packet[0]=='ENTRY_TRACE':
                        for event in packet[2]:
                            raw=json.dumps(event['payload'],sort_keys=True,separators=(',',':'),allow_nan=False)
                            digest=sha256(raw.encode()).hexdigest();identity=(event['kind'],event['trace_key'])
                            if trace_seen.get(identity)==digest:continue
                            trace_seen[identity]=digest;trace_seen.move_to_end(identity)
                            if len(trace_seen)>1024:trace_seen.popitem(last=False)
                            traces.append((self._run_id,event['kind'],event['trace_key'],digest,packet[1],raw))
                        continue
                    if len(packet)==2 and packet[0]=='WATCH':
                        event=packet[1]
                        watch.append((event['observed_at'],event['contract'],event['phase'],json.dumps(event,allow_nan=False)))
                        continue
                    observed,phase,symbol,key,spot,snapshots=packet
                    for q in snapshots:
                        payload=dict(signal_key=key,underlying_price=finite(spot),option_type=q.option_type,strike=q.strike,
                            expiration=q.expiration.isoformat(),bid=q.bid,ask=q.ask,bid_size=q.bid_size,ask_size=q.ask_size,
                            delta=finite(q.delta),gamma=finite(q.gamma),theta=finite(q.theta),vega=finite(q.vega),implied_volatility=finite(q.implied_volatility),
                            feed=q.feed,multiplier=100,source='EXISTING_SCHWAB_READ_NO_ADDITIONAL_REQUEST')
                        quote_at=q.quote_timestamp.isoformat() if q.quote_timestamp else None
                        fingerprint=json.dumps([quote_at,payload],sort_keys=True,allow_nan=False)
                        identity=(phase,q.symbol,key)
                        if seen.get(identity)==fingerprint:
                            self._count('duplicates');continue
                        seen[identity]=fingerprint;seen.move_to_end(identity)
                        if len(seen)>1024:seen.popitem(last=False)
                        records.append((observed,phase,symbol,q.symbol,quote_at,json.dumps(payload,allow_nan=False)))
                try:
                    db.executemany('INSERT INTO quotes(observed_at,phase,symbol,contract,quote_at,payload) VALUES(?,?,?,?,?,?)',records)
                    db.executemany('INSERT INTO position_quote_watch(observed_at,contract,phase,payload) VALUES(?,?,?,?)',watch)
                    db.executemany('INSERT OR IGNORE INTO entry_timing_trace VALUES(?,?,?,?,?,?)',traces)
                    if watch:db.execute('DELETE FROM position_quote_watch WHERE id < (SELECT MAX(id)-100000 FROM position_quote_watch)')
                    state=self.status();drops=state['dropped'];state['written']+=len(records);state['watch_written']+=len(watch);state['entry_trace_written']+=len(traces)
                    if drops>reported_drops:db.execute('INSERT INTO gaps VALUES(?,?,?)',(self.clock().isoformat(),drops-reported_drops,'DROPPED_OBSERVATION_PACKETS'))
                    db.execute('INSERT OR REPLACE INTO observer_status VALUES(1,?,?)',(self.clock().isoformat(),json.dumps(state)))
                    db.commit();reported_drops=drops;self._count('written',len(records));self._count('watch_written',len(watch));self._count('entry_trace_written',len(traces))
                except sqlite3.Error:
                    db.rollback();self._count('dropped',len(packets));seen.clear();trace_seen.clear()
                for _ in packets:self.queue.task_done()
            db.close()
            with self._lock:self._state['state']='STOPPED'
        except Exception:
            with self._lock:self._state['state']='UNAVAILABLE'
        finally:
            if db is not None:db.close()

    def stop(self,timeout=2):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout)
