# Seguimiento automático de estrategias PAPER

El scanner existente recibe barras de mercado y guarda evaluaciones posteriores
a 15, 30 y 60 minutos. `strategy_research.py` lee esas evaluaciones, sin escribir
en la base de mercado ni modificar decisiones. Actualiza un informe cada cinco
minutos mientras el proceso siga activo en este equipo.

La app muestra el informe en **Seguimiento de resultados de estrategias**.
Los archivos completos están en `exports/strategy_research/latest.md` y
`exports/strategy_research/latest.json`. El JSON incluye segmentos por símbolo,
horario, tendencia y alineación con el mercado cuando existen etiquetas guardadas.

La cobertura incluye las ocho familias y el detector complementario Expuesto
Bollinger, aunque no tengan resultados confirmados. Cuenta escaneos ejecutados,
detecciones, confirmaciones, omisiones y errores, y muestra requisitos pendientes
frecuentes y el último estado por símbolo. Una detección no equivale a una señal
operable.

La opción **Candidatas pendientes** analiza los movimientos de configuraciones
detectadas con requisitos incumplidos o sin datos. Sus resultados se calculan en
el informe, sin insertarlos en `paper_signal_evaluations` ni usarlos para aprobar
señales. Se exige la barra de entrada y la de cierre del horizonte exacto; una
barra tardía no suple el cierre faltante. Si falta el cierre, la observación queda
sin resultado; no se inventa un acierto ni un fallo. Los horizontes de 60 minutos
que cruzan el cierre de sesión pueden quedar sin resultado permanentemente.

El proceso no recibe datos externos por sí mismo. Si el scanner se detiene o
pierde conexión, no aparecerá nueva evidencia. El reporte incluye la última
salud y fecha de barra del scanner. No se ha configurado inicio al encender Windows.

## Método

### Auditoría y recuperación de minutos

El informe compara las últimas 20 sesiones del calendario guardado con las barras
locales de los símbolos del scanner. Respeta apertura y cierre de cada sesión,
incluidos cierres anticipados, y excluye minutos que todavía no han terminado.
Cuenta cobertura por símbolo, proveedor y feed y conserva rangos de minutos
ausentes. Si no hay calendario, informa SIN_CALENDARIO sin inventar sesiones.

MINUTOS_SIN_BARRA y SIN_COBERTURA_LOCAL describen la base local, no una pérdida
confirmada. Según la documentación oficial de Alpaca, una barra puede no generarse
si no hubo operaciones elegibles en el intervalo:
https://docs.alpaca.markets/us/docs/market-data-faq

La app permite seleccionar una sesión, introducir las claves de Alpaca en campos
enmascarados y consultar el mismo feed. Las claves no se escriben en archivos.
La recuperación inserta solo barras devueltas por el proveedor dentro del período
auditado y no sobrescribe barras existentes. No rellena con precios anteriores ni
cambia de feed. Si siguen faltando minutos después de consultar REST, la causa
queda NO_DETERMINADA; la respuesta sin barras no prueba ausencia de operaciones.

El trabajador del informe no tiene las claves que quedaron en la memoria del
scanner existente. Por ello la auditoría es automática, pero la recuperación
remota requiere las credenciales introducidas en el formulario. No se ha ejecutado
una recuperación real durante esta implementación. El informe y los estudios de
entrada reflejan las barras recuperadas en su siguiente actualización. Las
evaluaciones originales y las hipótesis registradas no se reescriben.

### Estudio de entrada posterior a la emisión

La opción **Posterior a la emisión** usa `strategy_alerts.created_at` como hora
de disponibilidad. Es una aproximación al registro de la señal, no constancia
de entrega de una notificación. La entrada de referencia es la apertura del
minuto estrictamente posterior al máximo entre esa hora y el cierre de la barra
que disparó la señal. La salida es el cierre del minuto que termina exactamente
15, 30 o 60 minutos después de esa entrada. Las barras se interpretan con timestamp
de inicio de minuto. Solo se evalúan barras terminadas al corte del informe.

Se exige continuidad de todas las barras y precios OHLC coherentes, positivos y
finitos. Los recorridos con datos incompletos, registros de sesiones anteriores y
horizontes fuera de 09:30–16:00 ET se identifican por separado. Este modelo aún no
utiliza el cierre especial de medias sesiones: no debe interpretarse como una
simulación completa de sesión ni de ejecución. La apertura siguiente tampoco
garantiza un precio ejecutable. No se incluyen órdenes, contratos, bid/ask ni costos.

Los resultados originales permanecen en **Cierre de la vela de señal**. La muestra
de entrada posterior puede ser distinta por disponibilidad de datos y exclusión
de huecos; comparar porcentajes sin revisar las muestras puede ser engañoso.
El JSON incluye las observaciones y sus precios y timestamps para auditoría.
Los experimentos anteriores de filtros siguen vinculados a su modelo original.

### Observación visual de Worden

En el detalle de una alerta de Efecto Imán se puede guardar una observación de
Worden: cruce observado, sin cruce o no evaluable, con fecha/hora observada y notas.
La captura es opcional y, si se vincula, debe pertenecer a esa alerta, ser de Hora
y declarar Worden visible. Las observaciones se versionan en `alert_worden_reviews`
y conservan la hora de registro; no modifican el reporte original, los criterios
del detector ni las decisiones históricas. Por tanto, el requisito del detector
permanece pendiente hasta una revisión metodológica específica. Es un registro
de evidencia visual, no automatización de Worden.

- Solo usa resultados cuyo horizonte y fecha de evaluación ya han transcurrido.
- Separa estrategia, dirección, horizonte y versión de metodología.
- Conserva los conteos completos y una muestra que excluye ventanas superpuestas
  del mismo símbolo, proveedor y feed dentro de cada grupo.
- Compara el 70 % inicial de sesiones con las sesiones restantes, sin partir una
  sesión entre períodos. No ajusta parámetros con ninguno de esos períodos.
- Define positivo como retorno direccional mayor que cero y negativo como menor
  que cero. Esto es distinto del umbral neutral que puede usar el evaluador PAPER.
- Muestra tamaño de muestra y número de sesiones. No interpreta la tasa positiva
  como probabilidad de la próxima señal ni prueba de rentabilidad.

Los símbolos todavía pueden estar correlacionados. Los resultados corresponden
al subyacente, no a opciones; no incluyen spread, comisiones ni deslizamiento.
Los segmentos pequeños sirven para investigar, no para aprobar filtros.

## Primer hallazgo, 6 de octubre de 2026

En CT15 bajista a 60 minutos, la muestra sin solapamiento contiene 169
evaluaciones de 20 sesiones. En el período reciente quedan 31 evaluaciones de
6 sesiones, con 10 movimientos positivos y 21 negativos y retorno direccional
medio de -0.051415 %. Es una observación que merece investigar por símbolo y
contexto; no demuestra todavía una degradación estadística ni autoriza invertir
la dirección de la estrategia.

La siguiente validación debe fijar una hipótesis a partir de las sesiones
anteriores y contrastarla con sesiones nuevas, conservando las reglas y los
resultados originales. Aumentar la tasa de aciertos tampoco basta si empeoran
las pérdidas, los costos o la cantidad de oportunidades.

## Operación

### Pruebas de filtros con sesiones futuras

Se registran tres hipótesis fijas: evitar tendencia lateral, limitar a apertura
y exigir tendencia de 15 minutos alineada con CALL/PUT. Se comparan por estrategia,
dirección, horizonte, versión y grupo (confirmadas o candidatas).

La evaluación inicial compara el 70 % inicial de sesiones con el resto. Se guarda
junto con la fecha de registro en `filter_experiments` de `latest.json`. Cada
actualización conserva esa evaluación y añade resultados de sesiones posteriores
al día de registro. Los datos futuros no reajustan filtros ni señales.

La comparación usa como referencia las observaciones del mismo período con
contexto conocido. Informa aciertos, retorno medio, excursión adversa media y
porcentaje de oportunidades retenidas. Diez resultados de al menos tres sesiones
son un mínimo descriptivo para estas pruebas; no son umbrales de trading.
Una mejora exige aumentar tasa positiva y retorno sin empeorar la excursión
adversa media. Si el retorno filtrado sigue negativo, se etiqueta
`MEJORA_RELATIVA_RETORNO_NEGATIVO`.

Las pruebas son exploratorias: múltiples comparaciones, correlación entre
símbolos y costos omitidos impiden interpretar una mejora descriptiva como
precisión demostrada. No se selecciona ni despliega automáticamente un ganador.
También se muestran las pruebas que fallan y las que carecen de muestra.
Para conservar las fechas y evaluaciones iniciales no se debe borrar `latest.json`.

Generar una vez:

```powershell
.\venv\Scripts\python.exe strategy_research.py
```

Seguimiento continuo:

```powershell
.\venv\Scripts\python.exe strategy_research.py --watch --interval 300
```

Solo se permite un trabajador por carpeta de salida. Para detener el trabajador
en segundo plano sin detener el scanner:

```powershell
.\venv\Scripts\python.exe scanner_control.py --lock-file exports/strategy_research/worker.lock --stop-file exports/strategy_research/worker.stop stop
```

El scanner ya abierto no recarga cambios de Python. Las correcciones en sus
módulos se aplicarán en su siguiente reinicio; el informe de investigación
usa un proceso nuevo y sus propias restricciones temporales desde ahora.

## Comparacion offline de una segunda estrategia — 7 diciembre 2026

El usuario busca oportunidades cuando la estrategia Bollinger vigente no aparece.
Se probaron hipotesis fijas con 19 fuentes congeladas IEX regular y 87 sesiones
del 31 de julio al 2 de diciembre. No se activo un detector adicional ni se
cambiaron las compras, salidas o colas. Script `scripts/study_complementary_entries.py`.

La ruptura de apertura usa las primeras cinco barras completas de un minuto,
su direccion y el primer cierre fuera del rango antes de las10:30. Su variante
de actividad exige volumen de apertura >=1.5 veces la mediana de exactamente20
sesiones previas con apertura completa. El retest exige tocar el nivel despues
de la ruptura y cerrar direccionalmente fuera en los siguientes cinco minutos;
un cierre intermedio dentro lo invalida. Son reglas de estudio, no autorizadas
como nueva estrategia de compra. La primera confirmacion ORB posible es09:36
en esta referencia de cierres de minuto; no se promete entrar a09:30.

El retroceso aVWAP usa HLC3 ponderado por volumen IEX de cada minuto desde09:30,
20 minutos previos completos, tres cierres alineados, pendiente del VWAP previa
y una mecha tocando el VWAP conocido antes de la vela con cierre direccional
fuera de su VWAP previo y actual. No equivale al VWAP consolidado de trades.

Se entra idealmente al open del minuto posterior a confirmar. Cada camino
futuro exige todos los minutos reales; no se rellenan huecos. Se comparan dos
carreras del precio de la accion/ETF: +0.10% frente a−0.20%, y+0.25% frente
a−0.25%. Estas cifras no representan objetivos o stops de una opcion.

Resultados de la carrera simetrica +0.25%/−0.25% en los30min siguientes:

| Variante | Señales | Fechas con señal/87 | Caminos completos | Objetivo primero | Stop primero | Ambiguos | Ninguno |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cambio de Tendencia Hora (referencia previa) |128|54|118|43|44|1|30|
| Ruptura de apertura5min |1088|85|933|461|379|13|80|
| Ruptura + retest |198|76|177|91|69|1|16|
| Ruptura + actividad elevada |187|60|183|102|68|4|9|
| Retroceso VWAP |727|85|659|262|270|0|127|

La variante con actividad elevada merece prioridad de observacion. Su media
conservadora bruta en la accion fue+0.04235%, quedo en+0.00235% tras friccion
hipotetica de2puntosbasicos porlado y fue negativa con5porlado. Los ambiguos se
cargan como stop, los gaps al open observado y los casos sin toque al cierre
del horizonte. El margen es estrecho; no establece alta certeza para opciones.
La carrera alternativa +0.10%/−0.20% no mostro ventaja robusta en estas variantes.

La referencia de primera señal por dia de actividad elevada genero60casos,
58completos:38objetivosprimero,14stops,3ambiguos,3sin toque; dos desconocidos.
El65.5% de objetivo primero no es una tasa de acierto de la app: hubo empates
en24de60dias y resultados distintos entre candidatas en13. Desempatar poralfabeto
no modela que contrato seria asequible ni cual responderia primero. Se preservan
todos los resultados, incluidos los de compañias o periodos desfavorables.

No se midio cuantos de esos dias carecian de BBV vigente: el historial regular
de un minuto no reconstruye fielmente Pre/Post y la ventana intraminuto30s.
Las particiones70/30 usan datos ya examinados y no son validacion independiente.
El remuestreo porfecha contempla dependencia entre compañias, no todos los sesgos.

El paso recomendado es comparar prospectivamente en simulacion BBVsolo frente
aBBV+ORBactividad, con las mismas cotizaciones de contratos, saldo, seleccion,
objetivo elegido, stop20 y restriccion de primeraoperacion global. Medir dias
adicionales, resultado neto, retrasos/spreads y operaciones BBV posteriores que
quedarian desplazadas por una entrada anterior. No se propone operar a diario
sin condiciones ni modificar limites reales a partir de este estudio.

Referencia externa primaria: [Zarattini, Barbon y Aziz (2024), Universidad de
St. Gallen](https://alexandria.unisg.ch/server/api/core/bitstreams/3c2989c4-688d-4d78-8a71-f02690990d51/content).
Motiva investigar ORB con actividad elevada. El estudio local no replica su
universo, seleccion, stops o cartera ni atribuye sus resultados a opciones.

Validacion:17pruebas nuevas y19existentes,36correctas. Auditoria independiente
recalcula19hashes,8582caminos y17164carreras desde los precios originales, con
comprobaciones de costes, calendario, denominadores y empates. Evidencia privada
en `exports/trade_review/2026-12-07_complementary_entries/`: REPORT.html,
analysis.json, provenance.json, validation.json, validate.py ytests.log.
No consultas a la base viva, broker, avisos, reinicios ni cambios en operaciones.

## Apertura en exportaciones TC2000 — 7 diciembre 2026, 15:04 ET

Se contrastan ORB5 y ORB15 sobre seis exportaciones de un minuto proporcionadas
por el usuario: AAPL, GLD, IWM, QQQ, SLV y SPY. Aperturas completas disponibles
2/3/4/7 de diciembre:24simbolo-sesion, solo cuatro fechas correlacionadas.
1Dic empieza10:31 y no se usa para apertura. Sin volumen ni pre/post, por lo
que esta muestra no valida la variante ORB+RVOL1.5x20aperturas.

Cada sesion completa contiene390filas09:31..16:00, consistente con etiquetas
de cierre de minuto. Se estudia esa inferencia normalizando menos60segundos;
metadata del proveedor no confirma el convenio. Baseline sin desplazamiento
conservado: ninguna apertura exacta09:30 disponible, no ausencia de estrategia.
No trasladar esta normalizacion a feeds que etiquetan inicio de minuto.

Reglas fijadas antes del replay: direccion del primer rango5/15min, primera
ruptura confirmada por cierre posterior1min en esa direccion antes10:30,
entrada ideal alopen siguiente. Sin seleccionar el mejor simbolo por futuro.
Objetivo/stop diagnostico subyacente+.25/-.25 en30min: ORB5 tiene13senales,
7objetivo primero/6stop; ORB15 tiene14,9objetivo/3stop/2ninguno. Carrera+.1/-.2
da12/13 y11/14objetivo primero, pero no demuestra ganar10%con opciones.
Las variantes comparten eventos y la mejor de esta muestra puede no dominar
prospectivamente. QQQ3Dic favorece temprano, IWM2Dic favorece esperar15min.

Retraso hipotetico1min, conservando finaloriginal30min, reduce objetivos
simetricos7a4 y9a7. Incluye distinto precio y un minuto menos de recorrido;
no se atribuye a latencia observada de la app. Costes/Ask/Bid reales de opcion
ausentes. Ninguna condicion BBV, SIM o REAL ha cambiado ni se activa otro radar.

Auditoria independiente Decimal de CSV:6hashes/27formaciones/135caminos/
270carreras correctos. Fuentes, protocolo, resultados por evento, baseline de
horas y auditoria privados en `exports/trade_review/2026-12-07_tc_opening/`.
Pendiente ampliar30-60sesiones con volumen, confirmar etiquetas de tiempo y
evaluar entrada/salida con cotizaciones de contratos y primera compania global.

Siguiente protocolo propuesto15:10ET, aun sin implementacion: reunir60sesiones
1mOHLCV por simbolo;20iniciales para referencia de actividad y40evaluables si
completas. Comparar ORB5/15 con/sin1.5xmediana20aperturas previas del mismo ancho
de ventana. No elegir ni optimizar por las cuatro fechas ya examinadas. Retener
periodo posterior no visto para validacion; el historialIEX87sesiones ya usado
no es holdoutnuevo. Antes de faseprospectiva de opciones confirmar etiquetasTC,
calidad/cobertura ydefinir adquisicion deAsk/Bidsin afectar la operacionactual.
Simulacion futura debe medir10%antes20%, costes, contrato elegible yprimeraempresa,
oportunidades añadidas yBBVposteriores desplazadas; no solo cantidad de senales.

## Segunda estrategia: revision de la seleccion - 10 diciembre, 15:12 ET

Usuario pide continuar buscando otro movimiento para dias sin BBV. Retomados
STRATEGY_RESEARCH.md y estudio complementario7Dic, ocho estrategias y aperturaTC.
Se prioriza como hipotesis ORB5 con actividad>=1.5xmediana20aperturas completas;
reglas fijadas previamente, no nuevos filtros ni compras. Rango09:30-09:35,
ruptura posterior confirmada por cierre1min, direccion inicial, antes10:30;
primera referencia causal09:36. Variantes retest/VWAP/CambioHora conservadas
como comparaciones, no elegidas por resultado posterior de cada dia.

Nueva restriccion offline al universo de diez de snapshot14:56, sin retocar
parametros ni elegir companias por retornos. ORBactividad45fechas,42caminos
completos30min:24objetivo primero/12stop/6ninguno y3desconocidos; ocho dias
con empate de primeras candidatas. Objetivo/stop+.25/-.25% SUBYACENTE, no
10%/-20% de opcion ni tasa de acierto operativa. Primera por dia se desempata
alfabeticamente, sin disponibilidad de contrato. Historial ya visto, no holdout.
Delay hipotetico1min manteniendo final original reduce objetivos24a14, sube
stops12a20; no latencia medida de la app ni mismo horizonte completo30min.
Hashes19fuentes verificados, sumas por compania reconciliadas y recuento
independiente315primeras referencias en cinco variantes correcto. Sin suite
de producto necesaria, pues solo analisis sobre archivos congelados.

Complementariedad real con dias sin BBV y ganancia neta de opciones pendientes
de prueba prospectiva: BBVsolo vsBBV+ORB con fuente/hora Ask/Bid reales, contratos
y fondos/rangos/5OTM actuales, costes/latencia/fills desconocidos explicitos,
primera compania global y BBV posteriores desplazados. No activar una estrategia
REAL ni afirmar simulador conectado: solo protocolo y analisis preparados.
Sin tocar datos vivos/broker/servicios/cola/avisos/ordenes/commit/push.
Evidencia privada exports/trade_review/2026-12-10_complementary_review/
{analysis.json,REPORT.md,validation.json,analyze.py}. Referencias primarias
StGallen2024 ORB+actividad y OIC Bid/Ask consultadas; paperacciones no valida
P&L de nuestras opciones. SaludREAL14:56 sigue historica, no revalidada aqui.

## Estudio profundo ORB completado - 10 diciembre, 15:37 ET

Usuario pide profundizar con datos existentes y proponer mejor aplicacion desde
movimientos positivos. Se comparan tambien negativos/ambiguos/faltantes.
Nuevo scripts/study_opening_application.py y16tests causales. Protocolo fijo
registrado antes del nuevo replay:9variantes/2desempates/2universos=36politicas.
Particion26octubre70/30 y todo historial ya visto: NOholdoutindependiente.

187formaciones RVOL,79en diez. Referencia primera diaria alfabetica:
base42completos24objetivo/12stop/6ninguno(3faltantes); cercana<=25%ancho inicial
38completos23/10/5(3faltantes); temprana<=09:45+cercana30completos19/7/4
(3faltantes); retest17completos7/7/3(1faltante). Carrera+.25/-.25% SUBYACENTE
en30min, no10/20opcion. Cercana cambia primera compania en3fechas y omite4dias
de base; temprana+cercana cambia3 y omite12. No mismas operaciones mejoradas.

Seleccion temporal por media neta hipotetica4bp usa SOLOtramoantiguo y minimo
20caminos/10fechas: eligio NEAR_LEVEL25/ALPHABETIC; antiguos23completos13/5/5,
posteriores15completos10/5/0. Temprana+cercana queda exploratoria:17antiguos<20.
Medias netas4bp positivas pero intervalos95% porfecha incluyen0; costes reales
de opciones pendientes. MayorRVOLenempate no mejoro referencia diez, VWAP no
cambio primera diaria, cuerpo60no mejoro media19. No hacerlos filtrosnuevos.

Delay1min base24a14objetivos/12a20stops, finalfijo29min; delay2min17objetivos/
19stops, no monotonicidad ni latenciarealmedida. MFE/MAE son camino30min entero,
no posicion hasta cierre. Gaps:41confirmacionescercanas dan36openposteriorcerca,
2alejados,3dentro; diagnostico, no nueva politica ajustada con beneficios.
Revalidar distancia/precio vigente requiere evaluacion prospectiva separada.

55testsOK0.877s; auditoria independiente19hashes/187featurescausales/725caminos
Decimal/36politicas y sumas/costesOK. Procesos propiosBelowNormal, sin SQLvivo/
broker/servicios/cola/avisos/ordenes. Datosfaltantes no rellenados ni fillmid.
Propuesta APPLICATION.md: BBVsolo vsBBV+ORB, mismos contratos/fondos/rangos/
ITM5OTM/salidas, primeraglobal, Ask/Bid reales/latencia/costes yBBV desplazados.
No monitor nuevo ni SIM/REAL nuevos activados. Sin commit/push ni nueva
afirmacion de saludoperativa;14:56 es historico. Fuentes primarias StGallen y
OIC consultadas. Evidencia privada exports/trade_review/2026-12-10_opening_application/
REPORT.md,REPORT.html,APPLICATION.md yprotocol/registration/analysis/validation/
application_checks.json. Estudio reproducible sin permisos de cuenta.


## Investigacion con datos reales completada - 10 diciembre, 16:20 ET

La preferencia actual del usuario sustituye el destino SIM de la propuesta
anterior: investigacion historica y observacion de precios reales, sin activar
una nueva estrategia de compra ni otro monitor. Practica conectada y REAL usan
owner_market_data en codigo, pero ejecuciones locales de practica son sinteticas;
no se afirma igualdad de configuracion viva, tiempos, costes o fills.

Archivo de opciones congelado RO:16.896observaciones OPRA existentes viaSchwab,
17Nov-10Dic. Cruce independiente con cincofamilias en diezsimbolos:155ventanas
en intervalo temporal, ninguna con quote delmismosimbolo en30sdesdeconfirmacion.
RVOL14deesasventanas; resto del historial anterior al archivo. Faltaquote significa
desconocido, no ausencia de contrato. No son precios historicos continuos ni fills.
No calcular rentabilidad+10%/-20% de opciones a partir de esta ausencia.

Reconciliadas cincofamilias, primera porfecha alfabetica, barreras+.25/-.25%
SUBYACENTE30min: ORB5 34/20/6 de60completos(25faltantes); RVOL24/12/6 de42(3);
retest24/21/7 de52(10); VWAP34/21/18 de73(11); CambioHora7/13/14 de34(5).
Objetivo/stop/ninguno; diferentes carteras, no mismas operaciones filtradas.
Variante cercana RVOL23/10/5 de38(3faltantes), temprana+cercana19/7/4 de30(3).
Mantener candidata cercana y comparar temprana; retest/VWAP/CambioHora no aportan
evidencia para reemplazarla. Ninguna demuestra ganancia de opciones ni oportunidad
adicional real a BBV. Muestra ya examinada, costes/cobertura desiguales.
RVOL senales solo en7de10simbolos; GLD sin20aperturas completas para referencia.
Los aparentes100% de ochoestrategias con1o4casos/otra metrica no justifican nuevas
compras; Iman carece de Worden. Preservar negativos y desconocidos.

Protocolo sin moduloSIM: futuras observaciones Ask/Bid, admision histórica,
ITM/5OTM/vencimientos/rangos/fondos/spread vigentes, horas originales y huecos;
comparar BBVsolo vsBBV+candidata/primera global y desplazamientos. Cotizacion
favorable no es fill confirmado. Diseñar captura acotada sin competir con compra/
salida ni presupuesto de proveedor; NOimplementada/activada por esta revision.

Auditoria independiente16.896filas/155ventanas/cincofamilias y SHA correctos;
sin testsproducto porque no cambio producto. Evidencia privada
exports/trade_review/2026-12-10_real_data_research/REPORT.md,coverage.json,
validation.json,observed_quotes.json.gz,inventory.json,coverage.py,validate.py.
APPLICATION.md anterior marcado como sustituido respecto al destinoSIM.
Sin nuevas llamadas broker, ordenes, avisos, servicios, commit/push o salud.


## Estudio de apertura activado solo con avisos - 10 diciembre, 17:21 ET

Usuario autoriza observador independiente de candidata con avisos, nunca ordenes.
Sustituye estado previo sin monitor; no activa SIM ni nueva compraREAL.
Protocolo y aislamiento: OPENING_RANGE_OBSERVATION.md. Registros privados
separados, fuentesRO sin peticiones nuevas a broker; opcion/admisión no
observadas quedan desconocidas. Las reglas actuales de operacion se
conservan. Prueba de entrega y actividad verificadas; primera sesion
prospectiva pendiente, no eficacia nueva demostrada. Detalle CURRENT y
diario; evidencia 2026-12-10_orb_observer/. No commit/push.
