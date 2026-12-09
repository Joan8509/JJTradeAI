# Continuidad de cotizaciones de posiciones REAL

Refuerzo24Nov2026 para investigar huecos entre observaciones de salida. No cambia
estrategia, compras, STEP10, STOP20, contratos, frescura ni porcentajes.

Sólo la fábrica REAL activa aislamiento de consultas de posiciones. Un fallo
transitorio de transporte o HTTP5xx en catálogos/entradas conserva su pausa de
entrada, pero no veta el GET de una posición conocida. Un fallo transitorio de
esa posición conserva una pausa local de1s. Autorizaciones,HTTP403,errores no
clasificados y429/Retry-After conservan protección global. La frecuencia mínima
del transporte sigue1s, incluida la consulta de posición.

El GET de cotizaciones de posiciones REAL usa timeout de red3s, antes15s. Es un
timeout del cliente HTTP, no garantía de duración total del ciclo: rate spacing,
OAuth,almacenamiento yoperaciones del sistema también pueden consumir tiempo.
No reintenta órdenes ni cambia timeouts del envío de órdenes/preview/catálogo.
Una respuesta antigua sigue descartada por los controles de frescura existentes.

PositionQuoteWatch conserva enmemoria cada START/CACHED/RESPONSE/ERROR con tiempos,
duración,edad/timestamp delprecio yerror saneado. El estado actual expone peticiones
en curso,fallos yfallos de instrumentación. OptionEvidenceRecorder escribe esos
eventos enbackground aposition_quote_watch, sin deduplicarlos por precio. Así,
precio idéntico y ausencia de petición ya pueden distinguirse. Cola acotada y
contador de descartes; máximo100000eventos,con índice porcontrato/hora.
No red adicional ni SQLite en la ruta deentrada/salida. Fallos delregistro no
autorizan ni impiden operaciones. SIM yclientes manuales no activan aislamiento.

El hueco histórico anterior no se reconstruye con estos eventos nuevos. La pausa
compartida se reproduce con fallos sintéticos; no demuestra que haya causado una
omisión concreta sin sus registros originales. Las salidas requieren siempre
confirmación deSchwab; el refuerzo no equivale a STOP/OCO nativo.

Pruebas y carga efectiva sólo según CURRENT_CONTEXT yregistro diario. Evidencia
operativa privada enexports/trade_review/2026-11-24_position_continuity/.
