# Identificacion de ordenes propias y ventas manuales

Correccion19Nov2026: el listado de ordenes de Schwab puede terminar despues
de que otro hilo haya enviado y confirmado el objetivo de venta de la app.
Compararlo con el diario anterior a esa consulta podia clasificar la propia
venta como externa y cancelar innecesariamente el objetivo.

ExternalManualCloses relee el diario despues de la consulta. Antes de efectos
secundarios, RealOrderLedger.attribute_external_closes comprueba los IDs exactos
bajo el bloqueo del diario. Excluye ordenes conocidas y resuelve retenciones
incorrectas al confirmar su identidad propia. No infiere identidad por precio,
cantidad ni hora. Una retencion por venta manual real permanece vigente.

Si existe un envio propio con identidad pendiente, conserva una retencion de
seguridad sin anunciar venta manual ni cancelar otras ordenes propias. La
conciliacion vuelve a comprobarlo al recibir el ID. Nunca repite un POST
incierto ni libera reservas de ordenes posiblemente enviadas. La cancelacion
de ordenes propias requiere resolver antes todas las identidades pendientes.

Se mantienen la deteccion y conciliacion de cierres reales desde thinkorswim,
la cola consumida despues de la primera entrada, los objetivos elegidos y el
stop local20%. No agrega consultas ni esperas a la ruta de compra automatica.
No modifica reglas de estrategia ni simulacion.

Ocho regresiones nuevas cubren objetivo enviado durante GET, ACK posterior a
la lectura, ID pendiente, recuperacion de retencion falsa, mezcla con venta
manual y comprobacion atomica sin escritura innecesaria. La reproduccion con
el monitor anterior falla por el incidente;190pruebas dirigidas de13modulos
pasan con la correccion. Todas usan almacenes y broker sinteticos.

Revision de carga: worker.external_close_attribution_revision=2. Despliegue
soloREAL19Nov20:13ET, con diario sin exposicion/pendientes, cola pausada y
consumida y consulta de ordenes del broker sin activas. Configuracion, cola,
diario, procesos de mercado y tarea de interfaz preservados; sin enviar
compras, ventas, cancelaciones ni previews de prueba. Verificacion posterior
y limitaciones en CURRENT_CONTEXT; evidencia privada en
exports/trade_review/2026-11-19_slv_sequence/.
