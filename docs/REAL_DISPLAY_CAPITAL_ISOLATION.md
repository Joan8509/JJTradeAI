# Lectura informativa del saldo sin retener el bloqueo de entrada

26Nov2026. El host calculaba el saldo mostrado bajo el mismo mutex de cuenta
que usa la admision de compras. La lectura y descifrado del diario dentro de
ese mutex podia hacer esperar una entrada por una consulta de pantalla.

display_budget_snapshot lee una publicacion atomica actual del diario sin
tomar su bloqueo de escritura y sin retener el mutex de cuenta durante I/O.
Luego calcula la informacion bajo el mutex y comprueba de nuevo la vigencia.
No guarda resultados ni concede permisos. budget_snapshot/funding_capacity,
reservas, previsualizacion y admision operativa conservan lectura bloqueada.
El host publica display_budget_isolation_revision=2. Su resumen de retenciones
externas tambien lee el diario atomico actual sin tomar el mutex del escritor.
Ambas lecturas son informativas; las consultas y guardas de ejecucion mantienen
su serializacion. Una lectura invalida no publica un estado listo. SIM no cambia.

La regresion con una lectura de pantalla detenida comprueba que funding_ceiling
puede tomar el mutex sin esperar. Otra mantiene el rechazo por incertidumbre
en el camino autoritativo aunque la pantalla tenga otra instantanea. No mide
el ahorro real de entrada ni demuestra la causa exclusiva de las pausas VPS.
Pruebas, carga y limitaciones actuales: CURRENT_CONTEXT y diario26Nov.
