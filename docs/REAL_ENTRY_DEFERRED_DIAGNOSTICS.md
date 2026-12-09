# Diagnosticos fuera del camino de compra REAL

3 de diciembre de 2026. El analisis informativo de contratos descartados deja
de preceder la siguiente fecha o compania. La seleccion canonica, los fondos,
la preview y cada revalidacion de senal siguen siendo sincronicos y obligatorios.
Solo se difiere la explicacion de un descarte ya decidido.

La factoria REAL activa `defer_contract_diagnostics=True`. El publicador entrega
en memoria la respuesta original, fecha, precios del detector y sus timestamps
a una cola de hasta 16 trabajos. Una unica tarea del worker procesa un trabajo
por vuelta. Nunca consulta senales, precios nuevos, cuenta, broker ni archivos
de trading para explicar esa respuesta. La evidencia usa sus fechas originales;
no se convierte un precio viejo en una cotizacion actual. SIM/manual mantienen
el comportamiento anterior. Sin trabajos, la tarea no hace I/O.

La entrega y publicacion de resultados no esperan los mutex informativos. Si
hay contencion o la cola esta llena, puede faltar un diagnostico. No cambia la
seleccion ni su error y no significa que no hubo consulta o senal. Se conservan
hasta 128 informes de entrega; el primer fallo conserva su propio informe una
vez asociado aunque informes posteriores desplacen la cache. La pantalla puede
ver inicialmente un fallo sin el desglose y recibirlo en un heartbeat posterior.
Una tarea lenta no retiene el hilo de entrada o el de salida. Su heartbeat/error
es informativo, sin convertirse en un nuevo requisito para comprar.

Los contadores y el estado de `OptionEvidenceRecorder` tampoco esperan su mutex
informativo para publicar una cotizacion o intento de posicion. Un contador
puede omitir una actualizacion concurrente; los paquetes aceptados conservan
su escritura asincrona y timestamps originales. No se anaden consultas HTTP,
escrituras en el hilo de entrada, reintentos de orden ni permisos cacheados.

Marcadores: `worker.entry_deferred_diagnostics_revision=1` y
`option_evidence_nonblocking_revision=1`. No cambia Bollinger, admision REAL,
ITM/cinco OTM, dos fechas/maximo de previews, plazo original, primera compania,
incertidumbre, objetivos, stop20 o proteccion5 escalonada. Pruebas con bloqueos
inyectados demuestran aislamiento local, no una nueva medicion de senal a fill
en mercado. Carga efectiva y comprobaciones: CURRENT_CONTEXT y registro diario.
