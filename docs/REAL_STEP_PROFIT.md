# Ganancia escalonada en REAL

Seleccion por compania en REAL > Preparar companias > Objetivo. Etiqueta:
**Ganancia escalonada**; identificador interno STEP10. Es una alternativa
voluntaria a los porcentajes fijos, sin cambiar las selecciones existentes.

Se calcula sobre el costo medio confirmado del contrato y cotizaciones Bid
actuales de ese mismo contrato. Espera el cierre de la compra para fijar su
costo. Desde la revision5 autorizada16Dic: al superar estrictamente +2,5%
activa proteccion al precio de compra (0% bruto). El toque exacto2,5 no arma.
Al alcanzar +10% redondeado hacia arriba al tick valido, sube el piso a+5%
y deja continuar; no vende inmediatamente al primer toque10. Al alcanzar
+15%, protege +10%; +20% protege +15%; +25% protege +20%, y asi cada5 puntos.
Ejemplo8/4/15: sigue abierta al retroceder a4 y luego arma10.
0bruto no significa resultado netocero tras costes y ejecucion.
Esta tabla sustituye la escalera superior previa. Solicita venta al volver
al piso activado; no usa cotizaciones futuras para decidir.
Si falta el incremento de precio, utiliza el porcentaje exacto como referencia
y los precios Bid observados para la orden, sin inventar un tick.
Una cotizacion repetida en el maximo no es retroceso, aunque el redondeo
del piso coincida con ese precio en contratos baratos o costo medio fraccional.
Exige Bid inferior al maximo observado y en el piso o por debajo para salir.

El ejecutor de la VPS vigila los escalones; no coloca una venta fija del 10%
en Schwab para esta modalidad. Conserva el stop local del 20%, que tiene
prioridad. Cotizacion de menos de tres segundos para decidir y despachar.
La salida utiliza el protocolo LIMIT al Bid disponible, reserva de cantidad,
conciliacion de fills y confirmacion terminal antes de reemplazar. Si el Bid
baja con una venta pendiente, solicita cancelacion y espera confirmacion antes
de vender el remanente. Un envio incierto no se duplica.

Estado de escalones y disparador persistidos bajo el mutex del diario antes
del envio. Reconectar no baja el nivel guardado. Mantiene la deteccion de
cierres manuales y la exclusion del resto de companias tras la primera entrada.
La seleccion exige un ejecutor que publique step_profit_revision=5. El estado
persistido anterior conserva todos sus pisos, incluido5, sin reducirlos a0; una cotizacion
duplicada/vieja no migra ni dispara. No se arma retroactivamente desde un pico
viejo. floor_bid=None significa no armado; floor_bid persistido con floor_pct0
significa equilibrio protegido. El diario registra esa activacion aunque el
porcentaje siga siendo0. Nuevas cotizaciones migran revision del estado.

Refuerzo20Nov: si una venta escalonada queda incierta o pendiente de confirmacion,
el monitor conserva un estado visible entre ciclos y el canal de avisos lo
identifica como salida escalonada pendiente. No se oculta al revisar otra quote
ni se repite un POST incierto. step_exit_watch_revision=1 indica este seguimiento.

El nivel es un disparador de salida, no un precio minimo de ejecucion. Una
cotizacion puede saltar niveles y una LIMIT puede quedar pendiente; este modo
depende de la VPS y su conexion. Los porcentajes fijos conservan su venta
objetivo en Schwab y su funcionamiento previo. No cambia SIM ni la estrategia
de entrada. Elegir STEP10 no agrega consultas ni esperas a la compra.

El estudio previo es exploratorio y no demuestra superioridad frente al fijo:
[estudio y limitaciones](PROFIT_STEP_RESEARCH_2026-11-19.md). Validacion y
despliegue efectivamente comprobados se registran en CURRENT_CONTEXT.
