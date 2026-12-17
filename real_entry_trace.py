"""Compact private timing evidence; never a trading permission or broker call."""
from datetime import datetime
import math,re

REVISION=1
KEY=re.compile(r'(?:[a-f0-9]{32}|REAL:[a-f0-9]{64})\Z')
STAGES=frozenset(('prepare_entry','queue_scan','queue_claim','submission_grant','journal_claim','journal_prepare_claim',
    'entry_dispatch_handoff','prepared_claim_take',
    'transport_initial_guard','authorization','rate_wait','transport_final_guard','order_http',
    'order_get','order_reconcile','exit_journal','exit_snapshot','exit_check',
    'order_get_max','order_reconcile_max','exit_journal_max','exit_snapshot_max','exit_check_max',
    'exit_calendar','exit_calendar_max','exit_admission','exit_admission_max','position_quote','position_quote_max','exit_prepare_claim'))
PREPARATION=frozenset(('detector','funding','contract_search','selection_and_revalidation',
    'broker_preview','final_revalidation','total'))


def stamp(value):
    if not isinstance(value,str) or len(value)>64:return None
    try:
        parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
        if parsed.tzinfo is not None and parsed.utcoffset() is not None:return value
    except (ValueError,TypeError,OverflowError):pass
    return None


def seconds(value):
    if isinstance(value,bool) or not isinstance(value,(float,int)):return None
    return value if math.isfinite(value) and 0<=value<=86400 else None


def code(value):
    return value if isinstance(value,str) and re.fullmatch('[A-Z_]{1,100}',value) else None


def _attempt(value):
    if not isinstance(value,dict):return {}
    out={k:value[k] for k in ('started_at','checked_at') if stamp(value.get(k)) is not None}
    if value.get('outcome') in ('PREPARED_NOT_SENT','UNAVAILABLE','NOT_PREPARED'):out['outcome']=value['outcome']
    if code(value.get('error_code')):out['error_code']=value['error_code']
    phase_seconds=value.get('seconds',{})
    if isinstance(phase_seconds,dict):out['seconds']={k:v for k,v in phase_seconds.items() if k in PREPARATION and seconds(v) is not None}
    return out


def compact_records(dispatch,attempts):
    """Allowlist only; omit response bodies, quote detail, accounts and secrets.

    Runs on the existing status thread, not the entry/exit threads. A missing
    sample never substitutes an earlier timestamp or permits a purchase.
    """
    output=[]
    if isinstance(dispatch,dict):
        for key,value in list(dispatch.items())[-64:]:
            if not isinstance(key,str) or KEY.fullmatch(key) is None or not isinstance(value,dict):continue
            result={};signal=value.get('signal_key')
            if isinstance(signal,str) and signal.startswith('REAL:') and KEY.fullmatch(signal):result['signal_key']=signal
            stages=value.get('stages',{})
            if isinstance(stages,dict):
                selected={}
                for name,fields in stages.items():
                    if name not in STAGES or not isinstance(fields,dict):continue
                    start=stamp(fields.get('started_at'));end=stamp(fields.get('finished_at'));duration=seconds(fields.get('seconds'))
                    if start is None or end is None or duration is None:continue
                    selected[name]=dict(started_at=start,finished_at=end,seconds=duration,error=code(fields.get('error')))
                if selected:result['stages']=selected
            if result:output.append(dict(kind='DISPATCH',trace_key=key,payload=result))
    if isinstance(attempts,dict):
        for key,value in list(attempts.items())[-128:]:
            if not isinstance(key,str) or not key.startswith('REAL:') or KEY.fullmatch(key) is None or not isinstance(value,dict):continue
            result=_attempt(value)
            for field in ('first_signal_at','observed_source_at','observed_received_at','observed_checked_at'):
                if stamp(value.get(field)):result[field]=value[field]
            symbol=value.get('symbol')
            if isinstance(symbol,str) and re.fullmatch('[A-Z0-9.]{1,8}',symbol):result['symbol']=symbol
            if isinstance(value.get('first_attempt'),dict):result['first_attempt']=_attempt(value['first_attempt'])
            failure=value.get('first_failure')
            if isinstance(failure,dict):
                result['first_failure']={k:v for k,v in failure.items() if
                    (k=='checked_at' and stamp(v)) or (k=='code' and code(v)) or (k=='phase' and isinstance(v,str) and v in PREPARATION)}
            if result:output.append(dict(kind='OPPORTUNITY',trace_key=key,payload=result))
    return tuple(output)
