"""Real-mode preparation UI. No execution worker, broker writes or simulation I/O."""
from datetime import datetime,timezone
import streamlit as st
from real_trade_preparation import RealPreparationSession,PreparationError,TARGETS,watched_symbols
from price_ranges import optimal_option_premium

VIEWS=('Cuenta','Con mi saldo','Preparar compañías','Cola real','Operaciones y resultados','Estado de la estrategia')


def _target(value):return 'Ganancia escalonada' if value=='STEP10' else 'Manual' if value=='MANUAL' else value+'%' if value else 'Elegir objetivo'


def _last_entry_blockers(status):
    """Keep the recorded first failure visible after the live signal retracts."""
    labels={'NO_ELIGIBLE_EXPIRATION_OR_RANGE':'No apareció contrato con rango, spread y vencimiento permitidos',
        'LIVE_SETTLED_CASH_INSUFFICIENT':'El contrato superaba el efectivo liquidado disponible',
        'LIVE_PREVIEW_NOT_ACCEPTED':'Schwab no aceptó la previsualización',
        'LIVE_PREVIEW_COSTS_INCOMPLETE':'Schwab no informó todos los costos',
        'OPTION_QUOTE_NOT_CURRENT':'La cotización del contrato no estaba vigente',
        'ENTRY_SPREAD_EXCEEDS_MAX':'El spread superaba el máximo permitido',
        'SIGNAL_ENTRY_WINDOW_EXPIRED':'La señal venció antes de completar la entrada',
        'TRADE_NOT_CURRENT':'Faltaba un precio reciente del activo'}
    result={};attempts=status.get('entry_attempts') or {}
    if not isinstance(attempts,dict):return result
    for attempt in sorted((v for v in attempts.values() if isinstance(v,dict)),key=lambda v:v.get('checked_at','')):
        symbol=attempt.get('symbol');failure=attempt.get('first_failure') or {}
        if symbol and attempt.get('outcome')=='PREPARED_NOT_SENT':
            result.pop(symbol,None);continue
        if not symbol or not isinstance(failure,dict) or not failure.get('code'):continue
        result[symbol]=labels.get(failure['code'],'Entrada no completada; requiere revisar el intento')
    return result


def _account():
    reader=st.session_state.get('real_account_reader');ref=st.session_state.get('real_selected_account_ref')
    try:return reader,ref,reader.preparation_binding(ref)
    except Exception:
        # A new browser session may display the account explicitly selected
        # earlier. Never replace an explicit current selection or its errors.
        if ref is None and not st.session_state.get('real_account_selection_cleared',False):
            from real_dashboard_selection import saved_selection
            saved=saved_selection()
            if saved:return reader,ref,saved['binding']
        return reader,ref,None


def _go_account():st.session_state['real_workspace_view']='Cuenta'
def _go_queue():st.session_state['real_workspace_view']='Cola real'


def _runtime(binding):
    if binding is None:return None
    runtime=st.session_state.get('real_execution_runtime')
    if runtime is None or runtime.binding!=binding:
        from real_live_control import RealRuntimeProxy
        runtime=RealRuntimeProxy(binding);st.session_state['real_execution_runtime']=runtime
    return runtime


def _queue_controls(runtime,plan,ready,visible,removable):
    """Always visible controls; only untouched waiting rows can be removed."""
    paused=bool(plan.get('paused'))
    session_current=datetime.now(timezone.utc)<datetime.fromisoformat(plan['session_close'])
    can_resume=ready and session_current and not plan.get('entry_owner') and not plan.get('entry_consumed') and any(
        r['state']=='PAUSED' for r in removable) and not any(
        r['state'] in ('SUBMITTING','ORDER_SENT','REQUIRES_REVIEW') for r in plan['rows'])
    if plan.get('entry_consumed') and not visible:
        st.info('Esta cola ya completó su operación. Las demás compañías quedaron fuera de la entrada automática; no hay compañías esperando una compra.')
    elif not visible:
        st.caption('No hay compañías en espera que puedas pausar o eliminar.')
    elif paused and not session_current:
        st.caption('La sesión de esta cola terminó. Activa una preparación para la próxima sesión desde «Preparar compañías».')
    left,right=st.columns(2)
    if left.button('Activar' if paused else 'Pausar',key='real_queue_toggle',
            disabled=(paused and not can_resume) or (not paused and not visible),width='stretch'):
        try:
            if paused:runtime.resume(plan['id'])
            else:runtime.pause()
            st.session_state['real_queue_notice']='Compañías activas bajo el radar.' if paused else 'Compras pausadas. El seguimiento de salidas continúa.'
            st.rerun()
        except Exception:
            st.error('No se pudo cambiar el estado. Si la sesión terminó, activa una nueva preparación; una compra en curso conserva su seguimiento.')
    if right.button('Eliminar todas las compañías en espera',key='real_queue_clear',disabled=not removable,width='stretch'):
        try:
            runtime.remove_waiting(plan['id'])
            st.session_state['real_queue_notice']='Compañías en espera eliminadas. Las operaciones iniciadas conservan su seguimiento.'
            st.rerun()
        except Exception:st.error('No se pudo vaciar la espera. La cola puede haber cambiado.')
    selected=None;choices={r['id']:r['symbol'] for r in removable}
    if choices:
        selected=st.selectbox('Compañía que quieres quitar de la cola',list(choices),
            format_func=choices.get,key='real_queue_remove_choice_'+plan['id'])
    if st.button('Quitar compañía de la cola real',key='real_queue_remove',disabled=not choices,width='stretch'):
        try:
            runtime.remove(plan['id'],selected)
            st.session_state['real_queue_notice']=choices[selected]+' quitada de la cola real.'
            st.rerun()
        except Exception:
            st.error('No se pudo quitar. La cola puede haber cambiado o tener una compra en curso.')
    st.caption('Pausar o quitar compañías solo detiene nuevas entradas. Las salidas de operaciones abiertas siguen activas.')


def render_real_workspace():
    from real_schwab_connection_panel import render_schwab_connection_status
    render_schwab_connection_status()
    from real_activation_panel import render_real_activation_status
    render_real_activation_status()
    _render_real_tabs()


def _render_real_tabs():
    # Navigation must request a full UI run. A parent-fragment tab event can
    # be overtaken by an account/status timer, selecting an empty client tab.
    # Only status/account/queue content uses periodic fragments.
    next_view=st.session_state.pop('real_workspace_next_view',None)
    if next_view in VIEWS:st.session_state['real_workspace_view']=next_view
    if st.session_state.get('real_workspace_view')=='Propuestas':
        st.session_state['real_workspace_view']='Preparar compañías'
    tabs=st.tabs(VIEWS,key='real_workspace_view',on_change='rerun')
    for view,tab in zip(VIEWS,tabs):
        if tab.open:
            with tab:_render_real_view(view)


def _render_real_view(view):
    if view=='Cuenta':
        from real_account_panel import render_real_account_panel
        render_real_account_panel();return
    if view=='Estado de la estrategia':
        from strategy_diagnostics_panel import render_strategy_diagnostics
        render_strategy_diagnostics(watched_symbols());return
    if view=='Operaciones y resultados':
        from real_results_panel import render_real_results
        render_real_results(_account()[2],go_account=_go_account,go_queue=_go_queue);return
    if 'real_preparation_service' not in st.session_state:
        st.session_state['real_preparation_service']=RealPreparationSession()
    service=st.session_state['real_preparation_service']
    reader,ref,binding=_account()
    if service.account_binding!=binding:
        service.preparation=None;service.last_result=None
    runtime=_runtime(binding)
    st.info('Configuración de operaciones reales · Revisa el estado en «Cola real».')
    if binding is None:
        st.caption('Consulta y selecciona tu cuenta para preparar las compañías de la cola real.')
        st.button('Consultar mi cuenta',on_click=_go_account,key='real_prep_go_account')
    else:
        snapshot=getattr(reader,'snapshot',None)
        if snapshot:label=snapshot['account_label']
        else:
            from real_dashboard_selection import saved_selection
            saved=saved_selection();label=saved['label'] if saved and saved['binding']==binding else 'Cuenta seleccionada'
        st.caption(label+' · Preparación independiente de la simulación')
    if view=='Con mi saldo':
        from real_affordability_panel import render_affordability
        render_affordability(binding)
    elif view=='Preparar compañías':_editor(service,binding)
    elif view=='Cola real':_queue(service,reader,ref,binding)


@st.fragment(run_every='2s')
def _queue(service,reader,reference,binding):
    selected=st.session_state.get('real_workspace_view')
    if selected is not None and selected!='Cola real':return
    st.subheader('Compras automáticas reales')
    st.caption('Prepara tus compañías antes de la apertura. Solo la primera entrada válida podrá comprar; las demás quedarán fuera de esta cola. Stop del 20% y cierre manual.')
    st.caption('El contrato debe caber en tu efectivo liquidado, con la cantidad elegida y los costos informados. Los precios pueden cambiar al abrir.')
    st.caption('Los porcentajes se calculan sobre la prima. El resultado neto descontará las comisiones reales.')
    if binding is None:return
    runtime=_runtime(binding)
    display_status=callable(getattr(type(runtime),'display_status',None))
    try:status=runtime.display_status() if display_status else runtime.status()
    except Exception:status={}
    last_blockers=_last_entry_blockers(status)
    # Only a server-owned runtime may be installed here. Loading a page, editing
    # rows or selecting Real never constructs a gateway or starts a worker.
    ready=False
    if runtime is not None and runtime.binding==binding:
        try:ready=status.get('ready_to_arm') is True if display_status else runtime.can_arm()
        except Exception:pass
    if not ready:
        st.warning('Esperando que el ejecutor confirme cuenta, fondos y previsualización. El estado se actualiza automáticamente.')
        if runtime is not None and hasattr(runtime,'status'):
            codes=status.get('blockers',[])
            labels={'LIVE_HOST_NOT_CURRENT':'Esperando al ejecutor de la VPS',
                'LIVE_EXPLICIT_ACCOUNT_SELECTION_REQUIRED':'Selecciona y consulta tu cuenta en «Cuenta»',
                'LIVE_PREVIEW_PROTOCOL_NOT_VERIFIED':'Previsualización de Schwab pendiente de validar',
                'LIVE_ACCOUNT_NOT_CURRENT':'Esperando lectura actual de cuenta',
                'LIVE_ACCOUNT_REAUTHORIZE':'Renueva JJTradeAI-Cuenta desde «Reconectar con Schwab»',
                'LIVE_OPTION_DATA_REAUTHORIZE':'Schwab pide reconectar JJTradeAI-Datos para consultar opciones',
                'LIVE_OPTION_DATA_AUTH_NOT_CURRENT':'Esperando verificación de la autorización de datos de opciones',
                'LIVE_SETTLED_CASH_UNPROVEN':'No se pudo comprobar el efectivo liquidado',
                'LIVE_ACCOUNT_REFRESH_UNAVAILABLE':'No se pudo actualizar la cuenta',
                'LIVE_EXIT_MONITOR_NOT_CURRENT':'Esperando al monitor de salidas',
                'LIVE_ENTRY_MONITOR_NOT_CURRENT':'El monitor de entradas se está actualizando; no es una falta de autorización',
                'LIVE_ORDER_MONITOR_NOT_CURRENT':'Esperando confirmaciones de órdenes de Schwab',
                'LIVE_ORDER_REQUIRES_RECONCILIATION':'Hay una solicitud que requiere conciliación con Schwab',
                'LIVE_EXTERNAL_CLOSE_REQUIRES_RECONCILIATION':'Schwab informa una venta externa: requiere conciliar el cierre manual',
                'LIVE_DEPLOYMENT_VALIDATION_IN_PROGRESS':'Validación de la integración en curso'}
            if isinstance(codes,list) and codes:st.caption('Estado: '+', '.join(labels.get(c,'Revisión de conexión pendiente') for c in codes))
    if runtime is not None and hasattr(runtime,'status'):
        notice=status.get('execution_notices',{})
        if isinstance(notice,dict):
            if notice.get('state')=='CURRENT':st.caption('Avisos reales activos: compras y ventas confirmadas se envían por Telegram.')
            elif notice.get('state')=='DELIVERY_REQUIRES_REVIEW':st.warning('Hay una notificación real sin entrega confirmada. Revisa Telegram y el historial de operaciones.')
            elif notice.get('state')=='WAITING_RETRY':st.caption('Telegram pidió esperar; el aviso real se enviará al terminar ese intervalo.')
        targets=status.get('broker_target_orders',{})
        if isinstance(targets,dict) and targets:
            for contract,item in targets.items():
                if item.get('state')=='BROKER_TARGET_WORKING':st.success('Venta por ganancia colocada en Schwab: '+contract+' · LIMIT $'+item['limit'])
                elif item.get('review'):st.warning('La venta requiere conciliación: '+contract+'. Revisa la posición y las órdenes en Schwab; los reintentos están bloqueados.')
                elif item.get('error'):st.warning('Objetivo aún no colocado en Schwab: '+contract+'. La VPS mantiene la salida automática y el stop.')
                elif item.get('state')=='BROKER_TARGET_ACKNOWLEDGED':st.caption('Schwab recibió la venta por ganancia; verificando su estado.')
        followup=status.get('opportunities',{})
        external=status.get('external_manual_closes',{})
        if isinstance(external,dict):
            for contract,item in external.items():
                if item.get('review'):
                    st.warning('Venta manual pendiente de conciliación: '+contract+'. Compras pausadas; revisa las órdenes en Schwab.')
                elif item.get('state')=='MANUAL_CLOSE_RECONCILED':
                    st.success('Venta manual conciliada: '+contract+' · Restantes: '+str(item['remaining'])+'. Las demás compañías siguen pausadas.')
                elif item.get('detected'):
                    st.info('Venta manual detectada: '+contract+'. Conciliando cantidades y retirando la salida pendiente de la app. Compras pausadas.')
        if isinstance(followup,dict) and followup:
            messages={'NO_CURRENT_SIGNAL':'Esperando estrategia válida','WAITING_FOR_VALID_SIGNAL':'Esperando estrategia válida',
                'ENTRY_BREAKOUT_TOO_SMALL':'Precio aún muy cerca de la banda: esperando separación mínima; 9:30 y 9:45 están exentas',
                'ENTRY_BREAKOUT_TOO_EXTENDED':'Movimiento ya avanzado: el precio supera el máximo de 5% del ancho entre bandas fuera del disipador',
                'ENTRY_QUALITY_GEOMETRY_INVALID':'No se pudo verificar la separación del precio respecto a la banda',
                'SIGNAL_ENTRY_WINDOW_EXPIRED':'Señal vencida; esperando una nueva',
                'LIVE_SETTLED_CASH_INSUFFICIENT':'Efectivo liquidado insuficiente',
                'LIVE_PREVIEW_NOT_ACCEPTED':'Schwab requiere revisar la propuesta',
                'LIVE_PREVIEW_COSTS_INCOMPLETE':'Esperando costos informados por Schwab',
                'COLLECTOR_NOT_CURRENT':'Esperando conexión de mercado',
                'TRADE_NOT_CURRENT':'Esperando precio reciente',
                'SIGNAL_AND_CONTRACT_PREPARED':'Entrada preparada; pendiente de ejecución',
                'NO_ELIGIBLE_EXPIRATION_OR_RANGE':'Sin contrato apto en el rango y vencimiento',
                'RATE_LIMITED':'Esperando el intervalo solicitado por Schwab'}
    st.info('Una sola operación entre todas las compañías. La primera solicitud reserva la entrada; una compra confirmada, incluso parcial, excluye a las demás. No se repite automáticamente después de vender.')
    notice=st.session_state.pop('real_queue_notice',None)
    if notice:st.success(notice)
    if runtime is not None and runtime.binding==binding:
        try:plan=runtime.display_plan() if callable(getattr(type(runtime),'display_plan',None)) else runtime.queue.read(binding)
        except Exception:plan=None
        if plan:
            st.caption('Sesión: '+plan['session_open']+' → '+plan['session_close'])
            if plan.get('paused'):st.warning('Compras reales pausadas. Ninguna compañía de esta cola puede iniciar una compra nueva.')
            if plan.get('winning_symbol'):
                st.success('Primera compra confirmada: '+plan['winning_symbol']+'. Las demás compañías quedaron fuera de la entrada automática.')
            elif plan.get('first_entry_only') and plan.get('entry_owner'):
                owner=next((r['symbol'] for r in plan['rows'] if r['id']==plan['entry_owner']),'')
                st.caption('Entrada reservada para '+owner+'. Las demás esperan la confirmación de Schwab; no pueden comprar.')
            def row_state(row):
                if row['state']=='EXCLUDED_FIRST_ENTRY':return 'Fuera de entrada automática: ya se compró en otra compañía'
                if row['state']=='ARMED' and plan.get('entry_owner'):return 'En espera: entrada reservada'
                if row['state']=='ARMED':return 'Bajo el radar'
                return {'PAUSED':'Pausada','SUBMITTING':'Compra en proceso',
                    'ORDER_SENT':'Operación en seguimiento','REQUIRES_REVIEW':'Requiere revisión'}.get(row['state'],row['state'])
            def row_followup(row):
                if row['state']=='PAUSED':return 'Compras pausadas'
                if row['state']=='ORDER_SENT':return 'Confirmando ejecuciones y vigilando la operación'
                if row['state']=='SUBMITTING':return 'Preparando el envío de compra'
                if row['state']=='REQUIRES_REVIEW':return 'Conciliación pendiente; nuevas compras bloqueadas'
                if plan.get('entry_owner'):return 'Esperando confirmación de la primera compra'
                if isinstance(followup,dict) and followup:
                    return messages.get(followup.get(row['symbol']),'Esperando estrategia válida')
                return 'Esperando estrategia válida'
            visible=[r for r in plan['rows'] if r['state'] not in ('REMOVED','EXPIRED','COMPLETED','EXCLUDED_FIRST_ENTRY')]
            removable=[r for r in visible if r['state'] in ('ARMED','PAUSED') and
                not r.get('request_id') and not r.get('claim') and plan.get('entry_owner')!=r['id']]
            st.caption('Compañías en esta cola: '+str(len(visible)))
            _queue_controls(runtime,plan,ready,visible,removable)
            if visible:
                st.dataframe([{'Compañía':r['symbol'],'Contratos':r['quantity'],'Objetivo':_target(r['target']),
                    'Estado':row_state(r),'Seguimiento':row_followup(r),
                    'Último impedimento de entrada':last_blockers.get(r['symbol'],'Sin intento registrado')
                        if r['state'] in ('ARMED','PAUSED') else '—'}
                    for r in visible],hide_index=True,width='stretch')
            else:st.info('No hay compañías en espera de operar. Puedes activarlas desde «Preparar compañías».')
        else:st.info('No hay compañías activadas. Elige las compañías y pulsa «Activar preparación» en «Preparar compañías».')
    positions=[];history=[]
    # A single fresh journal read supplies both displays. Never reuse this
    # presentation snapshot for an activation, close command or authorization.
    if runtime is not None and callable(getattr(type(runtime),'display_positions',None)):
        try:positions,history=runtime.display_positions()
        except Exception:pass
    elif runtime is not None:
        try:positions=runtime.positions()
        except Exception:pass
        try:history=runtime.trade_history()
        except Exception:pass
    if runtime is not None and hasattr(runtime,'positions'):
        if isinstance(positions,list) and positions:
            st.subheader('Mis posiciones reales de la app')
            for position in positions:
                st.write(position['contract']+' · '+str(position['quantity'])+' contratos · Objetivo '+_target(position['target']))
                if position['target']=='STEP10':
                    step=position.get('step_profit') or {}
                    st.caption('Salida escalonada en trámite.' if step.get('triggered') else
                        'Nivel de salida activo: '+str(step['floor_pct'])+'% · Vigilado por la VPS.' if step.get('floor_pct') else
                        'Esperando superar el +5% con margen para activar la protección · Vigilado por la VPS.')
                if st.button('Cerrar esta posición en REAL',key='real_close_'+position['id'],
                        disabled=position.get('external_close_pending',False),width='stretch'):
                    try:
                        runtime.close_manually(position['id'])
                        st.success('Cierre solicitado al ejecutor. La posición se confirma cerrada cuando Schwab informa la ejecución.')
                    except Exception:st.error('No se pudo registrar el cierre. Revisa el estado de la cuenta y del ejecutor.')
    if runtime is not None and hasattr(runtime,'trade_history'):
        if isinstance(history,list) and history:
            st.subheader('Operaciones reales confirmadas por Schwab')
            st.dataframe([{'Contrato':r['contract'],'Compra confirmada':r['bought'],
                'Precio de entrada':r['entry_average'],'Hora de compra (UTC)':r['entered_at'],
                'Venta confirmada':r['sold'],'Estado':'Cerrada' if r['state']=='CLOSED' else 'Abierta',
                'Cierre manual conciliado':'Sí' if r['manual_close'] else 'No'} for r in history],
                hide_index=True,width='stretch')
    st.caption('Los avisos de estrategia siguen su propio radar. La confirmación de una operación real aparece en esta cola y en Schwab.')


def _select_symbols(values):st.session_state['real_prep_symbols']=list(values)


def _editor(service,binding):
    universe=watched_symbols();scope=binding or 'UNSELECTED'
    models=st.session_state.setdefault('real_prep_models',{})
    if binding is not None and scope not in models:
        try:saved=service.load(binding)
        except Exception:saved=None
        if saved:
            rows={r['symbol']:dict(r) for r in saved['rows'] if r['symbol'] in universe}
            models[scope]=dict(selected=list(rows),rows=rows,generation=0)
    model=models.setdefault(scope,dict(selected=[],rows={},generation=0))
    if st.session_state.get('real_prep_widget_scope')!=scope:
        st.session_state['real_prep_widget_scope']=scope
        st.session_state['real_prep_symbols']=list(model['selected'])
    st.subheader('Preparar compañías')
    st.caption('Selecciona una, varias o todas; aplica cantidad y objetivo. «Activar preparación» las deja bajo el radar para comprar automáticamente con dinero real al detectar una entrada válida.')
    st.button('Seleccionar todas',on_click=_select_symbols,args=(universe,),key='real_prep_all',width='stretch')
    if 'real_prep_symbols' not in st.session_state:st.session_state['real_prep_symbols']=list(model['selected'])
    selected=st.multiselect('Compañías',universe,key='real_prep_symbols')
    st.button('Quitar todas las compañías de esta preparación',on_click=_select_symbols,args=((),),
        key='real_prep_none',disabled=not selected,width='stretch')
    st.caption('Este botón limpia la preparación. Las compañías ya activadas se gestionan en «Cola real».')
    if list(selected)!=model['selected']:
        model['selected']=list(selected);model['generation']+=1
    for symbol in selected:model['rows'].setdefault(symbol,dict(symbol=symbol,quantity=1,target=None))
    qty_col,target_col=st.columns(2)
    qty=qty_col.number_input('Contratos para todas',min_value=1,step=1,key='real_prep_common_quantity')
    target=target_col.selectbox('Objetivo para todas',[None,*TARGETS],format_func=_target,key='real_prep_common_target')
    if st.button('Aplicar a todas las seleccionadas',key='real_prep_apply',disabled=not selected or target is None,width='stretch'):
        for symbol in selected:model['rows'][symbol]=dict(symbol=symbol,quantity=qty,target=target)
        model['generation']+=1
    if not selected:
        st.caption('Selecciona al menos una compañía.');return
    rows=[]
    for symbol in selected:
        row=model['rows'][symbol]
        try:price_range=optimal_option_premium(symbol)
        except ValueError:price_range=None
        rows.append({'Compañía':symbol,'Contratos':row['quantity'],'Objetivo':'Ganancia escalonada' if row['target']=='STEP10' else row['target'] or 'ELEGIR',
            'Rango Ask':f'{price_range[0]}–{price_range[1]}' if price_range else 'Sin rango definido'})
    edited=st.data_editor(rows,hide_index=True,width='stretch',num_rows='fixed',
        key='real_prep_editor_'+scope[:12]+'_'+str(model['generation']),disabled=['Compañía','Rango Ask'],
        column_config={'Contratos':st.column_config.NumberColumn(min_value=1,step=1,required=True),
            'Objetivo':st.column_config.SelectboxColumn(options=['ELEGIR',*['Ganancia escalonada' if t=='STEP10' else t for t in TARGETS]],required=True)})
    payload=[dict(symbol=r['Compañía'],quantity=r['Contratos'],target='STEP10' if r['Objetivo']=='Ganancia escalonada' else r['Objetivo'] if r['Objetivo']!='ELEGIR' else None) for r in edited]
    for row in payload:model['rows'][row['symbol']]=dict(row)
    st.caption('Stop del 20% y cierre manual. La primera compra confirmada deja a las demás compañías fuera de la entrada automática.')
    runtime=_runtime(binding)
    try:
        display_status=callable(getattr(type(runtime),'display_status',None))
        status=(runtime.display_status() if display_status else runtime.status()) if runtime is not None else {}
        ready=runtime is not None and (status.get('ready_to_arm') is True if display_status else runtime.can_arm())
    except Exception:status={};ready=False
    account_reauthorize=(status.get('account_authorization_state')=='REAUTHORIZE'
        or 'LIVE_ACCOUNT_REAUTHORIZE' in status.get('blockers',[]))
    if account_reauthorize:ready=False
    if any(r['target']=='STEP10' for r in payload):
        st.info('Ganancia escalonada: al superar el +5% con margen, activa un primer piso del +5%. '
            'Si retrocede a ese piso, solicita vender; si continúa, conserva los niveles 10% → 20% → 30%… '
            'El cierre al 10% sin continuación se mantiene. La VPS vigila y envía la venta al retroceso, '
            'sin una venta fija esperando en Schwab. Stop del 20%. El precio ejecutado puede variar respecto al nivel.')
        step_ready=(status.get('worker') or {}).get('step_profit_revision')==2
        if not step_ready:
            ready=False
            st.warning('Ganancia escalonada: esperando que el ejecutor confirme esta modalidad antes de activarla.')
    if not ready:
        codes=status.get('blockers',[])
        if binding is None:
            st.warning('Para activar, selecciona tu cuenta en «Cuenta».')
        elif account_reauthorize:
            st.warning('Tu cuenta ya está seleccionada. Falta renovar la autorización de JJTradeAI-Cuenta en Schwab. '
                'Abre «Reconectar con Schwab» arriba y autoriza JJTradeAI-Cuenta; no hace falta volver a seleccionar la cuenta.')
        elif 'LIVE_OPTION_DATA_REAUTHORIZE' in codes:
            st.warning('Tu cuenta ya está seleccionada. Falta renovar la autorización de JJTradeAI-Datos en Schwab para consultar opciones. No hace falta volver a seleccionar la cuenta.')
        elif 'LIVE_OPTION_DATA_AUTH_NOT_CURRENT' in codes:
            st.info('Tu cuenta ya está seleccionada. Esperando que el ejecutor compruebe la conexión de datos de opciones.')
        else:
            st.caption('La cuenta está seleccionada. Revisa el motivo pendiente en «Cola real»; todavía no se puede activar la preparación.')
    if st.button('Activar preparación',key='real_prep_activate',disabled=not ready,type='primary',width='stretch'):
        try:
            if _account()[2]!=binding:raise ValueError('ACCOUNT_SELECTION_REQUIRED')
            plan=runtime.queue.read(binding)
            if (plan and not plan.get('paused') and not plan.get('entry_consumed') and not plan.get('entry_owner')
                    and datetime.now(timezone.utc)<datetime.fromisoformat(plan['session_close'])
                    and any(r['state']=='ARMED' for r in plan['rows'])
                    and not any(r['state'] in ('SUBMITTING','ORDER_SENT','REQUIRES_REVIEW') for r in plan['rows'])):
                notice='Compañías activas esperando estrategia.'
                active={r['symbol']:(r['quantity'],r['target']) for r in plan['rows'] if r['state']=='ARMED'}
                if any(active.get(r['symbol'])!=(r['quantity'],r['target']) for r in payload):
                    notice+=' Se conserva la cola vigente; los cambios de esta preparación no se han aplicado.'
                st.session_state['real_queue_notice']=notice
                st.session_state['real_workspace_next_view']='Cola real'
                st.rerun()
            if plan and any(r['state'] not in ('PAUSED','EXPIRED','COMPLETED','EXCLUDED_FIRST_ENTRY','REMOVED') for r in plan['rows']):
                raise ValueError('LIVE_QUEUE_ALREADY_EXISTS')
            saved=service.save(binding,payload)
            runtime.arm(saved['rows'],repeat_new_signals=False,first_entry_only=True)
            st.session_state['real_queue_notice']='Compañías activas esperando estrategia.'
            st.session_state['real_workspace_next_view']='Cola real'
            st.rerun()
        except PreparationError as error:
            st.error('Elige una cantidad entera y un objetivo para cada compañía.' if str(error) in ('QUANTITY_REQUIRED','TARGET_REQUIRED') else 'Revisa la selección antes de guardar.')
        except Exception as error:
            st.error('Ya existe una cola en seguimiento. Usa sus controles antes de activar otra preparación.'
                if str(error)=='LIVE_QUEUE_ALREADY_EXISTS' else 'No se pudo confirmar la activación. Revisa la cuenta y «Cola real» antes de volver a intentarlo.')
