# Estado operativo y motivos de espera

20Nov2026: un unico resumen dinamico distingue conexion, disponibilidad del
ejecutor y estado de la cola. Se actualiza cada cinco segundos con el estado
publicado de menos de cinco segundos. La lectura de cola es atomica y solo
de visualizacion; no toma el mutex de escritura ni inicia procesos de trading.

real_readiness.py devuelve un estado, mensaje y accion para cada situacion:
preparacion pendiente, esperando apertura/estrategia, pausa, orden en curso,
primera compra consumida, sesion terminada, saldo insuficiente o comprobacion
pendiente. Un documento incompleto no se muestra como listo. El modelo nunca
otorga permisos de compra ni sustituye las validaciones del ejecutor.

La autorizacion de Cuenta se publica separada de la disponibilidad de fondos.
Un error OAuth exige reconectar JJTradeAI-Cuenta; no se oculta como fallo
generico, tampoco al arrancar el host. Un saldo no verificable sigue bloqueando
compras, pero no se presenta como una autorizacion vencida. La evidencia de
autorizacion CURRENT caduca si no se actualiza; REAUTHORIZE permanece hasta
un consentimiento o consulta correctos. Revision informativa del host1.

El recuadro de parametros ya no contiene otra lectura de disponibilidad que
pueda quedar congelada. Los motivos y acciones estan junto a las conexiones;
Cola real conserva sus controles y las razones de cada intento de entrada.

Se mantienen los controles de saldo, contrato, spread, senal vigente, preview,
SEV25, una primera entrada por cola, objetivo elegido y stop20. Actualizar la
informacion no autoriza a eliminar esos requisitos. SIM no cambia.

La reconexion OAuth sigue usando los callbacks locales registrados, desde el
navegador de la VPS. Una futura distribucion web/movil necesita su propio
flujo seguro y callback registrado; no se publica el callback actual por este
cambio. No hay gestion multiusuario ni almacenamiento nuevo de credenciales.

Pruebas, despliegue y limitaciones vigentes: CURRENT_CONTEXT y diario.
Evidencia privada: exports/trade_review/2026-11-20_operating_status/.
