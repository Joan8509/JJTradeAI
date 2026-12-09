# Comprobacion inicial de fondos sin releer el diario

25Nov2026. La entrada REAL consultaba funding_capacity antes de pedir contratos
y otra vez despues de recibirlos. La primera consulta releia y descifraba todo
el diario aunque solo se usara para descartar un precio minimo imposible.

El host REAL habilita quick_funding_precheck. Ese primer descarte compara el
minimo con el techo de efectivo liquidado ya vigente de la cuenta, sin diario,
red ni permiso nuevo. Un techo suficiente no autoriza comprar: tras buscar
contratos permanece la consulta completa de reservas, fills e incertidumbres;
la previsualizacion exacta y admision final conservan sus controles originales.
Puede consultar una cadena que luego se descarte por reservas; nunca saltarse
el descarte final. Cuenta vencida/restringida sigue sin permitir el precheck.

No hay cache de saldo nueva ni de resultados de senal. Frescura3s, reloj30s,
volatilidad, contratos, cantidad, SEV25 y salidas no cambian. SIM y llamadas sin
opt-in conservan el comportamiento anterior. revision observable:
entry_funding_precheck_revision=1. Validacion/carga efectiva soloCURRENT_CONTEXT.
