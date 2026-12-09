# Dashboard azul al refrescar

Se separa la recuperacion de interfaz del ejecutor REAL y del radar.
No se modifica la cola, el diario, la estrategia ni la gestion de salidas.

La evidencia de la VPS incluyo bloqueo del hilo principal de Streamlit al
recorrer fuentes en Windows, errores al aceptar conexiones Proactor/WinError64
y una espera de arranque en platform._syscmd_ver mediante un subproceso.

La configuracion de produccion desactiva la vigilancia de fuentes con
server.fileWatcherType="none". Las actualizaciones de codigo requieren recarga
explicita de la interfaz. No desactiva refrescos de pantalla ni monitores REAL.

El lanzador scripts/start_jjtrade_app.ps1 utiliza python -m ui_server run app.py
con los mismos puerto y direccion anteriores. ui_server selecciona el bucle
Selector de Windows antes de importar Streamlit y usa la version nativa de
Windows para el sondeo interno de platform, sin esperar cmd/ver. Solo afecta
al proceso UI; no cambia librerias instaladas ni el arranque del broker.

El lanzador asigna prioridad Normal solamente al arbol UI; la tarea lo iniciaba
en BelowNormal. app.py deriva REAL/inicio a dashboard_entry antes de importar
pandas y las bibliotecas de simulacion. Los estilos y rutas se conservan; SIM
continua por su entrada anterior. price_ranges carga pandas/live_market solo
al calcular el rango estadistico; consultar las primas CSV no requiere analisis.

Al identificar procesos UI deben contemplarse los nombres streamlit y ui_server;
los procesos REAL y de mercado se verifican y preservan por separado.
La existencia de un PID o HTTP200 por si solos no prueban renderizado: verificar
apertura, navegacion y refresco en navegador, local y por el enlace del usuario.
Una demora de arranque no justifica repetir reinicios sin diagnosticar.

Estado efectivamente comprobado y recibos privados en CURRENT_CONTEXT y en
exports/trade_review/2026-11-20_blue_dashboard/. No contiene credenciales.
