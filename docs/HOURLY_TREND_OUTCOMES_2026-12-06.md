# Cambio de Tendencia en Hora: continuación del movimiento

Estudio iniciado4Dic y finalizado6Dic2026. Petición: estudiar profundamente
qué tan favorables son los movimientos posteriores a esta estrategia. No se
autoriza ni activa una nueva estrategia operativa.

## Fuente y reproducción

Mismo historial congelado del censo original:585024minutosIEX regular,19símbolos,
31Jul–02Dic2026. Se reproducen exactamente128eventos de CambioHora,72CALL y56PUT,
que representan122combinaciones compañía/sesión. Fuente:
[censo de ocho estrategias](EIGHT_STRATEGY_PLAYBACK_2026-12-04.md).

La interpretación mantiene regresión de13máximos/mínimos,70%de alineación de
tendencia previa, cruceSMA20, velaHora direccional cerrada y15m alineado. No se
adelanta la entrada ni se utiliza el atajo de gap. Hora está alineada al reloj
regular: primera barra09:30–10:00parcial, luego horas completas. Esta fuente
no equivale al gráficoNasdaqBasic conPre/Post deTC2000.

Referencia de estudio: apertura del minuto siguiente a la confirmación. Cada
camino posterior exige todos sus minutos reales, sin interpolar ni saltar
huecos o extender el recorrido a la sesión siguiente. Se distinguen ausencias
de minutos y fin de sesión. No son precios de ejecución de opciones.

## Resultados del subyacente

| Horizonte | Casos completos | Cierre en sentido de la señal | Proporción |
| --- | ---: | ---: | ---: |
|5min|121|62|51.2%|
|15min|120|63|52.5%|
|30min|118|66|55.9%|
|60min|114|59|51.8%|

A30min, CALL33/65favorables(50.8%), PUT33/53(62.3%). Intervalo95%remuestreando
fechas enteras: conjunto47.1–65.2%,CALL37.3–64.4%,PUT50.0–75.0%. No tratar
compañías que se mueven juntas el mismo día como observaciones independientes.

El avance máximo mediano a30min fue0.243%del precio y el retroceso máximo
mediano0.217%. El cierre mediano fue+0.036%.86/118casos tocaron un avance
de0.10%,57/118uno de0.25%y46/118uno de0.50%, aunque algunos toques ocurrieron
después de un retroceso considerable. Estos toques no son salidas ganadoras.

Prueba principal fijada antes de este análisis: avance0.25%frente a retroceso
0.25%del subyacente en30min.43alcanzaron primero el avance,44el retroceso,
1tocó ambos en el mismo minuto sin orden resoluble y30ninguno. Así, el cierre
favorable al final no demuestra que antes hubiera respetado un stop estrecho.
La mediana del primer toque entre los43casos favorables fue el intervalo del
minuto2. No se conoce el segundo exacto de ejecución.

## Dónde aparece mejor continuación

Primera confirmación10:00ET:31/51cierres favorables(60.8%), avance máximo
mediano0.560%,retroceso máximo mediano0.236%. En las confirmaciones posteriores,
35/67favorables(52.2%).10:00se divide en CALL18/31yPUT13/20. Son comparaciones
descriptivas, no nuevos filtros validados.

| Compañía | Cierres favorables a30min / completos |
| --- | ---: |
|NVDA|10/13|
|AAPL|5/14|
|AMZN|6/11|
|SPY|5/13|
|AVGO|7/8|
|META|5/8|
|MSFT|4/8|
|NFLX|6/9|
|SPCX|4/9|
|TSLA|4/7|
|IWM|3/6|
|QQQ|1/5|
|MU|4/4|
|AMD|2/3|

NVDA merece prioridad de observación prospectiva por esta muestra. El número
de eventos por compañía es pequeño; por ejemploMU4/4no demuestra una tasa
general100%. AAPLtuvo mayor frecuencia en el censo, pero menor continuación
favorable. BABA,DIA,GLD,NIO ySLVno tienen cobertura suficiente para concluir.

## Estabilidad y controles

- Primer70%del calendario:36/64favorables(56.3%); último30%,30/54(55.6%).
  Esa estabilidad global oculta diferencias por dirección: CALL pasa de14/33
  a19/32; PUTde22/31a11/22. Por tanto la ventaja agregadaPUTno se mantuvo
  igual en el periodo reciente. No establecer PUTcomo filtro automático.
- Exigiendo100%de minutos en las barras de formación:42eventos,39caminos30min
  completos,19favorables(48.7%). La clasificación de datos influye en el
  resultado; la positividad general no queda robustamente establecida.
- Tendencia previa80%en lugar de70%:106caminos completos,55.7%favorables.
  No mejora relevante que justifique endurecer esa condición.
- Quitar solapamientos60min por compañía no cambia los118caminos completos.
  La dependencia por fecha permanece y se contempla en el remuestreo.
- Panel idéntico con60min completos:114casos;56.1%favorables a30min. Permite
  comparar horizontes sin cambiar la composición por ausencias de datos.

Comparadores: hasta5velas horarias anteriores del mismo símbolo, hora y color,
sin esta estrategia, máximo20sesiones atrás, mínimo3controles. Se eligen por
fecha/cobertura, sin conocer su retorno.85señales pudieron emparejarse:54.1%
de cierres favorables frente a47.4%de los controles; diferencia+6.7puntos,
intervalo95%porfecha−3.1a+17.4puntos. La comparación es descriptiva y su intervalo
incluye ausencia de diferencia; no demuestra un efecto causal de la estrategia.
Los controles pueden reutilizarse y no eliminan todas las diferencias de régimen.

## Rapidez y características

Comparar los mismos118casos, manteniendo el final original a30min, da avances
máximos medianos de0.243%,0.226%,0.248%,0.231%al entrar0,1,3,5minmás tarde.
La entrada inmediata no domina uniformemente esta muestra. Esto no mide
milisegundos, latencia real, spread o pérdida de una oportunidad concreta.
No se introduce una espera de1/3/5minen la app.

Exploratorio: ambas bandasHora expandiéndose,12/19favorables(63.2%); sin esa
expansión simultánea,54/99(54.5%). Cuerpo>=60%del rango,41/70favorables(58.6%);
cuerpo menor,25/48(52.1%). MA40por delante no mostró separación clara:
39/70frente a23/42. Ninguna característica se convierte en filtro activo.

## Decisión de investigación

La estrategia tiene movimientos aprovechables en la muestra, con interés en
la primera confirmación y en algunos símbolos; su mayor frecuencia no basta
para incorporarla directamente a compras reales. El siguiente paso respaldado
es una observación prospectiva en simulación, con reglas visuales reconciliadas,
datos comparables y contratos reales cotizados, registrando entradas/salidas,
spread/costes y objetivo configurado. Mantener sin cambios la estrategiaBBV
que ya opera. No queda autorizado ni implementado un nuevo detector vivo.

No se calcula probabilidad de obtener10%en una opción desde estos porcentajes
de acción. El estudio no simula una cartera ni cuál compañía habría comprado
primero la app entre varias confirmaciones simultáneas. El historial ya fue
examinado anteriormente y la partición reciente no es un periodo virgen.

## Evidencia y validación

Scripts: `scripts/study_hourly_trend_outcomes.py` y19pruebas nuevas;
68pruebas dirigidas correctas con los módulos puros reutilizados. Evidencia
privada en `exports/trade_review/2026-12-04_hourly_continuation/` conserva la
fecha de inicio: REPORT.html,analysis.json,events.csv,provenance.json,tests.log,
validate.py,validation.json. Los ficheros finales indican creación06Dic.
Auditoría independiente verifica19fuentes/hash, reproducción del censo,
aritmética de precios/recorridos/toques, selección temporal de controles,
denominadores, particiones y evidencia final.

Sin cambios de estrategia operativa, radar, cuenta, cola, servicios, compras,
ventas o avisos; sin commit/push ni afirmaciones nuevas de saludREAL.
