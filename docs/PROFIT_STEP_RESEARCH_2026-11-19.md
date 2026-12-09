# Investigacion de objetivos por escalones

Peticion19Nov: estudiar si continuar por10/20/30% permite aprovechar movimientos
con una salida rapida y conservar el10% cuando no hay continuacion. Autorizacion
de estudio, sin activar una modalidad de salida nueva en REAL ni SIM.

Se preparo un comparador causal fuera del ejecutor para FIXED10, STEP10 y una
variante conservadora: en el primer cruce10 solo continua si el Bid ya supera
el piso redondeado por un tick; de lo contrario conserva la salida10. No utiliza
quotes futuras para decidir mantener, ni deduce la prima del subyacente.

Los datos disponibles tienen seguimiento incompleto despues de cierres reales.
Solo cinco pares tienen comparacion continua completa a250ms; una diferencia
favorable historica depende de una ultima quote/rebote y no valida superioridad.
No se cuentan las observaciones como operaciones ni los casos censurados como
perdidas o ceros. Los antiguos trades SIM no prueban la actual estrategia V9.

Hallazgo de ejecucion: un LIMIT nativo puede ejecutarse sin que el Bid capturado
llegue a su precio. Una salida local disparada por Bid no es equivalente al
objetivo fijo ya puesto en Schwab. No conviene dejar LIMIT10 y tratar de moverlo
despues del cruce; puede estar ejecutado. El protocolo de una futura modalidad
debe elegirse y verificarse antes, conservando reservas y cierre unico.

Se mantienen REAL con su objetivo elegido/stop20% y la simulacion existente.
El siguiente estudio requiere cotizaciones del mismo contrato despues del cierre
original y sesiones independientes, con presupuesto de datos que no compita con
las entradas. No se activo captura extendida ni un observador nuevo. No se
promete simultaneamente precio minimo10% y ejecucion inmediata ante saltos.

Validacion:19pruebas aisladas del modelo, inputs congelados con SHA256 y copia
SQLite de SIM consistente. Los modelos al siguiente Bid son sensibilidad de
quotes con tamanos/latencia, NO fills de LIMIT ni pruebas del broker. Fuentes
del ejecutor identicas al despliegue previo; sin ordenes, HTTP aSchwab, avisos,
reinicios, tareas nuevas o cambios a compra/salidas REAL/SIM por este estudio.

Resultados privados y limites detallados:
exports/trade_review/2026-11-19_profit_steps/REPORT.md,
preregister.json, coverage.csv, results.json, paired.json yvalidation.json.

Fuentes: [Schwab: stop yprecio de ejecucion](https://www.schwab.com/learn/story/help-protect-your-position-using-stop-orders),
[Schwab: stop-limit](https://www.schwab.com/content/how-to-place-stop-limit-order).
Disponibilidad API exacta para una escalera nativa de opciones no verificada.

Laboratorio posterior:32pruebas aisladas (19modelo+13protocolo) aprobadas.
Prueba reinicio simulado con Vault de memoria, parciales, ACKincierto, ventaunica,
STOP tras cancelacion terminal, cierre manual y rechazo sin reenvios ilimitados.
Solo Mock: no prueba persistencia real en disco, caidaOS o latenciaSchwab.
Sin activacion nueva REAL/SIM. Detalle privado EXECUTION_LAB_REPORT.md y
execution_lab_validation.json en la misma revision; tiempos locales sinteticos
no representan tiempo de fill en el broker.
