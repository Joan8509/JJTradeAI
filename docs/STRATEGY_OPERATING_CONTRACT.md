# Reglas estables de JJTrade AI

16Dic2026 noche: mejora autorizada de continuidad de entrada. Tras el claim
de cola, la fuente capturada durante preparacion puede sustituirse SOLO por
otra lectura autoritativa calificada de la MISMA identidad, primer reloj y
fin de sesion. Timestamp no retrocede; debe conservar frescura3s y ventana
original30s/draft. Reutiliza el chequeo existente sin HTTP de mercado, nuevo
preview ni renovacion del plazo; guardas antes/despues de OAuth siguen actuales.
La vigilancia asincrona de BUY pendiente usa lector exacto propio: no el de
salidas, que deliberadamente solo publica posiciones con fills. Mantiene
limites de frecuencia y recuperacion unica tras cancelacion confirmada sin
fills; parcial, incierto o pausa no habilitan duplicados. No cambia BBV,
exenciones09:30/09:45, contratos/fondos/preview, STEP5 ni STOP20. Marcas
entry_source_refresh_revision1/pending_entry_quote_reader_revision1. Pruebas
y carga efectiva exclusivamente CURRENT_CONTEXT/diario.

16Dic2026: usuario autoriza STEP revision5: +10 protege +5, +15 protege +10,
+20 protege +15, +25 protege +20 y asi sucesivamente cada5 puntos. Sustituye
la escalera superior anterior; conservar armado inicial estrictamente >2.5
con piso0 bruto, sin cambiarlo por un piso2.5. Pisos guardados nunca bajan;
sin retroarmado por picos anteriores, sin migrar con quotes viejas/duplicadas.
Incremento valido congela redondeo al alza; no inventar tick ausente. Salida
exige retroceso real y Bid al piso o inferior. STOP20 y controles intactos.
Verificacion de carga efectiva exclusivamente en CURRENT_CONTEXT/diario.

15Dic2026: usuario autoriza STEP revision4: solo cambia el armado inicial
de equilibrio bruto a Bid estrictamente superior a coste*1.025 (antes1.05).
Piso0 es precio de compra, antes de comisiones, no garantia de fill o neto0.
Alcanzar10 sigue armando5; escalera superior, STOP20 y controles intactos.
No retroarmar desde pico antiguo; no bajar pisos persistidos; timestamps
viejos/duplicados no arman ni disparan. Carga efectiva solo CURRENT/diario.

15Dic2026: cuando no existe minuto final exacto, el cierre anterior inmediato
solo puede proceder de un periodo completo consultado al mismo proveedor/feed
por ReferenceRecovery. El recibo durable debe concordar con el ultimo minuto
y cierre canonicos ACTUALES del mismo simbolo/periodo; dato posterior o cambio
de cierre invalida la prueba. No sintetiza minutos ni completa periodos vacios.
Los veinte periodos, apertura real, scope, geometria, relojes originales3s/30s,
deduplicacion y controles de orden permanecen. Sin HTTP inline ni senales desde
recuperacion; solo el hilo ordenado con nuevo precio vigente evalua entradas.
ReferenceReader/recovery revision3; prueba closed_period_reference_revision1.
Carga efectiva y comprobaciones exclusivamente en CURRENT_CONTEXT/diario.

15Dic2026: proyeccion de filas del diario en requests() conserva el mismo
bloqueo de escritor y comprueba SID/ciphertext completo ACTUAL en cada lectura.
Solo copia todas las solicitudes propias, incluidas retenciones, reservas y
estados inciertos; valida purpose/requests/events y conserva historial intacto.
No copiar eventos archivados ni otras cuentas no permite omitir una orden de
la cuenta seleccionada. load() completo sigue aislado; sin TTL, mtime o fallback
a resultados anteriores. Las dos guardas antes/despues OAuth, 3s/30s, fondos,
preview, STOP20/STEP3 y BBV quedan vigentes. Marca de ejecutor
journal_request_projection_revision1; pruebas y carga solo CURRENT/diario.

14Dic2026: autorizacion actual STEP revision3 sustituye SOLO los primeros
pisos de revision2: Bid estrictamente >coste*1.05 arma0 bruto; alcanzar10
redondeado al tick arma5. No venta inmediata al tocar10. Desde20 escalera
superior anterior, pisos guardados nunca bajan. floor_bidNone sin armar;
floor_pct0 con floor_bid persistido si protege. STOP20 y controles intactos.
Si piso redondeado coincide con pico, cotizaciones planas al pico no disparan;
STEP exige retroceso bajo pico y al piso o inferior. Sin espera adicional.
Carga y pruebas efectivas solo CURRENT_CONTEXT/diario.

14Dic2026: la agenda inicial del monitor de salida usa la publicación atómica
actual del diario sin mutex de escritor. No es autoridad para vender: _exit
lee con bloqueo y usa el padre ACTUAL de esa lectura; conserva guardas de
transporte, reservas, cantidad, retenciones, sesión, Bid, STOP20 y STEP.
Un padre ausente impide vender. Marca exit_scheduling_publication_revision1.
Preparación de calendario revision4 usa publicación actual de cola sin mutex
ni historial, solo como agenda; sin TTL ni permiso de orden. Carga/pruebas
efectivas se documentan únicamente en CURRENT_CONTEXT y el diario.

14Dic2026, limpieza decola tras preparacionnoenviada: unicamente pruebaRAMdel
mismoexecution, errorRealEntryNotDispatched yledgerausente permiten reintentar
guardadofallidodelaliberaciondelclaimoriginal. Releerledger yrevalidar plan/
fila/claim/owner/no-request/no-retry/no-consumo. Mantenerusedsignal/relojes,
pausa/finsesion. Reinicio/timeoutambiguo/solicitudaparecida/claimdistinto NO
autoliberan. No reenviarordenni pulsohistorico. entry_unsent_cleanup_revision1.
TrazaRAMadicionalhandoff/claimtake sinI/Oextraenentrada/salida. Estado de
carga ypruebas SOLOCURRENT/diario. No modificaBBV,3s/30s,contratos,STOP20/STEP.

14Dic2026, agendaREAL: pistas asincronas usan conexionRO propia de hilo con
identidadactual y transaccionnueva por lectura, sinTTL o reutilizacionderesultado.
Mantiene fallbackautoritatitivo y presupuestos10msllamador/50msSQL. Worker
consumehintmanual antesdeleerestado; hintsduranteciclo preservados paraotro
chequeosinintervaloextra; nativeautoresetintacto. Marcas entry_signal_hints_revision3
y wakeup_handoff_revision2. No geometria/contratos/frescura/plazos/STOP20/STEP
nuevos, ni autoriza reenviar ordenincierta. Carga/pruebas soloCURRENT/diario.

14Dic2026, usuario autoriza expresamente excepcion del MAXIMO de cercania5%
para las velas oficiales09:30 y09:45 ET, en ambos lados. Desde10:00 yfuera de
esasvelas conserva maximo5%inclusivo; minimo.75exposicion yexencionapertura
previos intactos. Sustituye SOLOla aplicaciondelcap enprimeras2velas descrita
el11dic abajo. Conservar abertura desdeDENTRO, ancho previo>=.75%media,
expansion>=3%deCADA banda, relojes originales30s/frescura3s, contratos/fondos,
SEV25,STOP20/STEP5/10+. La excepcion depende de velaoficial, no horaactual
de lectura, ni tamano del movimiento futuro. measure revision3 publica cap
aplicadoNone enapertura y configurado5; guardasantes/despuesOAuth siguenmedir.
No renueva ventanas ni habilita avisos/ordenes historicos. Estado de pruebas
y carga efectiva SOLOCURRENT/diario. La autorizacion no demuestra despliegue.

14Dic2026, preparacion de calendario delcolector: cacheasincrona existente
calienta hoy/manana fechaNY alarranque ycadasegundo del loop, sinSQL/HTTP
inline ni esperas. No aplica resultados a estados del simbolo, borra apertura
perdida o crea reloj desde consultas; observe conserva autoridades yguardas.
Recibo/timing session_reference_warmup_revision1. Carga SOLOCURRENT/diario.

11Dic2026 noche, usuario autoriza cercania de entrada REAL: maximo inclusivo5%
de exposicion del precio fuera de la banda, normalizado por ancho ACTUAL entre
bandas. Simetrico superior/inferior y tambien obligatorio en09:30/09:45;
exencion de esas velas aplica SOLOal minimo0.75%exposicion previo. Revalidar en
cadalectura autoritativa/guardas existentes, sinnuevoI/O/timer/espera ysinrenovar
30s ni identidad. No activarse para avisosbase/SIM/manualgenerico ni salidas.
No confundirse con piso5ganancia ni apertura5bandas. Conserva previo0.75media,
expansion3cada, STOP20/STEP/contratos/fondos. real_entry_quality revision2,
fabricaREALmaximum_exposure_pct5, causa ENTRY_BREAKOUT_TOO_EXTENDED legible.
Activacion efectiva y pruebas soloCURRENT/diario. Sustituye candidata soloestudio
unicamente para esta condicion autorizada; noactivarimpulso25/ambasbandas5.

11Dic2026, usuario autoriza minimo de separacion PREVIA0.75% de la media de
Bollinger, combinado con salida desde dentro y apertura haciaafuera de CADA
banda>=3%del anchoanterior. Ancho previo=superior-inferior de ultima vela
completada; normalizar por su propia media, nunca porprecio o bandas nuevas.
Minimo inclusivo en detector compartido y revalidacion REAL, sin exencion por
hora, sin consultas/timers/cierrevela ni renovar reloj30s. En la misma vela
no puede salvarse referencia estrecha con ensanchamiento posterior. Avisos y
guardas usan detect_values; identidad/versiondedup conservadas. Exposicion
delprecio REAL0.75%anchoactual desde10:00 es OTRA condicion yconserva su exencion
09:30/09:45. Contratos/fondos/primeraentrada/STOP20/STEP5/10+ sin cambios.
Evidencia publica numerica con prior_bandwidth_revision1 y minimo0.75; carga
efectiva/pruebas soloCURRENT/diario. Metodo BOLLINGER_BANDWIDTH_PLAYBACK.md.

11Dic2026: fabricaREAL puede agrupar preparacion y claim de cierrepropio conpadre
en una escritura durable. TicketPreparedExitClaim distinto del de compra, unuso,
ligado a ledger/cuenta/solicitud, emitido solo trasguardado; no reinicio/adopcion.
Propiedad/cantidad/reserva/recoveryproof yholdmanual vigentes en transaccion;
dosguardas actuales antes/despuesOAuth conservadas. NoBROKER_TARGET, nuevoBid,
plazo ampliado o resendincierto. Misma recuperacion UNICA existente. Sin cambios
estrategia/stop20/STEP5/10+ ni SIM. Marcar exit_atomic_claim_revision1; carga y
pruebas efectivas solo CURRENT/diario. Detalle REAL_EXIT_DISPATCH_RECOVERY.md.

10Dic2026: fabrica REAL agrupa PREPARED/SUBMITTING en una escritura durable
con ticket efimero de un uso ligado a ledger/cuenta/solicitud. Publicacion solo
tras fsync; no ticket tras fallo/reinicio. Dos guardas actuales y validacion
completa conservadas, nunca reenviar incierto. Recuperacion exacta cotiza el
contrato autorizado sin repetir catalogo; inventario completo/5OTM/preview
siguen vigentes. Descubrimiento fallido del mismo evento/cantidad tiene ritmo
0.75s no bloqueante; primera busqueda inmediata y no renueva30s. Clientes Data
del mismo proceso comparten espaciado/RetryAfter, no presupuesto entre procesos.
No cambiar estrategia,3s/30s,rangos,fondos,SEV25,STEP/STOP20. Detalle
REAL_ENTRY_REQUEST_PRECISION.md; pruebas/carga solo CURRENT y diario.

09Dic2026, detector: consultas de calendario/historia/apertura/relojes salen
del hilo ordenado de precios a pool fijo/acotado. Lecturas RO con transaccion
nueva, resultados por simbolo/vela/generacion; commit invalida revision ybarra
pendiente conserva fence. Poll no bloqueante, sin fallbackSQL inline. Un
resultado no cambia estados ni emite senal desde hilo auxiliar; solo nuevo
tick real vigente aplica referencias. Conservar apertura cierta, correcciones,
scope, periodos, dedup,3s/30s originales; no renovar reloj ni emitir historicos.
Detalle BOLLINGER_REFERENCE_INPUTS.md; carga/pruebas soloCURRENT/diario.

09Dic2026: agenda REAL usa publicacion atomica actual decola solo para elegir
candidatas; claim/escrituras siempre serializados y revalidando pausa/retirada.
Optin decodedreuse decola exige bytes/SID actuales iguales, no permisos TTL.
Recuperacion unica ya autorizada espera senal vigente SIN gastar preview/intent
si falta vigencia, dentro30soriginales/reservaoriginal; no amplia elegibilidad.
Guardas antes/despuesOAuth siguen nuevas y guardan causa saneada sin cambiar
prueba noHTTP. REAL aisa cotizaciones de exposicion confirmada y calendario en
roles separados: no reestampar quotes, frescura3sSTEP/30sotros; calendario<3s
desde INICIOlectura ysin reuse despueserror; horaactual sigue dentro de sesion.
Salidas conservan claims/cantidad/retenciones/cierre manual/STOP20. Fillsdurables
despiertan roles tambien mediantewrapperdeproduccion. Detalle
REAL_EXIT_INPUTS_PRECISION.md. No pisostempranosnuevos/estrategia/SIM. Carga y
pruebas efectivas SOLOcontexto/diario, no inferir salud desde estas reglas.

08Dic2026: diario/recibos/avisos pueden reutilizar decodificacion SOLOtrasleer
ciphertext actual completo ySIDactual iguales byteporbyte, sinTTL/mtime/fallback.
Copias aisladas; OAuth/credenciales excluidos. Claims/locks/dosguardas frescas y
fsync cifrado siguen vigentes; espera RLock+byte-lock comparte presupuesto2s,
nunca reejecutar cuerpo oHTTP. Observer comparte snapshotdelciclo conrecibos,
actualizacadafila reconciliada ydespierta Events trasfillDURABLE, antesdeotroGET.
ACKsinfill no es compra; las mutaciones posteriores conservan controles atomicos.
Fases auxiliares get/reconcile/journal/exit y maximos por escritor existente,
nuevoaviso de revision conserva codigo/tiposeguro sin cuerpo de excepciones.
No cambiar entradaBBV/ventanas/fondos/contratos/STEP5/10+/STOP20 oSIM; detalle
REAL_MONITOR_CONFIRMATION_FAST.md, pruebas/carga soloCURRENT/diario.

07Dic2026: preflight de venta propia solo durante llamada activa exacta, sin
lectura redundante del diario. Reserva/claim durable y DOSguardas actuales antes
y despuesOAuth se mantienen. Recuperacion inmediata UNICA siEXPIRED prueba
ORDER_HTTP_NOT_ATTEMPTED/ORDER_REQUEST_NOT_CURRENT, sinbroker_id/fills, con prueba
durable releida, padre/cantidad/holds/sesion yquote estrictamente posterior.
No ampliar frescura(3sSTEP10), reutilizarprecio viejo, duplicar envio incierto,
eludirrechazos o cambiarstop20/escalones/entradas/SIM. Segundo fallo conserva
backoff1s entreciclos. Fases de transporte de ventas se archivan en escritor
existente, sinI/Oextra ni permiso de telemetria. Marca worker
exit_dispatch_recovery_revision1; detalleREAL_EXIT_DISPATCH_RECOVERY.md.
Pruebas/carga efectiva soloCURRENT ydiario, no inferirlas de esta regla.

04Dic2026, medicion integral REAL: archivo privado asincrono de fases/intentos
desde copias ya tomadas por el hilo de estado, con tiempos originales y claves
de solicitud/senal. NoSQL/archivo/HTTP nuevos en compra o salida, ni permiso
desde telemetria. Huecos se mantienen explicitos yno se convierten en cero;
fill de broker/precision yHTTP distintos. created_at/SUBMITTING no son inicio
HTTP. Conserva contratos/guardas/estrategia/salidas. Detalle
REAL_ENTRY_TIMING_ARCHIVE.md; carga/pruebas efectivas soloCURRENT/diario.

03Dic2026, diagnosticos de descartes REAL se entregan a un unico rol auxiliar
acotado, con respuesta y timestamps originales, sin llamadas nuevas a mercado,
cuenta, senales o broker. No preceden la segunda fecha o siguiente compania.
Contencion/cola llena pueden omitir explicaciones, nunca cambiar el descarte o
autorizar una compra. Primer fallo conserva su informe original una vez
asociado; resultado puede llegar en un heartbeat posterior. Contadores de
evidencia no deben esperar mutex informativos para publicar quotes de entrada
o posicion. Mantiene seleccion/fondos/preview/guardas, estrategia y salidas.
Detalle REAL_ENTRY_DEFERRED_DIAGNOSTICS.md; pruebas y carga solo CURRENT/diario.

03Dic2026, usuario confirma piso temprano5% en Ganancia escalonada REAL STEP10.
Revision2: Bid al menos un tick valido por encima del umbral5 redondeado hacia
arriba arma piso5; sin incremento conocido exige superar5exacto. Primer toque
no arma/vende. Retroceso posterior a<=piso solicita salida alBid actual. La
rejilla puede elevar porcentaje efectivo en primas pequenas;5esbruto antescostes.
Conserva FALLBACK10 al cruce sin extension aunque piso5 estuviera armado, y
escalones10/20/30 sin bajar pisos guardados. Stop20 prioritario, fuentes3s,
persistencia/conciliacion/cierre manual/primera compania sin cambios. UI exige
step_profit_revision2 y explica5. No cambia entradas, fijos oSIM; noHTTP ni
esperas nuevas en compra. Pruebas/carga soloCURRENT/diario; detalleREAL_STEP_PROFIT.

02Dic2026, preflight activo de compra: solo la llamada enter() en curso del
mismo proceso puede comprobar su borrador sin otra lectura previa del diario.
Claim durable y DOSguardas con lecturas nuevas antes/despuesOAuth se conservan;
ningun permiso se reutiliza tras espera, reinicio o llamada terminada. No omite
readiness/senal/preview ni cambia grant de venta/cancelacion. Diagnosticos de
preparacion/watch no esperan mutex informativos; muestras pueden omitirse y
no son permisos. Observacion confirmada terminal/fill despierta cola, sin
autorizar otra compra. Recuperacion unica revision2 acepta CANCELED confirmado
sin fills o EXPIRED local SINbroker_id con prueba durable exacta de noHTTP;
conserva misma senal/contrato/cantidad y30s originales, cotizacion/preview/fondos
nuevos. PREPARED debe abandonarse primero. Incertidumbre/error generico no
acreditan prueba; ningun tercer intento. Sustituye exclusion previa de todos
los EXPIRED solo para los no enviados probados. No
cambia cancelacion local10s, precios, contratos, estrategia ni salidas. Detalle
REAL_ENTRY_ACTIVE_PREFLIGHT.md; pruebas/carga efectiva solo CURRENT/diario.

02Dic2026, nueva indicacion del usuario: compras automaticas REAL exigen
separacion minima del precio respecto a la banda salvo las primeras DOS velas
oficiales,09:30 y09:45ET. Se elige provisionalmente0.75% del ancho ACTUAL entre
bandas desde vela10:00. Formula superior100*(precio-superior)/(superior-inferior),
inferior100*(inferior-precio)/(superior-inferior); minimo inclusivo y simetrico.
No es%de accion/opcion ni aumento del minimo3%de expansion de cada banda.
Exencion por vela oficial, no por hora de ejecucion ni primera senal recibida.
La estrategia BASE completa, apertura dentro y volatilidad siguen obligatorias.
Cada lectura autoritativa REAL valida condicion, incluida tras preview y en
guardas antes/despuesOAuth. SinHTTP/timer adicional, cierre de vela o renovar30s.
Solo admision automatica; avisos base, SIM/manual generico y salidas sin cambio.
Estado privado publica revision/minimo/exencion y decision por compania; causa
de espera legible.0.75 es decision provisional tras comparacion de seleccion y
demora, no umbral de beneficio demostrado. Codigo real_entry_quality.py;
estudio scripts/study_entry_exposure.py. Pruebas/carga solo CURRENT/diario.

02Dic2026, revision2 de guardas: retenciones externas se comprueban atomicamente
al reservar compra, eliminando su lectura previa; guardas de transporte conservan
lecturas nuevas antes y despues de OAuth/esperas. Ventas usan un unico snapshot
autoritativo por guarda para padre/recuperacion/objetivo. Presupuesto mantiene
lectura bloqueada del diario sin retener mutex de capital durante I/O y revalida
cuenta/saldo despues. No omite controles, cachea permisos ni modifica estrategia,
vigencia, precios, objetivos o stop. Detalle REAL_ENTRY_DISPATCH_LATENCY.md;
validacion y carga efectivas solo CURRENT_CONTEXT/diario.

02Dic2026: usuario autoriza corregir compra limitada que no ejecuta. HostREAL
puede vigilar contrato pendiente en hilo auxiliar y solicitar cancelacion si
Ask actual subio. Una unica recuperacion de la misma senal exige CANCELED por
broker sin fills, nueva seleccion/preview/fondos, mismo contrato y cantidad,
rango/5OTM/spread/calendario vigentes y limite30s original sin renovarlo. La
recuperacion permite una preview adicional del contrato exacto, sin otra fecha.
Reserva de primera compania se conserva; fill parcial o envio/cancelacion incierto
impiden recuperar. Nunca MARKET, duplicacion ciega o compra mas alla del rango.
Guards y diario validan vinculo atomicamente; SIM sin cambio. Detalle:
REAL_ENTRY_REQUOTE.md; pruebas y carga efectiva solo CURRENT_CONTEXT/registro.

01Dic2026: optimizacion del envio REAL sin cambiar condiciones de estrategia.
Cada guard de transporte usa una lectura autoritativa para identidad y holds;
se repite con lectura nueva tras OAuth/espera. El radar copia solo el plan actual,
conservando historial en disco/lectura completa y claim atomico contra pausas o
retiradas. Metricas de fases acotadas en memoria, publicadas por heartbeat
cifrado existente; no son permisos ni anaden I/O o reintentos de orden.
Guarda los controles actuales de senal, fondos/preview, cantidad, contrato,
primera entrada y salidas. Detalle REAL_ENTRY_DISPATCH_LATENCY.md; pruebas y
carga efectiva solo CURRENT_CONTEXT y registro diario.
Revision2 de metricas01Dic: registro/vinculacion/copia sin esperar a mutex de
diagnostico; si esta ocupado se omite la muestra. No condiciona el envio ni
suprime un rechazo real. Bloqueos autoritativos de trading permanecen.

30Nov2026, usuario ratifica MANTENER ITM/primeros cinco OTM. La optimizacion
de consulta conjunta no amplia contratos ni rangos. Opt-in REAL puede obtener
las dos fechas ya autorizadas en un unico GET de quotes si caben sus inventarios
completos en49opciones+subyacente; de otro modo conserva consulta original.
Calendario completo y fechas realmente cotizadas son evidencias distintas.
La segunda fecha puede usar esa misma respuesta solo en el mismo intento y
dentro de1s desde recepcion monotonic, revalidado tras fondos; conserva reloj,
frescura real, cantidades, fondos, preview y salidas. No restampa cotizaciones
ni altera defaults SIM. Detalle REAL_ENTRY_CATALOG_RECOVERY.md; cargaCURRENT_CONTEXT.

30Nov2026, autorizacion expresa: REAL prueba primero el vencimiento mas cercano
permitido por el calendario y corte14ET. Si no hay contrato valido y asequible,
puede consultar SOLO el siguiente vencimiento listado. Sustituye la restriccion
previa de permanecer exclusivamente en la primera fecha en este caso. Una fecha
posterior no desplaza un contrato valido/asequible de la primaria. Maximo dos
fechas y dos previews en total, sin inventar fechas ni renovar la senal30s.
Revalida senal antes de la segunda consulta y contrato exacto al final. Solo
descarte de seleccion/fondos habilita continuar: avisos/rechazos del broker,
transporte incierto o autorizacion ausente no se eluden. Mantiene ITM/5OTM,
rango, spread, frescura, fondos/costes y salidas. SIM conserva regla anterior.
Detalle REAL_ENTRY_CATALOG_RECOVERY.md; carga efectiva solo CURRENT_CONTEXT.

30Nov2026, usuario confirma OTM valido dentro de rango y preferencia por ITM.
REAL prioriza ITM entre candidatos ya elegibles y asequibles; OTM permitido
sigue utilizable en el mismo intento si ITM falta/no cumple/no alcanza saldo.
Mantiene primeros5OTM y cercania dentro de cada grupo. La alternativa mas
barata tras preview explicitamente rechazado por fondos sigue vigente, max2;
otros rechazos no se eluden. Sin nuevosHTTP/esperas ni cambiosSIM. Detalle
REAL_ENTRY_CATALOG_RECOVERY.md; carga efectiva solo CURRENT_CONTEXT.

30Nov2026: recuperacion de catalogo REAL, sin cambiar aptitud de contratos.
Opt-in REAL reduce reutilizacion de quotes de catalogo5s a<1s; si el inventario
original contiene strikes ausentes de contratos normalizados, el refresco usa
cadena completa del vencimiento seleccionado en lugar de un lote incompleto.
No fabrica identidades, altera escaleraOTM, calendario, limitador/Retry-After,
fondos, preview o reloj de señal. Diagnostico de descarte con precios/timestamps
originales por el escritor asincrono existente; no autoriza compras. SIM conserva
configuracion previa. Detalle REAL_ENTRY_CATALOG_RECOVERY.md; pruebas y carga
efectiva solo CURRENT_CONTEXT.

26Nov2026, prioridad ratificada por usuario: detectar, operar rapido, salir al
objetivo elegido o stop20% y continuar avisando. UI/Telegram no deben bloquear
ejecucion. Conservar impedimentos reales de datos/fondos/cuenta/broker con causa
y accion claras, sin duplicar envios inciertos ni cambiar estrategia. Resumen:
EXECUTION_CONTINUITY_PRIORITIES.md. Supervision no publica disponibilidad para
armar junto con blockers y registra fallos por etapa sin informacion privada.
Pruebas y carga efectiva solo en CURRENT_CONTEXT; no inferir estabilidad total.
Tras capturar Win5 en STATUS_PUBLICATION26Nov, se aisla solo el error conocido
de acceso/comparticion del archivo informativo: no provoca falso fallo general
ni renueva el documento anterior. Proximo ciclo normal; otros errores/etapas
conservan revision. No cambia guardas de compra/venta ni monitores.

26Nov2026, informacion del host REAL: saldo y resumen de retenciones para la
pantalla leen publicaciones atomicas actuales sin esperar al bloqueo del diario
de ejecucion ni retener el mutex de capital durante I/O. No cachean resultados
ni autorizan compras; reservas, conciliacion, preview y admision siguen sus
lecturas/guardas autoritativas. Detalle REAL_DISPLAY_CAPITAL_ISOLATION.md;
validacion y carga efectiva solo CURRENT_CONTEXT.

25Nov2026, precheck de fondos REAL: el descarte inicial por prima minima puede
usar solo el techo liquidado vigente sin releer el diario. Es una condicion
necesaria, nunca permiso de compra. Despues de buscar contratos conserva la
consulta completa de reservas, fills e incertidumbres, preview exacto y admision
final. No cambia frescura, fondos autorizados, estrategia, cantidad ni salidas.
Solo opt-in del host; detalleREAL_FAST_FUNDING_PRECHECK.md y cargaCURRENT_CONTEXT.

25Nov2026, recuperacion de huecos: el detector puede despertar al hilo REST
existente con una solicitud en memoria ante referencias/apertura ausentes.
Agrupada y limitada, sin SQL/HTTP en el hilo de precios; Retry-After global
preservado. Solo ventanas oficiales faltantes del mismo feed/alcance; primera
apertura solo desde el primer minuto exacto ya completado. Respuesta vacia no
crea barras. Recuperar historia no autoriza una entrada ni renueva sus relojes.
DetalleREFERENCE_RECOVERY_WAKEUP.md; pruebas/carga efectiva soloCURRENT_CONTEXT.

25Nov2026, continuidad almacenamiento y disponibilidad: SQLITE_BUSY/LOCKED al
guardar barras oficiales se reintenta con el mismo lote idempotente en el hilo
background existente; nunca se reconoce commit ni se levantan referencias antes
de persistir. Corrupcion/otros errores conservan fallo cerrado; limites de cola
y evidencia siguen vigentes. No reintentos de ordenes ni HTTP por este mecanismo.
Disponibilidad REAL incluye salud actual del receptor (estado/feed/heartbeat y
muestra<=3s), muestreada enbackground: Cuenta/Datos autorizados no prueban feed.
Esta salud informa disponibilidad; la entrada conserva relectura autoritativa
fresca y reloj original, sin esperar al monitor de interfaz ni omitir controles.
Lectorrevision2 reutiliza conexion, nunca resultados ni snapshot entre consultas;
reintentosSQL conservan solo observacion previa con su caducidad3s original.
Historico REAL terminal totalmente vendido, sin hijos activos ni retenciones,
puede descartarse desde el snapshot de la vuelta; posiciones abiertas/parciales
y cualquier incertidumbre mantienen relecturas/controles de salida originales.
Detalle COLLECTOR_STORAGE_CONTINUITY.md; carga efectiva soloCURRENT_CONTEXT.

25Nov2026: evidencia diferida revision2 amplia la correccion23Nov. En un stream
continuo desde antes de abrir la vela, conservar observaciones ordenadas incluso
si se procesan tarde o esperan referencias/relojes SQLite. Replay acotado4096
con tiempos originales solo cuando referencias/apertura estan disponibles;
overflow, reconexion a mitad devela, cuarentena/fuera deorden mantienen veto.
Un precio viejo nunca publica señal ni autoriza compra;30s no se renuevan.
No reconstruir precios ausentes ni sustituirlos por OHLC/rangos imaginados.
Consulta de fondos no debe vetar su propio envio SUBMITTING activo exacto del
proceso; cualquier otra incertidumbre, reinicio, vencimiento o cambio de identidad
mantiene el bloqueo. No cambiafondos/preview/SEV25/estrategia/objetivos/STOP.
Carga efectiva solo en CURRENT_CONTEXT; no asumir éxito de envío por preparación.

24Nov2026: continuidad quotes de posiciones REAL. Catálogos con fallotransitorio
no deben imponer su cooldown a una posición conocida; retrytransitorioposicion1s,
AUTH/403/429yRetryAfterglobalesyrate1s conservados. TimeoutredGETquotesposicion3s,
sin cambiar3sfrescura,STEP/STOP,previos/envíos ni alcanceSIM. Registrar intentos
incluso conquoteidéntica mediantebackgroundexistente,sinHTTPextra ni permiso de
operación. No asumir cobertura continua a partir de heartbeat; no reconstruir
gaphistorico coneventosnuevos. Carga real sóloCURRENT_CONTEXT. Detalle
POSITION_QUOTE_CONTINUITY.md;3sredno equivaleatiempodeventa total.

23Nov2026: correccion tecnica de evidencia retrasada, sin cambiarV9 ni filtros.
Un trade viejo nunca autoriza entrada. Con apertura/historia ya conocidas,
recepcion ininterrumpida,ordenada ysinincertidumbre, se conservan sus relojes
reales para no vetar una estrategia fresca posterior ni renovar su plazo30s.
Precios actuales siguen<=3s, aperturasprevias/iniciales/actualesdentro y3% por
cada banda; reconexion/unknownopen/correccion mantienen guardas. Evidencia
durable porvela independiente delrawcap, sin permiso deoperacion ni escrituras
extra en hilo de precios. Detalle DELAYED_STRATEGY_EVIDENCE.md; carga comprobada
solo en CURRENT_CONTEXT. No demuestra causaexacta delcasoApplehistorico23Nov.

19Nov2026: distinguir ventas propias/manuales por ID exacto y diario actualizado
despues de consultar ordenes. Atribucion atomica antes de retener/cancelar;
identidad de envio propio pendiente conserva reservas y espera conciliacion,
sin cancelar otras ventas por esa ambiguedad. Una confirmacion propia retira
solo su retencion falsa; mantiene retenciones manuales autenticas. No cambia
estrategia, objetivo, stop20%, primera entrada ni reglas contra POST duplicados.
Detalle REAL_EXTERNAL_ORDER_ATTRIBUTION.md; carga efectiva en CURRENT_CONTEXT.

Refuerzo17/11/2026 de salida STOP20%: limpieza atomica de ventas propias
PREPARED vencidas/sin enviar, prioridad del stop sobre objetivo no enviado y
cancelacion de objetivo aceptado tras STOP persistido aun sin nueva quote.
Venta nueva requiere Bid valido y cantidad propia libre/confirmada. Esperas
prolongadas o inciertas del stop generan revision/aviso, sin reenviar POST
inciertos ni liberar reservas de envios posibles. No cambia umbral20%, objetivo,
V9 de entrada ni primera entrada. Sigue STOP local, no nativo. Detalle
REAL_STOP_REINFORCEMENT.md; carga efectiva en CURRENT_CONTEXT.

Actualizacion17/11/2026, autorizacion expresa "activala, me gusta esa mejora":
V9 cuenta el plazo maximo30s desde la PRIMERA estrategia COMPLETA por
feed/alcance/simbolo/vela/lado. Intenta entrar inmediatamente; no espera30s.
Sustituye el vencimiento desde primer cruce autorizado06Nov, conservado abajo
como historia. El primer cruce queda como evidencia, no como veto temporal.
El reloj completo se persiste junto con la senal antes del despertarIPC y no
se renueva por retraccion, pausa o reconexion. Sin evidencia no se inventa.
Se conservan apertura dentro de bandas previas/iniciales/actuales,3% por cada
banda, precio fuera/direccion/media, frescura3s, contratos, fondos, preview,
dedup y primera entrada; objetivos y stop20% sin cambios. Version
v9_primera_estrategia_completa_30s. Carga efectiva solo en CURRENT_CONTEXT;
detalle STRATEGY_COMPLETE_CLOCK_PREPARED_2026-11-17.md.

Actualizacion17/11/2026: el usuario confirma que la apertura debe quedar dentro
de las bandas de la vela ANTERIOR, antes de recalcularlas con la vela nueva.
Version v8_apertura_dentro_bandas_previas. Abrir fuera invalida toda esa vela,
aunque despues reentre y salga o se ensanchen las bandas. Se conservan tambien
los controles de bandas iniciales/actuales, 3% por cada banda, direccion/media,
precio fuera, relojes originales30s y frescura3s. Sin espera de cierre ni red
adicional. Sustituye la suficiencia de referencia inicial06/11 descrita abajo.
No renueva eventos, avisos, identidad REAL v7 ni armado. Detalle en
STRATEGY_PREVIOUS_OPENING_2026-11-17.md; carga efectiva en CURRENT_CONTEXT.

13/11/2026: preparación REAL de catálogos ampliada a la sesión de la cola,
incluida recuperación de autorización de datos. Solo compañías ARMED, hilo
separado y metadata; conserva cotizaciones, preview, fondos y frescura originales.
No cambia estrategia ni salidas. Detalle: REAL_ENTRY_PREPARATION.md. Estado de
carga y comprobaciones en CURRENT_CONTEXT.

Actualizacion06/11/2026, peticion de corregir avisos tardios SPCX/META/AAPL/TSLA:
version v7_ruptura_temprana_30s limita nuevas oportunidades a30segundos desde la
PRIMERA salida observada por cada lado en esa vela, aunque todavia no cumpla3%.
Si el3% llega minutos despues, no publicar señal ni autorizar compra nueva.
Es un endurecimiento del inicio del reloj respecto a esperar la primera señal
con todas las condiciones; no describirlo como regla anterior ya implantada.
No esperar30segundos: una ruptura valida puede operar inmediatamente. Primer
instante no se renueva por retraccion, actualizacion de referencias, pausa o
reconexion. Persistir porfeed/alcance/simbolo/vela/lado, claves previas y dedup
intactas. Mantener tambien la caducidad de primera señal, frescura3s, apertura
inicial dentro, expansion3%, objetivos/stop20% y monitores de salidas. Estado de
carga en CURRENT_CONTEXT; hasta validarla no afirmar activo ni todosloscasos
resueltos. La evidenciaTSLA reciente no demuestra fallo de regla matematica.

Actualizacion06/11/2026: usuario confirma "Si, descartar esa vela" ante la pregunta
de si debe excluirse una vela que YA empieza fuera de Bollinger. Version nueva
v6_apertura_dentro_bandas_iniciales: apertura oficial dentro de bandas calculadas
con19cierres anteriores y esa apertura; una ampliacion posterior no la habilita.
Sustituye la interpretacion dinamica26/10 conservada abajo como historia. Mantiene
3% por cada banda, precio fuera/direccion/media, apertura tambien dentro de bandas
actuales, sin veto del cierre previo ni espera de cierre. Estado de carga efectiva
en CURRENT_CONTEXT. Detalle STRATEGY_ORIGIN_REVIEW_2026-11-06.md.

Actualización05/11/2026, recuperación de salidas: un rechazo sin fills no debe
anular silenciosamente el stop. Solo se autoriza una nueva venta acotada tras
verificar posiciones y órdenes actuales de Schwab, cantidad propia exacta y
ausencia de salida activa. Reserva y prueba quedan vinculadas; nunca repetir
un envío incierto ni crear un bucle de rechazos. Stop20% persistente y avisos
de fallos de salida separados. Detalle REAL_EXIT_RECOVERY_2026-11-05.md; carga
efectiva y estado de cola en CURRENT_CONTEXT. No añade STOP/OCO nativo.

Actualización05/11/2026: regla general REAL para todas las compañías. La compra
válida tiene prioridad y no espera Telegram. El aviso de compra confirmada se
emite después de verificar los fills de Schwab, en su hilo independiente. La
venta por ganancia conserva el porcentaje de esa fila al activar la preparación,
calculado sobre el costo medio efectivamente ejecutado; no sustituirlo por10%
fijo ni por un objetivo de otra compañía. Tras compra final y preview exacto se
coloca la LIMIT DAY en Schwab, redondeada hacia arriba cuando corresponda. Las
ediciones de preparaciones posteriores no cambian posiciones ya abiertas.
Se conserva stop20% y pausa/exclusión después de primera entrada. Una selección
MANUAL explícita conserva su significado. Recuperación de acuses y estado de
carga: REAL_ACK_RECOVERY_2026-11-05.md y CURRENT_CONTEXT.

Actualización04/11/2026, controles de la cola REAL: el usuario autoriza que
«Activar preparación» guarde y arme las compañías seleccionadas en una sola
acción explícita. Cola real conserva quitar una pendiente, Pausar/Activar la
misma cola y eliminar todas las pendientes sin claim/solicitud iniciada. Reanudar
no renueva señales ni reinicia primera entrada/claims; no revive excluidas,
retiradas, completadas o revisiones, ni pasa una cola vencida a otro día. Limpiar
espera no cancela órdenes ni vende posiciones; monitores de salida continúan.
Visitar páginas/consultar cuenta no arma. Refresco local de interfaz no consulta
broker ni activa operaciones. Ver [controles](REAL_QUEUE_CONTROLS_2026-11-04.md).

Actualización03/11/2026, cierre manual externo: el usuario autoriza detectar y
conciliar ventas desde thinkorswim/Schwab del contrato exacto comprado por la
app en la cuenta seleccionada. Pausar nuevas compras, conservar exclusiones y
primera entrada, retirar solo órdenes propias y confirmar estados terminales
antes de atribuir ejecuciones. SINGLE MARKET/LIMIT con fills completos; una
venta parcial conserva gestión del remanente y la cola pausada. Evidencia
incierta/compleja exige revisión; nunca adoptar compras externas, inferir un
cierre de posiciones omitidas, duplicar ventas ni rearmar por haber cerrado.
Sustituye confirmación individual previa cuando la evidencia es verificable.
Estado de carga en CURRENT_CONTEXT; detalle en
[cierres manuales externos](REAL_EXTERNAL_MANUAL_CLOSES_2026-11-03.md).

Confirmadas por el usuario en el mensaje de continuidad de la PC del
15/10/2026. Este contrato fija el comportamiento; el estado operativo y la
evidencia vigente se consultan en [CURRENT_CONTEXT.md](CURRENT_CONTEXT.md).
Una prueba unitaria no demuestra funcionamiento en mercado ni entrega real.

## Estrategia

- Actualización autorizada 02/11/2026 tras revisar QQQ: mínimo vigente
  **3% por cada banda**, inclusive, respecto del ancho anterior. Sustituye
  el mínimo de 5% autorizado el 30/10, que se conserva abajo como historia.
  No cambia Bollinger 20/2, apertura dentro, dirección ni ventana de entrada.
  Cambiar este umbral no rearma la cola REAL. El armado o la pausa vigentes
  y la carga efectiva se comprueban en CURRENT_CONTEXT y en el estado actual.
- Versión `v5_apertura_dentro_bandas_actuales`, velas de 15 minutos,
  Bollinger 20 períodos, desviación 2, `ddof=0`.
- Aclaración expresa del usuario26/10/2026, tras captura y pregunta concreta:
  apertura real de esa misma vela dentro de las **bandas del momento de la
  salida**, calculadas con19cierres anteriores y el precio conocido ahora.
  Apertura fija/oficial; bandas evolucionan intravela, sin usar cierre futuro.
  Sustituye el veto de bandas congeladas al primer instante de v4. Apertura
  desconocida o todavía fuera de las bandas actuales no autoriza señal.
- Ambas bandas se expanden frente a la vela anterior: superior sube e inferior
  baja. Mayor anchura o movimiento de una sola banda no bastan.
- Actualización autorizada30/10/2026 tras revisar entrada marginal: mínimo
  **5% por cada banda**, inclusive, respecto del ancho anterior. Sustituye
  el3% autorizado26/10 y la decisión28/10 de mantener5% solo observacional.
  Es la nueva regla autorizada para señales/entradas nuevas; su activación
  efectiva depende de cargarla sin interrumpir posiciones existentes. Consultar
  CURRENT_CONTEXT y no deducir carga del valor en disco. No altera stops,
  objetivos, cierres ni operaciones ya registradas. No espera cierre de vela.
  La comparación histórica3%vs5% se conserva separada de la auditoría5% activa.
- Referencia histórica26/10/2026: mínimo **3% por cada banda** respecto
  del ancho anterior, inclusive. Tanto el avance de la superior como el
  descenso de la inferior, divididos por el ancho anterior y multiplicados
  por100, debían ser >=3; el nuevo mínimo autorizado30/10 es >=5.
  No es5% del precio ni del crecimiento total del ancho. Sigue intravela,
  sin esperar cierre. [Detalle](BAND_EXPANSION_FILTER_2026-10-22.md).
- Salida superior: precio sobre banda superior y apertura, punto medio subiendo.
  Salida inferior: precio bajo banda inferior y apertura, punto medio bajando.
- Un cierre anterior fuera no veta una nueva vela con apertura propia dentro.
  No reintroducir ese veto ni tolerancias de apertura. No autoriza una apertura
  que permanezca fuera de las bandas del momento de detección.
- SMA20/40/100/200, Hora/Diario, niveles y memoria son descriptivos. No son
  nuevos filtros, aprobaciones, probabilidades ni umbrales de fuerza.
- Sin datos futuros, barras inventadas, sustitución de períodos ausentes por
  otros antiguos o mezcla de versiones de estrategia. Consultar calendario
  oficial para períodos cerrados, sesión previa y cierre anterior requerido.

## Recepción y avisos

Actualización03/11/2026 para REAL: confirmaciones de compra y venta por Telegram
basadas en ejecuciones auténticas de Schwab, separadas del aviso de estrategia.
Diario DPAPI y emisor independiente: no retrasa la entrada ni el monitor de
salida, no reenvía entregas aceptadas o inciertas. Rechazo explícito429 espera
Retry-After. No reemitir operaciones históricas al instalar ni resetear el corte
al reiniciar. El objetivo elegido se activa con el Bid del contrato respecto
del costo medio ejecutado; stop20% conservado. Ver
[implementación y límites](REAL_TRADE_NOTICES_AND_FAST_EXITS_2026-11-03.md).

Actualización29/10/2026 autorizada para ejecución simulada:30s desde el primer
EXIT auditado por el detector, no desde que la cola esté preparada; sin evidencia
no se renueva el reloj. Nuevos stops simulados venden al siguiente Bid válido,
aunque la pérdida supere20%; objetivos mantienen su mínimo de ganancia.
Cierre manual, estrategia y órdenes reales deshabilitadas se conservan.
[Políticas, límites y pruebas](EXECUTION_REPAIR_2026-10-29.md).

Actualización autorizada20/10/2026: preparar referencias con premarket y
after-hours para el gráfico TC2000 del usuario, manteniendo avisos/operaciones
en sesión regular. Implementación extendida preparada; activación supeditada
a cobertura real y comparación, sin inventar ni sustituir períodos. REGULAR
sigue activa por falta de datos extendidos. No cambia la fórmula ni las reglas
anteriores. [Estado y pruebas](EXTENDED_REFERENCE_ALIGNMENT_2026-10-20.md).

- Detección intraminuto por trades, una conexión de mercado compartida,
  recepción separada del análisis pesado. Mantener IEX; no cambiar feed para
  ocultar ausencia de datos. IEX no representa todo el mercado consolidado.
- Mantener condiciones de trade, orden temporal, exclusión de duplicados,
  reconexión y apertura oficial. Tras reconexión a mitad de vela no tomar el
  primer precio observado como apertura. La barra del primer minuto oficial
  confirma la apertura; un minuto posterior no la sustituye.
- Máximo de tres segundos al recibir/procesar; rechazar tiempos futuros.
  Correcciones y cancelaciones ponen la vela en cuarentena y quedan auditadas.
- Antes de enviar, revisar salida vigente, precio y conexión recientes. Un
  minuto antiguo no resucita una salida retraída con el stream activo.
- Deduplicación persistente por chat/proveedor/feed/símbolo/vela/lado, UTC
  canónico y alias históricos ET/UTC, entre reinicios y fuentes trade/barra.
  Conservar primer evento y auditoría. Un intento incierto o en curso también
  ocupa su clave: nunca reintentarlo automáticamente.
- Conservar los 154 registros originales: 138 ENVIADO y 16
  ENVIO_NO_CONFIRMADO. No borrar ni sobrescribirlos para habilitar avisos.
  Recuperación/backfill solo inserta datos oficiales faltantes, sin evaluar
  avisos históricos. Futuras señales se evalúan con datos actuales.
- Telegram conserva formato de cuatro líneas, último resultado
  y errores visibles. Autenticación, aceptación del servidor y lectura del
  teléfono son comprobaciones diferentes.
- Actualizacion21/10: aviso de estrategia SIN botones. Compra automatica
  simulada confirmada tiene aviso independiente con boton al dashboard; cierre
  conserva resultado. No cambia deteccion/dedup ni habilita ordenes reales.

## Operación y conservación

Actualización03/11/2026: el usuario autoriza colocar el objetivo de ganancia
REAL como SELL_TO_CLOSE LIMIT DAY en Schwab tras confirmar la compra y su
costo/cantidad finales. Requiere preview auténtico del precio exacto, reserva
de cantidad, conciliación persistente y aviso de WORKING distinto de fill.
Stop20% sigue en la VPS: cancelar y confirmar la ganancia antes de reemplazar,
sin duplicar ventas ni repetir envíos inciertos. Compras pausadas no se rearman.
No cambia la simulación ni añade STOP nativo/OCO. Ver
[objetivo colocado en broker](REAL_BROKER_PROFIT_LIMIT_2026-11-03.md).

Actualización22/10/2026 posterior al spread0.08: usuario autoriza contratos ITM
y también los primeros **cinco strikes OTM distintos**, incluyendo el quinto,
del vencimiento elegido: CALL por encima del spot, PUT por debajo. Se cuentan
los strikes del mapa original del proveedor antes de filtrar precios/liquidez;
el sexto no se convierte en quinto por falta de cotizaciones aptas anteriores.
No equivale a cinco dólares. ATM exacto no se incorpora en esta autorización.
Rangos de Ask, spread máximo0.08, datos vigentes y demás controles permanecen.
La compra final revalida la posición respecto del spot; sin inventario verificado
no se autoriza OTM. Órdenes reales continúan deshabilitadas.


Actualización22/10/2026: spread máximo de entrada Ask menos Bid de **.08
inclusive**, autorizado por el usuario; sustituye el límite anterior de .05
en selección manual y automática. Rangos de Ask, ITM y demás controles siguen
vigentes. No cambia incrementos mínimos de cotización ni reglas de salida.


Actualización29/10/2026: usuario autoriza tantas compras SIMULADAS como sean
necesarias para nuevas oportunidades, sin máximo diario elegido. La opción
«Repetir con señales nuevas después de finalizar cada operación» se muestra
activada al preparar NUEVAS autorizaciones. Se guarda permiso explícito con
la fila; no se convierte retrospectivamente una autorización de compra única.
Cada fila sigue siendo una sola solicitud y conserva su claim. Solo tras
finalización local confirmada y conciliación, sin posición ni orden pendiente
en la compañía, se crea una fila sucesora con cantidad/objetivo/rango/tope
idénticos y referencia nueva. Espera una señal NUEVA posterior; no compra por
el aviso consumido ni por señales vistas mientras existía exposición. Sin
rearme tras estado incierto, fuera de sesión, pausa, eliminación o mantenimiento.
No se traslada al siguiente día. Pausar/eliminar cualquier miembro desactiva
su permiso y pausa sucesores armados, conservando solicitudes/operaciones.
La fila anterior queda en historial y se oculta de la cola al crear sucesora.
Esto sustituye la restricción histórica de compra única solo para autorizaciones
que incluyen repetición. No hay refuerzos, ampliación de riesgo por compra,
frescura/ventana renovada para la misma señal ni órdenes reales habilitadas.

Actualización21/10/2026: el usuario autoriza una cola de entradas AUTOMÁTICAS
solo en SIMULACIÓN LOCAL. Cada compañía requiere sesión oficial, cantidad y
objetivo elegidos y armado explícito. Una solicitud por fila; caduca al cierre,
sin rearmado diario ni replay tras reinicio. Solo una señal nueva VIGENTE dispara
CALL/PUT, sin la excepción de referencia manual durante toda la sesión. Conserva
IEX3s, Schwab30s, ITM actual más cercano al spot, rango Ask/spread0.08, vencimiento,
stop20% para nuevas operaciones (actualización23/10), cierre manual, conciliación y deduplicación. El precio autorizado es el
Ask actual dentro del rango/tope de primas mostrado, cantidad x100 xAsk máximo;
las compras manuales conservan consentimiento exacto de precio. Pausar la cola
no cierra posiciones ni anula solicitudes ya registradas. Reales OFF. Ver
[cola y pruebas](AUTOMATIC_ENTRY_QUEUE_2026-10-21.md).

Actualización28/10/2026 autorizada expresamente: la oportunidad de compra
automática caduca a los **30 segundos**, inclusive, desde el trade de la
primera señal válida del detector (corrección29/10: antes se contaba desde
su observación por la cola). Ese inicio se guarda en SQLite
por identidad de señal; otro trade, retroceso, consulta, plan o reinicio no
renuevan el plazo. Una señal caducada no compra; la fila puede esperar otra
señal nueva sin rearmarse ni repetir una compra consumida. La orden de compra
caduca al menor de10s desde su registro y el fin de esos30s; tampoco se llena
después de ese límite. Compras parciales conservan su posición y plan de
salida; solo se cancela el remanente. No afecta a la referencia manual por
aviso, a las ventas, ni a la detección/notificación de Bollinger. No garantiza
rentabilidad y puede descartar señales válidas que tardan en tener contrato.
Ver [ventana y pruebas](SIGNAL_ENTRY_WINDOW_2026-10-28.md).

Actualización23/10/2026: entrada automática con límite máximo al techo del
rango de primas ya autorizado, sin superar cantidad ni costo máximo de la fila.
Fill únicamente al Ask real de una quote posterior a la orden; spread y
ITM/OTM5 se comprueban de nuevo. Caduca remanente sin llenar a los10s inclusive,
con cancelación local confirmada/conciliación, sin rearme ni repetir claims.
Registrar solicitud despierta monitor sin esperar Telegram. Nuevas operaciones
stop20%, las ya ejecutadas conservan el plan original. Manual conserva su Ask
exactamente confirmado. [Detalle](BOUNDED_ENTRY_STOP20_2026-10-23.md).

Actualización21/10/2026 por petición del usuario: en el ENSAYO MANUAL, un aviso
ENVIADO conserva su referencia durante su misma sesión oficial, aunque cambie
la vela o haya un retroceso. La fuente original sigue debiendo pertenecer a su
vela y no se modifica su clave ni dirección. Se preselecciona el ITM apto más
cercano al spot; la preparación queda conservada. Una cotización guardada es
solo visual: comprar exige precios actuales, ITM actual, Ask/rango y spread.
Esta decisión sustituye la caducidad por cambio de vela descrita a continuación;
la detección y los avisos no cambian. Solo ManualPracticePolicy, reales OFF.
[Detalle vigente](MINIAPP_RETAINED_ENTRY_2026-10-21.md).

Regla histórica del usuario19/10/2026, sustituida solo en su vigencia de vela:
un aviso ENVIADO, verificado del propietario/proveedor/feed/versión/vela/lado,
es la referencia de entrada durante su vela original de15min. Una retracción o
que el detector ya no marque EXIT no cancelan por sí solos esa compra manual.
No se espera otra salida para confirmar. La detección v4 y su frescura IEX3s
no cambian; no se fabrican snapshots EXIT. La entrada por aviso usa cotizaciones
actuales Schwab del subyacente y opciones (máximo30s), con ITM, Ask/rango,
spread0,08, vencimiento, cantidad/objetivo explícitos, monitor y deduplicación.
Permanece solo ManualPracticePolicy; la automatización genérica exige su señal
vigente y las órdenes reales están deshabilitadas. La sesión Telegram HMAC del
aviso usa el mismo máximo8h de la consulta, sin sustituir la vigencia de vela
ni de precios. Compras genéricas conservan120s. Stop20% para nuevas operaciones, objetivos y cierre
manual se aplican después del fill, independientemente de la señal de entrada.
Esta instrucción sustituye los documentos que exigían recuperar EXIT antes de
comprar manualmente desde ese aviso. [Detalle](MANUAL_ALERT_ENTRY_2026-10-19.md).

- Configuración privada DPAPI bajo Administrator; secretos solo por consola
  local oculta. Nunca texto, argumentos, registros, manifiestos, parches o Git.
- PC sin escritores durante operación VPS. Verificar procesos, heartbeat,
  suscripción, frescura por símbolo y persistencia; tarea habilitada o PID vivo
  no bastan. Evitar una segunda conexión simultánea al endpoint de mercado.
- Radar solo tras acreditar datos aptos y recepción estable. Autenticación
  Telegram sin mensajes puede avanzar aunque falte historia.
- Recuperaciones espaciadas, límites del proveedor y Retry-After respetados.
  Consultas SQLite activas cortas e indexadas: DELETE puede bloquear escritores
  aun con lectores readonly. Integridad y escaneos completos sobre copias.
- Conservar código/pruebas, diferencias locales, SHA-256 y backups SQLite
  verificables antes de cambiar lógica. No reemplazar avances por Git antiguo.
  Si una corrección conocida falta, pedir su paquete identificando el archivo.
- Probar desconexión RDP y reinicio de Windows de forma coordinada, con respaldo
  y recuperación preparados. Sesión 0/Password demuestra identidad de servicio,
  pero no sustituye una prueba real de desconexión o reinicio.
- Desarrollo de conexión y simulación Schwab autorizado el16/10/2026.
  Actualización30/10/2026: el usuario autoriza avanzar en la activación real,
  con cantidades y objetivos elegidos y parámetros iguales a simulación.
  Sustituye la restricción anterior de autorización solo preparatoria.
  Actualizacion01/11: integracion del ejecutor real y armado por cuenta/sesion,
  con cantidades/objetivos elegidos y opcion explicita de repeticion. El estado
  efectivo de habilitacion se consulta en CURRENT_CONTEXT; no pedir de nuevo
  permiso generico ni confundir seleccion de vista con armar ordenes.
  Antes de habilitarlo verificar cuenta, fondos/costos, contratos, despacho,
  conciliación y salidas. Estado efectivo en CURRENT_CONTEXT, sin órdenes reales
  en ensayos sintéticos ni avisos históricos. Consola de recuperación y prueba
  de reinicio quedan pendientes operativos y no bloquean el desarrollo.

## Evidencia de código y regresiones

| Protección | Código | Regresiones |
|---|---|---|
| Apertura, ambas bandas, dirección, cierre previo fuera | `bollinger_phone_worker.py:detect_values`, `bands_at_open` | `test_bollinger_phone_worker.py`, `test_bollinger_tick_stream.py` |
| Reconexión, condiciones, 3s, futuro, cuarentena | `bollinger_tick_stream.py:TickGeometry` | `test_bollinger_tick_stream.py`, `test_bollinger_contract.py` |
| Períodos oficiales, recuperación sin sustitución | `TickGeometry._history`, `_minute_reference_ready` | `test_bollinger_tick_stream.py`, `test_bollinger_contract.py` |
| Retracción y revisión al enviar | `bollinger_phone_worker.py:tick` | `test_bollinger_tick_stream.py`, `test_bollinger_contract.py` |
| Alias, dedup, primer evento e inciertos | `canonical_candle`, `candle_keys`, `claim_notice` | `test_bollinger_phone_worker.py`, `test_bollinger_tick_stream.py`, `test_bollinger_contract.py` |
| Contexto descriptivo y disponibilidad temporal | `bollinger_ma_context.py`, `bollinger_price_levels.py`, `bollinger_pattern_memory.py` | Pruebas homónimas, `test_bollinger_strategy_study.py` |

Documentos de detalle: [intraminuto](BOLLINGER_INTRAMINUTE.md),
[recuperación de avisos](BOLLINGER_NOTICE_RECOVERY.md),
[salud](RADAR_HEALTH.md), [SMA](BOLLINGER_MA_CONTEXT.md),
[niveles](BOLLINGER_PRICE_LEVELS.md), [recuperación VPS](VPS_RECOVERY_2026-10-15.md)
y [configuración privada](VPS_PRIVATE_TASKS.md). Sus estados históricos y cifras
de pruebas no sustituyen comprobaciones actuales; los textos que mencionan v3
en SMA/niveles no autorizan volver de v4 a una regla anterior.


Actualizacion01/11/2026 posterior a integracion REAL: radar de varias companias,
una sola entrada total por cola armada. La solicitud inicial reserva el cupo
antesHTTP; primer fill incluso parcial excluye las demas y no repite al cerrar.
Solo rechazo/cancelacion terminal sin fills o prueba de ningun envio permite
seguir buscando; incertidumbre conserva reserva. Nueva cola solo por accion
explicita, no rollover automatico. Simulacion conserva sus reglas anteriores.

Actualizacion09/11/2026: lectura SMA de direccion y recorrido incorporada a
REAL/Estadoestrategia y tarjetasSIM. Mismas20/40/100/200HoraDiario ymetodologia
previa; fecha/preciooriginal yfaltantes visibles. Resumen de orden/pendiente,
conflictos y siguientes medias/roles/distancias es descriptivo. No convierte
medias en aprobacion/veto, prediccion de precio o targetautomatico; conserva
entrada independiente, reglaBollinger, objetivosseleccionados ystop20%. Noesperar
calculo de medias para enviar compra o aviso. Detalle BOLLINGER_MA_CONTEXT.md.

## Indicador paralelo de fuerza - 11/11/2026

Se incorpora observacion descriptiva de velocidad/aceleracion, continuidad,
expansion y volumen relativo. Las clasificaciones son experimentales, con
faltantes explicitos; no son requisito de entrada ni mueven objetivo/stop.
Observador propio y archivo independiente; sin llamadas al broker o Telegram
ni escrituras en la base de mercado. REAL y SIM muestran lecturas originales.
Detalle: [fuerza observada](MOVEMENT_STRENGTH_2026-11-11.md). Estado comprobado,
limitaciones y despliegue en CURRENT_CONTEXT, no inferir operatividad de esta nota.

Aviso actualizado 11/11/2026: el mismo mensaje añade ancho actual de Bollinger
y ritmo observado, sin filtros, espera o consultas adicionales. No confundir
ancho porcentual actual con expansión del 3% de cada borde. Datos insuficientes
se indican explícitamente. [Definiciones](BOLLINGER_NOTICE_BANDWIDTH.md).


19/11/2026: modalidad opcional REAL Ganancia escalonada (STEP10) por compania.
VPS vigila Bid fresco y niveles10/20/30; cierra al retroceso o fallback inicial10,
con stop20 prioritario. Sin venta objetivo fija en Schwab en este modo.
Los porcentajes fijos conservan su funcionamiento; no modifica estrategia ni SIM.
Detalle [Ganancia escalonada](REAL_STEP_PROFIT.md); estado de carga en CURRENT_CONTEXT.


10Dic2026, autorizacion expresa de estudio: observador ORB5_RVOL_NEAR separado
puede detectar y enviar Telegram ENESTUDIO, sin callbacks, compras, ventas
ni escrituras en senales/colaREAL. Protocolo fijado y archivos propios en
OPENING_RANGE_OBSERVATION.md. No modificar BBV, contratos, fondos, entrada
o salidas existentes. Cotizaciones faltantes no son fills/rentabilidad;
activar compras requiere nueva decision. Activacion/salud solo CURRENT.
