# Prevencion de interrupciones de autorizacion

El supervisor revisa los perfiles de datos y cuenta para avisar antes de que una
reconexion pendiente impida nuevas compras. No inicia sesion por el usuario ni
extiende el consentimiento del broker. El refresco automatico del acceso sigue
a cargo de la integracion OAuth existente.

Antes de la apertura oficial del calendario local realiza una comprobacion de
solo lectura de ambos perfiles a 60, 30, 10 y 5 minutos de abrir. En una sesion
habitual corresponde a 8:30, 9:00, 9:20 y 9:25 ET. No inventa aperturas en fines
de semana o festivos. Cada checkpoint se ejecuta una vez, con ventana de 90s;
si el supervisor no estaba funcionando entonces, no declara aquella revision
realizada. Si la primera consulta alcanza la apertura, omite la segunda.
La proxima apertura oficial se conserva en memoria durante la misma fecha ET;
se vuelve a leer al cambiar de fecha o alcanzar esa apertura. Un fallo espera
60s antes de reintentar. No abre SQLite en cada heartbeat ni inventa calendario
si no hay lectura valida. El presupuesto SQL comienza tras abrir la conexion.

Durante la sesion lee el estado reciente publicado por el ejecutor cada 30s.
No anade consultas al broker al detectar una estrategia, comprar o vender.
Las comprobaciones previas usan cotizaciones de acciones y lista de cuentas;
no consultan ni crean ordenes. Comprobar autorizacion no demuestra una senal,
un contrato asequible, efectivo disponible ni una ejecucion futura.

Telegram distingue reconexion necesaria, comprobacion fallida y recordatorio
preventivo por autorizacion de cinco dias o mas. Este ultimo no significa
que el permiso haya vencido ni constituye un plazo oficial del broker. El
mensaje identifica el perfil y enlaza la pantalla de reconexion. Al comprobar
ambos perfiles en la ultima revision previa puede enviar una confirmacion
de conexiones. Autorizar sigue requiriendo el navegador de la VPS y la pagina
oficial de Schwab. La seleccion y la cola se conservan.

Los mensajes tienen deduplicacion durable. Un envio con resultado incierto no
se repite automaticamente; el dashboard avisa de la falta de confirmacion.
Un rechazo explicito 429 respeta la espera solicitada y solo se reintenta
si el motivo del aviso sigue vigente. No existe un segundo lector de Telegram.

El launcher de la tarea existente de la app inicia el supervisor oculto con la
identidad del propietario. Un bloqueo exclusivo impide dos supervisores activos.
Publica su propio estado mediante reemplazo atomico; no escribe control, cola
ni diario de operaciones. La UI muestra revision reciente, calendario pendiente,
renovacion preventiva y avisos sin confirmacion; estas notas no conceden ni
retiran permisos de compra. El estado actual del ejecutor sigue siendo la
referencia operativa.

Codigo: schwab_connection_watch.py, scripts/watch_schwab_connections.py,
real_schwab_connection_panel.py y scripts/start_jjtrade_app.ps1.
Pruebas: tests/test_schwab_connection_watch.py. Resultado efectivo de carga,
heartbeat y navegador solo en CURRENT_CONTEXT y diario correspondiente.

## Aclaracion del ultimo aviso en el dashboard — 8 diciembre 2026

Un aviso de «no se pudo comprobar» no demuestra que el consentimiento haya
vencido. Si una comprobacion posterior del ejecutor vuelve a confirmar Cuenta
y Datos, el dashboard muestra el aviso anterior con su hora y aclara el estado
actual. No inventa la causa del fallo ni la hora exacta de recuperacion.
Si el estado actual es UNKNOWN o requiere autorizacion, no reutiliza el exito
viejo del supervisor ni presenta la conexion como recuperada.

La aclaracion usa el ultimo aviso entregado y su clave durable ya existente,
sin nuevas consultas, mensajes o cambios al supervisor. Los avisos preventivos
por edad mantienen su explicacion separada. En «Preparar companias», una
autorizacion pendiente de Cuenta se identifica expresamente como JJTradeAI-Cuenta;
no solicita seleccionar la misma cuenta otra vez ni habilita activar por una
bandera de disponibilidad contradictoria. Las guardas reales se conservan.

64pruebas correctas y navegador local/remoto verificados; recarga soloUI y
estado final segun CURRENT_CONTEXT y diario08Dic. No se envio otroTelegram para
esta aclaracion ni se modificaron companias, compras o salidas.
