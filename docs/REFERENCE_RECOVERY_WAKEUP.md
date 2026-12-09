# Recuperacion de referencias al detectar un hueco

25Nov2026: la recuperacion periodica esperaba300segundos entre barridos ysolo
comprobaba veinte periodos previos. Un hueco posterior podia durar toda una
oportunidad. Tampoco recuperaba el primer minuto completado de la vela actual
cuando su apertura era desconocida.

Revision2 conserva el barrido300s y permite al detector avisar al mismo hilo
de recuperacion mediante una solicitud en memoria por simbolo conocido. No
hay SQL, REST ni espera de red en esa llamada. Agrupa duplicados, maximo un
aviso aceptado por simbolo cada15s, cuatro simbolos por turno y un segundo
minimo entre peticiones HTTP. Retry-After y pausasHTTP globales se conservan.

Solo recupera ventanas oficiales faltantes del mismo proveedor/feed/alcance.
Para apertura desconocida busca exclusivamente el primer minuto ya completado.
Nunca usa un minuto posterior ni crea barras ante una respuesta vacia. No
sobrescribe datos existentes. Geometria relee referencias confirmadas en sus
reintentos existentes. No emite senal por recuperarOHLC, renueva30s ni permite
precios antiguos. No abre otroWebSocket ni cambia las ventas.

Corrige la espera local300s cuando el proveedor tiene los datos; no soluciona
ausencia de negociacion elegible enIEX ni conectaNasdaqBasic. La procedencia
de minutosDIA requiere contraste. Validacion/carga soloCURRENT_CONTEXT.
