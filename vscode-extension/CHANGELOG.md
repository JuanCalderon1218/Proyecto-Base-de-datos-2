# Historial de cambios

## 1.1.3 - 2026-12-06

- Nuevo: **iniciar sesión con Google**. La extensión abre el navegador y, al terminar, vuelve a VS Code con la sesión iniciada. Un código de un solo uso evita aceptar inicios que la extensión no pidió.
- Nuevo: **cambiar el estado de una alerta** desde el detalle del panel, desde la barra lateral (botón ✓) o con el comando «NoSQL: Cambiar estado de alerta». La justificación es obligatoria.
- El estado muestra desde dónde se cambió («Revisada · VS Code», «Resuelta · Web») y el detalle incluye el historial de cambios con su justificación.
- Si un administrador desactiva tu cuenta, la extensión cierra la sesión y lo explica en lugar de mostrar un error genérico.
- Cada solicitud envía la cabecera `X-Client` para que la bitácora del sistema registre que la acción vino de VS Code.

## 1.1.2 - 2026-12-04

- Corregido: las fechas se mostraban 5 horas adelantadas. Ahora se interpretan en UTC y se muestran en la hora local.
- Corregido: el dato "Última vez" del detalle de una alerta siempre aparecía vacío; ahora muestra la última actualización.
- El estado de las alertas se muestra en español (Pendiente, Revisada, Resuelta).

## 1.1.1 - 2026-12-03

- Corregido: al seleccionar una alerta, el detalle se mostraba al final de la tabla, fuera de la vista. Ahora aparece encima de la tabla y se desplaza automáticamente hasta él.
- El detalle de la alerta se presenta ordenado (severidad, score, usuario, operación, colección, registros, ocurrencias, fechas y reglas con su motivo) en lugar de JSON.
- La fila seleccionada queda resaltada, se puede abrir con el teclado (Enter) y el panel muestra el estado de carga o el error.

## 1.1.0 - 2026-12-01

- Nuevo recuadro **Monitoreo en vivo** en el panel: estado del agente en la nube (activo, reconectando o desactivado), base vigilada, colecciones, cambios detectados, lotes enviados y último cambio.
- Nueva línea de estado del monitoreo en la barra lateral.
- Consulta `GET /monitor/status` con JWT junto con el resto de los datos al pulsar Actualizar.

## 1.0.1 - 2026-11-27

- Se incorporó el icono PNG (128 x 128) para la ficha pública del Marketplace.
- Se registraron correctamente el README, el icono, la licencia y el historial de versiones como recursos del paquete VSIX.
- Se mejoró la descripción y la guía de instalación para el público.
- Sin cambios en el motor FastAPI ni en las reglas de detección.

## 1.0.0 - 2026-11-27

- Primera versión funcional: panel nativo de VS Code, consultas de eventos y alertas, y envío de pruebas a FastAPI.
- Conexión JWT y API Key, visualización del Score y estado de las integraciones con Discord/GitHub Issues.
