# Referencias auxiliares del detector - diciembre2026

## Periodos cerrados sin ultimo minuto - 15 diciembre

La ausencia del ultimo minuto exacto no permite usar sin prueba una fila local
anterior. ReferenceRecovery revision3 solicita el periodo completo al mismo
proveedor/feed. Tras recibir toda la respuesta y guardar solo minutos reales
faltantes, registra su ultimo timestamp/cierre si coincide con la fila local
actual, dentro de una transaccion corta sin HTTP. El recibo identifica fuente,
simbolo, periodo y fecha de consulta posterior al cierre. No crea minutos.

ReferenceReader revision3 y el lector sincrono verifican ese recibo cuando
falta el minuto exacto. Cambio del ultimo timestamp/cierre local lo invalida;
un periodo vacio sigue bloqueado. No se cambia apertura, scope ni los veinte
periodos, condiciones de Bollinger, relojes, precios frescos o deduplicacion.
La recuperacion no emite senales: un nuevo tick vigente debe evaluarse por el
hilo ordenado. Se conserva el recuperador limitado existente, sin REST nuevo
en el camino de entrada. Carga efectiva y validacion: CURRENT_CONTEXT/diario.

## Preparacion antes de apertura - 14 diciembre

Se prepara el calendario del dia NY actual y siguiente al arrancar y cada
segundo en el loop existente. El precio no dispara la primera solicitud del
nuevo dia tras un fin de semana. Las llamadas poll son no bloqueantes y usan
el mismo pool acotado; no agregan SQL o HTTP al hilo de precios. No cambian el
calendario aplicado a la geometria: observe sigue consultando su dia exacto.

La preparacion no borra missed_openings ni revive velas perdidas, no publica
senales desde un hilo auxiliar y no sustituye precios tardios por apertura.
Si la lectura no esta lista, los rechazos existentes siguen vigentes. Recibos
y timing indican session_reference_warmup_revision1; no inferir carga desde
este documento. Estado comprobado en CURRENT_CONTEXT y registro diario.

El collector de produccion activa ReferenceInputs al crear el worker rapido.
Calendario oficial, veinte cierres requeridos, apertura oficial recuperada y
relojes durables se consultan en cuatro hilos auxiliares fijos. Sus conexiones
SQLite son RO, con transaccion nueva/rollback por lectura; no consultan mercado,
cuenta, broker ni Telegram. Busy/locked/interrupt no renuevan un resultado.

El hilo ordenado de precios consulta resultados ya publicados mediante poll
no bloqueante. Si faltan, conserva la espera para esa referencia y continua
procesando los demas mensajes. No existe fallback SQL sincrono en produccion.
La cola auxiliar admite128tareas y el mapa512resultados; las solicitudes se
coalescen por tipo, simbolo, vela y generacion. No crea nuevos hilos al atascarse.

Los commits oficiales incrementan la revision de la referencia del simbolo.
Una lectura iniciada con una revision anterior no se aplica a la nueva. Las
barras pendientes siguen impidiendo usar referencias potencialmente anteriores.
Los resultados no mutan estados de precios desde los hilos auxiliares: solo
el hilo de trades aplica historia, apertura, relojes y correcciones en orden.

Al esperar referencias se mantienen los precios observados con sus timestamps
originales y el replay causal acotado existente. No se renuevan los30s de
primera estrategia completa, no se autoriza un precio de mas de3s y una
actualizacion de referencias por si sola no genera una senal. Se necesita un
tick real nuevo. Relojes por lado, deduplicacion, scope y condiciones siguen.

Si no hubo calendario oficial al observar la primera apertura, un precio
posterior no puede sustituirla. Se conserva la incertidumbre y la recuperacion
oficial, sin inventar un cruce faltante tras reconectar. Apertura fuera,
cuarentena por correccion, periodos ausentes y falta de ultimo cierre siguen
impidiendo senales. El calendario usa la misma interpretacion diaria previa.

El recibo loaded.json conserva version y hashes, con
async_reference_inputs_revision1 y referencia al SHA del modulo nuevo.
El pool publica revision2, que incluye normalizar aUTC la clave de apertura
oficial aun cuando la vela del calendario este expresada en horaNuevaYork.
ingest timing publica conteos de trabajadores/resultados/errores, sin precios
ni respuestas privadas. Los adaptadores sincronos de pruebas permiten comparar
la matematica anterior; la fabrica en vivo elige explicitamente el modo nuevo.

El playback aislado de datos retenidos y referencias canonicas, con resultados
ya preparados y sin cola interna simulada, no mide el tiempo real de compra,
entrega al telefono o rentabilidad. Carga y observaciones efectivas se registran
en CURRENT_CONTEXT y el diario. No inferir despliegue por existir este archivo.
