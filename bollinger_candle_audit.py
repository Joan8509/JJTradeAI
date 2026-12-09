"""Bounded per-candle evidence, written in the existing background transaction."""
import json
from datetime import datetime,timedelta,timezone

REVISION=1

def initialize(db):
    db.execute('''CREATE TABLE IF NOT EXISTS bollinger_candle_audit (
        feed TEXT NOT NULL,scope TEXT NOT NULL,version TEXT NOT NULL,symbol TEXT NOT NULL,
        candle TEXT NOT NULL,reason TEXT NOT NULL,first_at TEXT NOT NULL,last_at TEXT NOT NULL,
        observations INTEGER NOT NULL,first_json TEXT NOT NULL,last_json TEXT NOT NULL,
        PRIMARY KEY(feed,scope,version,symbol,candle,reason))''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_bollinger_candle_audit_time ON bollinger_candle_audit(candle)')
    cutoff=(datetime.now(timezone.utc)-timedelta(days=14)).isoformat()
    db.execute('DELETE FROM bollinger_candle_audit WHERE rowid IN (SELECT rowid FROM bollinger_candle_audit WHERE candle<? LIMIT 5000)',(cutoff,))

def persist(db,rows,*,feed,scope,version):
    grouped={}
    for received,symbol,source,reason,message in rows:
        if reason in ('EXCLUDED_CONDITION','DUPLICATE','OUTSIDE_SESSION') or not symbol or not source:continue
        try:
            stamp=datetime.fromisoformat(source.replace('Z','+00:00')).astimezone(timezone.utc)
            p=json.loads(message);meta=p.get('_jjtrade') or {};g=meta.get('geometry')
            detail=reason
            if reason=='READY_NO_EXIT' and g:
                if not g['previous_lower']<=g['opening']<=g['previous_upper']:detail='OPENING_OUTSIDE_PREVIOUS'
                elif not g['initial_opening_lower']<=g['opening']<=g['initial_opening_upper']:detail='OPENING_OUTSIDE_INITIAL'
                else:detail='GEOMETRY_NOT_COMPLETE'
            sample=json.dumps(dict(source_at=source,price=p.get('p'),received_at=received,
                connected=meta.get('connected'),connected_at=meta.get('connected_at'),
                opening_uncertain=meta.get('opening_uncertain'),geometry=g),separators=(',',':'))
            candle=stamp.replace(minute=stamp.minute//15*15,second=0,microsecond=0).isoformat()
            key=(feed,scope,version,symbol,candle,detail)
            if key not in grouped:grouped[key]=[received,received,1,sample,sample]
            else:
                item=grouped[key];item[1]=received;item[2]+=1;item[4]=sample
        except (ValueError,KeyError,TypeError):continue
    db.executemany('''INSERT INTO bollinger_candle_audit VALUES(?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(feed,scope,version,symbol,candle,reason) DO UPDATE SET
        last_at=excluded.last_at,observations=bollinger_candle_audit.observations+excluded.observations,
        last_json=excluded.last_json''',[(*key,*value) for key,value in grouped.items()])
