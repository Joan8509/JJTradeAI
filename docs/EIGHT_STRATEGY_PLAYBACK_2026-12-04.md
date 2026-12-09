# Playback de las ocho estrategias originales — 4 diciembre 2026

Petición: estudiar cuáles de las ocho estrategias enviadas en imágenes se
presentan más en las compañías actuales. Es investigación offline; no se
activan estrategias adicionales ni se modifican entradas, salidas o colas.

Identidades: [revisión de imágenes](IMAGE_STRATEGY_REVIEW.md), páginas190–205.
Son cuatro familias con dos variantes, diferentes de las ocho familias que
enumeraba el scanner histórico.

## Fuente y alcance efectivo

19 símbolos de `config/watchlist.json`;585024 barras congeladas IEX de1minuto;
87 sesiones de calendario entre31Jul y02Dic2026. Archivos y manifiesto
verificados porSHA256. Sesión regular; Hora alineada al reloj, con intervalo
parcial09:30–10:00. No se asume equivalencia con NasdaqBasic/PrePost deTC2000.

BASE exige apertura y minuto final reales, con al menos80% de minutos en cada
barra agregada. Sensibilidad FULL_MINUTES exige100%. No se interpolan huecos ni
se saltan periodos ausentes al calcular indicadores. Cada historia requerida
reduce el denominador evaluable. Cierres diarios: minuto final real de cada
sesión. La vela expuesta de Imán exige siempre sus15minutos completos.

**BABA,DIA,GLD,NIO ySLV carecen de cobertura suficiente para conclusiones por
compañía en esta fuente.** Un0/0 significa no evaluable. No demuestra que no
hubiera oportunidades ni que el scanner actual omitiera avisos.

## Resultado exploratorio

Un caso es una combinación símbolo/sesión con al menos una formación de esa
variante. Confirmaciones horarias distintas se conservan como eventos aparte.

| Variante original | Casos | Símbolo/sesiones evaluables |
| --- | ---: | ---: |
|1 Cambio Hora al alza, CALL|68|757|
|2 Cambio Hora a la baja, PUT|54|757|
|3 Rebote Punto Medio al alza, CALL|3|453|
|4 Rebote Punto Medio a la baja, PUT|4|453|
|5 Lateral abre por arriba, reversión PUT|2|423|
|6 Lateral abre por abajo, reversión CALL|3|423|
|7 Imán, tendencia bajista, reversión CALL|6 candidatas|390|
|8 Imán, tendencia alcista, reversión PUT|0 candidatas|390|

En el panel común de228símbolo/sesiones evaluables para las cuatro familias:
CambioHora43casos, PuntoMedio6, Imán4candidatas, Lateral3. Por tanto la mayor
recurrencia de CambioHora no procede únicamente de tener más cobertura.

CambioHora también encabeza la sensibilidad100%minutos:23casos alcistas y17
bajistas sobre232símbolo/sesiones evaluables. Con tendencia previa80%en lugar
de70%, BASE pasa de68/54 a63/48. Su recurrencia aparece en ambos periodos:
primer70%del calendario34/31casos sobre410evaluables; último30%,34/23sobre347.

Compañías con más sesiones de CambioHora: AAPL15/59, NVDA13/67, SPY12/63,
AMZN11/48; AVGO,MSFT,NFLX,SPCX yTSLA9cada una con distintos denominadores.
El informe incluye las19compañías y los ocho conteos por símbolo.

## Qué falta para considerar confirmadas las estrategias

- CambioHora:13barras previas,70%del lado anterior, regresión de máximos/mínimos,
  cruceSMA20, vela horaria cerrada direccional y15m alineado. La regresión es
  una aproximación a la línea visual de contactos. No se sustituye la vela
  cerrada por un gap. No es una alternativa de entrada instantánea a09:30:
  conserva el tiempo de confirmación que requiere su metodología.
- PuntoMedio: tres cierres acercándose a SU media histórica, Diario/Hora
  contrarios, rechazo15m y posterior confirmaciónHora. Tolerancia exploratoria
  BASE0.05%desde el lado correcto sin cruce de mecha; no es una regla aprobada.
  Con toque exacto0casos, con0.02%4, con criterio legado de rechazo al cierre
  permitiendo mecha cruzada14. La frecuencia depende de esa definición.
- Lateral: compresiónP25, pendiente<=0.03%/barra, gapP90 y reversión1m antes
  de09:35recuperando10%del gap. Son cuantificaciones de estudio, no todos
  umbrales de las imágenes.5casosBASE;11sin mínimo de recuperación;2con25%.
  Preparación premarket y un oscilador independiente de sobrecompra/sobreventa
  no verificados. No usa el cierre futuro de la vela15m para entrar antes.
- Imán:14horas previas de medias20/40ordenadas, distanciaP90 y primera15m
  entera fuera deBollinger. **No existe serie Worden:** ninguna de las6
  candidatas es una estrategia íntegramente confirmada.3ocurren el mismo día
  en símbolos distintos; no son6ensayos independientes. No se certifica el
  camino de todas las medias superiores.

Estos criterios son interpretaciones explícitas para comparar formaciones.
No están reconciliados como ocho reglas operativas literales. El estudio no
calcula rentabilidad de opciones ni probabilidad de alcanzar10%en un contrato.
El recorrido posterior de30minutos del subyacente se publica por separado y
exige minutos consecutivos completos desde la apertura del minuto siguiente.
En Imán,09:45es una referencia descriptiva, no su entrada Worden desconocida.

## Conclusión y siguiente evidencia

La formación cuantificada más recurrente es Cambio de Tendencia en Hora. Es
la primera familia a revisar visualmente si se busca ampliar investigación,
con AAPL,NVDA,SPY yAMZN como ejemplos frecuentes de este archivo. Antes de
automatizarla falta validar líneas de contacto, alineación visual y coherencia
conNasdaqBasic/PrePost. Completar cobertura de los cinco símbolos anteriores
es necesario para una clasificación del universo completo. PuntoMedio y
Lateral necesitan fijar sus tolerancias; Imán necesitaWorden.

No se altera la estrategia Bollinger con volatilidad vigente. Ningún resultado
de investigación se convierte en filtro o autorización de operación.

## Reproducción y validación

Script `scripts/study_eight_image_strategies.py`;20pruebas nuevas.49pruebas
dirigidas correctas incluyendo los tres módulos de investigación reutilizados.
No requirió suite de ejecución real ni reinicios. Auditoría privada verifica
hashes19fuentes, unicidad de eventos, ventanas temporales, denominadores,
particiones y aislamiento de las ocho sensibilidades.

Evidencia privada en `exports/trade_review/2026-12-04_eight_strategies/`:
REPORT.html,analysis.json,events.csv,tests.log,validate.py,validation.json.
Sin órdenes, previsualizaciones, cancelaciones, mensajes, commits o publicación.
