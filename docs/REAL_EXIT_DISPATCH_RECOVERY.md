# Envio y recuperacion de salidas REAL

7 de diciembre de 2026. Se reduce el trabajo entre una salida activada y su
envio, y la espera tras un intento que vence localmente sin HTTP. Esto conserva
los objetivos, la ganancia escalonada, el stop20%, las cantidades y el cierre
manual. No cambia entradas, senales o simulacion.

Una venta propia recien preparada mantiene una autorizacion local solamente
durante su llamada actual al coordinador. Ese preflight comprueba identidad,
contrato, cantidad, precio, vigencia y modalidad del borrador sin otra lectura
del diario. La reserva y el claim SUBMITTING siguen siendo durables y atomicos.
Las DOS guardas de transporte siguen leyendo el diario actual, antes y despues
de OAuth/esperas. Una retencion por cierre manual posterior impide enviar.
La autorizacion local desaparece al terminar, fallar o reiniciar; objetivos
nativos conservan su ruta independiente de autorizacion.

Si una venta devuelve EXPIRED, sin broker_id ni fills, y exactamente las causas
ORDER_HTTP_NOT_ATTEMPTED/ORDER_REQUEST_NOT_CURRENT, puede obtener otra cotizacion
y preparar UNA recuperacion inmediata en el mismo ciclo. La recuperacion relee
esa prueba durable y el padre, y exige un timestamp de precio estrictamente
posterior. Repite sesion, apertura de posicion, retenciones externas, cantidad
restante, precio reciente, prioridad STOP, reserva, claim y ambas guardas.
No prolonga el timestamp del precio anterior ni los limites de frescura:
STEP10 sigue requiriendo menos de3s y el resto mantiene su regla existente.

La llamada termina como maximo tras dos intentos locales. Si el segundo tambien
vence, conserva el backoff de1s para ciclos posteriores. Un timeout/envio incierto,
rechazo del broker, falta de autorizacion, guarda denegada o prueba de recuperacion
de rechazo no habilitan esta recuperacion inmediata. Los rechazos conservan su
conciliacion existente; no se repite una orden que pudo llegar a Schwab.

El mismo registro acotado de fases que ya mide compras ahora mide tambien el
transporte de ventas: guardas, OAuth, rate wait y HTTP. Se guarda por el escritor
asincrono existente; no agrega SQL/red a la ruta de salida ni condiciona permisos.
Los huecos siguen siendo datos ausentes. La marca de carga del worker es
`exit_dispatch_recovery_revision=1`.

Las pruebas sinteticas comprueban vencimiento durante OAuth con un solo POST,
recuperacion acotada, precio nuevo/antiguo/futuro, cierre manual entre guardas,
resto tras un fill, prioridad del stop y expiracion al finalizar la sesion.
Los resultados, carga y mediciones reales se registran en CURRENT_CONTEXT y el
diario. No se atribuye una latencia futura ni se garantiza un precio de ejecucion
por pasar fixtures. La evidencia de operaciones se conserva en la carpeta privada.

Carga comprobada7Dic2026 19:37ET:193pruebas correctas, recarga plana solo del
host REAL y revision1 presente en su estado nuevo. Cuenta/Datos y monitores
verificados; diario/cola, interfaz, radar/collector, supervisor de autorizaciones
y tarea conservados. Sin operaciones ni mensajes de prueba. Falta una salida
real posterior para medir el tiempo efectivo con esta version.
