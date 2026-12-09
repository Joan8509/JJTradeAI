# Prioridades operativas confirmadas26Nov2026

El usuario ratifica cuatro resultados: detectar la estrategia vigente, entrar
rapidamente cuando sea valida y operable, gestionar la salida segun el objetivo
elegido o el stop20%, y continuar enviando avisos de las detecciones.

La interfaz y Telegram no deben detener el detector ni las compras/ventas.
El aviso no es permiso de orden. Los fallos transitorios se deben recuperar en
su componente conservando tiempos y pruebas originales, sin rearmar una senal
vencida ni repetir una orden de resultado incierto. Las salidas deben mantener
su seguimiento aunque una nueva entrada o una notificacion esten pendientes.

Conservar estrategia, contratos, fondos disponibles, autorizacion y controles
del broker. Un impedimento autentico requiere motivo y accion claros; no se
convierte en permiso por ocultarlo o ampliar la edad de una cotizacion.

Supervision26Nov: un estado con blockers nunca debe publicar ready_to_arm=True.
El host conserva el ultimo fallo con etapa, tipo, errno/winerror y fecha, aun
despues de recuperarse, sin mensajes de error, respuestas privadas ni locales.
Una excepcion no se reintenta dentro del mismo ciclo ni reinicia monitores;
el supervisor mantiene su siguiente ciclo normal. No cambia admision, entradas,
salidas o Telegram. host_error_diagnostics_revision=1. Pruebas/carga efectiva
solo en CURRENT_CONTEXT y diario; la instrumentacion no demuestra que se haya
resuelto la causa historica de un error no registrado.

Durante la observacion26Nov se capturaron dos PermissionError/Winerror5 en la
etapa STATUS_PUBLICATION, recuperados despues sin tocar autorizacion/monitores.
No atribuirlos a antivirus o lector concreto sin evidencia. La correccion
status_publication_isolation_revision=1 aisla solo OSError de acceso/comparticion
(Win5/32/33, o PermissionError13 sin winerror) en ESA etapa informativa.
No republica inmediatamente un fallo del ejecutor por ese problema de pantalla;
el siguiente ciclo normal intenta un estado nuevo. Mantiene la fecha original
del documento anterior: si envejece, la UI sigue mostrandolo no vigente.
Control/cuenta/diario, errores desconocidos, disco lleno o formato invalido
conservan revision; no se ocultan. No cambia validaciones ni monitores reales.

Revision integral26Nov posterior: el almacenamiento de comandos manuales se
procesa en un rol independiente en REAL (manual_command_isolation_revision=1).
Una lectura lenta o fallida de ese archivo no precede la vigilancia de precios,
observacion de ordenes o entrada. Error y vigencia del rol quedan visibles en
worker.errors.commands/commands_current; no se presentan como fallos del stop.
La solicitud manual conserva su registro, propiedad y cierre idempotente. Una
venta real sigue coordinando reservas y cancelaciones con las demas salidas.

entry_symbol_isolation_revision=1 limita el backoff transitorio sin Retry-After
de catalogo/entrada al instrumento y consulta afectados. Otros simbolos pueden
seguir evaluandose. Se conserva la pausa15s para esa consulta, posicion1s,
espaciado REST y reglas globales de autorizacion/403/429/errores desconocidos.
Un Retry-After explicito no se convierte en excepcion por simbolo. SIM conserva
su comportamiento previo. No flexibiliza fondos, frescura o estrategia.

Cobertura de revision: tick/referencia/reloj original y origen dentro de BB;
despertar de entrada y preparacion; fondos y preview exacto; envio/recepcion
incierta; primera compra y exclusiones; fills parciales; objetivo nativo;
STOP20, STEP10 y reconciliacion de cierre manual; canales/UI independientes;
heartbeat, autorizacion y publicacion. La evidencia de pruebas y carga queda
en CURRENT_CONTEXT y revision privada2026-11-26_pipeline_audit. Pruebas con
fallos inyectados no demuestran futura latencia ni ejecucion de un broker.
