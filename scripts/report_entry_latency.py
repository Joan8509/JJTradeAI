"""Read private archived timings and an optional journal row; never execute trades."""
from pathlib import Path
from contextlib import closing
from datetime import datetime
import json,sqlite3,time,sys,argparse
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from real_entry_trace import KEY


def read_trace(database,key,*,limit=512):
    if not isinstance(key,str) or KEY.fullmatch(key) is None:raise ValueError('TRACE_KEY_INVALID')
    if type(limit) is not int or not 1<=limit<=1024:raise ValueError('TRACE_LIMIT_INVALID')
    start=time.monotonic();out=[]
    with closing(sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro',uri=True,timeout=.05)) as db:
        db.execute('PRAGMA query_only=ON');db.set_progress_handler(lambda:time.monotonic()-start>.2,1000)
        def fetch(identity):
            rows=db.execute('SELECT rowid,run_id,kind,trace_key,observed_at,payload FROM entry_timing_trace WHERE trace_key=? ORDER BY observed_at DESC,rowid DESC LIMIT ?',
                (identity,limit)).fetchall()
            return [dict(archive_sequence=r[0],run_id=r[1],kind=r[2],trace_key=r[3],observed_at=r[4],payload=json.loads(r[5])) for r in rows]
        out=fetch(key)
        links={r['payload'].get('signal_key') for r in out if r['kind']=='DISPATCH'}
        for linked in sorted(v for v in links if isinstance(v,str) and v.startswith('REAL:') and KEY.fullmatch(v))[:4]:
            if linked!=key:out.extend(fetch(linked))
    return out


def timeline(records,request,events=()):
    """Missing measurements stay missing. created_at is not HTTP or durable-ready."""
    identity=request['id'];direct=[r for r in records if r['kind']=='DISPATCH' and r['trace_key']==identity]
    stages={};signal=(request.get('entry_signal') or {}).get('key')
    order=lambda r:(r['observed_at'],r.get('archive_sequence',0))
    for record in sorted(direct,key=order):
        signal=record['payload'].get('signal_key',signal);stages.update(record['payload'].get('stages',{}))
    related=[r for r in records if r['trace_key']==signal]
    for record in sorted(related,key=order):
        if record['kind']=='DISPATCH':stages.update(record['payload'].get('stages',{}))
    parse=lambda x:datetime.fromisoformat(x.replace('Z','+00:00'))
    cutoff=(stages.get('queue_claim') or stages.get('prepare_entry') or {}).get('started_at',request.get('created_at'))
    opportunities=[r['payload'] for r in related if r['kind']=='OPPORTUNITY' and r['payload'].get('checked_at')
        and (not cutoff or parse(r['payload']['checked_at'])<=parse(cutoff)) and r['payload'].get('outcome')=='PREPARED_NOT_SENT']
    opportunity=max(opportunities,key=lambda p:parse(p['checked_at'])) if opportunities else {}
    first=(request.get('entry_signal') or {}).get('first_at') or opportunity.get('first_signal_at')
    points=[]
    def add(label,at,source):
        if at:points.append(dict(label=label,at=at,source=source))
    add('Primera estrategia completa',first,'DETECTOR_ORIGINAL_CLOCK')
    add('Inicio de preparacion',opportunity.get('started_at'),'APP_WALL_CLOCK')
    add('Contrato y preview preparados',opportunity.get('checked_at'),'APP_WALL_CLOCK')
    add('Inicio de solicitud local',request.get('created_at'),'JOURNAL_CREATED_AT_NOT_HTTP')
    add('Solicitud durable preparada',stages.get('prepare_entry',{}).get('finished_at'),'APP_PHASE')
    http=stages.get('order_http',{})
    add('Inicio de llamada HTTP',http.get('started_at'),'APP_HTTP_CALL')
    add('Fin de llamada HTTP',http.get('finished_at'),'APP_HTTP_CALL_NOT_FILL')
    fills=sorted(request.get('fills',{}).values(),key=lambda f:parse(f['time']))
    if fills:
        add('Primer fill del broker',fills[0]['time'],'BROKER_EXECUTION_TIME')
        add('Ultimo fill del broker',fills[-1]['time'],'BROKER_EXECUTION_TIME')
    observations=[e for e in events if e.get('request')==identity and e.get('state') in ('PARTIALLY_FILLED','FILLED')]
    if observations:add('App confirma ejecucion',min(observations,key=lambda e:parse(e['at']))['at'],'DURABLE_JOURNAL_EVENT')
    result=dict(request_id=identity,signal_key=signal,state=request['state'],timeline=points,preparation_seconds=opportunity.get('seconds',{}),
        dispatch_seconds={k:v.get('seconds') for k,v in stages.items()},missing=[])
    if first and http.get('started_at'):
        delta=(parse(http['started_at'])-parse(first)).total_seconds()
        if delta>=0:result['signal_to_http_seconds']=delta
        else:result['missing'].append('CLOCK_ORDER_INVALID')
    else:result['missing'].append('SIGNAL_OR_HTTP_START_NOT_ARCHIVED')
    if not opportunity:result['missing'].append('MATCHING_PREPARATION_NOT_ARCHIVED')
    if fills and first:
        delta=(parse(fills[0]['time'])-parse(first)).total_seconds()
        if delta>=0:result['approx_signal_to_first_fill_seconds']=round(delta,2)
        else:result['missing'].append('BROKER_CLOCK_PRECISION_OR_ORDER')
        result['broker_fill_subsecond_accuracy_proven']=False
    result['limits']=['Archived snapshots can be absent during queue contention, writer failure or a restart before the next status sample.',
        'No missing duration is reconstructed from a later quote or replaced by zero.',
        'HTTP duration is not broker/exchange fill latency; broker whole-second times do not prove subsecond accuracy.']
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--database',required=True)
    parser.add_argument('--request-json',required=True,help='Private JSON with one journal request and optional events')
    args=parser.parse_args();document=json.loads(Path(args.request_json).read_text(encoding='utf-8'))
    request=document.get('request',document);records=read_trace(args.database,request['id'])
    print(json.dumps(timeline(records,request,document.get('events',())),indent=2))

if __name__=='__main__':main()
