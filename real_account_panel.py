"""Explicit account selection and observation. Never arms a queue or an order."""
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
import streamlit as st
from real_account_readonly import AccountReadOnlySession

MESSAGES={
    'ACCOUNT_APP_SETUP_REQUIRED':'Falta configurar la aplicación separada de acceso a cuentas.',
    'ACCOUNT_READ_ONLY_PROFILE_REQUIRED':'La configuración de cuentas necesita revisión; solo se admite lectura.',
    'AUTHORIZATION_REQUIRED':'La aplicación de cuentas todavía no está autorizada.',
    'REAUTHORIZATION_REQUIRED':'Hay que renovar la autorización de la aplicación de cuentas.',
    'ACCOUNT_ACCESS_NOT_AUTHORIZED':'Schwab no autorizó esta consulta. Revisa el producto Accounts and Trading Production y la vinculación.',
    'RATE_LIMITED':'Schwab pide esperar antes de consultar otra vez.',
    'TRANSPORT_FAILURE':'No se pudo contactar con Schwab. Puedes volver a consultar.',
    'ACCOUNT_SELECTION_REQUIRED':'Selecciona una cuenta para consultar.',
    'SELECTED_ACCOUNT_NOT_LINKED':'La cuenta elegida ya no aparece vinculada. Actualiza la lista de cuentas.',
    'ACCOUNT_IDENTITY_MISMATCH':'La identidad de la cuenta no coincide. Lectura detenida.',
    'ACCOUNT_RESPONSE_INVALID':'Schwab devolvió datos que no se pudieron verificar.',
    'ACCOUNT_READ_UNAVAILABLE':'No se pudo verificar la lectura de la cuenta.'}


def _stamp(value):
    try:return datetime.fromisoformat(value).astimezone(ZoneInfo('America/New_York')).strftime('%d/%m/%Y %H:%M:%S ET')
    except (ValueError,TypeError):return 'sin comprobar'


def _render_read_failure(code):
    if code in ('AUTHORIZATION_REQUIRED','REAUTHORIZATION_REQUIRED'):
        from real_schwab_connection_panel import current_status,connection_states
        if connection_states(current_status())[1]=='CURRENT':
            st.info('JJTradeAI-Cuenta ya está autorizada. Este resultado corresponde a una consulta anterior. '
                'Pulsa «Consultar conexión y cuentas» para actualizar la lista; no necesitas reconectar.')
            return
    st.warning(MESSAGES.get(code,MESSAGES['ACCOUNT_READ_UNAVAILABLE']))


def _register_account_read(reader,reference):
    """Accept a completed verified read on the UI thread, without another GET."""
    st.session_state.pop('real_account_connection_error',None)
    if reference is None:return
    try:
        result=reader.snapshot
        if not result or result.get('state')!='ACCOUNT_READABLE' or result.get('reference')!=reference:
            return
        from real_live_control import register_selected_account,RealRuntimeProxy
        context=reader.preview_context(reference)
        register_selected_account(context)
        runtime=st.session_state.get('real_execution_runtime')
        if runtime is None or runtime.binding!=context.binding:
            st.session_state['real_execution_runtime']=RealRuntimeProxy(context.binding)
        st.session_state['real_account_connected_binding']=context.binding
    except Exception as error:
        safe={'LIVE_ACCOUNT_HAS_PENDING_ORDERS','LIVE_ACCOUNT_HAS_POSITIONS','LIVE_ACCOUNT_HAS_ACTIVE_QUEUE'}
        code=str(error)
        st.session_state['real_account_connection_error']=code if code in safe else 'ACCOUNT_SELECTION_NOT_REGISTERED'


def _account_task():
    if 'real_account_read_task' not in st.session_state:
        from real_account_tasks import AccountReadTask
        st.session_state['real_account_read_task']=AccountReadTask()
    return st.session_state['real_account_read_task']


def _read_selected_account(reader,reference):
    if reference is not None:
        _account_task().start(reader,'snapshot',reference)


def _finish_account_read():
    completion=_account_task().take_result()
    if not completion:return
    reference=completion['reference']
    if reference is None or reference!=st.session_state.get('real_selected_account_ref'):
        return
    if completion['error']:
        st.session_state['real_account_connection_error']='ACCOUNT_SELECTION_NOT_REGISTERED'
        return
    _register_account_read(st.session_state['real_account_reader'],reference)


def _select_account():
    reference=st.session_state.get('real_account_choice')
    st.session_state['real_account_selection_cleared']=reference is None
    if reference!=st.session_state.get('real_selected_account_ref'):
        # This removes only the browser handle. The independent host keeps exits.
        st.session_state.pop('real_execution_runtime',None)
        st.session_state.pop('real_account_connected_binding',None)
    st.session_state['real_selected_account_ref']=reference
    _read_selected_account(st.session_state['real_account_reader'],reference)


@st.fragment(run_every=1)
def render_real_account_panel():
    selected=st.session_state.get('real_workspace_view')
    if selected is not None and selected!='Cuenta':return
    st.info('Selecciona tu cuenta una sola vez. Se usará al preparar compañías y en la cola real.')
    st.caption('Consultar o seleccionar una cuenta no activa compras. Las compañías se activan desde «Preparar compañías».')
    if 'real_account_reader' not in st.session_state:st.session_state['real_account_reader']=AccountReadOnlySession()
    reader=st.session_state['real_account_reader']
    _finish_account_read()
    task=_account_task()
    if st.button('Consultar conexión y cuentas',key='real_accounts_connect',disabled=task.busy,width='stretch'):
        task.start(reader,'inventory',st.session_state.get('real_selected_account_ref'))
    _finish_account_read()
    busy=task.busy
    if busy:st.info('Consultando tu cuenta en Schwab. Puedes seguir navegando; la selección se confirmará al terminar.')
    inventory=reader.inventory
    if inventory is None:
        from real_dashboard_selection import saved_selection
        saved=saved_selection()
        if saved:
            st.info(saved['label']+' ya está seleccionada en la VPS. Puedes ver tus compañías en «Cola real».')
            st.caption('Esta selección guardada no es una nueva consulta de saldo. Usa «Consultar conexión y cuentas» para actualizarlo.')
            return
        st.caption('Todavía no se ha consultado ninguna cuenta real.')
        return
    st.caption('Última consulta de cuentas: '+_stamp(inventory['checked_at']))
    if inventory['state']!='ACCOUNTS_READABLE':
        _render_read_failure(inventory['state'])
        return
    choices={row['ref']:row['label'] for row in inventory['choices']}
    if not choices:
        st.warning('Schwab no devolvió cuentas vinculadas.');return
    saved=st.session_state.get('real_selected_account_ref')
    if saved in choices:
        st.session_state['real_account_choice']=saved
    elif st.session_state.get('real_account_choice') not in choices:
        st.session_state['real_account_choice']=None
    reference=st.selectbox('Cuenta que quieres consultar',[None,*choices],key='real_account_choice',
        format_func=lambda ref:'Selecciona tu cuenta' if ref is None else choices[ref],on_change=_select_account,disabled=busy)
    error=st.session_state.get('real_account_connection_error')
    if error:
        blocked={'LIVE_ACCOUNT_HAS_PENDING_ORDERS','LIVE_ACCOUNT_HAS_POSITIONS','LIVE_ACCOUNT_HAS_ACTIVE_QUEUE'}
        st.warning('No se cambió la cuenta del ejecutor: la cuenta anterior tiene una cola, orden o posición pendiente.'
            if error in blocked else 'No se pudo conservar la selección para la cola real. Pulsa «Consultar conexión y cuentas» para volver a comprobarla.')
    result=reader.snapshot
    if not result or result.get('reference')!=reference:return
    if result['state']!='ACCOUNT_READABLE':
        _render_read_failure(result['state']);return
    st.success(result['account_label']+' · Lectura verificada')
    try:shared=reader.preparation_binding(reference)==st.session_state.get('real_account_connected_binding')
    except Exception:shared=False
    if shared:st.caption('Cuenta seleccionada para todo el proceso real. Continúa en «Preparar compañías» o «Cola real».')
    st.caption('Última lectura: '+_stamp(result['checked_at'])+' · Tipo de cuenta: '+result['account_type'])
    try:
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(result['checked_at'])).total_seconds()
        if age>60:st.caption('Los saldos mostrados son de la última consulta. Pulsa «Consultar conexión y cuentas» para actualizarlos; tu selección se conserva.')
    except (ValueError,TypeError):pass
    st.markdown('**Saldos informados por Schwab**')
    if result['balances']:
        st.dataframe([{'Concepto':r['concept'],'Importe informado':r['value']} for r in result['balances']],hide_index=True,width='stretch')
    else:st.caption('La respuesta no incluyó los campos de saldo previstos.')
    st.caption('Estos importes no autorizan una compra. El ejecutor verifica efectivo liquidado y consulta la previsualización de Schwab para cada entrada.')
    closing_only=result.get('closing_only_restricted')
    if closing_only is True:
        st.warning('Schwab informa que esta cuenta está restringida a cerrar posiciones. No habilitar nuevas compras.')
    elif closing_only is False:
        st.caption('Schwab no marca restricción de solo cierre en esta lectura. Esto no confirma aprobación para opciones.')
    else:
        st.caption('La respuesta no permite verificar la restricción de solo cierre.')
    st.markdown('**Posiciones de la cuenta**')
    if result['positions']:
        st.dataframe([{'Símbolo':r['symbol'],'Tipo':r['asset_type'],'Cantidad larga':r['long_quantity'],
            'Cantidad corta':r['short_quantity'],'Precio medio':r['average_price'],'Valor informado':r['market_value']}
            for r in result['positions']],hide_index=True,width='stretch')
    elif result['positions_known']:st.caption('Schwab devolvió una lista de posiciones vacía.')
    else:st.caption('La respuesta no incluyó una lista de posiciones; no se interpreta como cero.')
    if result['positions_truncated']:st.caption('Se muestran las primeras 200 posiciones de '+str(result['position_count'])+' recibidas.')
    st.caption('Esta consulta no incorpora posiciones externas. La app gestiona las compras confirmadas que registra su propia cola real.')
    st.markdown('**Órdenes recibidas · últimas 24 horas**')
    if result['orders']:
        st.dataframe([{'Orden Schwab':r['order_id'],'Estado':r['status'],'Tipo':r['order_type'],
            'Símbolos':r['symbols'],'Cantidad':r['quantity'],'Ejecutados':r['filled_quantity'],'Fecha informada':r['entered_at']}
            for r in result['orders']],hide_index=True,width='stretch')
    else:st.caption('Schwab devolvió una lista vacía para el intervalo consultado.')
    if result['orders_truncated']:st.caption('Se muestran las primeras 200 de '+str(result['observed_order_count'])+' órdenes recibidas.')
