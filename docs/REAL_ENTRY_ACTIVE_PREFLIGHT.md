# Menos espera antes de enviar la compra REAL

2 de diciembre de 2026. La comprobación previa del coordinador para una entrada
activa usa el borrador y la identidad de la llamada `enter()` que está ejecutando
ese mismo proceso. Revalida cuenta, caducidad del borrador, disponibilidad,
estrategia actual y permiso de preview exacto. No descifra por separado todo el
diario para encontrar una solicitud que acaba de preparar.

Esto es una comprobación local previa, no una autorización durable reutilizable.
`begin_submit` sigue reclamando la solicitud bajo bloqueo, validando identidad,
estado, plazo, incertidumbres y prueba de recuperación. Antes del POST se siguen
leyendo dos snapshots nuevos del diario, uno antes de OAuth y otro después de
OAuth/esperas. Retenciones nuevas, cambios en la solicitud, señales retractadas,
preview/fondos no actuales y plazos vencidos siguen impidiendo el envío.
Una llamada terminada o un proceso reiniciado no pueden reutilizar el borrador.
Las ventas y las cancelaciones conservan su lectura previa original.

Si falla esa comprobación previa se distingue disponibilidad cambiada, señal no
vigente o preview no vigente, en vez de registrar únicamente un rechazo genérico.
No se atribuye retrospectivamente a uno de ellos un incidente sin evidencia.

La publicación de tiempos de preparación y el resumen del seguimiento de precios
no esperan a sus mutex informativos. Si están ocupados se omite esa muestra o
resumen; no se cambia una decisión de entrada/salida ni se devuelve un permiso
anterior. La evidencia asíncrona de intentos de cotización conserva su publicación.
Los contadores/resúmenes pueden quedar incompletos bajo contención; su ausencia
no significa que no hubo señal, consulta o fallo. Se conserva el error original.

Una observación confirmada de cancelación, rechazo, expiración o fill despierta
la cola, además del monitor de salida existente, sin esperar el intervalo normal
de entradas. Despertar es solo una pista de planificación. La cola vuelve a leer
el diario y mantiene la recuperación máxima de una compra con prueba de no
ejecución, mismo contrato/cantidad y ventana original de 30 segundos.
PENDING_CANCEL, incertidumbre o fills parciales no autorizan otra compra.

La prueba admite CANCELED por el broker sin fills, o EXPIRED local sin broker_id
con LOCAL_REQUEST_NOT_DISPATCHED u ORDER_HTTP_NOT_ATTEMPTED. Una solicitud solo
PREPARED debe abandonarse de forma durable primero; ni un error genérico ni la
ausencia de recibo prueban que no hubo HTTP. El caso no enviado conserva la
reserva de primera compañía y la señal para una única recuperación con nueva
cotización/preview. Resuelve el descarte anterior de una señal usada aunque su
solicitud no llegó al POST; no identifica retrospectivamente la condición que
rechazó aquella compra. Las solicitudes históricas sin prueba exacta no adquieren
permiso. Un segundo fallo, aviso de preview o caducidad no habilita un tercero.

No se cambia el plazo local de 10 segundos, el precio límite al Ask observado,
la estrategia vigente, rangos, ITM/cinco primeros OTM, dos vencimientos permitidos,
preview, fondos, primera compañía, beneficio elegido o stop20. Una orden limitada
puede seguir sin ejecutarse; no se desactiva su cancelación de caducidad ni se
reenvía una orden de resultado incierto para aparentar una entrada más rápida.

El worker publica `entry_active_grant_revision=1` y
`entry_confirmation_wakeup_revision=1`; el host informa
`entry_diagnostic_nonblocking_revision=1` y `position_watch_nonblocking_revision=1`.
`entry_requote_revision=2` identifica la recuperación con prueba local no enviada.
Pruebas ejecutadas, mediciones y carga efectiva solo en CURRENT_CONTEXT y el
registro diario. Los recuentos de I/O y carreras sintéticas no constituyen una
nueva medición de tiempo entre señal y fill en el mercado.
