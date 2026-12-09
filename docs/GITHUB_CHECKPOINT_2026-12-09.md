# Checkpoint del 9 de diciembre de 2026

Guardado solicitado por el usuario y publicado en `main`.
Codigo: `35ed9e21b2ad95013fb3e0282d65e3f0a86c9161` (26 archivos).
SHA remoto comprobado igual por consulta directa el 2026-12-09T16:01:31.673273-05:00.
Esta confirmacion se conserva en el commit documental posterior al de codigo.

Incluye referencias asincronas acotadas del detector, apertura oficial con clave
UTC, agenda REAL desde publicacion atomica, recuperacion dentro del plazo original,
diagnostico preciso de guardas y adquisicion independiente de precios/calendario
de salida. Las referencias salen del hilo de precios; las decisiones y las
mutaciones ordenadas siguen en su hilo propietario. Se mantienen estrategia,
frescura, deduplicacion, controles de contrato/fondos/preview, cierres manuales,
STOP del 20% y ganancia escalonada vigente. No implementa pisos intermedios nuevos.

Diseno en [BOLLINGER_REFERENCE_INPUTS.md](BOLLINGER_REFERENCE_INPUTS.md) y
[REAL_EXIT_INPUTS_PRECISION.md](REAL_EXIT_INPUTS_PRECISION.md); contrato en
[STRATEGY_OPERATING_CONTRACT.md](STRATEGY_OPERATING_CONTRACT.md).

## Validacion

979 pruebas pasaron en 208.189 segundos, compilacion y hashes estables.
Incluyen regresiones de SQL fuera del hilo de precios, concurrencia entre
simbolos, referencias por generacion, apertura UTC, relojes originales, datos
vencidos, correcciones y controles del ejecutor. Las pruebas usan datos
aislados y no requieren enviar ordenes reales ni mensajes de prueba.

La reproduccion aislada recupero las cuatro detecciones investigadas con sus
tiempos originales, con referencias preparadas y sin cola interna simulada.
Ventanas parciales/canonicas: no es una medicion real de entrada ni rentabilidad.

Carga del collector adoptada el 9 de diciembre a las 15:46:56 ET, con control,
cola y diario preservados. Verificacion independiente a las 15:48:17 ET:
30/30 muestras saludables, 661 precios, cola maxima 0.373878 segundos.
Estos datos corresponden a esa ventana y al detector, no al tiempo de ejecucion
de Schwab ni a una comprobacion nueva realizada al guardar en GitHub.
El arranque con respaldo normal excedio el plazo inicial del helper; fallos y
recuperacion quedan documentados localmente. No reiniciar servicios por publicar.

## Privacidad y continuidad

Solo codigo, pruebas y documentacion tecnica seleccionados. Los 79 documentos
historicos ajenos a esta entrega permanecen intactos y fuera del commit.
Diarios operativos, credenciales, configuracion privada, cuentas, contratos de
operaciones, bases y respaldos quedan locales bajo las exclusiones existentes.
El contexto completo previo se conserva en el respaldo privado de esta entrega;
el resumen publicado es [CURRENT_CONTEXT.md](CURRENT_CONTEXT.md).

Guardar en GitHub no modifica autorizaciones, cola, procesos ni servicios, y no
envia operaciones o mensajes. Falta medir deteccion a POST/fill en la siguiente
operacion autorizada; no usar una cola consumida como prueba de compra.
