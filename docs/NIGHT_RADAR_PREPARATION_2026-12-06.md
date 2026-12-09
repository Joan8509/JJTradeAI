# Preparacion del radar nocturno y revision de Alpaca

## CALL/PUT nocturnos: producto y acceso son comprobaciones distintas - 06Dic 18:34 ET

El usuario insiste en operarCALLPUT y no confirma la propuesta deaccionesSIM.
Se comprueba directamenteCboe: **SPX,XSP,VIX,RUT tienenGTH20:15-09:25ET**,
iniciando domingo20:15ET. SIexisten compras/ventas deCALLPUTnocturnos enesos
productos. [GTHactualCboe](https://www.cboe.com/about/global-trading-hours).

Opciones deacciones/ETFselectos tienenotraampliacion:07:30-09:25ET ycurb
16-16:15ETsegunclase, no sesion21. El anuncioacciones23/5no las convierte
enopcionesnocturnas. [TablaexplicitaCboe](https://www.cboe.com/document/tech-spec/document/technical-specifications/equity-options-extended-trading-hours-faq/).

Schwab publica5Nov2026 que susclientespuedenusar desde02Novlas sesiones
07:30-09:25/16-16:15 yqueincluyeSPXXSPVIXRUTMRUT. Esa publicacion no confirma
20:15-09:25paraSchwab ni ordenesAPI; no afirmar ni probarunrechazoausente.
[AvisopropioSchwab](https://workplace.schwab.com/story/extended-hours-select-cboe-options-on-schwab).

Resultado concreto: opcionesnocturnasSIenCboeindices; nuestros equityETFoptions
no21; accesoSchwab/APIGTHnocturno pendiente de confirmacion oficial. Ninguna
orden/cuenta se modifica. No se autoriza moduloaccionespor esta respuesta;
no basta cambiar reloj/activarcola/cambiar ticker. FreeovernightAlpaca ofrece
stockdata, no acreditaindiceGTHni replica nuestra estrategia enesosproductos.

## La elegibilidad de acciones no confirma ejecucion automatica - 2026-12-06 18:30 ET

Usuario pregunta si podemos ponerapp de noche. Podemos evaluar un modulo de
acciones; se pideconfirmacion explicita del cambioproducto paraevaluacionSIM,
sin enviosreales. Nuestraimplementacion deordenes actualserializaOPTION/NORMAL.
No se activa con cambiar reloj oarmarcompanias. No trasladar10%/stop20opciones
aacciones sin decisiones del usuario yvalidaciondeentradas/salidas.

Schwabpublica que sesionovernightEXTO esexclusiva dethinkorswim; esto no prueba
que laAPIdeJJTrade lo admita. Dosrutasdeldeveloperportal noexponen texto legible;
no se obtuvo contrato oficialactual deovernightAPI yno se prueba unaorden.
Se conserva incertidumbre, sin basarseenafirmacionesdeterceros ni adivinarque
SEAMLESS incluyeovernight. [AlcancepublicadoSchwab](https://www.schwab.com/stocks/extended-hours-trading).

Observador comprobado vivo18:29ET, PID9872,esperando,sin avisos/ordenes. Etapa
actual: recopilar/validardatos, no operacionautomatica nocturna habilitada.

## Lista de acciones por cobertura publicada - 06Dic 18:26 ET

Para responder cuales de nuestras19 pueden negociarse directamente de noche,
se cruza la cobertura publicada de Schwab (todosS&P500/Nasdaq100/Dow30, mas
cientosETF) conla lista de constituyentes que publicaNasdaq. Resultado:
**AAPL,NVDA,TSLA,AMD,META,MSFT,MU,AMZN,NFLX,AVGO,SPCX**. Es una inferencia
basada en esas dos fuentes, no una orden aceptada o comprobacion individual
enla cuenta delusuario. No trasladarla aCALLPUT ni asumir accesoAPIEXTO.
[CoberturaSchwab](https://www.schwab.com/stocks/extended-hours-trading),
[constituyentesNasdaq](https://www.nasdaq.com/articles/global-indexes/nasdaq-100-index).

No se encontro enpaginaspublicas consultadas una confirmacion individual de
BABA,NIO o los seisETF de radarSPY,QQQ,IWM,DIA,GLD,SLV. Eso no significa que
esten excluidos. Para listaexacta vigenteSchwab indica enTOS Watchlists/Public/
24HourTrading oicono24 delsimbolo. No usar otrobroker para confirmarSchwab;
ni quotes gratuitasAlpaca comoelegibilidaddeorden. Sin nuevasactivaciones.

## Confirmacion explicita del alcance del anuncio - 06Dic 18:02 ET

El usuario insiste en que la apertura habilita todo como de dia. El propio
FAQ de Nasdaq23/5, diciembre2026, **pagina5**, apartado sobre opciones, futuros
y ETF, indica expresamente que futuros y opciones conservaran sus horarios
existentes y que los ETF pasaran al23/5 junto a las acciones. Por tanto, el
anuncio no habilita automaticamente los CALLPUT de acciones/ETF actuales.
[FAQ oficial, pagina5](https://www.nasdaq.com/docs/nasdaq-global-trading-hours-faqs-for-issuers#page=5).

Verificacion independiente Cboe: opciones de acciones elegiblesGTH07:30-09:25,
RTH09:30-16,curbselect16-16:15; clasesETFya16:15 mantieneneseRTH. Si hay opciones
de indicesSPX,VIX,XSP,RUT conGTH20:15-09:25: otrosinstrumentos, no equivalen a
opcionesAAPL/QQQ/SPY ni pruebanaccesoSchwabAPI o aptitud deJJTrade paraoperarlas.
[Horarios Cboe actuales](https://www.cboe.com/about/hours/us-options).

No se cambian los contratos, ordenes, horarios o controles de JJTrade; no se
infieren permisos deotroproducto. Lectura de textoPDF exitosa, captura de
imagen en herramienta fallo; no se declara comprobacion visual de la pagina.

Revision: 6 de diciembre de 2026, 16:38 ET. Estado: investigacion y preflight;
el detector nocturno NO esta implementado ni desplegado.

## Prueba gratuita preparada y proceso verificado - 06Dic 17:48 ET

El usuario pregunta como seguir. Se implementa una prueba pasiva de datos,
sin cambiar el detector de estrategia, las compras, los avisos ni la cola.
`overnight_feed_observer.py` consulta solo datos de mercado gratuitos de las
19companias de la lista actual. Frecuencias: quotes cada5s, latestbars15s,
trades30s e historicoBOATS300s con corte de al menos16min de antiguedad.

Ventana unica: **domingo06Dic20:00ET a lunes07Dic04:20ET**. La hora20 inicia
la captura de contexto de BOATS; incluye las21:00 y21:15 solicitadas. Esta
prueba mide datos, no aplica aun prioridades de estrategia ni emite alertas.
Tras terminar normalmente genera comparacion OHLC de las primeras versiones
capturadas de barras derivadas contra las barras reales publicadas despues.
Huecos, discrepancias y falta de comparaciones se mantienen explicitos.
Coincidir OHLC no demuestra deteccion a tiempo, apertura observada ni BBV.

Pruebas:13unittest correctos, compilacionPython yparse de lanzadorPS correctos.
Comprobacion nativa --check: cuatroGET200, cobertura19quotes/bars/trades con
datos delviernes, historico de ventana actual vacio antesdeapertura. Disco:
37.46GiBlibres; la prueba para al alcanzar128MiB o quedar<512MiB disponibles.
Auth401/403 detiene,429 aplica backoff; rutasHTTPSGETfijas sinredirects, sin
secretos en logs; singleton independiente de los archivos de operacion real.

Lanzadorprivado confirmado a17:47:47ET. Segunda comprobacion17:48:18ET:
PID9872 vivo, estadoWAITING_SESSION, heartbeat actualizado yedad1.42s.
Evidencia privada bajo exports/trade_review/2026-12-06_night_radar/:
launch_receipt.json; observer_check/; overnight_observation/status.json,
samples.jsonl cuando haya consultas, report.json al terminar normalmente.
Es un proceso unico acotado, sin tarea recurrente ni autorrearranque.

El radar de senales nocturnas sigue sin activar. No se enviaron mensajes ni
ordenes, se contrataron servicios o se reiniciaron componentes regulares.
No se certifico la salud viva REAL en este trabajo. Siguiente: revisar los
datos recogidos y decidir la aptitud de esta fuente antes de crear avisos.
Esta seccion sustituye el estado de preparacion/carga pendiente anterior.

Actualizacion 16:47 ET: el usuario pide revisar otras vias de Alpaca sin pagar.
Se comprobo acceso gratuito adicional; ver la seccion siguiente. No equivale
a una activacion del radar ni a trades nocturnos realtime validados.

## Alternativas gratuitas revisadas el 06Dic a las 16:47 ET

Cuatro GET nativos de solo lectura a las 16:46:58 ET dieron HTTP200:
quotes, latest bars y snapshots `overnight` para AAPL/QQQ; y barras historicas
`boats` de QQQ del viernes 04Dic, 00:00-04:00 ET (16 barras de 15 minutos).
Timestamps de quotes/latest bars siguen siendo del viernes porque aun no
abre la sesion nocturna del domingo. Evidencia privada: `preflight_free.json`
en la misma carpeta del probe. Cero ordenes y mensajes.

**Via gratuita posible para evaluar observacion:** `overnight` ofrece quotes
indicativas en tiempo real y latest bars/snapshots. Una quote es una oferta
orientativa de compra/venta; no acredita una operacion ejecutada. Las barras
se documentan como derivadas: no esta probado su retraso efectivo, procedencia
de cada precio ni fidelidad para la apertura/salida BBV. No afirmar que todas
las modalidades gratuitas llevan exactamente15min: esa demora esta explicitada
para trades e historico, no para las quotes indicativas.
[Oferta gratuita nocturna](https://docs.alpaca.markets/us/docs/245-trading-for-trading-api),
[naturaleza derivada y endpoint de barras](https://docs.alpaca.markets/us/reference/stocklatestbars-1).

Por tanto, rechazar BOATS realtime no significa que no exista ningun acceso
gratis. Se corrige esa posible lectura de las notas previas. Un radar
experimental de quotes seria otro tipo de observacion y debe identificarse;
no afirmar cumplimiento de la estrategia establecida sobre esa base sin
validarlo. La peticion actual es investigar; no se cambia el detector, se
implementa otro radar ni se programan muestreos futuros en esta etapa.

Otras vias revisadas:

- Historico BOATS gratuito con15min de retraso: util para playback o confirmar
  despues, no para avisar del instante inicial.
- Posible prueba temporal: el14Jun2024 Dan_Whitnable_Alpaca sugirio solicitar
  a soporte un cupon de30dias. Es evidencia historica, no promocion vigente
  confirmada ni prueba de que incluya BOATS hoy. No se contacto a soporte ni
  se activo ninguna prueba. [Respuesta original](https://forum.alpaca.markets/t/create-opposing-orders/3482/10).
- Elite publica Algo Trader Plus gratuito para uso personal con deposito de
  USD100000. No es una alternativa gratuita sin condiciones de capital;
  no se recomienda ni inicia ese movimiento. [Condiciones oficiales](https://alpaca.markets/elite).

Siguiente comprobacion tecnica si se continua: medir quotes y barras durante
sesion abierta, validar referencias y compararlas con precios reales diferidos.
Una respuesta200 fuera de sesion no resuelve eso. No se ha hallado una via
gratuita permanente y sin condiciones que otorgue BOATS realtime autentico a
la conexion actual. Se mantiene la decision del usuario de no pagarUSD99.

Decision posterior, 16:44 ET: el usuario no quiere pagar USD99 por ahora.
No contratar ni cambiar la suscripcion. El radar nocturno queda pendiente;
se conserva la configuracion de opciones desde las09:30. Esta decision
sustituye el pendiente sobre el coste al final de este documento.

El usuario eligio radar nocturno y avisos desde las 21:00 ET, con prioridad
para las velas de 21:00 y 21:15, conservando las opciones REAL desde las 09:30.
Despues autorizo revisar el acceso de pago de Alpaca, **sin contratarlo**.
El estudio de otras estrategias permanece pausado.

## Resultado comprobado

Consulta privada de solo lectura el 06Dic a las 16:32:25 ET, con las credenciales
existentes y sin mostrarlas: GET latest trades para AAPL y QQQ.

| Fuente solicitada | Respuesta | Interpretacion |
| --- | --- | --- |
| `boats` | HTTP 403, mensaje clasificado SUBSCRIPTION_REQUIRED | Esta conexion no tiene el acceso nocturno inmediato solicitado. |
| `overnight` | HTTP 200, ultimos trades del viernes 04Dic | Responde el servicio alternativo; no prueba datos frescos en domingo por la tarde. |

No se enviaron ordenes ni mensajes. El helper y la respuesta saneada permanecen
en `exports/trade_review/2026-12-06_night_radar/probe.py` y `preflight.json`.
HTTP 200 no demuestra una suscripcion realtime, la recepcion por simbolo ni la
entrega de Telegram. No se abrio otra conexion IEX que compita con la existente.

Alpaca documenta BOATS en tiempo real para Algo Trader Plus. En el plan gratis,
los trades `overnight` llevan 15 minutos de retraso y las quotes son indicativas.
No sirven como sustituto de trades actuales para este radar rapido.
[Documentacion nocturna de Alpaca](https://docs.alpaca.markets/us/docs/245-trading-for-trading-api).

## Acceso de pago revisado

La documentacion oficial publica **Algo Trader Plus por USD 99 al mes**, con
acciones/ETF SIP, mas simbolos por stream e historico sin restriccion de los
ultimos 15 minutos. No es una oferta de Nasdaq Basic ni garantiza las mismas
velas de TC2000. El precio final aplicable a la cuenta debe verse en el panel
antes de contratar. No se verifico elegibilidad, factura ni checkout privados.
[Planes oficiales](https://docs.alpaca.markets/us/docs/about-market-data-api).

Para revisar el plan: entrar en la cuenta de Alpaca asociada a las credenciales
actuales, ir a **Plans & Features**, y consultar **Market Data / Upgrade to
AlgoTrader Plus**. El usuario no ha autorizado confirmar el pago ni cambiar la
suscripcion. No hace falta trasladar las compras de Schwab como parte de esta
propuesta: Alpaca aportaria los datos y Schwab conservaria la ejecucion.
[Ruta del panel documentada por Alpaca](https://docs.alpaca.markets/us/docs/market-data-faq).

El stream BOATS usa `wss://stream.data.alpaca.markets/v1beta1/boats`; IEX usa
otro endpoint. La documentacion limita conexiones y menciona errores 406; hay
que verificar la convivencia efectiva con el proceso existente, no inferirla
del numero de simbolos permitido o de un GET exitoso.
[Endpoints de datos](https://docs.alpaca.markets/us/docs/real-time-stock-pricing-data),
[limites y autenticacion](https://docs.alpaca.markets/us/docs/streaming-market-data).

## Alcance preparado para la futura implementacion

1. Ventana solicitada 21:00-04:00 ET; prioridad 21:00 y 21:15. BOATS abre a las
   20:00: las 21:00 serian el inicio elegido para nuestro radar, no la apertura
   de esa plaza. No confundir BOATS con la nueva sesion de NYSE Arca/Nasdaq.
2. La fecha operativa debe ser la del siguiente dia habil; el domingo de noche
   corresponde al lunes. Verificar calendario, festivos y cambios de hora.
3. Conservar la estrategia completa: apertura dentro de las bandas, salida
   desde dentro y expansion de ambos disipadores. La prioridad de apertura no
   permite omitir estas condiciones ni esperar al cierre de la vela.
4. Verificar las 20 referencias de 15 minutos y su procedencia. No mezclar
   BOATS con IEX/SIP sin una politica explicita y comprobada, rellenar huecos
   o reutilizar sin aviso referencias de sesiones distintas. La seleccion
   definitiva de estas referencias sigue pendiente de validar la fuente.
5. Proceso, almacenamiento y deduplicacion de avisos separados de REAL. Los
   avisos deben indicar NOCTURNO / SOLO OBSERVACION / fuente y hora. No deben
   crear senales de compra REAL, reactivar colas ni ejecutarse a las 09:30
   como si fueran detecciones nuevas de esa hora.
6. Recepcion de trades frescos por simbolo, apertura observada, reconexion y
   entrega de avisos deben comprobarse antes de declarar el radar funcionando.

La operacion regular y su configuracion no se cambiaron. No se verifico ahora
su salud viva; conservar codigo no equivale a certificar conexiones actuales.
No hubo reinicios, tareas nuevas, activaciones, cambios de plan, commits o push.
Cambios de esta etapa: documentacion y probe privado de solo lectura; no suite
de pruebas porque no se modifico codigo operativo.

Siguiente paso: revisar la decision del usuario sobre el coste. Si obtiene el
acceso, repetir preflight y validar historia/stream antes de implementar y
activar el radar nocturno. Pagar por si solo no activa este modulo en JJTrade.
