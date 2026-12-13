# Observacion de ruptura del rango de apertura

Autorizacion del usuario, 10 diciembre 2026: aplicar y notificar la candidata
solo para estudiar; conservar lo construido y no operar con esta estrategia.

## Regla congelada

`ORB5_RVOL_NEAR_OBSERVATION_V1`, en proceso independiente:

- Velas de un minuto ALPACA/IEX ya guardadas en la VPS y calendario oficial local.
- Rango de las primeras cinco velas completas desde 09:30 ET.
- Direccion segun cierre del rango frente a su apertura; doji sin candidata.
- Volumen del rango >=1.5 veces la mediana de exactamente veinte aperturas
  anteriores completas. Una sesion ausente ocupa su lugar; no usar dias mas viejos.
- Primera ruptura por cierre de un minuto en esa direccion, 09:36-10:30 ET.
- Extension positiva <=25% del ANCHO del rango. Una primera ruptura demasiado
  alejada no se sustituye por otra posterior mas atractiva.
- Ventana hasta09:45 registrada como comparacion, no filtro obligatorio adicional.
- Aviso solo si confirmacion posterior a activacion y antiguedad <=30segundos.
  Reiniciar no renueva ese reloj ni envia señales historicas.

El minimo de expansion Bollinger vigente, la apertura dentro, los contratos,
fondos, entradas, salidas, escalones y stop de REAL no se modifican. Esta
estrategia no escribe en tablas de senales/avisos/cola de la operativa.

## Aislamiento

`opening_range_observer.py` y `scripts/observe_opening_range.py` abren la base
de mercado y archivo existente de opciones con mode=ro/query_only, consultas
indexadas acotadas y snapshots breves. No hay APIs de mercado, OAuth, cuentas,
previews, ordenes ni callbacks de compra. No importa clases de ejecucion.
Datos y deduplicacion propios bajo una carpeta privada ignorada por Git.
No se reinicia ni modifica ninguna tarea o proceso de produccion.

Telegram corre en hilo separado; los mensajes dicen EN ESTUDIO y que no hubo
orden. Claim durable antes del envio; resultado incierto no se reenvia a ciegas.
El worker no lee actualizaciones del bot ni compite con su poller de botones.
La tarea propia SYSTEM puede usar una clave Telegram dedicada protegida DPAPI
LocalMachine, en carpeta restringida a SYSTEM/Administrators. No copia claves
Schwab, Alpaca ni credenciales de cuentas. Solo permite sendMessage a destino
autorizado, sin markup ni botones. CPU de este proceso por debajo de prioridad
normal; lecturas SQL acotadas a0.5s. No usar modo Windows de I/O de fondo:
en la prueba privaba de disco al propio observador y agotaba su plazo de lectura.

## Analisis y limites

Se guardan formacion, veinte referencias, tiempos, cobertura, casos tardios y
faltantes. Tras treinta minutos completos se mide carrera simetrica +0.25%/
-0.25% del SUBYACENTE desde open siguiente, referencia ideal, nunca un fill.
Ambas barreras en la misma vela quedan ambiguas; huecos quedan desconocidos.
Los eventos tardios no cuentan como eficacia prospectiva. Resultados por
simbolo/fecha no equivalen a primeras operaciones globales ni dias adicionales
a BBV; estas comparaciones posteriores requieren su cronologia original.

Las cotizaciones de opciones se copian pasivamente del archivo ya generado por
Schwab. No se lanzan solicitudes nuevas. Esa cobertura puede ser insuficiente
para saber si habia contrato asequible o si ofrecio +10% antes de -20%; se
declara desconocido, no se inventan cotizaciones o ganancias. La captura
continua especifica de contratos y la admision prospectiva siguen pendientes
de un diseno que no afecte el presupuesto de la operativa.

El balance inicial de diez sesiones y revision20-40sesiones son revisiones,
no aprobacion automatica de compras. El periodo empieza cuando se verifique
captura en una sesion nueva; activar fuera de mercado no cuenta como jornada.

## Operacion del observador

Tarea nueva `JJTrade-EstudioApertura-Rango`; registro con
`scripts/register_opening_range_observer.ps1 -Register` solo tras pruebas y
configuracion privada. Activacion/identidad, prueba de entrega y comprobacion
de preservacion se registran exclusivamente en CURRENT_CONTEXT y diario.
Este documento no demuestra que este funcionando en una fecha posterior.

Estado privado: `exports/private_runtime/opening_range_observer/heartbeat.json`.
Archivo privado: `research.sqlite3`, protocolo y universo congelados al preparar.
Detener solo estudio: crear `stop.request` en esa misma carpeta y deshabilitar
su tarea exacta. No afecta REAL ni salidas de posiciones abiertas.
