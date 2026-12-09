# Ganancia escalonada en REAL

Seleccion por compania en REAL > Preparar companias > Objetivo. Etiqueta:
**Ganancia escalonada**; identificador interno STEP10. Es una alternativa
voluntaria a los porcentajes fijos, sin cambiar las selecciones existentes.

Se calcula sobre el costo medio confirmado del contrato y cotizaciones Bid
actuales de ese mismo contrato. Espera el cierre de la compra para fijar su
costo. Desde la revision2 autorizada03Dic, activa un primer piso de proteccion
del5% al superar el umbral5 redondeado hacia arriba por al menos un tick valido.
Si no existe metadata de incremento, exige Bid estrictamente superior al5%
exacto, sin inventar tick. El primer toque5 no activa ni vende; despues de
armarse, un retroceso al piso o por debajo solicita venta alBid disponible.
Para contratos baratos la rejilla puede representar un porcentaje superior
al5% nominal. Porcentaje sobre prima antes de comisiones, no ganancia neta.

Si el primer cruce del 10% no deja un tick adicional disponible, solicita
la venta inmediatamente, incluso si ya habia un piso5. Si deja margen, activa
el nivel 10% y deja continuar.
Al superar los siguientes niveles activa 20%, 30%, etc.; solicita venta al
volver al ultimo nivel activado. No usa cotizaciones futuras para decidir.
Si falta el incremento de precio, utiliza el porcentaje exacto como referencia
y los precios Bid observados para la orden, sin inventar un tick.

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
La seleccion exige un ejecutor que publique step_profit_revision=2. El estado
persistido anterior conserva sus pisos10/20/30 sin reducirlos a5; una cotizacion
duplicada/vieja no migra ni dispara. No se arma retroactivamente desde un pico
viejo que no tenia proteccion5. Nuevas cotizaciones migran revision del estado.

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
