# Referencias auxiliares del detector - diciembre2026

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
