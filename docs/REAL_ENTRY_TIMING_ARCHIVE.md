# Medicion persistente de entrada REAL

4 de diciembre de 2026. Los tiempos reales deben distinguir la primera
estrategia completa, preparacion de contrato/preview, registro durable, inicio
de HTTP, respuesta HTTP y fills confirmados. `SUBMITTING` y `created_at` no
demuestran que el POST haya comenzado. Tampoco el tiempo HTTP mide por si
solo la ejecucion en la bolsa. Una prueba sintetica no es una compra real.

El hilo de estado ya recopila los tiempos de `EntryLatency` y los intentos de
`RealOpportunities`. Ahora entrega una proyeccion compacta a la cola existente
de `OptionEvidenceRecorder`. Su escritor independiente guarda los cambios en
`entry_timing_trace`, dentro de la base privada de evidencia de opciones.
No anade SQL, archivos, consultas de precio, previews o HTTP al hilo de compra
o de salida. No modifica permisos, filtros, estrategia, contratos ni salidas.

La preparacion guarda un inicio de reloj de pared observado, ademas del final
y duraciones monotonic existentes. Se conservan el primer reloj completo y
los timestamps reales de la cotizacion que fue validada en ese intento; estos
ultimos no se confunden con la primera deteccion de la vela. Las fases mantienen
sus tiempos originales. Identidades hash permiten unir solicitud y senal.
La proyeccion elimina cuentas, credenciales, cuerpos HTTP y desgloses de quotes.
El archivo contiene datos operativos privados y permanece en exports/trade_review.

Se conservan hasta 64 solicitudes de tiempos y 128 intentos por instantanea,
con la cola acotada ya existente. El escritor deduplica instantaneas iguales y
conserva las revisiones distintas entre reinicios. Fallo del escritor, cola
llena, mutex informativo ocupado o reinicio antes de la siguiente publicacion
pueden dejar huecos; se informan como datos ausentes, nunca como duracion cero
ni como permiso. Los contadores del observador pueden omitir actualizaciones
bajo contencion. El archivo informativo no es un requisito para comprar.

`scripts/report_entry_latency.py` consulta por clave con indice, modo solo
lectura y limite de filas. Une solicitud y senal; acepta una fila privada del
diario y sus eventos para distinguir fill del broker y confirmacion local.
No atribuye la preparacion de un reintento posterior a una solicitud anterior.
No inventa tiempos de fases ausentes o precision subsegundo de los fills.
La creacion local de solicitud se etiqueta como inicio, no como fin de registro.

Marcadores de carga: `entry_timing_archive_revision=1` y
`option_evidence.entry_trace_revision=1`. La salud/carga actual, pruebas y
mediciones de operaciones concretas solo se declaran en CURRENT_CONTEXT y el
registro diario. No presentar una latencia historica de codigo anterior como
medicion de la version actual.
