# Playback de anchura y apertura de Bollinger

## Excepcion de apertura autorizada - 14 diciembre

Usuario confirma quitar el maximo5% de exposicion SOLOen las velas oficiales
09:30/09:45 ET. Desde10:00 se conserva. Esta decision sustituye la aplicacion
de cap a esasdosvelas descrita debajo; no cambia ancho previo.75, apertura3
de cadabanda, desdeDENTRO ni relojes/fondos/contratos/salidas. Revision3 de
real_entry_quality. Pruebas y carga efectiva figuran soloencontexto/diario.
La muestra investigada no demuestra rentabilidad de contratos ni garantiza
que una senal admitida tenga contrato valido o fill. No emitir ordenhistorica.

## Autorizacion posterior de cercania REAL

Tras el estudio de hipotesis, usuario solicita "aplica la mejora". Se autoriza
maximo5%anchoactual de exposicionfuera de banda en compras automaticasREAL,
incluyendo09:30/09:45. No activa impulso25 o apertura5. Es validacion actual
enprovider/guardas, no esperar nuevo precio ni renovar30s. Avisosbase/SIM/salidas
no cambian. real_entry_quality revision2 y recibo de maximo5. Estadoefectivo y
1195pruebas en CURRENT/diario12dic; carga08:56:12ET. Esta decision sustituye
solo el estado noactivado de cercania en las entradas historicas de abajo.

## Hipotesis adicionales sin esperas - 11 diciembre, 20:54 ET

scripts/study_bbv_refinements.py evalua tres comparaciones fijas y separadas:
exposicion del precio fuera de la banda <=5% del ancho actual, impulso desde
apertura >=25% del ancho previo, y aperturas individuales ya>=5% en la foto
original. No ajustar umbrales, combinar ganadores o modificar elegibilidad.
Impulso respeta direccion CALL/PUT y usa apertura oficial y ancho anterior.
Una medida de distancia5% no es porcentaje de ganancia ni piso de salida.

La candidata de cercania aumenta la proporcion descriptiva pero elimina
movimientos favorables y no aumenta favorables de primera observada diaria.
Impulso mayor no supera referencia; foto5% con un caso no informa trayectoria
de esperar primer5. No se activa ninguna regla ni espera adicional. Conservar
la operacion actual y contrastar candidata en datos prospectivos con contratos.
Datos ya explorados, cobertura incompleta y resultados del subyacente siguen
siendo limitaciones; la comparacion no demuestra +10opcion/rentabilidad.

Cinco pruebas nuevas mas30regresiones, conciliacion independiente72features y
4politicas, hashesoperativos sin cambios. Evidencia privada en
exports/trade_review/2026-12-11_bbv_refinements/. No monitor ni telemetria nuevos.

## Alcance corregido el 11 de diciembre, 20:33 ET

El usuario aclara que el estudio profundo solicitado es de la estrategia BBV
ACTIVA, saliendo desde dentro de Bollinger con volatilidad. No es ORB ni rangos
de apertura de uno/tres/cinco minutos. Se conserva investigacion ORB separada.
Nuevo scripts/study_bbv_precision.py reutiliza exclusivamente el snapshot ya
congelado y la cohorte de este documento. No cambia el detector o la operacion.

Compara la regla vigente (ancho previo>=0.75%media y cada banda>=3%ancho previo)
en las primeras dos velas09:30/09:45 y el resto, por simbolo, direccion, bandas
de anchura, partes temporales y primera senal observada por dia. No selecciona
simbolo por rendimiento futuro. Primera observada no reproduce contratos,
fondos, compra efectiva o todas las oportunidades no capturadas.

Retrasos hipoteticos de0/1/2min parten del open del minuto siguiente y conservan
MISMA hora final original, con casos completos comunes. Recalculan referencia
del subyacente, no cotizacion/fill de opcion. No inferir retraso de segundos ni
latencia del detector desde tiempo transcurrido dentro de vela. Faltantes,
conflictos de minutos, sesiones incompletas y doble toque quedan explicitos.

Evidencia privada 2026-12-11_bbv_precision_corrected/REPORT.html,analysis.json,
validate.py,validation.json/tests.log. Siete pruebas nuevas mas23regresiones
de estudio/gate; conciliacion independiente de caminos con precios absolutos.
Resultados cuantitativos y limitaciones actuales en CURRENT/diario. No subir
minimos ni activar filtro nuevo por el mejor segmento de una muestra examinada.

## Autorizacion posterior de aplicacion

Tras revisar los resultados el usuario solicita "ok aplicalo". El minimo previo
0.75%media se incorpora al detector compartido y su revalidacion REAL, junto con
apertura3%de CADA banda y salida desde dentro. No modifica STOP20/STEP5/10+ ni
renueva relojes. El estudio no lo activa automaticamente: esta autorizacion
posterior sustituye el estado de candidato. Codigo bollinger_expansion.py y
bollinger_phone_worker.py; recibos prior_bandwidth_revision1. Estado efectivo y
validacion permanecen en CURRENT/diario. Se conserva informe original como
evidencia exploratoria, sin convertir resultados del subyacente en +10opcion.

## Correccion temporal solicitada por el usuario

El primer informe mide el ancho AL PRIMER AVISO. El usuario precisa estudiar
primero separacion existente, despues apertura individual.
scripts/study_bollinger_band_sequence.py conserva el informe anterior y crea
otro en exports/trade_review/2026-12-11_band_sequence_playback/. Usa el mismo
JSON congelado y mismas senales/futuros/particiones. Primera etapa:
100*(previous_upper-previous_lower)/previous_middle, bandas de ultima vela
completada. Semantica contrastada con bollinger_tick_stream._shape, que calcula
previous usando veinte cierres previos. No usa extremos posteriores ni bandas
finales de la vela nueva. Es una referencia previa explicita, no reconstruccion
de la anchura al primer tick o inmediatamente antes del toque intrabar.

Segunda etapa conserva salida desde dentro y desplazamiento hacia afuera de
CADA banda >=3% del ancho previo. Aumentar solo ancho total no basta si una
banda no se abre hacia afuera. Presenta ambos desplazamientos originales sin
inventar primeros cruces. Sensibilidad conjunta4/5 sigue siendo foto inicial
al3, no reproduce esperar hasta el primer cruce4/5.

Compara minimos fijos previos0/0.5/0.75/1/1.25/1.5/2 con informe AL AVISO al
lado; por compania, primeras dos velas/resto, partes anterior/posterior y casos
favorables descartados. No elige automaticamente un umbral ni activa filtros.
Cinco pruebas nuevas mas once anteriores cubren independencia del ancho previo
respecto al precio/ensanchamiento nuevo, ambas aperturas, seleccion, geometria,
deduplicacion causal y futuros desconocidos. Validacion privada concilia features
contra JSON crudo, barreras de precio absoluto y baseline/futuros identicos.
No prueba fills, +10opciones ni salud actual. Cifras en CURRENT y diario.

Estudio del 11 de diciembre de 2026 solicitado por el usuario. No cambia el
detector, las compras, los avisos, las salidas ni la simulacion. No crea tareas.
Codigo: scripts/study_bollinger_bandwidth.py; pruebas:
tests/test_bollinger_bandwidth_study.py. Datos y resultados de la instancia
permanecen en exports/trade_review/2026-12-11_bandwidth_playback/, ignorado Git.

## Dos medidas distintas

- Anchura normalizada: 100 * (superior - inferior) / media.
- Apertura minima de cada banda: el menor de los desplazamientos hacia afuera
  de superior e inferior, dividido por el ancho anterior y multiplicado por100.

La regla existente exige al menos3 en la segunda medida. El estudio compara
anchuras minimas0/0.5/0.75/1/1.25/1.5/2 y aperturas3/4/5/7.5/10.
Se usan valores del primer evento original, sin recalcular con el cierre futuro.
La comparacion de apertura4/5 NO reproduce esperar al primer cruce de4/5:
capturar la primera senal al3 censura esa trayectoria. Del mismo modo, seleccionar
por anchura inicial no equivale a esperar a que una senal estrecha se ensanche.

## Protocolo reproducible

La captura usa SQL query_only/mode=ro, watermark de eventos y paginas cortas;
minutos por simbolo/fecha con indices y plazos acotados. Sin interfaces de
cuentas, ejecucion, OAuth ni HTTP. Congela la seleccion actual de diez simbolos,
eventos y minutos con hashSHA256. La cohorte estudia solo versionv9, operaciones
TRADE, sesion regular, apertura dentro de bandas anteriores, expansion>=3 y
exposicion REAL vigente, exenta en las dos primeras velas. No es una busqueda
de todas las configuraciones que pudieron existir ni una reproduccion de
fondos, contratos o la primera compra global de la app.

Los resultados usan la apertura del MINUTO SIGUIENTE como referencia ideal
del subyacente; se excluye el minuto parcial de la senal. Puede retrasar hasta
60segundos y no permite inferir una ejecucion rapida ni +10% de una opcion.
Horizontes1/3/5/15minutos, barreras simetricas0.10/0.10 y0.25/0.25porciento.
La comparacion principal es+0.25 antes de-0.25 en15minutos. Un doble toque en
la misma vela sin orden demostrable es ambiguo; un gap observado a la apertura
se ordena antes de los extremos de esa vela. Minutos ausentes, horizonte aun
no completo o cruce de cierre quedan desconocidos, sin rellenar precios.

Dividir fechas en70%anteriores y30%posteriores. La seleccion exploratoria en
anteriores exige30casos completos,5fechas y35%retencion; desempata a favor de
menor restriccion. Fechas ya estudiadas anteriormente: NO validacion independiente.
Sensibilidad por simbolo, primeras dos velas/resto y remuestreo de dias completos
conserva correlacion del mismo dia. No elimina mezcla de simbolos, seleccion de
senales notificadas ni comparaciones multiples; no demuestra causalidad.

## Validacion y entrega

El HTML playback.html contiene tablas, division temporal, descartes favorables,
segmentos por compania e intervalos descriptivos. analysis.json conserva cada
evento y sus resultados; validation.json concilia las barreras de forma
independiente usando precios absolutos y comprueba hashes/conteos. Pruebas cubren
distincion de medidas, causalidad, no usar el minuto parcial, apertura exterior,
sesion/calidad REAL, PUT, futuros, huecos, ambiguedad, gaps y deduplicacion.
Resultados efectivos, fecha y limitaciones de la muestra solo en CURRENT y diario.
Ningun minimo nuevo queda habilitado por generar el informe.
