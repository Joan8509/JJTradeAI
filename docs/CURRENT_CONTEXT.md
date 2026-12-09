# Continuidad actual de JJTrade AI

Actualizado 2026-12-08T20:30:19-05:00. Usuario solicita guardar las ultimas mejoras en GitHub.
Codigo, pruebas y documentacion revisados; 793 pruebas de 60 modulos aprobadas en 138.14 segundos.
Codigo publicado en main: e59558cc84bb68977abec18d7119c1cb5054212f. SHA remoto comprobado
2026-12-09 06:00 ET. El recibo documental se guarda despues. Detalle en
[GITHUB_CHECKPOINT_2026-12-08.md](GITHUB_CHECKPOINT_2026-12-08.md).
Contexto operativo completo previo y diarios conservados localmente en
exports/trade_review/2026-12-08_github_checkpoint/CURRENT_CONTEXT.before.md y
docs/SESSION_STATE_2026-12-08.md. No inferir datos privados desde este resumen.

## Contrato vigente y prioridades

Leer [STRATEGY_OPERATING_CONTRACT.md](STRATEGY_OPERATING_CONTRACT.md).
Detectar BBV15min y entrar inmediatamente cuando la senal sea valida y operable,
sin esperar Telegram, cierre de vela o agotar la ventana. V9:30s desde primera
estrategia COMPLETA, sin renovar reloj por relecturas. Apertura dentro de bandas
previas, iniciales y actuales; expansion minima3% por cada banda, precio fuera,
direccion/media y frescura conservadas. REAL exige exposicion0.75%del ancho
actual desde10:00; exentas solo las velas oficiales09:30/09:45. Avisos base y
SIM conservan sus reglas. No convertir estudios en filtros de entrada.

Contratos ITM preferidos y primeros cinco OTM, sin ampliar a strikes mas lejanos;
rangos, spread, fondos/cargos y preview exacto vigentes. Si la fecha primaria
no tiene contrato valido/asequible, probar solo el siguiente vencimiento listado.
No eludir SEV25 ni otros rechazos del broker. Una recuperacion acotada requiere
cancelacion confirmada sin fills o prueba durable exacta de que no hubo envio;
nunca repetir un POST incierto ni extender los30s. Primera compra consume la
cola y excluye otras companias; un cierre manual no rearma entradas.

Objetivos fijos mantienen LIMIT en broker sobre fill real. STEP10 vigila Bid
desde la VPS y conserva revision2: piso temprano5% tras margen valido de un
tick sobre umbral redondeado; sin metadata, superar umbral exacto. FALLBACK10
actual vende al primer toque10 sin extension; superados los hitos protege
10/20/30, nunca reduce pisos. STOP20 local tiene prioridad. No STOP/OCO nativo;
cotizacion reciente, cantidad libre, cancelacion/confirmacion y guardas frescas
siguen obligatorias. Referencia [REAL_STEP_PROFIT.md](REAL_STEP_PROFIT.md).

## Propuesta aclarada, aun SIN aplicar

08Dic19:26ET: usuario define tocar20sin superar ->proteger15; superar20(p.ej23)
->proteger20; tocar30->25, superar30->30, sucesivamente. Conservar piso5 y
stopinicial20, sin bajar pisos ya protegidos. No es trailing continuo de5.
Usuario estaba aclarando y habia pedido mantener comportamiento actual; no
implementar por una confirmacion conceptual o por guardar en GitHub. Futuro
cambio expreso debe conciliar FALLBACK10 y rejilla real. Ningun codigo de
estos escalones intermedios se ha implementado ni cargado.

## Mejoras incluidas y evidencia

[REAL_MONITOR_CONFIRMATION_FAST.md](REAL_MONITOR_CONFIRMATION_FAST.md):
fill durable despierta salidas/avisos antes del siguienteGET; historial de avisos
sin relectura por cada evento entregado; decoder opt-in SOLOtras bytes actuales
ySIDiguales; OAuth excluido. Mutexlocal+byte-lock comparte2s de adquisicion;
claims, escrituras y dos guardas nuevas preservados. Marcas confirmacion2,
publication1,mutex1. No confundir presupuesto de lock con plazo total de orden.
[REAL_EXIT_DISPATCH_RECOVERY.md](REAL_EXIT_DISPATCH_RECOVERY.md): preflight
activo y recuperacion unica solo con prueba durable de noHTTP/quote nueva.
[REAL_ENTRY_ACTIVE_PREFLIGHT.md](REAL_ENTRY_ACTIVE_PREFLIGHT.md),
[REAL_ENTRY_CATALOG_RECOVERY.md](REAL_ENTRY_CATALOG_RECOVERY.md) y
[REAL_ENTRY_DEFERRED_DIAGNOSTICS.md](REAL_ENTRY_DEFERRED_DIAGNOSTICS.md)
detallan menos I/O repetido, fechas permitidas y diagnosticos fuera de compra.
[REAL_ENTRY_TIMING_ARCHIVE.md](REAL_ENTRY_TIMING_ARCHIVE.md) archiva fases
asincronamente. delivery_finished_at separa retornodelsender de at(claim);
ninguno demuestra lectura en telefono. No atribuir huecos historicos sin prueba.
Navegacion REAL, reconexion/preavisos y estado operativo simplificados; no
cambiar autorizaciones, seleccionar cuenta o rearmar por actualizar pantalla.

## Estado comprobado con fecha y limites

Ultima auditoria operativa08Dic20:00ET, HISTORICA: procesos identificados,
Cuenta/DatosCURRENT, receptorIEXconectado, siete monitores actuales sin errores,
blockers[],readytrue y marcas de mejoras cargadas. Cola de08Dic consumida;
NO habia nueva preparacion activada para09Dic. Usuario informado de activar
la preparacion para la proxima sesion. No rearmar automaticamente descartadas.
Primera lectura SQL auxiliar excedio50ms; segundo pase completo correcto.
Sin cambios de presupuesto de trading. No promete salud futura ni tiempo de
ejecucion de broker. Medir siguiente trade autorizado por deteccion/POST/fill/
salida/aviso; no equiparar heartbeat a latencia de entrada.

## Continuidad y siguiente paso

Estudio ORB/estrategias adicionales EN PAUSA por usuario; ninguna nueva
estrategia activada. Radar nocturno distinto de opciones regulares; no se
contrato suscripcion de pago. Datos TC2000NasdaqBasic/prepost eIEX no son identicos.
Credenciales, cuentas, trades, bases/DPAPI, configuracion privada y diarios
fuera deGit.79documentos historicos locales fuera de la seleccion, preservados.
Guardado NO reinicia servicios, arma colas, envia ordenes o prueba Telegram.
Siguiente: conservar recibo de publicacion y medir proxima operacion autorizada. Antes de
afirmar funcionamiento actual volver a comprobar proceso/heartbeat/conexion.

Publicacion comprobada 2026-12-09T06:01:33-05:00. Sin reinicios ni cambios operativos por guardar.
