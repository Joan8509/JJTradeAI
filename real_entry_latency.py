"""Bounded in-memory entry measurements; never a trading permission or I/O."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from threading import Lock
import re
import time

REVISION=2


class EntryLatency:
    def __init__(self,*,limit=64,clock=lambda:datetime.now(timezone.utc)):
        self.limit=limit;self.clock=clock;self._lock=Lock();self._attempts={}

    def record(self,key,stage,started_at,seconds,error,*,finished_at=None):
        if not isinstance(key,str) or not 1<=len(key)<=256:return
        # Observability is optional. A heartbeat copying metrics must never
        # make an entry wait; skip this sample instead of joining its mutex.
        if not self._lock.acquire(blocking=False):return
        try:
            if key not in self._attempts:
                if len(self._attempts)>=self.limit:self._attempts.pop(next(iter(self._attempts)))
                self._attempts[key]=dict(stages={})
            measurement=dict(started_at=started_at,
                finished_at=finished_at or self.clock().isoformat(),seconds=round(max(0.,seconds),6),error=error)
            stages=self._attempts[key]['stages'];stages[stage]=measurement
            if stage in ('order_get','order_reconcile','exit_journal','exit_snapshot','exit_check','exit_calendar','exit_admission','position_quote'):
                # Keep the longest completed sample across later fast cycles;
                # the status writer can archive it without I/O on this thread.
                prior=stages.get(stage+'_max')
                if prior is None or measurement['seconds']>prior['seconds']:
                    stages[stage+'_max']=dict(measurement)
        finally:self._lock.release()

    def snapshot(self):
        if not self._lock.acquire(blocking=False):return {}
        try:return deepcopy(self._attempts)
        finally:self._lock.release()

    def bind_request(self,identity,signal_key):
        if not self._lock.acquire(blocking=False):return
        try:
            if identity not in self._attempts:
                if len(self._attempts)>=self.limit:self._attempts.pop(next(iter(self._attempts)))
                self._attempts[identity]=dict(stages={})
            self._attempts[identity]['signal_key']=signal_key
        finally:self._lock.release()


@contextmanager
def phase(metrics,key,stage):
    """Instrumentation failure never changes submission or retries HTTP."""
    if metrics is None:
        yield;return
    started=time.monotonic();started_at=datetime.now(timezone.utc).isoformat();error=None
    try:
        yield
    except Exception as failure:
        from schwab_connection import SchwabError
        from real_order_ledger import RealOrderBlocked
        raw=((getattr(failure,'cause_code',None) or getattr(failure,'code',None)) if isinstance(failure,SchwabError) else
            str(failure) if isinstance(failure,RealOrderBlocked) else None)
        error=(raw if isinstance(raw,str) and re.fullmatch('[A-Z_]{1,100}',raw) else
            'LOCAL_PERMISSION_ERROR' if isinstance(failure,PermissionError) else 'ENTRY_PHASE_FAILED')
        raise
    finally:
        try:metrics.record(key,stage,started_at,time.monotonic()-started,error)
        except Exception:pass
