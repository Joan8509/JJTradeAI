# Estudio de precision de la candidata de apertura

Investigacion de candidata realizada el 11 de diciembre de 2026. Despues el
usuario aclaro que la peticion de profundizar era sobre la estrategia BBV
ACTIVA. Este estudio de apertura se conserva como investigacion separada; el
estudio corregido es BOLLINGER_BANDWIDTH_PLAYBACK.md y study_bbv_precision.py.
No cambia el observador congelado ni la estrategia BBV principal.

Codigo `scripts/study_opening_precision.py`, pruebas aisladas en
`tests/test_opening_precision_study.py`. Archivos privados bajo
`exports/trade_review/2026-12-11_opening_precision_extended/`: protocolo, analisis,
informe HTML, conciliacion independiente y log de pruebas. La primera corrida
de87sesiones se conserva en `2026-12-11_opening_precision/`; la ampliacion usa
otro directorio y deja intactos los archivos de estudios anteriores.

## Datos y causalidad

Historial congelado original:87sesiones del31julio al2diciembre, diez companias
actuales. Se anexan exclusivamente fechas posteriores de otro snapshot congelado,
3/4/7/8/9/10/11diciembre, hasta su corte15:03ET del11; total94sesiones.
No sobrescribe barras antiguas con precios revisados del segundo snapshot.
El calendario suplementario futuro se excluye; tampoco acepta minutos aun no
completos a la hora de congelacion. Archivos y protocolo identificados por SHA256.

Rangos de1/3/5minutos completos, direccion segun cierre frente a apertura del
rango, primera ruptura por cierre de minuto. Volumen comparado con mediana de
exactamente20aperturas anteriores de IGUALduracion; un hueco no se sustituye por
un dia mas antiguo. La primera ruptura demasiado alejada no se cambia por otra
posterior. Minutos faltantes interrumpen el reloj en vez de comprimirlo.

## Comparaciones

56variantes: formacion1/3/5, actividad1/1.25/1.5, extension maxima10/25/50% del
ancho del rango, limite de confirmacion10:00/10:30ET. El limite10:00 incluye la
confirmacion al finalizar la segunda vela15m; no significa una regla activada.
Dos controles adicionales prueban VWAP aproximado por HLC3/volumen y cuerpo
inicial>=60% sobre la variante de5min/1.5/25%/10:00. Descriptivos separan primeras
confirmaciones diarias hasta09:45,09:45-10:00 ydespues10:00.

Selecciona primera senal OBSERVABLE por fecha, desempate alfabetico, antes de
mirar su resultado. No reproduce la primera compra efectiva: datos faltantes
pueden esconder una senal anterior; fondos y contratos no se simulan. Sensibilidad
con seis companias densas en fechas de cobertura comun evita comparar distintos
huecos; tampoco representa el universo completo de la cola REAL.

La seleccion exploratoria usa solo fechas anteriores al26octubre y exige20casos
completos/10fechas. Parte26octubre-2diciembre ya estudiada y siete fechas anexadas
se muestran por separado. Ninguna parte se presenta como validacion prospectiva
independiente; comparar56modelos puede sobreajustar la seleccion.

## Resultados y limites

Horizontes5/15/30minutos. Comparacion principal: +0.25% del SUBYACENTE antes de
-0.25%, desde apertura del minuto siguiente a confirmacion, referencia ideal,
nunca fill real ni +10%deopcion. Doble toque intraminuto sin orden demostrado
es ambiguo; para media conservadora se carga como stop. Gaps conocidos se
ordenan por apertura. Minutos desconocidos no se rellenan ni cuentan como perdida.
Costes hipoteticos de ida y vuelta4/10bp son del subyacente, no spreads o comisiones
medidas de opciones. Intervalos descriptivos remuestrean fechas de primera senal.

Retrasos hipoteticos1/2minutos mantienen el final original de observacion y usan
los mismos casos con caminos completos para las tres referencias. Los conteos
sin esa mascara tambien se conservan, pero no se interpretan como efecto puro
del retraso. Este estudio no mide demoras de segundos ni disponibilidad real de
las barras justo en su confirmacion.

Validacion independiente reconstruye volumen/primer cruce/cercania desde precios
crudos, barreras por niveles absolutos y primera seleccion diaria de cada variante.
La porcion vieja concilia62senales de base y38primeras referencias completas del
estudio anterior. Verifica que las fuentes operativas sigan iguales al ultimo
despliegue aprobado; no consulta cuentas, OAuth o mercado, ni emite avisos.
El detalle numerico efectivamente ejecutado permanece en CURRENT/diario.

La investigacion orienta conservar5minutos, volumen alto y cercania, y estudiar
la ejecucion pronta despues de confirmar. Cualquier revision del observador o
compra con esta candidata requiere una decision posterior. Mantener el protocolo
de `OPENING_RANGE_OBSERVATION.md` en la captura prospectiva actual.
