# Preparacion y envio de entradas REAL

1 de diciembre de 2026. Se reduce trabajo local entre la estrategia completa y
el envio de la compra. Esto no modifica el momento en que la estrategia cumple
sus condiciones ni atribuye toda la latencia historica a un solo componente.

`RealExecutionService.commit_guard` usa una sola lectura cifrada y bloqueada del
diario para comparar la solicitud y detectar retenciones de cierre externo en
esa comprobacion. La puerta de transporte vuelve a llamar al guard despues de
OAuth y de cualquier espera del limitador: no reutiliza la lectura previa ni
su permiso. Cambios de solicitud o retenciones posteriores siguen bloqueando.
Las comprobaciones de precio, fondos, preview, senal, cuenta y vencimiento
permanecen, y la transicion durable SUBMITTING precede cualquier POST.

`RealAutomaticQueue.read_current` devuelve una copia actual del plan sin copiar
su historial de planes anteriores. Descifra y valida el documento en cada
llamada bajo el mismo bloqueo. El historial se conserva integro en disco y en
`read`; tampoco cambia filas, relojes, señales usadas o consumo de primera
entrada. El claim final sigue releyendo la cola y rechaza pausas o retiradas
ocurridas durante la preparacion. No crea una cache de autorizacion.

`EntryLatency` registra en memoria, de forma acotada, preparacion, claim de cola,
admision, claim del diario, autorizacion, espera de frecuencia, guardas de
transporte y HTTP. Distingue el estado local SUBMITTING del inicio efectivo de
la llamada HTTP. Las fases de preparacion se vinculan con la solicitud; sus
tiempos y errores saneados se publican mediante el heartbeat cifrado existente.
No anade SQL, archivos, red ni avisos en el camino de entrada. Fallar al guardar
la metrica no autoriza ni impide una orden, ni repite un POST incierto.
Revision2: el registro, vinculacion y copia usan adquisicion NO bloqueante;
si el mutex informativo esta ocupado, se omite esa muestra. No espera al
heartbeat para medir, ni espera a medir para comprar. Pruebas con el mutex
retenido fuerzan tanto un envio valido como un rechazo real, sin esperar a
liberarlo. Los controles autoritativos mantienen sus bloqueos normales.

Revision2 de guardas (2 de diciembre): la comprobacion de retenciones externas
de una compra se hace dentro de `ledger.prepare`, bajo el mismo bloqueo que
crea la reserva durable. Elimina una lectura completa previa y detecta tambien
retenciones llegadas durante la cotizacion. Las dos guardas posteriores al
claim siguen leyendo documentos nuevos, incluida la guarda posterior a OAuth.

Las ventas usan una sola lectura por guarda para solicitud, posicion padre,
recuperacion de rechazo y objetivo nativo. No reutilizan ese documento entre
guardas; un cierre manual o stop posterior sigue bloqueando el envio contrario.
El presupuesto autoritativo mantiene su lectura bloqueada del diario, pero
libera el mutex de admision durante ese I/O. Al terminar vuelve a comprobar
cuenta, saldo vigente, reservas e incertidumbres; no crea permisos ni cache.
Esto evita que otra consulta de presupuesto retenga las comprobaciones de
una compra ya preparada mientras espera disco/DPAPI.

Marcas de carga en el estado del worker: `entry_guard_snapshot_revision=2`,
`entry_queue_current_revision=1`, `entry_dispatch_latency_revision=2`.
Pruebas ejecutadas, mediciones y carga efectiva: CURRENT_CONTEXT y diario.
El coste local medido no es una medicion nueva de senal a fill en produccion.
Los parametros de estrategia, contratos, una primera compra, objetivos,
stop20 y ganancia escalonada se mantienen.
