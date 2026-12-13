# Continuidad actual de JJTrade AI

## Entrega de codigo del 13 de diciembre de 2026

El usuario solicita guardar en GitHub las mejoras acumuladas desde el checkpoint
del 9 de diciembre. Se publican codigo, pruebas y documentacion tecnica
seleccionados. El contexto operativo completo previo se conserva localmente en
exports/trade_review/2026-12-13_github_checkpoint/CURRENT_CONTEXT.before_publication.md.
Los diarios SESSION_STATE y evidencias privadas no se publican.
Validacion de publicacion:1207pruebasOK233.485s el13dic08:47:18ET, compilacion y
hashes de fuentes estables;52archivos seleccionados. Codigo c46eef3861a2cf8102c4dbd08c12f79910cd611f
publicado enmain, SHA remoto comprobado igual el13dic08:57:59ET. Confirmacion
en GITHUB_CHECKPOINT_2026-12-13.md; recibo se guarda en commit documental posterior.

## Estrategia BBV vigente y alcance autorizado

La estrategia principal es salir DESDE DENTRO de Bollinger con volatilidad en
velas de 15 minutos. La apertura oficial debe estar dentro de las bandas previas,
iniciales y actuales; se conserva direccion del precio y de la media. Primero:
ancho de las bandas de la ultima vela terminada >=0,75% de su media. Despues:
desplazamiento hacia afuera de CADA banda >=3% del ancho anterior. No esperar
al cierre de la vela nueva ni usar su ensanchamiento para salvar ancho previo.

Compras automaticas REAL: exposicion del precio fuera de la banda <=5% inclusive
del ancho ACTUAL entre bandas, en ambos lados, tambien en velas09:30/09:45.
El minimo de exposicion0,75% del ancho actual desde10:00 conserva su exencion
en las primeras dos velas oficiales. Son tres porcentajes diferentes: ancho
previo/media, apertura de cada banda/ancho previo y distancia del precio/ancho
actual. El maximo5 no es piso de ganancia ni exige esperar una salida de5%.
La cercania REAL no modifica avisos base, SIM o salidas. Revalidar en cada
lectura autoritativa y guardas actuales antes/despues de OAuth; sin nuevo I/O,
timer, plazo o identidad. Mantener el reloj original30s y frescura original.

STOP inicial20%, piso inicial5% y escalones vigentes se conservan. Los pisos
intermedios15%/25% propuestos anteriormente siguen sin implementarse; comprobar
contrato y codigo antes de prometerlos. Conservar ITM y solo primeros5OTM,
siguiente vencimiento autorizado, fondos, spread, preview y politicaSEV25.
Una primera compra confirmada excluye las otras companias; no rearmar colas
consumidas al validar. Cierres manuales y envios inciertos conservan sus guardas.

## Precision de ejecucion

Preparacion y claim de compra propios pueden persistirse juntos, con ticket
efimero de un uso emitido solo tras fsync y ligado a ledger/cuenta/solicitud.
Lo mismo para venta propia con padre, mediante un ticket distinto. No reutilizar
tras reinicio/fallo ni reenviar un envio incierto. Las dos guardas actuales,
propiedad, cantidad, reservas, permisos, calendario y recuperacion unica siguen.
La recuperacion exacta cotiza el contrato autorizado sin repetir todo el catalogo,
manteniendo inventario5OTM, preview y controles. Busquedas fallidas del mismo
evento/cantidad tienen ritmo no bloqueante0,75s; la primera es inmediata.
Clientes Data del mismo proceso comparten espaciado/RetryAfter. No se omiten
rechazos del broker ni se amplian frescura o ventana de entrada.

## Investigacion independiente

BBV activa y candidata ORB son estrategias distintas. El usuario aclaro que el
estudio profundo solicitado era de BBV: scripts/study_bbv_precision.py y
study_bbv_refinements.py son la investigacion corregida. Los estudios de ORB
se conservan separadamente. ORB5_RVOL_NEAR_OBSERVATION_V1 solo observa y envia
avisos EN ESTUDIO; no compra/vende ni escribe senales/cola de la operativa.
Usa archivos locales de mercado/opciones en solo lectura y estado propio.
Faltantes son desconocidos, no operaciones ganadoras o perdedoras.

Los playbacks de subyacente no prueban +10% del contrato ni fills. La cercania5
fue autorizada para REAL tras estudio exploratorio; esa muestra tambien pierde
movimientos favorables y no demuestra mejora de rentabilidad o primera compra.
No activar impulso25 o ambas aperturas5. Seguir evidencia prospectiva y Bid/Ask
de contratos, distinguiendo segundos reales de una referencia OHLC de un minuto.

## Validacion y activacion historicas

La suite de carga de cercania termino con1195pruebas correctas y hashes estables.
Carga protegida comprobada12dic08:56:12ET: revisioncalidad2/maximo5, control
restaurado, cola/diario conservados, sin rearmar ni enviar ordenes de prueba.
Solo REAL/UI recargados; mercado, watch y observador preservados. La separacion
previa0,75 ya se habia cargado11dic16:28:39ET con1172pruebas. Son verificaciones
historicas, no salud actual ni garantia de funcionamiento en otra sesion.

Guardar en GitHub no reinicia servicios, reconecta cuentas, activa compras ni
envia mensajes. Verificar procesos/heartbeat/recepcion actuales antes de afirmar
operacion. Evidencia completa solo en exports/trade_review y diarios locales.
Validacion de esta publicacion y confirmacion remota: GITHUB_CHECKPOINT_2026-12-13.md.

## Respaldo y siguiente paso

El respaldo comprimido de noviembre conserva snapshot18nov y NO incorpora las
mejoras posteriores. Su copia al PC personal seguia pendiente; se indico usar
unidades locales redirigidas por RDP al fallar pegar. No se creo respaldo nuevo
ni se comprobo transferencia/integridad recibida al preparar este checkpoint.
GitHub conserva fuentes seleccionadas, no credenciales, bases o respaldo completo.

Siguiente: comprobar la siguiente sesion con seleccion habitual y medir deteccion,
HTTP/fill y salidas reales; no usar una cola consumida para pruebas. Conservar
privados backups/configuracion/DPAPI/datos y consultar diarios locales antes de
inferir estados de cuenta o instalacion desde un clon publicado.
