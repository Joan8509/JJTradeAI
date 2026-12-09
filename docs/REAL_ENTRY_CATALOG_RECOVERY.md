# Recuperacion de contratos en REAL

La preparacion anticipada conserva el calendario completo y el inventario de
strikes de Schwab. Antes, el refresco por lotes podia consultar solo contratos
que habian tenido cotizacion normalizable en aquel catalogo. Un contrato con
Bid o tamaño cero podia quedar fuera del lote aunque despues volviera a cotizar.

Con `ManualMarketData.entry_catalog_recovery=True`, habilitado solo por la
factoria REAL, se compara el inventario del vencimiento seleccionado con los
strikes representados en los contratos normalizados. Si faltan strikes, se usa
el GET existente de la cadena completa de ese vencimiento. No se inventan
identidades ni precios para incorporarlos a un lote. El calendario completo
mantiene su vigencia anterior y la escalera sin filtrar sigue determinando los
primeros cinco OTM. Un sexto OTM no se convierte en primero porque falten quotes.

Ese mismo modo reduce la reutilizacion de cotizaciones del catalogo de cinco
segundos a menos de un segundo. Una respuesta sin contratos elegibles se vuelve
a consultar en los turnos habituales al vencer ese plazo. No agrega un bucle
HTTP, adelanta el limitador compartido, ignora Retry-After ni renueva relojes de
la señal. SIM/manual conservan su configuracion anterior.

La seleccion vacia conserva un diagnostico acotado en el estado cifrado REAL:
razones, precios, timestamps, referencias del detector/broker e inventario.
El primer fallo conserva su propia evidencia aunque cambien intentos posteriores.
Las cotizaciones rechazadas normalizadas cercanas al precio, hasta 200 por
respuesta, se entregan en memoria al escritor opcional existente como
`ENTRY_REJECTED`. El escritor guarda fuera del hilo de entrada y deduplica por
cotizacion/contrato/señal. No se solicita otra cotizacion para diagnosticar;
un fallo del observador no modifica el descarte ni permite una compra.

Estos cambios corrigen caminos reproducibles del codigo; no demuestran por si
solos el motivo exacto de una respuesta historica cuyas quotes no se conservaron.
Los contratos deben seguir cumpliendo Ask, spread, vencimiento, moneyness,
frescura, identidad, fondos y preview originales. Estrategia, objetivos, stop20%,
SEV25 y consumo de la cola con primera compra confirmada se conservan.

Regresiones y carga efectiva se registran en CURRENT_CONTEXT y diario30Nov.
El host cargado publica `entry_catalog_recovery_revision=1`.

## Preferencia ITM solicitada el 30Nov

La seleccion REAL da prioridad a ITM despues de descartar contratos no elegibles
y primas superiores al disponible. Dentro de ITM y OTM mantiene la cercania
anterior. Un ITM fuera de rango, ausente o no asequible permite seleccionar el
OTM permitido en el mismo intento. Se mantienen los primeros cinco strikes OTM;
la peticion de admitir OTM no elimina ese limite anterior. El rechazo explicito
del preview por fondos conserva su alternativa mas barata y maximo de dos
previews. No agrega consultas ni esperas; la seleccion SIM no cambia.
El host cargado publica `entry_itm_preference_revision=1`; pruebas y carga
efectiva se registran en CURRENT_CONTEXT y el diario.

## Siguiente vencimiento autorizado el 30Nov

La busqueda automatica REAL conserva la primera fecha como prioridad. Si no hay
contrato elegible/asequible, intenta una unica fecha adicional: la siguiente
explicitamente listada en el calendario completo vigente. Respeta el descarte
de vencimiento de hoy despues14ET. No inventa dias ni salta a una tercera fecha.
El modo opt-in del proveedor REAL pasa la fecha elegida tanto al refresco del
catalogo como a la revalidacion final del mismo contrato. Manual/SIM no cambian.

La segunda consulta exige la misma senal original aun vigente. Comparte con la
primera fecha el maximo existente de dos previews: un rechazo explicito por
fondos puede permitir alternativa, mientras avisos, otros rechazos y transporte
incierto terminan el intento. No reenvia compras ni renueva el plazo de30s.
Rango, spread, ITM/primeros5OTM, cantidad, fondos/costes exactos y salidas se
conservan. Marcador del host `entry_next_expiration_revision=1`; pruebas y
carga efectiva se registran en CURRENT_CONTEXT y el diario.

## Consulta conjunta y reutilizacion acotada del 30Nov

Usuario ratifica conservar cinco primeros OTM. La mejora modifica transporte,
sin ampliar rangos, moneyness, saldo, cantidad, preview o estrategia. El modo
REAL `entry_two_expiry_batches` solicita ambas fechas autorizadas en un solo
GET de quotes existente solo si caben completas en49opciones+subyacente y ambas
escaleras estan representadas. Inventario incompleto o exceso de tamanio conserva
la ruta primaria anterior, sin truncar ni excluir contratos por prima previa.

`ManualChain.quoted_expirations` registra fechas de la respuesta efectiva y se
distingue de `expirations`, calendario completo. Un refresco de solo una fecha
no se presenta como nuevas quotes de la otra. La cadena completa fria tambien
registra las fechas efectivamente devueltas. Cotizaciones faltantes/invalidas
no conservan sus precios anteriores.

El proveedor REAL puede reutilizar la respuesta recibida para el segundo
vencimiento del MISMO intento si cubre esa fecha y han pasado menos de1s desde
su recepcion monotonic. Revisa ese plazo de nuevo tras leer fondos, y valida
senal/reloj/cotizacion exacta con los controles originales. No cambia timestamps
del broker, vigencia de calendario ni max2previews. Respuesta envejecida o sin
cobertura exige consulta habitual. Primario valido sigue teniendo prioridad;
avisos/rechazos/429 no se eluden con una segunda fecha.

Marcador preparado `entry_two_expiry_quote_revision=1`, opt-in de la factoria
REAL. Defaults SIM/manual permanecen anteriores. Es una reduccion de viajes
de red cuando se cumplen las condiciones; no representa medida de latencia
productiva ni garantiza que exista contrato asequible. Pruebas y carga efectiva
solo en CURRENT_CONTEXT y diario30Nov.
