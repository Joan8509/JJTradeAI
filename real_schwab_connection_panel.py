"""Visible fresh OAuth status and explicit reconnect controls, separate from orders."""
from datetime import datetime, timezone
import streamlit as st


def preventive_status():
    try:
        import json
        from pathlib import Path
        from schwab_connection_watch import current_watch
        path=Path(__file__).resolve().parent/'exports/private_runtime/schwab_connection_watch.json'
        return current_watch(json.loads(path.read_text(encoding='utf-8')),datetime.now(timezone.utc))
    except Exception:return None


def _open_reconnect():st.session_state['real_reconnect_open']=True


def render_preventive_status(states=None):
    value=preventive_status()
    if not value:
        st.caption('Comprobación preventiva de conexiones: esperando una revisión reciente de la VPS.')
        return
    from zoneinfo import ZoneInfo
    checked=datetime.fromisoformat(value['checked_at']).astimezone(ZoneInfo('America/New_York')).strftime('%H:%M:%S ET')
    st.caption('Comprobación preventiva activa · Última revisión: '+checked+'. Revisiones antes de la apertura: 8:30, 9:00, 9:20 y 9:25 ET en sesiones habituales.')
    if value.get('calendar_available') is False:
        st.warning('No se pudo verificar el calendario de las próximas revisiones preventivas.')
    profiles=value.get('profiles') or {}
    names=[label for key,label in (('data','JJTradeAI-Datos'),('account','JJTradeAI-Cuenta'))
        if (profiles.get(key) or {}).get('renewal_recommended')]
    if names:
        if all((states or {}).get(p)=='CURRENT' for p in ('data','account')):
            st.caption('Recordatorio preventivo opcional: '+', '.join(names)+
                ' tiene una autorización de cinco días o más. Sigue autorizada; no necesitas reconectarla ahora para operar.')
        elif not any((states or {}).get(p)=='REAUTHORIZE' for p in ('data','account')):
            st.caption('La autorización de '+', '.join(names)+
                ' tiene cinco días o más. Su antigüedad no confirma que esté vencida; espera la comprobación actual.')
    last=value.get('last_notice') or {}
    if last.get('state') in ('CLAIMED','UNCONFIRMED'):
        st.warning('El último aviso preventivo de Telegram no tiene entrega confirmada. Revisa aquí el estado de conexión.')
    elif last.get('state')=='RETRY_AFTER':
        st.caption('Telegram pidió esperar; el aviso preventivo se reintentará si sigue siendo necesario.')
    from schwab_connection_notice import notice_context
    context=notice_context(value,states or {})
    if context:getattr(st,context['severity'])(context['text'])


def current_status():
    try:
        from real_live_control import RealHostStatusStore
        from real_live_storage import load_display_document
        status = load_display_document(RealHostStatusStore())
        age = (datetime.now(timezone.utc)-datetime.fromisoformat(status['checked_at'])).total_seconds()
        if status.get('purpose') == 'REAL_HOST_STATUS_V1' and 0 <= age < 5:
            return status
    except Exception:
        pass
    return {}


def connection_states(status, account_error=None):
    blockers = status.get('blockers') or []
    data = ('REAUTHORIZE' if 'LIVE_OPTION_DATA_REAUTHORIZE' in blockers else
            'CURRENT' if status.get('option_market_authorization_current') is True else 'UNKNOWN')
    errors = {'AUTHORIZATION_REQUIRED', 'REAUTHORIZATION_REQUIRED'}
    auth=status.get('account_authorization_state')
    account = ('REAUTHORIZE' if auth=='REAUTHORIZE' or 'LIVE_ACCOUNT_REAUTHORIZE' in blockers or account_error in errors or any(code in errors for code in blockers) else
               'CURRENT' if auth=='CURRENT' or (auth is None and status.get('account_current') is True) else 'UNKNOWN')
    return data, account


def connection_summary(data,account):
    """Display only. Never infers expiry from age or grants trading readiness."""
    labels={'data':'JJTradeAI-Datos','account':'JJTradeAI-Cuenta'}
    states=dict(data=data,account=account)
    required=[p for p in ('account','data') if states[p]=='REAUTHORIZE']
    if required:
        names=' y '.join(labels[p] for p in required)
        return dict(severity='error',required=required,
            text='Necesitas reconectar: '+names+'. Las compras automáticas están bloqueadas hasta reconectar.')
    if data==account=='CURRENT':
        return dict(severity='success',required=[],
            text='No necesitas reconectar ninguna cuenta. JJTradeAI-Cuenta y JJTradeAI-Datos están autorizadas.')
    names=' y '.join(labels[p] for p in ('account','data') if states[p]!='CURRENT')
    return dict(severity='info',required=[],
        text='Comprobando conexión: '+names+'. Todavía no hay una autorización vencida confirmada; no reconectes por este mensaje.')


def current_account_error(inventory,status,*,now=None):
    """Only a just-completed account-tab failure may supplement unknown status."""
    if status.get('account_authorization_state') in ('CURRENT','REAUTHORIZE') or status.get('account_current'):
        return None
    if not isinstance(inventory,dict) or inventory.get('state') not in ('AUTHORIZATION_REQUIRED','REAUTHORIZATION_REQUIRED'):
        return None
    try:
        at=datetime.fromisoformat(inventory['checked_at'].replace('Z','+00:00'))
        age=((now or datetime.now(timezone.utc))-at).total_seconds()
        if 0<=age<5:return inventory['state']
    except (KeyError,AttributeError,TypeError,ValueError):pass
    return None


def current_plan(status):
    if not status.get('binding'):return None
    try:
        from real_automatic_queue import RealAutomationStore,PURPOSE
        from real_live_storage import load_display_document
        doc=load_display_document(RealAutomationStore())
        if doc.get('purpose')!=PURPOSE or not isinstance(doc.get('profiles'),dict):return False
        return doc['profiles'].get(status['binding'])
    except FileNotFoundError:return None
    except Exception:return False


def _control(profile, label):
    from schwab_reauthorization import prepare_receiver, receiver_ready, start_url, receiver_launch_finished
    key = 'schwab_reconnect_'+profile
    # A health-verified receiver is already usable, even after a page refresh
    # loses the widget's requested flag. Showing a link does not start OAuth.
    ready = receiver_ready(profile)
    if ready:
        st.link_button('Abrir Schwab · '+label, start_url(profile), width='stretch')
        st.caption('Completa la autorización en Schwab y vuelve a JJTrade.')
        return
    if st.button('Preparar reconexión de '+label, key=key, width='stretch'):
        result = prepare_receiver(profile)
        st.session_state[key+'_requested'] = result != 'UNAVAILABLE'
        if result == 'UNAVAILABLE':
            st.error('No se pudo preparar el acceso local. No introduzcas credenciales aquí; revisa la conexión de la VPS.')
    if st.session_state.get(key+'_requested'):
        if receiver_ready(profile):
            st.link_button('Abrir Schwab · '+label, start_url(profile), width='stretch')
            st.caption('Acceso disponible temporalmente. Después de autorizar, vuelve a esta pantalla; el estado se comprueba automáticamente.')
        else:
            if receiver_launch_finished(profile):
                st.error('El acceso local terminó sin quedar disponible. Pulsa «Preparar reconexión» para intentarlo de nuevo.')
            else:
                st.info('Iniciando el acceso a Schwab. El enlace aparecerá aquí cuando esté disponible.')


@st.fragment(run_every=5)
def render_schwab_connection_status():
    status = current_status()
    reader = st.session_state.get('real_account_reader')
    inventory = getattr(reader, 'inventory', None)
    # An old account-tab error cannot override a fresh successful host check.
    error = current_account_error(inventory,status)
    data, account = connection_states(status, error)
    summary=connection_summary(data,account)
    missing=bool(summary['required'])
    getattr(st,summary['severity'])(summary['text'])
    render_preventive_status(dict(data=data,account=account))
    from real_readiness import readiness
    operation=readiness(status,current_plan(status))
    if operation['state']=='ARMED':st.success(operation['text'])
    elif operation['state'] in ('BLOCKED','WAITING','FUNDS'):st.warning(operation['text'])
    else:st.info(operation['text'])
    st.caption(operation['action'])
    if len(operation['details'])>1:
        with st.expander('Otros requisitos pendientes'):
            for reason,action in operation['details'][1:]:st.write(reason+' '+action)
    if missing and not st.session_state.get('real_reconnect_was_missing',False):
        st.session_state['real_reconnect_open']=True
    st.session_state['real_reconnect_was_missing']=missing
    if st.query_params.get('reconectar')=='1' and not st.session_state.get('real_reconnect_link_consumed'):
        st.session_state['real_reconnect_open']=True
        st.session_state['real_reconnect_link_consumed']=True
    panel=st.expander('Reconectar con Schwab', expanded=missing,
        key='real_reconnect_open',on_change='rerun')
    if not panel.open:return
    with panel:
        if not missing:
            st.caption('Reconexión manual opcional. No necesitas usar estos botones cuando ambas conexiones están autorizadas.')
        st.caption('Abre estos enlaces en el navegador de la VPS. Desde el teléfono o tu PC, entra primero al escritorio remoto de la VPS. Escribe tu usuario y contraseña únicamente en la página oficial de Schwab.')
        st.caption('Reconectar conserva tu selección y tu cola. Si estaban activas, podrán operar ante una nueva señal válida al recuperar la autorización.')
        profiles=summary['required'] if missing else ['account','data']
        for profile in profiles:
            label='JJTradeAI-Cuenta' if profile=='account' else 'JJTradeAI-Datos'
            st.write('Reconecta '+label if missing else label)
            _control(profile,label)
        if len(profiles)==1:
            other='JJTradeAI-Datos' if profiles[0]=='account' else 'JJTradeAI-Cuenta'
            if (data if profiles[0]=='account' else account)=='CURRENT':
                st.caption(other+' ya está autorizada; no necesitas reconectarla.')
