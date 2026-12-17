# Checkpoint del 16 de diciembre de 2026

Publicacion solicitada por el usuario. Fuentes y pruebas seleccionadas desde
el checkpoint del13Dic; evidencias operativas completas permanecen locales.
Codigo publicado: `a7085a4c3125389827a2ff395aabe54dc00f9953` (56 archivos).
SHA remoto confirmado igual por consulta directa el 2026-12-16T21:04:19.406404-05:00.
Esta confirmacion queda en un commit documental posterior al de codigo.

## Cambios incluidos

- Entradas: lectura actual de la misma senal tras el claim, sin repetir cadena
  o preview ni renovar identidad, sesion, frescura3s o ventana original30s.
- Lector propio para Ask de compras pendientes, separado del de posiciones
  compradas. Recuperacion unica solo tras cancelacion confirmada sin fills;
  incertidumbre, parciales y pausa mantienen las restricciones existentes.
- Primeras velas09:30/09:45 exentas del maximo5% de exposicion, ademas del
  minimo previo; desde10:00 se conserva minimo0,75% y maximo5% del ancho actual.
  Apertura desde dentro, ancho previo>=0,75%media y expansion3%cada banda.
- STEP revision5: superar estrictamente+2,5% arma precio de compra0%bruto;
  +10 protege+5, +15 protege+10, +20 protege+15 y asi cada5 puntos. Bid fresco,
  retroceso real, pisos persistidos nunca bajan y STOP20 prioritario.
- Referencia causal de cierre anterior, calendario preparado, publicacion de
  agenda y lecturas autoritativas del diario; limpieza de claims no enviados
  solo con prueba local exacta. Guardas antes/despues de OAuth permanecen.
- Panel de conexion distingue autorizacion vigente, faltante y desconocida;
  pruebas adicionales de claridad y herramientas de investigacion offline.

## Validacion

1389 pruebas de la entrega de entrada: correctas,239.421s, compilacion y hashes
estables. Incluye detector, contratos, ejecucion, referencias y STEP5. Ademas
20 pruebas de claridad de conexion y estudio offline correctas en
5.669s, con hashes estables de sus fuentes adicionales.
Manifest privado verifica las fuentes antes de guardar. Registros de carga
protegida y comprobacion del ejecutor permanecen locales; son historicos, no
demuestran salud en una sesion futura ni ejecucion exacta de los pisos.

No se activa expansion2%, distancia15%, otra estrategia ni operacion nocturna.
Publicar no cambia seleccion, cola, autorizaciones o procesos de la VPS.
No incluye cuentas, credenciales, bases, backups, datos de operaciones ni
diarios privados. El contexto completo anterior se conserva localmente bajo
exports/trade_review/2026-12-16_github_checkpoint/.
