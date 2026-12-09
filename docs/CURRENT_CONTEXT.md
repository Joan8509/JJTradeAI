# Continuidad actual de JJTrade AI

## Guardado solicitado - 9 de diciembre de 2026

Publicado el codigo en `main`: `35ed9e21b2ad95013fb3e0282d65e3f0a86c9161`.
SHA remoto comprobado igual mediante consulta directa el 2026-12-09T16:01:31.673273-05:00.
26 archivos de codigo, pruebas y documentacion tecnica. Las fuentes coinciden
con las 979 pruebas previas; esta publicacion no ejecuta una suite nueva.
Los 79 documentos historicos locales ajenos a la entrega se conservan intactos.
Este recibo documental se guarda en el commit posterior al de codigo.
No se reiniciaron servicios, activaron compras ni enviaron mensajes por guardar.

La continuidad operativa detallada y sus evidencias permanecen en la VPS:
`docs/SESSION_STATE_2026-12-09.md` y
`exports/trade_review/2026-12-09_github/CURRENT_CONTEXT.before.md` conservan el
contexto completo anterior. Los diarios, revisiones de operaciones, bases,
respaldos, configuracion DPAPI y credenciales estan excluidos de Git. En un clon
pueden faltar; no reconstruir cuentas ni permisos desde el codigo publicado.

## Mejoras incluidas

El detector mueve calendario, veinte cierres oficiales, apertura oficial y
relojes durables a cuatro lectores auxiliares acotados. El hilo ordenado de
precios consulta resultados en memoria sin esperar SQL. Resultados por vela y
generacion; commits invalidan referencias, barras pendientes siguen cercadas.
La apertura recuperada normaliza Nueva York a UTC. Pool revision 2; fabrica
de produccion activa explicitamente el modo asincrono. Detalle en
[BOLLINGER_REFERENCE_INPUTS.md](BOLLINGER_REFERENCE_INPUTS.md).

REAL agenda candidatas desde la publicacion atomica actual de la cola y vuelve
a reclamar bajo bloqueo. La recuperacion autorizada espera evidencia vigente
sin gastar su unico intento mientras conserva el plazo original. Las guardas
de transporte registran la causa saneada del rechazo local, manteniendo ambas
validaciones nuevas. Cotizaciones de posicion y calendario de salida tienen
roles independientes; menos lecturas redundantes y despertar tras fill durable
tambien mediante el wrapper de comandos. Lectores RO mantienen conexiones por
hilo con transacciones nuevas; fallos no renuevan resultados. Detalle en
[REAL_EXIT_INPUTS_PRECISION.md](REAL_EXIT_INPUTS_PRECISION.md).

## Contrato que se conserva

Leer [STRATEGY_OPERATING_CONTRACT.md](STRATEGY_OPERATING_CONTRACT.md) antes de
cambiar condiciones. Bollinger requiere apertura dentro y salida con expansion
minima del 3% por banda, manteniendo controles actuales de direccion, referencias,
scope, correcciones y deduplicacion. No autorizar precios de mas de 3 segundos
ni renovar los 30 segundos de primera estrategia completa al esperar referencias.
No reemitir avisos historicos ni inventar aperturas al reconectar.

Conservar contratos ITM y los primeros cinco OTM, siguiente vencimiento solo
segun la alternativa autorizada, fondos, spread, preview y politica SEV25.
Conservar primera entrada y exclusiones, pausa, propiedad/cantidad, retenciones
por cierres manuales, claims durables y tratamiento de envios inciertos.
STEP vigente mantiene piso inicial del 5% y escalones actuales; STOP del 20%.
Los pisos intermedios del 15%/25% propuestos previamente siguen SIN implementar.
Esta entrega no cambia estrategia, porcentajes, permisos ni simulacion.

## Validacion y carga comprobadas

979 pruebas pasaron en 208.189 segundos, compilacion y hashes de fuentes estables.
La reproduccion aislada con referencias preparadas recupero las cuatro primeras
estrategias investigadas con sus timestamps originales. Es un contrafactual con
ventanas retenidas parciales y referencias canonicas, no playback completo de
TC2000 ni medida de rentabilidad o de entrada real. La funcion historica exacta
que produjo la cola anterior no quedo registrada: no inventar esa atribucion.

La recarga cooperativa del collector y la adopcion final terminaron a las
15:46:56 ET. Se mantuvo el respaldo normal de arranque; este excedio la espera
inicial de 600 segundos y el fallo del helper quedo preservado. No se inicio
un segundo collector. Inventarios de tareas contienen candidatos transitorios
de singleton: verificar el propietario real, no comparar listas volatiles.
Control original restaurado; cola/diario preservados, sin rearmar companias.
Propietarios REAL, radar, interfaz y supervisor de conexion conservados.

Verificacion independiente terminada a las 15:48:17 ET: 30/30 muestras saludables,
30 heartbeats distintos y 661 precios de 18 simbolos. En ESA ventana, cola
interna mediana 0.000823 s, maxima 0.373878 s y calculo maximo 0.032812 s.
Cuenta/Datos y nueve roles se observaron vigentes entonces. No confundir estos
tiempos con POST, fill de Schwab o entrega al telefono, ni con disponibilidad
futura. No se genero un trade nuevo para medirlos ni para probar STOP real.

Evidencia privada en `exports/trade_review/2026-12-09_radar_fix/` y
`exports/trade_review/2026-12-09_precision_fix/`; los fallos iniciales de pruebas
y carga se conservan junto con la validacion final. No ampliar pruebas verdes
historicas a un estado de proceso actual: volver a comprobar identidad,
heartbeat y recepcion antes de afirmar funcionamiento en otra sesion.

## Siguiente paso

Medir deteccion, POST y fill en la proxima operacion autorizada sin rearmar una
cola consumida para pruebas. Revisar el arranque lento con respaldo por separado
si se necesita reducir tiempo de reinicio. Publicar codigo no reinicia servicios,
reconecta cuentas, activa compras ni envia mensajes. El recibo GitHub se registra
en [GITHUB_CHECKPOINT_2026-12-09.md](GITHUB_CHECKPOINT_2026-12-09.md).
