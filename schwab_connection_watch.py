"""Preventive connection notices. No trading, queue, login or order interface."""
from datetime import datetime,timedelta,timezone
from hashlib import sha256
from zoneinfo import ZoneInfo
import json

PURPOSE='SCHWAB_CONNECTION_WATCH_V1'
ET=ZoneInfo('America/New_York')
PROFILES=('data','account')
LABELS={'data':'JJTradeAI-Datos','account':'JJTradeAI-Cuenta'}
LEAD_MINUTES=(60,30,10,5)
APP_URL='https://win-vi96ovqi4i6.tail599e0a.ts.net/?modo=real&reconectar=1'


def stamp(value):
    if not isinstance(value,str):raise ValueError('TIMESTAMP_REQUIRED')
    result=datetime.fromisoformat(value.replace('Z','+00:00'))
    if result.tzinfo is None:raise ValueError('AWARE_TIMESTAMP_REQUIRED')
    return result.astimezone(timezone.utc)


def checkpoint(now,opening):
    if opening is None:return None
    for minutes in LEAD_MINUTES:
        scheduled=opening-timedelta(minutes=minutes)
        if timedelta(0)<=now-scheduled<timedelta(seconds=90):
            return opening.isoformat()+':'+str(minutes)
    return None


def next_checkpoint(now,opening):
    if opening is None:return None
    return next((at.isoformat() for minutes in LEAD_MINUTES
        if (at:=opening-timedelta(minutes=minutes))>now),None)


class OpeningCache:
    """Read the official calendar once per ET date, retry failures after 60s."""
    def __init__(self,read):
        self.read=read;self.day=None;self.value=None;self.retry_at=None

    def __call__(self,now):
        day=now.astimezone(ET).date()
        if self.day==day and self.value is not None and self.value>now:return self.value
        if self.retry_at is not None and now<self.retry_at:return None
        self.value=None;self.day=day;self.retry_at=now+timedelta(seconds=60)
        try:
            value=self.read(now)
            if value is not None and value.tzinfo is not None and value>now:
                self.value=value
        except Exception:pass
        return self.value


def host_states(host,now):
    try:
        if not timedelta(0)<=now-stamp(host['checked_at'])<timedelta(seconds=5):raise ValueError
        blockers=host.get('blockers') or []
        data=('REAUTHORIZE' if 'LIVE_OPTION_DATA_REAUTHORIZE' in blockers else
            'CURRENT' if host.get('option_market_authorization_current') is True else 'UNKNOWN')
        account=('REAUTHORIZE' if host.get('account_authorization_state')=='REAUTHORIZE' or 'LIVE_ACCOUNT_REAUTHORIZE' in blockers else
            'CURRENT' if host.get('account_authorization_state')=='CURRENT' else 'UNKNOWN')
        return dict(data=data,account=account)
    except (ValueError,TypeError,KeyError):return dict.fromkeys(PROFILES,'UNKNOWN')


class ConnectionWatch:
    def __init__(self,document,*,save,host,metadata,opening,verify,send,clock,pid=0):
        if document and document.get('purpose')!=PURPOSE:raise ValueError('WATCH_DOCUMENT_INVALID')
        self.doc=document or dict(purpose=PURPOSE,notices={},checkpoints={})
        self.save=save;self.host=host;self.metadata=metadata;self.opening=opening
        self.verify=verify;self.send=send;self.clock=clock;self.pid=pid

    def cycle(self):
        now=self.clock()
        try:opening=self.opening(now)
        except Exception:opening=None
        states=host_states(self.host(),now)
        meta=self.metadata()
        slot=checkpoint(now,opening)
        checked=False
        if slot and slot not in self.doc['checkpoints']:
            results={}
            for profile in PROFILES:
                try:
                    previous=(self.doc.get('last_preflight') or {}).get('profiles',{}).get(profile,{})
                    if self.clock()>=opening:
                        results[profile]=dict(state='UNKNOWN')
                    elif previous.get('retry_at') and self.clock()<stamp(previous['retry_at']):
                        results[profile]=dict(state='UNKNOWN',retry_at=previous['retry_at'])
                    else:results[profile]=self.verify(profile)
                except Exception:results[profile]=dict(state='UNKNOWN')
                state=results[profile].get('state')
                states[profile]=state if state in ('CURRENT','REAUTHORIZE') else 'UNKNOWN'
            self.doc['checkpoints'][slot]=self.clock().isoformat()
            self.doc['checkpoints']=dict(list(self.doc['checkpoints'].items())[-16:])
            self.doc['last_preflight']=dict(checked_at=self.clock().isoformat(),slot=slot,profiles=results)
            meta=self.metadata();checked=True
        profiles={}
        for profile in PROFILES:
            item=meta.get(profile) or {}
            try:
                age=now-stamp(item['authorization_started_at'])
                days=age.total_seconds()/86400 if age>=timedelta(0) else None
            except (ValueError,TypeError,KeyError):days=None
            profiles[profile]=dict(state=states[profile],authorization_age_days=round(days,3) if days is not None else None,
                renewal_recommended=days is not None and days>=5)
        self.doc.update(checked_at=self.clock().isoformat(),pid=self.pid,profiles=profiles,
            next_check_at=next_checkpoint(now,opening),regular_session_extra_requests=False,
            orders_enabled=False,calendar_available=opening is not None)
        unknown=any(v=='UNKNOWN' for v in states.values())
        if unknown:self.doc.setdefault('unknown_since',now.isoformat())
        else:self.doc.pop('unknown_since',None)
        problem=[p for p in PROFILES if states[p]=='REAUTHORIZE']
        kind='authorization' if problem else None
        if not kind and unknown and (checked or now-stamp(self.doc['unknown_since'])>=timedelta(seconds=120)):
            problem=[p for p in PROFILES if states[p]=='UNKNOWN'];kind='check_failed'
        if not kind:
            problem=[p for p in PROFILES if profiles[p]['renewal_recommended'] and states[p]=='CURRENT']
            if problem:kind='reminder'
        if kind:
            names=', '.join(LABELS[p] for p in problem)
            if kind=='authorization':
                text='JJTrade · RECONEXIÓN NECESARIA\n'+names+' necesita autorización.\nAbre la app y autoriza en Schwab para recuperar las compras automáticas.'
            elif kind=='check_failed':
                text='JJTrade · REVISAR CONEXIÓN\nNo se pudo comprobar '+names+'.\nRevisa la conexión antes de operar.'
            else:
                text='JJTrade · RENOVACIÓN PREVENTIVA\n'+names+' lleva cinco días o más autorizada.\nRenueva antes de la próxima apertura para anticiparte a una solicitud del broker. La conexión responde ahora; no es una fecha de vencimiento confirmada.'
            text+='\n'+APP_URL+'\nTu selección y cola se conservan. Completa la autorización desde el navegador de la VPS.'
            signature={p:(meta.get(p) or {}).get('authorization_started_at','unknown') for p in problem}
            digest=sha256(json.dumps(signature,sort_keys=True).encode()).hexdigest()[:24]
            key=kind+':'+now.astimezone(ET).date().isoformat()+':'+digest
            self._deliver(key,text,now)
        elif checked and slot.endswith(':5') and all(v=='CURRENT' for v in states.values()):
            self._deliver('preopen_ok:'+slot,
                'JJTrade · CONEXIONES VERIFICADAS\nJJTradeAI-Datos y JJTradeAI-Cuenta respondieron en la revisión previa a la apertura.\n'+APP_URL,now)
        self.doc['notices']=dict(list(self.doc['notices'].items())[-128:])
        self.save(self.doc)
        return self.doc

    def _deliver(self,key,text,now):
        prior=self.doc['notices'].get(key)
        if prior:
            if prior.get('state')!='RETRY_AFTER' or now<stamp(prior['retry_at']):return
        self.doc['notices'][key]=dict(state='CLAIMED',at=now.isoformat())
        self.doc['last_notice']=dict(self.doc['notices'][key])
        self.save(self.doc)  # Durable claim before a possibly uncertain send.
        try:
            self.send(text)
            self.doc['notices'][key]['state']='SENT'
        except Exception as error:
            delay=getattr(error,'retry_after_seconds',None)
            if getattr(error,'code',None)=='HTTP_429' and isinstance(delay,(int,float)) and not isinstance(delay,bool) and delay>0:
                self.doc['notices'][key].update(state='RETRY_AFTER',retry_at=(now+timedelta(seconds=max(30,delay))).isoformat())
            else:self.doc['notices'][key]['state']='UNCONFIRMED'
        self.doc['last_notice']=dict(self.doc['notices'][key])


def current_watch(value,now):
    if not isinstance(value,dict):return None
    try:
        if value.get('purpose')==PURPOSE and timedelta(0)<=now-stamp(value['checked_at'])<timedelta(seconds=120):return value
    except (ValueError,TypeError,KeyError):pass
    return None
