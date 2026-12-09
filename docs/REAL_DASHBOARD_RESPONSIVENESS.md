# Seleccion de cuenta y navegacion en REAL

7 de diciembre de 2026. La consulta explicita de cuentas y la seleccion ya no
ejecutan los GET de Schwab en el hilo que dibuja la pantalla. Un trabajo por
navegador realiza la lectura existente, con sus limites y validaciones. No
admite una cola de clicks repetidos ni registra cuentas desde el hilo auxiliar.

El panel consulta la finalizacion cada segundo. Antes de compartir la cuenta
con el ejecutor, comprueba que el usuario siga eligiendo esa referencia y usa
el contexto de lectura verificado y reciente existente. Una respuesta posterior
a borrar o cambiar la eleccion no restaura otra cuenta. Si se abandona la
pestana, la lectura puede terminar; el registro espera al panel de cuenta.
Un resultado demasiado antiguo no evita la validacion de vigencia.

La seleccion explicita se conserva separada del valor temporal del widget.
Esto evita que un repintado mientras llega la respuesta pierda la seleccion.
Una consulta pendiente se indica en pantalla y permite navegar a otras vistas.
No se conceden permisos nuevos de operacion al iniciar o terminar un GET.

El apartado Reconectar con Schwab utiliza apertura controlada: solo comprueba
los receptores HTTPS locales cuando esta abierto. Se abre al detectar que
falta una autorizacion. El banner operativo sigue consultando publicaciones
actuales, sin usar cotizaciones ni autorizaciones antiguas como vigentes.

La seleccion guardada y el plan mostrado en Cola real se leen desde archivos
publicados atomicamente, sin esperar los bloqueos del escritor. Estas lecturas
solo dibujan informacion. Armado, pausa, retirada, registro de cuenta y ordenes
mantienen las lecturas y guardas autoritativas existentes. El editor utiliza
una sola lectura informativa de estado por repintado.

No modifica estrategia, contratos, cantidades, objetivos, stop, OAuth del
ejecutor, cola real o gestion de salidas. No instala tareas de Windows ni
inicia consultas de cuenta al cambiar de pestana.

Validacion: 86 pruebas apropiadas pasaron, incluida una consulta retenida que
deja responder a la pantalla y solo registra la cuenta al terminar. Otras
pruebas cubren identidad erronea, resultados para selecciones abandonadas,
errores privados, ausencia de consultas HTTPS con reconexion cerrada y lectura
informativa sin mutex. Una repeticion de 56 pruebas tambien paso.

Se cargo reiniciando exclusivamente la interfaz; el PID del host real y los
cuatro procesos de mercado, la tarea y los hashes de control, cola y diario
se conservaron. Navegador propio comprobo local y enlace Tailscale, solo con
clicks de pestanas, sin excepciones ni cambios de esos archivos.

La prueba no demuestra latencia cero ni un ahorro porcentual: la medicion
anterior no completo el render y no sirve como comparacion numerica. Despues
de la carga hubo transiciones locales ya calientes entre 0.254 y 0.401 s,
pero tambien una primera visita a Cola real de 9.290 s; por el enlace las
medidas fueron de 0.334 a 4.220 s. Incluyen navegador y render, no entrada de
operaciones. Primera carga local 14.964 s y remota 5.751 s en esa prueba. No
presentar los mejores tiempos como limites garantizados. Seleccionar cuenta
con broker demorado se valido de forma sintetica; el navegador productivo no
pulso consulta ni cambio la cuenta del usuario.

Evidencia privada: exports/trade_review/2026-12-07_ui_latency/.
Estado de activacion y limitaciones: CURRENT_CONTEXT y diario07Dic.

Revision adicional del 7 de diciembre, 14:25 ET: la navegacion por pestanas
solicita ahora una ejecucion completa de la UI. Los refrescos de conexion,
cuenta y cola permanecen independientes; el temporizador de Cuenta no dibuja
ni registra lecturas cuando otra pestana esta activa. Esto evita depender de
un fragmento padre para cambiar de vista. No modifica compras ni ventas.

Ultima version paso 51 pruebas, incluida una llamada del temporizador de Cuenta
estando en otra vista. Carga exclusiva de UI preservo ejecutor, mercado, tarea
y hashes operativos. La medicion posterior completo 30 cambios entre Cuenta,
Preparar companias y Cola real, en local y Tailscale, sin contenido ausente ni
excepciones; 20 tardaron menos de 2s. Medianas local1.265s/remoto1.549s, maximo
local7.522s/remoto5.404s. Apertura inicial13.864s/5.950s respectivamente.

El verificador espera que termine la pantalla anterior y usa clics fisicos de
navegador. Las pruebas anteriores con DOM.click al aparecer el primer texto
detectaron pantallas vacias o un clic no conservado; se guardaron como evidencia.
Cambiar tambien el metodo de medicion impide atribuir toda la diferencia al
codigo. El resultado no prueba resolucion de clics durante una carga en curso,
ni latencia instantanea o de trading. Evidencia navigation_1424.json y
navigation_summary_1424.json en la carpeta privada mencionada arriba.
