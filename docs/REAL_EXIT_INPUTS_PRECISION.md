# Entradas y seguimiento de salidas - 9 diciembre 2026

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

No cambia Bollinger, contratos, filtros, porcentajes, STEP10 actual, STOP20 o
SIM. Pisos intermedios15/25 propuestos08Dic siguen sin implementar. Carga y
pruebas efectivas solo segun CURRENT_CONTEXT y el diario; no asumir carga por
existir este documento ni prometer precision absoluta de fills.
