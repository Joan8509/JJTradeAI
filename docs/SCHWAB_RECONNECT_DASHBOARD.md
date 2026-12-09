# Reconexion visible desde Operacion Real

El indicador superior comprueba cada cinco segundos el estado publicado por
el ejecutor. Solo acepta publicaciones de menos de cinco segundos. Distingue
Datos y Cuenta: autorizada, requiere autorizacion o pendiente de comprobar.
Un estado desconocido no se presenta como conectado. No consulta al broker.

En «Reconectar con Schwab», «Preparar reconexion» inicia, solo a peticion del
usuario, el receptor HTTPS local existente de cada perfil. Se reutiliza un
receptor ya disponible y no se duplica un proceso que esta arrancando.
El enlace aparece solo si el health local confirma autorizacion habilitada.
Los procesos son ocultos y duran como maximo treinta minutos. No se crean
certificados ni se cambian callbacks, claves, perfiles o reglas de operacion.

Los callbacks actuales son loopback: Datos8182 y Cuenta8186. Los enlaces se
abren en el navegador de la VPS. Desde otro equipo se necesita escritorio
remoto; no apuntan al localhost del telefono. El dashboard lo explica junto
a los controles. No se publica OAuth en Tailscale ni se recogen credenciales
en Streamlit. El usuario inicia sesion y consiente directamente en Schwab.

Preparar acceso no inicia OAuth ni envia ordenes. El estado se actualiza
despues del consentimiento cuando el ejecutor verifica su autorizacion.
La cola conserva su estado; una cola activa puede evaluar nuevas senales
al recuperar autorizacion. No se rearman colas consumidas ni se repiten
senales vencidas. SIM, estrategia y gestion de salidas no se modifican.

Implementacion: real_schwab_connection_panel.py, schwab_reauthorization.py,
integracion en real_preparation_panel.py. Pruebas aisladas sin broker en
tests/test_schwab_reauthorization.py. Carga y comprobacion efectivas en
CURRENT_CONTEXT y diario del dia.
