# Consulta auxiliar de entradas separada del monitor

20Nov2026: se observo el monitor de entradas mas de cinco segundos dentro de
entry_signal_symbols. Los limites SQLite de espera/progress no interrumpen
necesariamente esperas de disco. El estado seguia fresco, pero entries_current
era falso y ready_to_arm falso, aun con ambas autorizaciones vigentes.

BoundedSignalHints revision2 ejecuta esa consulta auxiliar en un unico lector
daemon. El ciclo solicita un resultado con una espera nominal maxima10ms;
si tarda, falla o hay una consulta pendiente, retorna None y la cola aplica
las validaciones autoritativas completas existentes. No abre otro lector
mientras el primero esta ocupado. Cada resultado pertenece a su solicitud;
los resultados tardios no se reutilizan, incluidos los negativos.

Un hint positivo no autoriza ninguna compra. Se conservan V9, ventana de la
primera estrategia completa, geometria y datos vigentes, seleccion de contrato,
fondos, preview y controles contra duplicados. No se relajan los umbrales
de salud del monitor ni se repiten senales antiguas. Sin cambios a SIM o salidas.

El host publica LIVE_ENTRY_MONITOR_NOT_CURRENT cuando falta frescura del
monitor de entradas; antes podia indicar readyfalse con blockers vacio.
La revision cargada se ve en worker.entry_signal_hints_revision=2.

Pruebas y carga efectiva en CURRENT_CONTEXT y diario; evidencia privada en
exports/trade_review/2026-11-20_entry_monitor/. La espera nominal del hint
no describe la latencia total del sistema operativo, feed o broker.
