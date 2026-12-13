# Preparacion y consultas de entrada REAL - 10 diciembre de 2026

La primera busqueda de una senal nueva sigue siendo inmediata. Si una busqueda
termina sin contrato admisible o sin fondos suficientes, el mismo evento y
cantidad esperan hasta 0.75 segundos antes de otra busqueda. El ritmo es una
decision informativa en memoria, no un resultado de seleccion conservado: se
lee la senal actual antes de decidir, cada nueva senal/compania es independiente,
y la espera no renueva los 30 segundos originales. No espera mutex ni bloquea
a las otras companias, las salidas o los avisos. El mapa esta acotado a 128.
Errores del proveedor conservan su propio Retry-After; no se ocultan con este
ritmo ni se convierten en permiso para repetir HTTP. La recuperacion exacta
ya autorizada queda fuera del ritmo de descubrimiento.

Una recuperacion de entrada con prueba durable de no ejecucion conserva su
contrato, cantidad, senal, vencimiento y limite de intentos. En lugar de buscar
otra vez todo el vencimiento, obtiene la cotizacion de ese contrato y de su
subyacente. La respuesta conserva inventario de strikes y calendario completos:
los cinco primeros OTM, seleccion temporal, rango, spread, fondos y preview se
comprueban normalmente. Un sexto OTM no se convierte en el primero por recibir
una sola cotizacion. Falta de metadata usa la recuperacion existente de identidad,
nunca datos inventados o un contrato distinto. Un preview nuevo sigue siendo
obligatorio; cotizaciones y senal conservan sus timestamps y frescura originales.

## Escritura conjunta de preparacion y reserva

La fabrica REAL activa una ruta que crea PREPARED y SUBMITTING en una sola
transaccion cifrada durable. Conserva ambos eventos y todas las comprobaciones
de cuenta, identidad, exposicion, retenciones, reservas, cantidad, precio,
vencimiento y recuperacion de la preparacion y de begin_submit. No reutiliza
filas existentes ni adopta solicitudes de un proceso anterior.

Antes de publicar, registra exclusivamente la propiedad efimera de esta llamada
activa para que un refresco concurrente de cuenta pueda reconocer la reserva.
Solo despues de guardar/fsync/reemplazar emite un ticket en memoria ligado a
ese ledger, cuenta, solicitud y proceso. El ticket se consume una sola vez
bajo mutex. Copias informativas no cambian su contenido. No sobrevive a un
reinicio; una fila SUBMITTING abandonada sigue siendo incierta, no reenviable.
Si falla el guardado no se emite ticket, se retira la propiedad efimera y no se
llama al transporte. Si falla la concesion posterior y el gateway aun no se ha
invocado, se guarda la prueba de noHTTP en esa solicitud exacta.

El ticket no concede permiso al broker. Las dos guardas de transporte siguen
leyendo el diario actual y comprobando senal, precio, identidad, propiedad y
preview antes y despues de OAuth/esperas. Mutaciones concurrentes y senales
retraidas impiden HTTP. La ruta antigua sigue por defecto en adaptadores;
solo la fabrica REAL habilita esta optimizacion. No se cambian las ventas.

## Presupuesto de consultas

Los clientes de datos creados por owner_market_data dentro del mismo proceso
comparten transporte por identificador de aplicacion. Crear otro cliente no
reinicia el espaciado ni Retry-After. El pool acotado conserva solo transporte
y clave hash, no perfiles, tokens, respuestas o permisos. OAuth vuelve a cargar
el perfil normalmente. Esto NO es un presupuesto global entre procesos y no
asegura la desaparicion de todos los HTTP429. El espaciado minimo y los limites
del broker se conservan. La salud del adaptador publica fechas de reintento y
contadores de codigos saneados, sin respuestas ni identificadores de cuenta.

Marcas: entry_atomic_claim_revision1, entry_request_pacing.revision1,
entry_exact_recovery_quote_revision1 y market_request_budget_revision1.
Fase journal_prepare_claim en traza privada existente, sin I/O de diagnostico
nuevo en el envio. Validacion y carga efectivas solo en CURRENT_CONTEXT/diario.
No afirmar mejoras de latencia real o rentabilidad desde una prueba sintetica.
Se mantienen Bollinger3%,3s/30s, ITM+5OTM, fondos/spread/preview/SEV25,
primera entrada y exclusiones, STEP vigente/piso5 y STOP20.
