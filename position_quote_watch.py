"""In-memory quote-attempt timing. Evidence is optional and never authorizes trades."""
from copy import deepcopy
from datetime import datetime
from threading import Lock
import re

REVISION=1
NONBLOCKING_REVISION=1
FIELDS=frozenset(('contract','phase','observed_at','started_at','seconds','quote_at','bid','quote_age_seconds','error_code'))

class PositionQuoteWatch:
    def __init__(self,*,clock,monotonic,recorder=None):
        self.clock=clock;self.monotonic=monotonic;self.recorder=recorder;self.lock=Lock();self.rows={}

    def event(self,contract,phase,*,started_at,started,quote=None,error=None):
        now=self.clock();record=dict(contract=contract,phase=phase,observed_at=now.isoformat(),
            started_at=started_at,seconds=round(max(0.,self.monotonic()-started),6))
        if quote is not None:
            record.update(quote_at=quote.quote_timestamp.isoformat() if quote.quote_timestamp else None,
                bid=quote.bid,quote_age_seconds=(now-quote.quote_timestamp).total_seconds() if quote.quote_timestamp else None)
        if error is not None:
            code=getattr(error,'cause_code',None) or getattr(error,'code',None) or str(error)
            record['error_code']=code if isinstance(code,str) and re.fullmatch('[A-Z_]{1,100}',code) else 'POSITION_QUOTE_FAILED'
        if self.lock.acquire(blocking=False):
            try:
                previous=self.rows.get(contract,{})
                row=dict(record,attempts=previous.get('attempts',0)+(phase=='START'),failures=previous.get('failures',0)+(phase=='ERROR'))
                if phase!='START':row['last_response_at']=now.isoformat()
                elif previous.get('last_response_at'):row['last_response_at']=previous['last_response_at']
                if phase=='START':row['active_since']=now.isoformat()
                self.rows[contract]=row
                if len(self.rows)>8:self.rows.pop(next(iter(self.rows)))
            finally:self.lock.release()
        if self.recorder is not None:
            try:self.recorder.record_watch(record)
            except Exception:pass

    def status(self):
        if not self.lock.acquire(blocking=False):return dict(revision=REVISION,contracts={},busy=True)
        try:rows=deepcopy(self.rows)
        finally:self.lock.release()
        now=self.clock()
        for row in rows.values():
            row['event_age_seconds']=round((now-datetime.fromisoformat(row['observed_at'])).total_seconds(),3)
            if row.get('active_since'):row['active_seconds']=round((now-datetime.fromisoformat(row['active_since'])).total_seconds(),3)
        return dict(revision=REVISION,contracts=rows)
