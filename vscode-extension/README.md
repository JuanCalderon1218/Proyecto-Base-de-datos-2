# NoSQL Anomaly Monitor — VS Code

**Monitoriza eventos, consulta alertas y verifica el Score del Detector de Anomalías NoSQL desde Visual Studio Code.**

Extensión propia del proyecto **Sistema Web Inteligente para la Detección de Anomalías NoSQL**. Conecta VS Code con FastAPI/MongoDB y muestra el historial de eventos y alertas desde el editor; permite enviar pruebas controladas y consultar las integraciones automáticas de Discord/GitHub Issues.

## Funciones

![NoSQL Anomaly Monitor](resources/icon.png)


- Panel integrado y botón propio en la barra lateral.
- **Alertas y eventos por base de datos**: columna «Base», filtro por base (`GET /events/databases`) y alertas agrupadas por base en la barra lateral.
- **Bases conectadas** (`GET /sources`): ver qué base se vigila. Los administradores pueden cambiarla (`POST /sources/{id}/activate`) y probar su conexión (`POST /sources/{id}/test`).
- **Explorador de datos** (`/explorer/tree`, `/explorer/documents`, `/explorer/indexes`, `POST /explorer/run`): ver colecciones, documentos e índices, y ejecutar consultas desde un archivo `.mongodb.js` con `Ctrl+Enter`.
- **Avisos en vivo**: actualización automática, notificación de alertas pendientes nuevas, contador en el ícono y base vigilada en la barra de estado.
- Indicador **Monitoreo en vivo** (`GET /monitor/status`): muestra si el agente en la nube vigila la base del cliente, los cambios detectados y los lotes enviados.
- Comprobar `/health` y cambiar el destino entre Render y localhost.
- Iniciar sesión **con Google** (se abre el navegador y vuelve a VS Code) o con usuario y contraseña (JWT), y consultar `GET /dashboard/summary`, `/alerts`, `/events` e `/integrations/history`.
- Guardar `EVENT_API_KEY` y JWT mediante `vscode.SecretStorage` (no en el repositorio ni settings.json).
- Enviar eventos por `POST /events` con `X-API-Key`: normal, UPDATE de 550, DELETE de 550, DELETE de 1500, horario inusual y formulario personalizado.
- Mostrar resultado real de FastAPI: Score, severidad, reglas y estado de las integraciones.
- **Cambiar el estado de una alerta** (Revisada, Resuelta o Pendiente) con una justificación obligatoria. En la web se ve como «Revisada · VS Code» y queda en el historial de la alerta y en la bitácora.
- Ver el historial de estados de cada alerta: quién la cambió, desde dónde (Web o VS Code) y por qué.
- Si un administrador desactiva tu cuenta, la extensión cierra la sesión y te indica cómo pedir la reactivación desde la web.
- Abrir las incidencias de GitHub y el dashboard web.
- Confirmación antes de enviar eventos sintéticos. **No modifica documentos reales de MongoDB:** solo registra eventos en el detector, que pueden crear alertas y notificaciones.

## ¿Qué puedes hacer desde VS Code?

- Consultar el dashboard de FastAPI/MongoDB Atlas, los eventos, las alertas y el historial de integraciones.
- Ejecutar una prueba READ normal con **Score 0, NORMAL**.
- Enviar una prueba sintética DELETE de 1500 registros y consultar el resultado **MASS_DELETE, Score 75, CRITICAL** (sujeto a reglas adicionales).
- Consultar si Discord notificó y GitHub Issues creó una incidencia.
- Utilizar `vscode.SecretStorage` para las credenciales JWT y la API Key.

**Aviso:** los eventos del editor son sintéticos y no eliminan documentos de MongoDB, pero pueden activar notificaciones reales y crear Issues. La extensión requiere credenciales autorizadas de la API; no incluye acceso público a la base de datos de terceros.

## Instalación rápida

1. En VS Code: **Extensiones** (`Ctrl+Shift+X`) → menú `...` → **Install from VSIX...**.
2. Seleccionar `NoSQL_Anomaly_Monitor-1.2.0.vsix` y recargar VS Code si se solicita.
3. En la barra lateral abrir el icono **NoSQL Monitor** → **Abrir panel completo**.
4. Pulsa **Comprobar API**. La URL predeterminada es `https://detector-anomalias-nosql.onrender.com`.
5. Pulsa **API Key** e ingresa el `EVENT_API_KEY` de Render (no el JWT; no publicarlo).
6. Pulsa **Iniciar con Google** (el navegador pedirá permiso para volver a VS Code) o **Iniciar sesión** con usuario y contraseña. Es independiente de la API Key.
7. Pulsa **Actualizar** y prueba primero **Normal**. Después puedes enviar **DELETE 1500 · CRITICAL** (puede crear GitHub Issue/Discord).
8. Comprueba resultados en el panel y en GitHub/Discord. No repitas pruebas críticas sin necesidad.
9. Abre una alerta y usa **Marcar revisada** o **Marcar resuelta**: escribe la justificación y confirma. También puedes usar el botón ✓ junto a la alerta en la barra lateral o el comando **NoSQL: Cambiar estado de alerta**.
10. Usa el filtro **Base de datos** del panel (o el botón de filtro de la barra lateral) para ver solo una base.
11. Crea un archivo `consultas.mongodb.js`, escribe `db.<coleccion>.find({})` y pulsa `Ctrl+Enter`: el resultado se abre al lado.
12. En **Configuración** (`nosqlMonitor`) ajusta `autoRefreshSeconds` (0 lo desactiva) y `notifyMinSeverity`.

## Prueba de desarrollo

Abre esta carpeta `vscode-extension` en VS Code, presiona `F5` para iniciar **Extension Development Host** y utiliza la barra lateral NoSQL Monitor. No requiere `npm install` para ejecutar; solo usa APIs nativas de VS Code.

Ejecuta `npm test` para las pruebas unitarias y `npm run check` para verificar sintaxis (requiere Node.js 18+ para la suite de tests).

## Icono, descripción y publicación

La ficha del Marketplace usa el icono PNG de 128 × 128 de `resources/icon.png`, este README y el archivo `CHANGELOG.md`. El publicador es `calderonmango`. El logo del perfil de publicador es distinto del icono de la extensión.

## Empaquetado oficial

Con Node.js 22 o superior y conectividad al registro npm:

```bash
npm install -g @vscode/vsce
vsce package --no-dependencies
```

Si no tienes conexión al registro de npm, el ZIP de entrega incluye un instalador `.vsix` ensamblado directamente siguiendo la estructura VSIX; ejecuta el script `scripts/build_vsix.py` para regenerarlo.

## Publicación en el repositorio con pocos commits

El código fuente se mantiene en `vscode-extension/`, sin subir claves, tokens, `node_modules` ni instaladores `.vsix` al árbol fuente. Las pruebas de extremo a extremo se verificaron en VS Code con una operación READ normal y una operación DELETE simulada de 1500 registros, con Score 75, Discord enviado y GitHub Issue creada.

## Arquitectura

```text
VS Code (extensión JavaScript)
     ├── /health (GET, sin credenciales)
     ├── /auth/login (POST, usuario y contraseña)
     ├── /dashboard/summary, /alerts, /events, /integrations/history (GET, JWT)
     ├── /events/databases, /sources, /monitor/status (GET, JWT)
     ├── /sources/{id}/activate, /sources/{id}/test (POST, JWT de administrador)
     ├── /explorer/tree, /explorer/documents, /explorer/indexes (GET) y /explorer/run (POST, JWT)
     └── /events (POST, X-API-Key)
               └── FastAPI existente -> Motor de anomalías -> MongoDB Atlas
                                                   └── Discord / GitHub Issues
```

La extensión sirve como tercera integración del **entorno de desarrollo** si el docente acepta extensiones propias de VS Code. No sustituye las integraciones de alertas Discord/GitHub Issues ni implementa MCP/Agent Skills.
