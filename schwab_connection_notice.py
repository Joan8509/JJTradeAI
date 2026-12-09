"""Explain historical connection notices using current display evidence only.

No broker, file access, readiness grant or notification sender.
"""
from datetime import datetime,timezone
from zoneinfo import ZoneInfo


def notice_context(watch,states,*,now=None):
    if not isinstance(watch,dict) or not isinstance(states,dict):return None
    last=watch.get('last_notice')
    if not isinstance(last,dict) or last.get('state')!='SENT':return None
    if not isinstance(last.get('at'),str):return None
    try:
        at=datetime.fromisoformat(last['at'].replace('Z','+00:00'))
        if at.tzinfo is None or at>(now or datetime.now(timezone.utc)):return None
    except (KeyError,TypeError,ValueError):return None
    # The initial watcher stores the kind in its durable deduplication key.
    # Read existing records without migrating or changing the running watcher.
    notices=watch.get('notices')
    if not isinstance(notices,dict):return None
    kinds={key.split(':',1)[0] for key,item in notices.items()
        if isinstance(key,str) and isinstance(item,dict) and item.get('at')==last['at'] and item.get('state')=='SENT'}
    if len(kinds)!=1 or next(iter(kinds)) not in ('check_failed','authorization'):return None
    kind=next(iter(kinds));when=at.astimezone(ZoneInfo('America/New_York')).strftime('%d/%m a las %H:%M:%S ET')
    original=('no se pudo comprobar la conexión' if kind=='check_failed' else 'se solicitó renovar la autorización')
    text='Aviso de Telegram del '+when+': '+original+'. '
    if all(states.get(p)=='CURRENT' for p in ('data','account')):
        return dict(state='RESOLVED',severity='info',text=text+
            'Comprobación actual: Cuenta y Datos están autorizadas; no hay una reconexión pendiente.')
    if any(states.get(p)=='REAUTHORIZE' for p in ('data','account')):
        return dict(state='PENDING',severity='warning',text=text+
            'Sigue pendiente la autorización indicada arriba. Usa «Reconectar con Schwab».')
    return dict(state='UNKNOWN',severity='caption',text=text+
        'Todavía falta una comprobación actual para confirmar si se recuperó.')
