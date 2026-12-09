# Precios retrasados con apertura ya conocida

Corrección técnica23Nov2026; carga efectiva en CURRENT_CONTEXT, no inferirla
por existir código en disco. Preserva V9,3% por cada banda,apertura dentro,
precio actual máximo3s,plazo30s original y toda validación SIM/REAL.

Carga comprobada23Nov18:57ET:colector4088,ambasrevisiones1 ySHAfuentesvalidado.
480pruebas aprobadas; evidencia privada de despliegue y límites en continuidad.

Antes, cualquier trade procesado con más de3s añadía la vela a missed_openings,
incluso con apertura ya conocida e historia completa. Un retraso de precio
que no era una estrategia podía impedir el primer reloj completo de una
estrategia válida y fresca posterior de esa misma vela.

Ahora solo una vela ininterrumpida y ordenada, con apertura e historia ya
conocidas, sin referencias pendientes, sin cuarentena ni incertidumbre previa,
puede conservar evidencia de un trade retrasado. STALE_EVIDENCE_ONLY nunca
contiene señal ni autoriza una compra. Si la geometría era completa, conserva
su timestamp real para NO renovar la ventana al recibir después otro precio.
Una señal posterior requiere un precio nuevo y fresco y el plazo original.
Si el plazo ya venció, sigue descartada. Duplicados ya observados no invalidan
una apertura conocida. No hay HTTP ni espera nueva en este tratamiento.

Apertura perdida, reconexión a mitad de vela, corrección, fuera de orden no
conocido, datos futuros, historia o commits pendientes conservan las guardas
anteriores. No se reconstruye una oportunidad desconocida ni se rearma una
cola. Los precios viejos no se convierten en precios actuales.

Se persiste bollinger_candle_audit en la transacción de publicación ya existente:
por feed/alcance/versión/símbolo/vela/motivo conserva primer/último ejemplo y
contador, independientemente del raw limitado a200000filas. Retención14días con
limpieza acotada al arrancar. Sin credenciales ni respuestas de broker. No es
una fuente de señales ni permiso de entrada. Un errorSQL de esta evidencia
opcional se revierte por savepoint sin perder publicación de señal/reloj;
candle_audit_failures se expone en diagnóstico de ingestión.

El recibo de carga publica delayed_evidence_revision1 y candle_audit_revision1.
Esta corrección reproduce un fallo del código anterior; no demuestra que fuera
la causa exacta de los candidatos Apple23Nov, cuyos ticks recibidos de mañana
ya no se conservaban. No cambia la divergencia NasdaqBasic/IEX de BABA ni
reduce filtros para admitir aperturas fuera. No modifica objetivos,escalones,
stop20%,fondos,contratos,preview,SEV25 ni la primera entrada.
