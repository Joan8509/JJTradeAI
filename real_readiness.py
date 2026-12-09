"""Pure display model. Never grants permission or changes orders or queues."""
from datetime import datetime,timezone
from decimal import Decimal,InvalidOperation

REASONS={
 'LIVE_POSITION_QUOTES_UNAVAILABLE':('La consulta de precios de la posicion requiere revision.','Revisa la conexion de datos y las posiciones en Schwab.'),
 'LIVE_EXIT_CALENDAR_NOT_CURRENT':('El calendario de salidas no esta actualizado.','La VPS vuelve a comprobarlo; revisa el servicio si persiste.'),
 'LIVE_COLLECTOR_NOT_CURRENT':('El receptor de precios no está actualizado.','Las compras esperan a que se recupere la conexión de mercado; tu selección se conserva.'),
 'LIVE_HOST_NOT_CURRENT':('El ejecutor no ha publicado un estado reciente.','Espera la comprobación de la VPS; si persiste, revisa el servicio.'),
 'LIVE_OPTION_DATA_REAUTHORIZE':('Falta autorizar JJTradeAI-Datos.','Usa «Reconectar con Schwab» → JJTradeAI-Datos.'),
 'LIVE_ACCOUNT_REAUTHORIZE':('Falta autorizar JJTradeAI-Cuenta.','Usa «Reconectar con Schwab» → JJTradeAI-Cuenta.'),
 'LIVE_OPTION_DATA_AUTH_NOT_CURRENT':('Se está comprobando la conexión de datos.','La app vuelve a comprobarla automáticamente.'),
 'LIVE_EXPLICIT_ACCOUNT_SELECTION_REQUIRED':('Falta seleccionar tu cuenta.','Ve a «Cuenta», consulta la conexión y selecciona tu cuenta.'),
 'LIVE_ACCOUNT_NOT_CURRENT':('La lectura de cuenta aún no está vigente.','Espera la actualización automática o consulta «Cuenta».'),
 'LIVE_ACCOUNT_REFRESH_UNAVAILABLE':('No se pudo actualizar la cuenta.','La app volverá a consultar; revisa «Cuenta» si persiste.'),
 'LIVE_ENTRY_MONITOR_NOT_CURRENT':('El monitor de entradas no está actualizado.','La app lo comprueba automáticamente; si persiste, requiere revisión técnica.'),
 'LIVE_EXIT_MONITOR_NOT_CURRENT':('El monitor de salidas no está actualizado.','Revisa las posiciones en Schwab; requiere revisión técnica si persiste.'),
 'LIVE_ORDER_MONITOR_NOT_CURRENT':('Falta confirmar el estado de las órdenes.','Espera la conciliación; no repitas una compra pendiente.'),
 'LIVE_EXTERNAL_CLOSE_MONITOR_NOT_CURRENT':('La comprobación de ventas manuales está pendiente.','Espera la conciliación con Schwab.'),
 'LIVE_PREVIEW_PROTOCOL_NOT_VERIFIED':('Falta verificar la previsualización de Schwab.','Espera la comprobación automática; revisa la conexión si persiste.'),
 'LIVE_SETTLED_CASH_UNPROVEN':('Schwab no informó efectivo liquidado verificable.','Consulta «Cuenta» y comprueba la disponibilidad en Schwab.'),
 'LIVE_CASH_UNAVAILABLE':('No se pudo verificar el efectivo disponible.','Consulta «Cuenta» antes de activar compras.'),
 'LIVE_ACCOUNT_CLOSING_ONLY':('Schwab permite cerrar posiciones, pero restringe nuevas compras.','Revisa la restricción directamente en Schwab.'),
 'LIVE_EXTERNAL_WORKING_ORDER':('Hay una orden externa pendiente en Schwab.','Revisa esa orden; la app no la cancela automáticamente.'),
 'LIVE_ORDER_REQUIRES_RECONCILIATION':('Hay una orden con resultado pendiente de confirmar.','Revisa «Operaciones y resultados» y las órdenes de Schwab.'),
 'LIVE_EXTERNAL_CLOSE_REQUIRES_RECONCILIATION':('Hay un cierre manual pendiente de conciliar.','Espera la conciliación y revisa las órdenes en Schwab.'),
 'LIVE_DEPLOYMENT_VALIDATION_IN_PROGRESS':('Se está verificando una actualización.','Espera a que termine la comprobación; la selección se conserva.'),
 'LIVE_HOST_REQUIRES_REVIEW':('El ejecutor requiere revisión técnica.','Revisa el servicio de la VPS antes de activar nuevas compras.'),
 'LIVE_HOST_ACCOUNT_RESTART_REQUIRED':('El ejecutor conserva otra selección de cuenta.','Revisa las operaciones pendientes antes de cambiar la cuenta; requiere revisión técnica.'),
 'LIVE_ACCOUNT_MISMATCH':('La cuenta recibida no coincide con la seleccionada.','Consulta la selección en «Cuenta»; las compras quedan detenidas.'),
 'LIVE_CASH_ACCOUNT_REQUIRED':('La cuenta no cumple el tipo CASH configurado para operar.','Revisa la cuenta seleccionada; no cambies sus controles para forzar una compra.'),
 'LIVE_ORDERS_UNAVAILABLE':('No se pudo verificar la lista de órdenes de Schwab.','Espera la consulta automática y revisa las órdenes pendientes en Schwab.'),
}


def readiness(status,plan=None,*,now=None):
    now=now or datetime.now(timezone.utc)
    def result(state,text,action='',details=()):
        return dict(state=state,text=text,action=action,details=list(details))
    if not status:return result('WAITING','Estado del ejecutor pendiente de comprobar.','La app comprueba el estado automáticamente; todavía no confirma nuevas compras.')
    codes=list(status.get('blockers') or [])
    if (status.get('collector_health') or {}).get('current') is False and 'LIVE_COLLECTOR_NOT_CURRENT' not in codes:
        codes.append('LIVE_COLLECTOR_NOT_CURRENT')
    for field,code in (('entries_current','LIVE_ENTRY_MONITOR_NOT_CURRENT'),('exits_current','LIVE_EXIT_MONITOR_NOT_CURRENT'),('orders_current','LIVE_ORDER_MONITOR_NOT_CURRENT'),('external_closes_current','LIVE_EXTERNAL_CLOSE_MONITOR_NOT_CURRENT')):
        if (status.get('worker') or {}).get(field) is False and code not in codes:codes.append(code)
    if codes:
        details=[REASONS.get(code,('Hay una comprobación operativa pendiente.','Revisa «Cola real» y la conexión; no se omite el control.')) for code in dict.fromkeys(codes)]
        return result('BLOCKED','Nuevas compras detenidas: '+details[0][0],details[0][1],details)
    if status.get('ready_to_arm') is not True:
        return result('WAITING','Comprobación operativa incompleta.','Revisa «Cola real»; aún no se confirma disponibilidad para nuevas compras.')
    if plan is False:return result('WAITING','Ejecutor conectado; falta comprobar tu cola.','Vuelve a abrir «Cola real».')
    if plan is None:return result('PREPARE','Ejecutor conectado. No hay una cola activada.','Selecciona tus compañías en «Preparar compañías» y pulsa «Activar preparación».')
    if not isinstance(plan,dict) or not isinstance(plan.get('rows'),list) or not all(isinstance(row,dict) for row in plan['rows']):
        return result('WAITING','No se pudo comprobar el contenido de tu cola.','Revisa «Cola real» antes de activar nuevas compras.')
    if plan.get('entry_consumed'):return result('CONSUMED','La primera compra de esta cola ya fue confirmada.','Las demás compañías quedan fuera; consulta «Operaciones y resultados».')
    if plan.get('entry_owner') or any(r.get('state') in ('SUBMITTING','ORDER_SENT','REQUIRES_REVIEW') for r in plan.get('rows',[])):
        return result('IN_PROGRESS','Hay una operación en preparación o seguimiento.','Consulta «Cola real» y «Operaciones y resultados». Las demás compañías no pueden iniciar otra compra.')
    try:
        opening=datetime.fromisoformat(plan['session_open']);closing=datetime.fromisoformat(plan['session_close'])
        if opening>=closing:raise ValueError('Invalid session')
        if now>=closing:return result('FINISHED','La sesión de esta cola terminó.','Activa una preparación para la próxima sesión.')
    except (KeyError,ValueError,TypeError):return result('WAITING','No se pudo comprobar la sesión de tu cola.','Revisa «Preparar compañías» y «Cola real».')
    if plan.get('paused'):return result('PAUSED','Las compras están pausadas.','Pulsa «Activar» en «Cola real» cuando quieras reanudarlas. Las salidas siguen en seguimiento.')
    count=sum(r.get('state')=='ARMED' for r in plan.get('rows',[]))
    if not count:return result('PREPARE','No hay compañías esperando una entrada.','Activa tu selección desde «Preparar compañías».')
    try:
        if Decimal((status.get('budget') or {})['available'])<=0:
            return result('FUNDS','No hay efectivo liquidado disponible para una compra.','Consulta «Con mi saldo» y «Cuenta». La conexión está autorizada, pero el contrato debe caber en tu saldo.')
    except (KeyError,TypeError,InvalidOperation):pass
    if now<opening:return result('ARMED',f'{count} compañías activas, esperando la apertura.','La entrada automática exige una nueva estrategia válida y un contrato apto.')
    return result('ARMED',f'{count} compañías activas, esperando estrategia.','La app evaluará la compra automática al detectar una señal válida, con tus cantidades y objetivo.')
