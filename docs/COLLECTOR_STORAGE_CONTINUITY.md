# Continuidad de barras y estado del receptor

El25Nov la comprobacion de una recarga detecto que guardar barras oficiales
terminaba todo el receptor ante SQLITE_BUSY(5). El estado de cuenta y los
monitores del ejecutor seguian vigentes y podian mostrar disponibilidad aunque
el receptor estuviera detenido. La evidencia y las operaciones privadas estan
en exports/trade_review/2026-11-25_missed_cases/; no equivaler ese fallo a una
perdida de autorizacion Schwab ni presentar una comprobacion previa como actual.

bollinger_tick_stream conserva el mismo lote durante BUSY/LOCKED y vuelve a
intentar solo su transaccion idempotente, en el hilo de almacenamiento ya
existente. La conexion del receptor y la evaluacion no esperan ese retry.
Las referencias afectadas siguen pendientes; bars_committed solo se publica
despues del commit real. No se sustituyen referencias, no se descartan precios
ni se publica una senal de un precio viejo. El buffer de observaciones conserva
los relojes originales cuando las referencias vuelven a estar disponibles.
Colas/buffer conservan limites; otros errores siguen fatales. En parada no se
reconocen lotes no confirmados. El diagnostico expone reintentos/tiempo ocupado
y el recibo de carga bar_storage_busy_retry_revision1.

real_collector_health lee una fila publica de estado en un hilo propio, sin
credenciales, HTTP, WebSocket ni ordenes. EstadoCONECTADO, feediex, heartbeat y
muestra de observacion <=3s son necesarios para informar current=True. Datos
futuros, muestra antigua, fallo desconocido de lectura o estado distinto dejan
current=False. SQLBUSY/LOCKED/INTERRUPT conservan solo la observacion previa,
sin actualizar su hora ni ampliar el limite3s. El lectorrevision2 reutiliza la
conexion del propio hilo y hace BEGIN/consulta/rollback nuevos en cada lectura;
no reutiliza resultados ni mantiene una fotografiaWAL entre consultas.
No hay consulta SQL en el hilo que publica el estado REAL. El host agrega
LIVE_COLLECTOR_NOT_CURRENT y ready_to_arm=False si falta salud vigente.
real_readiness muestra una razon comprensible y conserva las selecciones.
No es un permiso adicional para comprar: la entrada sigue verificando precio,
geometria, reloj, cuenta, contrato y preview con sus fuentes autoritativas.
La vigilancia de posiciones y salidas continua independiente del feed de acciones.

La revision posterior tambien redujo lecturas repetidas del diario REAL: las
compras historicas terminales, completamente vendidas, sin hijos activos ni
retencion manual se descartan desde un unico snapshot de la vuelta. Las
posiciones abiertas/parciales o ambiguas conservan la relectura y el camino de
salida original. No hay cache de posiciones vivas ni cambio de objetivos/STOP.
La ultima observacion fue59/60completa; una muestra no cumplio todo criterio,
aunque registraba fuente/monitores sanos ysinblockers. No dar estabilidad
absoluta ni atribuir su causa exacta sin los campos que faltan. CURRENT_CONTEXT
y los artefactos privados conservan resultados anteriores yultima lectura.

Pruebas especificas fuerzan BUSY y BUSY_SNAPSHOT, commit efectivo con un unico
ack, parada sin ack, corrupcion fatal, heartbeat/muestra antiguos, futuro, feed
incorrecto y fallos de lectura. La regresion del host obliga a informar bloqueo
con cuenta autorizada y monitores sanos si el receptor esta detenido.
Carga y validacion final soloCURRENT_CONTEXT; no prometer latencia cero ni
equivalencia IEX/NasdaqBasic a partir de pruebas aisladas.

Los arranques normales incluyen copia/verificacion obligatoria y pueden ser
largos en esta VPS. Conservar esa comprobacion, evitar reinicios repetidos y
preferir recargas fuera de sesion cuando la reparacion lo permita. Confirmar
PID/recibo/hash, heartbeat y recepcion despues; un procesoSTARTING o un backup
terminado no demuestra conexion. No quitar solicitudes de parada ajenas ni
reactivar oportunidades anteriores para compensar una interrupcion.
