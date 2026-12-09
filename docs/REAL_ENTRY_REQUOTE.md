# Recuperacion limitada de compra no ejecutada

Revision2,02Dic2026: tambien admite EXPIRED local SINbroker_id/fills, con prueba
durable exacta LOCAL_REQUEST_NOT_DISPATCHED u ORDER_HTTP_NOT_ATTEMPTED. Una fila
solo PREPARED se abandona atomicamente primero; error generico/sin recibo no
prueban ausenciaHTTP. Conserva reserva de primera compania, mismo evento,
contrato/cantidad/objetivo y UNA recuperacion dentro30s originales con nueva
cotizacion/preview/fondos. Primer fallo no enviado no pierde la senal mientras
puede validarse otra vez. Cambia la exclusion anterior de EXPIRED locales solo
para esta prueba exacta; expiracion broker, fills, incertidumbre o segundo
intento fallido siguen sin permiso. No reanima historico sin entry_signal.
Detalle REAL_ENTRY_ACTIVE_PREFLIGHT.md; carga/pruebas solo CURRENT/diario.

02Dic2026: usuario pide resolver compras recibidas por Schwab que quedan sin
ejecutar mientras la estrategia sigue vigente. La implementacion usa otra
orden identificada y enlazada, solo despues de CANCELED confirmado por GET
sin ningun fill. No reenvia un POST de resultado incierto ni usa MARKET.

La primera compra conserva su camino inmediato, sin temporizador nuevo.
Un hilo auxiliar consulta el contrato pendiente desde2s despues de su creacion,
como maximo tres consultas separadas por2s. No toma el bloqueo del observador
de ordenes ni de entradas/salidas. Si ve un Ask actual mayor que el limite,
solicita al observador cancelar; este vuelve a leer la orden y comprueba
ausencia de fills antes de actuar. Un fallo de consulta conserva el limite y
su vencimiento previo. No cambia Retry-After ni los limitadores existentes.

El radar conserva la reserva de esa compania hasta resolver el intento. Solo
el modo primera entrada, activo y sin consumo, admite una unica recuperacion
para el mismo evento. Prepara de nuevo el MISMO contrato/cantidad/objetivo y
fecha con la cotizacion actual y nueva previsualizacion. Seleccion sigue rango,
ITM/primeros5OTM, calendario, spread, saldo liquidado y comisiones. Filtrar el
contrato despues de evaluar la escalera completa evita promover otro strike a
primer OTM artificialmente. Un aviso/rechazo de preview no se elude.
La recuperacion anade una sola preview del contrato exacto a la preparacion
original, que conserva su presupuesto previo de hasta dos; no busca otra fecha.

Se conserva first_signal_at: el presupuesto original30s no se renueva. Pausa,
retractacion, expiracion, cuenta/datos no actuales o ausencia de contrato valido
impiden la nueva compra. Fills parciales, CANCEL_UNCERTAIN, PENDING_CANCEL,
rechazos y expiraciones locales no acreditan cancelacion cero-fill. El diario
enlaza entry_retry_of y entry_requote_request en una escritura atomica; comprueba
prueba de cancelacion y cantidades al preparar, reclamar y en los dos guards de
transporte. Una ejecucion tardia de la primera orden impide el segundo envio.
La clave del evento se mantiene para validacion de senal; el intento nuevo tiene
una identidad distinta y unica, y no permite un tercero. Al primer fill siguen
excluyendose las demas companias. Stop20 y ganancia elegida conservan su politica.

Campos nuevos de diario son privados. Entradas historicas sin first_signal_at
persistido no adquieren permiso de recuperacion. SIM y servicios genericos
mantienen opt-in desactivado; el host REAL selecciona el modo explicito y publica
revision/activacion en heartbeat. Estado realmente cargado y pruebas efectuadas
solo CURRENT_CONTEXT/registro diario; este documento no demuestra despliegue.

Una orden limite puede seguir sin obtener contraparte. Esta mejora corrige el
abandono inmediato del evento tras un cero-fill confirmado, no acredita que
una operacion historica contrafactual hubiese ganado. El BBO historico ausente
no puede reconstruirse inventando precios. Consultas nuevas quedan registradas
por el escritor asincrono de evidencia existente.
