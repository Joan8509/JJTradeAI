# Continuidad actual de JJTrade AI

## Entrega vigente de codigo - 16 de diciembre de 2026

El usuario solicita guardar en GitHub los cambios acumulados desde13Dic.
Detalle de alcance y validacion: [checkpoint16Dic](GITHUB_CHECKPOINT_2026-12-16.md).
Codigo `a7085a4c3125389827a2ff395aabe54dc00f9953` publicado enmain; SHA remoto comprobado igual el 2026-12-16T21:04:19.406404-05:00.
Confirmacion conservada en el checkpoint y un commit documental posterior.
Contexto operativo completo anterior conservado localmente en
exports/trade_review/2026-12-16_github_checkpoint/CURRENT_CONTEXT.before_publication.md.
Diario vigente local: SESSION_STATE_2026-12-16.md. Un clon no contiene esas
evidencias privadas: no inferir autorizacion, saldo, seleccion o salud actual.

## Contrato vigente

Consultar [STRATEGY_OPERATING_CONTRACT](STRATEGY_OPERATING_CONTRACT.md).
BBV15min: apertura desde dentro de bandas previas/iniciales/actuales;
ancho previo>=0,75%media y movimiento hacia afuera de CADA banda>=3%ancho
previo. Direccion precio/media y relojes originales30s/frescura3s intactos.
REAL09:30/09:45 minimoextra0 y exencionmaximoexposicion; desde10:00 minimo
0,75% y maximo5% del ancho actual. Son medidas distintas, no pisos de ganancia.
Consulta de reducir expansion a2% NO autoriza cambiar el3%; distancia15% no
activada. Primer cruce con todas las condiciones; no operar solo por tocar.

STEP5 vigente: Bid estrictamente>+2,5% arma0bruto; +10 protege5, +15 protege10,
+20 protege15, +25 protege20 y sucesivos5. No vende al primer toque10; al
retroceso al piso solicita venta. Redondeo valido, timestamps frescos, pisos
persistidos nunca bajan y STOP20 prioritario. La VPS vigila Bid; el piso es
un disparador, no garantia del precio de fill o resultado neto. Detalle en
[REAL_STEP_PROFIT](REAL_STEP_PROFIT.md). Objetivos fijos mantienen su protocolo.

ITM y primeros5OTM, siguiente vencimiento autorizado, rango, saldo, spread,
preview y SEV25 conservados. Primera compra confirmada excluye las otras;
no rearmar una cola consumida al validar o publicar. Pausa no detiene salidas.
Incertidumbre y cierres manuales requieren sus pruebas y conciliacion.

## Continuidad de ejecucion

Tras claim, sustituir fuente vieja de preparacion solo por lectura calificada
de MISMA identidad, primer reloj y sesion. No renovar plazos ni repetir cadena
o preview. Guardas actuales antes/despuesOAuth siguen validando. Lector Ask de
BUY pendiente independiente del de posiciones con fill; hilo separado y
recuperacion unica solo tras cancelacion terminal confirmada sinfills.
Marcas entry_source_refresh_revision1/pending_entry_quote_reader_revision1.

Claims conjuntos de un uso, prueba del cierre anterior causal, lectura del
diario autoritativa y agenda por publicacion conservan sus regresiones.
Ver [referencias](BOLLINGER_REFERENCE_INPUTS.md) y
[entradas/salidas](REAL_EXIT_INPUTS_PRECISION.md). No omitir permisos del broker
ni ampliar plazos para evitar un rechazo. Configuracion no demuestra carga.

## Investigacion y siguiente comprobacion

Estudios offline de accion no prueban+10% de opcion ni fills. Comparacion2vs3
historica no demostro mejora de certeza al bajar expansion. ORB es observador
separado, solo estudio/avisos, sin operar o cambiar BBV. No activar filtros
nuevos a partir de una muestra ya examinada.

La entrega de entrada tiene1389pruebasOK y hashes estables; suplemento20OK.
La carga protegida del16Dic verifico STEP5 y ambos adaptadores, conservando
control/cola/diario y procesos de mercado. Son hechos historicos; comprobar
procesos, heartbeat, autorizaciones y recepcion por simbolo antes de afirmar
salud actual. Siguiente: medir deteccion, preparacion, POST/fill y salida en
la proxima senal elegible de la seleccion del usuario, sin ordenes de prueba.

GitHub conserva fuentes seleccionadas, no datos privados ni un backup completo
de la VPS. Respaldo de noviembre no incorpora cambios posteriores. Conservar
herramientas privadas y datos exclusivos al conciliar PC/VPS/baseGit segun
las instrucciones de AGENTS.md y documentos locales de migracion.
