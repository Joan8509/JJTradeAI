# Entradas y seguimiento de salidas - 9 diciembre 2026

## Ajuste de agenda y lectura de radar - 14 diciembre

El monitor de posiciones selecciona qué revisar a partir de la publicación
atómica actual del diario, sin tomar el mutex del escritor. Esta lectura solo
agenda trabajo. Cada revisión de salida sigue leyendo el diario con bloqueo y
obtiene de esa misma lectura la compra padre actual: retenciones manuales,
disparadores persistidos y plan no se toman de la selección anterior. Las dos
guardas de transporte continúan leyendo su propia instantánea nueva.

Así un histórico cerrado no ocupa el bloqueo de escritura en cada ciclo y una
posición activa evita una lectura con bloqueo redundante antes de la revisión.
Las reservas, cantidades y la persistencia del stop/ratchet conservan sus
transacciones originales. Una compra padre ausente no permite vender.
Marca exit_scheduling_publication_revision1.

La preparación de calendarios usa igualmente la publicación actual de cola
solo para agenda, sin bloquear la reclamación de entrada ni copiar el historial.
No conserva un resultado anterior si la lectura falla. Pausa, consumo, compañías
y sesión se leen en cada ciclo; la preparación sigue sin conceder órdenes o
previews. La revisión de preparación pasa a4; ventana previa30min sin cambios.

La cola conserva en memoria una prueba limitada cuando una preparacion devuelve
RealEntryNotDispatched, el diario actual no tiene esa solicitud y falla despues
el guardado de la liberacion de la reserva. En el siguiente ciclo vuelve a leer
el diario y solo puede liberar la misma fila/plan/claim todavia sin solicitud,
sin recuperacion pendiente, sin consumo y sin otro propietario. Conserva la
senal como usada y los relojes originales; respeta pausa y fin de sesion. Esto
libera la cola para futuras oportunidades, sin enviar de nuevo el pulso fallido.

La prueba esta ligada al mismo objeto ejecutor y no sobrevive a un reinicio.
Un timeout generico, una solicitud que aparezca despues o un cambio de claim
no permiten esa liberacion automatica. Un fallo de almacenamiento conserva la
prueba para el siguiente ciclo, sin HTTP ni otro intento de entrada desde la
limpieza. No se recuperan reservas historicas solo por su antiguedad. Marca
entry_unsent_cleanup_revision1. Sin prueba pendiente no hay lectura adicional.

Las mediciones opcionales entry_dispatch_handoff y prepared_claim_take separan
el paso local de la preparacion al envio y el consumo de la prueba durable de
compra o venta. Se registran en memoria sin esperar mutex y se archivan fuera
de los hilos de entrada/salida. No implican que una demora historica haya sido
explicada o eliminada, ni sustituyen las dos guardas actuales de transporte.

El lector asincrono de pistas de entrada conserva una conexion SQLite RO propia
de su hilo, en lugar de reabrir la base y su WAL cada vez que agenda entradas.
Cada llamada comprueba la identidad del archivo y hace BEGIN/rollback nuevos:
no conserva un resultado negativo, ni una transaccion, ni una autorizacion.
Mantiene presupuesto50ms y espera maxima10ms en el llamador; cualquier demora
o fallo devuelve el control a las comprobaciones autoritativas existentes.
BUSY/LOCKED/INTERRUPT conservan solo la conexion ya revertida; otros errores
la cierran. Cambiar archivo o consulta nunca permite reutilizar una pista vieja.
Marca entry_signal_hints_revision3.

El worker consume el aviso pendiente al comenzar la comprobacion, antes de
leer el estado. Los avisos nuevos que lleguen durante esa comprobacion quedan
pendientes para la siguiente, sin esperar al intervalo periodico; se evita
repetir un ciclo por un aviso que la lectura actual ya atendio. Los eventos
nativos auto-reset conservan su consumo en wait. Marca wakeup_handoff_revision2.
No cambia intervalos, consultas HTTP, geometria, ventanas originales, controles
de envio, cantidades, precios, stop20 o ganancia escalonada. No atribuir una
demora historica a esta ruta sin evidencia. Pruebas/carga soloCURRENT/diario.

El lector de la cola para agendar usa la publicacion cifrada atomica actual,
sin esperar al mutex de escritura ni copiar el historial. Siempre comprueba
SID/bytes actuales, sin TTL ni fallback. Esta lectura solo decide que evaluar;
reclamar una compania vuelve a bloquear y validar cola, pausa, retirada, sesion,
primera entrada y senal. La cola opta por la misma reutilizacion de descifrado
por bytes/SID exactos del diario. Credenciales y OAuth siguen excluidos.

Una recuperacion ya permitida tras cancelacion confirmada sin fills o prueba
durable de noHTTP no gasta su unica preparacion/preview si la senal aun no esta
vigente. Conserva la reserva de esa compania mientras espera, como el resto
del protocolo de recuperacion. Cada ciclo vuelve a comprobar la senal y los
30s ORIGINALES; no renueva reloj, contrato, saldo, precio o permiso. Al expirar
se libera por la misma evidencia terminal. No cambia tratamiento de envios
inciertos, rechazos, fills parciales ni el maximo de una recuperacion.

La validacion de transporte mantiene dos lecturas nuevas antes y despues de
OAuth/esperas. Si devuelve false, conserva causa saneada de ese hilo y esa
solicitud: cambio de fila, retencion, disponibilidad, senal o preview. El codigo
general del transporte y su prueba noHTTP permanecen; guard_failure en diario
y causa de la fase en traza dan detalle sin respuestas/secretos ni otro I/O.
Esto no reconstruye la subcausa de una solicitud historica que no la guardo.

La fabrica REAL consulta precios de exposicion confirmada en un rol separado
de la logica de salida y del calendario. Antes de consultar lee el diario:
no cotiza una mera orden aceptada sin fills ni una posicion ya cerrada o con
retencion manual. Un resultado nunca autoriza una venta; el ejecutor vuelve
a validar identidad, timestamp real, propiedad, cantidad libre y retenciones.
Mantiene3s para STEP y30s para otros planes; no restampa ni permite usar una
quote vencida porque exista en memoria. La preparacion inicial sin precio tiene
una espera informativa maxima3s; un fallo real o una ausencia mas larga queda
visible. Cotizaciones nuevas despiertan al monitor de salida.

El calendario oficial se consulta en otro rol, con la lectura SQL acotada
existente. Su muestra de fechas debe tener menos de3s desde INICIO de consulta;
lecturas lentas o errores borran el exito previo. El hilo de salida no espera
SQL ni mutex del lector. Siempre verifica su hora actual contra inicio y fin;
la muestra no extiende una sesion ni concede permiso de trading. Si no hay
muestra vigente, conserva bloqueo y explicacion mientras precios siguen en
su propio rol. Plazos nominales no acotan I/O del sistema operativo o red.

La comprobacion nativa posterior detecto intermitencia al reabrir la base de
mercado en cada consulta. El lector REAL mantiene una conexion RO propia del
hilo y comprueba la identidad del archivo; cada consulta usa BEGIN/rollback
nuevos, con el mismo presupuesto SQL de50ms. No conserva resultados ni una
transaccion entre llamadas. BUSY/LOCKED/INTERRUPT invalidan la muestra y se
reintentan en el siguiente ciclo con la conexion ya revertida; otros errores
la cierran. Cierre del worker libera la conexion desde su hilo. Marca adicional
exit_calendar_reader_revision1. Validacion y carga finales segun contexto.

La observacion posterior detecto que el lector de salud de mercado tambien
cerraba su conexion tras cada interrupcion SQLite. CollectorHealth revision4
conserva la conexion RO ya revertida para BUSY/LOCKED/INTERRUPT, manteniendo
los dos hilos fijos y sus conexiones independientes. El fallo no publica un
nuevo resultado ni renueva la muestra anterior: la disponibilidad sigue
exigiendo heartbeat real y muestra de menos de3s. Errores distintos cierran
la conexion; cambios de archivo y desconexiones siguen invalidando salud.

La comprobacion de cierres externos usa la instantanea autoritativa que el
ejecutor ya acaba de leer, evitando otra lectura redundante. Cada guarda de
transporte tiene su propia instantanea nueva. Se mantienen checks contra
ventas manuales concurrentes, cantidades, reservas atomicas y envio incierto.
El callback de fill durable alcanza tambien al servicio cuando esta envuelto
por CommandExecution en produccion; no queda asignado solo al wrapper.

Fases queue_scan/exit_calendar/exit_admission/position_quote y maximos completan
la traza asincrona existente, sin SQL o HTTP de diagnostico en trading. No se
infiere una causa historica exacta por demostrar una ruta lenta en pruebas.
Marcas: entry_schedule_publication_revision1, entry_requote_revision3,
exit_inputs_revision1; nuevos roles position_quotes y exit_calendar.

La integracion de lectores no cambia Bollinger, contratos, filtros, STOP20 o
SIM. Actualizacion16Dic: la politica escalonada vigente es revision5 y sustituye
la propuesta pendiente del08Dic; +10 protege5, +15 protege10, +20 protege15 y
asi cada5 puntos. La definicion completa esta en REAL_STEP_PROFIT.md. Carga y
pruebas efectivas solo segun CURRENT_CONTEXT y el diario; no asumir carga por
existir este documento ni prometer precision absoluta de fills.
