# Confirmacion y seguimiento de operaciones reales

8 de diciembre de 2026. Se reduce trabajo repetido del diario y se despiertan
salidas y avisos al confirmar cada ejecucion, sin esperar otras consultas.
No cambia la estrategia, contratos, objetivos, piso temprano5% o stop20%.

El diario de ordenes, sus recibos de envio y el registro de avisos pueden
reutilizar una decodificacion solo despues de leer nuevamente el archivo
cifrado completo y comprobar la identidad del proceso actual. Los bytes y
el SID deben ser exactamente iguales. No usa TTL, mtime, tamanos o permisos
guardados; el llamador obtiene una copia independiente. Un archivo nuevo,
cierre manual, lectura denegada, corrupcion o identidad distinta no hereda el
estado anterior. Los almacenes OAuth/credenciales mantienen su ruta original.
El cache opcional es acotado y nunca hace esperar por su propio mutex.

Las reservas, claims, conciliaciones, dos guardas frescas de transporte y
escrituras cifradas con fsync mantienen su serializacion. El presupuesto de
espera de2s que ya existia para el byte-lock incluye ahora tambien el mutex
entre hilos. Al agotarse no entra en la transaccion ni repite su cuerpo o un
envio HTTP. Este limite de adquisicion no constituye un plazo garantizado para
el sistema operativo, una escritura durable, DPAPI, red o ejecucion del broker.

El observador comparte una lectura actual entre la recuperacion de recibos y
la seleccion de ordenes pendientes; cada respuesta del broker se concilia
durablemente y reemplaza su fila. En ese momento despierta con Events al
monitor de salida, objetivos y avisos. Un GET posterior lento no retrasa esos
despertares. ACK sin fills no se convierte en una compra confirmada. Las
cancelaciones y ventas siguen revalidando su estado autoritativo; no se manda
un aviso por adelantado ni se espera Telegram antes de comprar o vender.

Los avisos ya entregados o reclamados se filtran desde una sola lectura actual
del registro. Solo los eventos pendientes hacen otra lectura para su claim
atomico; se conserva la comprobacion contra otro remitente concurrente y el
tratamiento de429/envio incierto. El coste de revisar el historial entregado
ya no crece con una lectura cifrada adicional por cada operacion antigua.
El registro distingue el momento del claim de delivery_finished_at, posterior
a la respuesta o fallo del remitente; ninguno prueba lectura en el telefono.

Las fases opcionales order_get/order_reconcile/exit_journal/exit_snapshot/
exit_check se guardan mediante el escritor asincrono ya existente. Cada una
retiene tambien la muestra maxima terminada, para que ciclos rapidos posteriores
no borren una espera lenta antes del heartbeat. No anade SQL o HTTP en estas
fases ni convierte una muestra en permiso. Los avisos de revision futuros
conservan codigo y tipo seguro de error, sin mensajes privados de excepciones.

Marcas de codigo: current_publication_revision=1,
bounded_storage_mutex_revision=1, order_confirmation_fast_revision=2. La carga
efectiva, resultados de pruebas y limites observados se registran en
CURRENT_CONTEXT y el diario. La causa exacta de un hueco historico sin muestras
no se deduce de una prueba posterior; el beneficio en otra operacion real se
mide al producirse esa operacion autorizada, sin enviar operaciones de prueba.
