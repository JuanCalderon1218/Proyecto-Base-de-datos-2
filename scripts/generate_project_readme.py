from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
REPORT = ROOT / "reporte-documentacion.md"

COLLECTIONS = {
    "users": [
        ("_id", "ObjectId", "Identificador interno de MongoDB"),
        ("username", "string", "Nombre de usuario único"),
        ("password_hash", "string/opcional", "Hash seguro de la contraseña (no existe en cuentas de Google)"),
        ("role", "string", "Rol: admin o analyst"),
        ("active", "boolean", "Indica si el usuario está habilitado"),
        ("created_at", "datetime", "Fecha de creación"),
        ("created_by", "string", "Administrador que creó el registro, o «google» si se registró con Google"),
        ("updated_at", "datetime", "Última actualización"),
        ("updated_by", "string", "Usuario que realizó la actualización"),
        ("auth_provider", "string/opcional", "Forma de ingreso: password o google"),
        ("email", "string/opcional", "Correo verificado por Google"),
        ("google_sub", "string/opcional", "Identificador de la cuenta de Google (índice único)"),
        ("display_name", "string/opcional", "Nombre que muestra Google"),
        ("last_login_at", "datetime/opcional", "Último inicio de sesión"),
    ],
    "reactivation_requests": [
        ("_id", "ObjectId", "Identificador interno de MongoDB"),
        ("request_id", "string", "Identificador funcional REQ-XXXXXXXX"),
        ("username", "string", "Cuenta desactivada que pide volver a entrar"),
        ("email", "string/null", "Correo de la cuenta, si es de Google"),
        ("message", "string", "Mensaje opcional para el administrador (máximo 500 caracteres)"),
        ("ip", "string/null", "IP desde la que se envió"),
        ("status", "string", "pending, approved o rejected"),
        ("disabled_by", "string/null", "Administrador que desactivó la cuenta"),
        ("resolved_by", "string/opcional", "Administrador que la atendió"),
        ("created_at", "datetime", "Fecha de la solicitud en UTC"),
        ("resolved_at", "datetime/opcional", "Fecha en que se atendió"),
    ],
    "events": [
        ("_id", "ObjectId", "Identificador interno de MongoDB"),
        ("event_id", "string", "Identificador funcional EVT-XXXXXXXX"),
        ("user_id", "string", "Usuario de la base monitoreada que realizó la operación (no es una cuenta del sistema)"),
        ("operation", "string", "READ, INSERT, UPDATE o DELETE"),
        ("collection", "string", "Colección NoSQL afectada"),
        ("database", "string/opcional", "Base del cliente donde ocurrió el cambio (la envía el agente)"),
        ("cluster", "string/opcional", "Clúster de esa base, sin credenciales"),
        ("records_affected", "integer", "Cantidad de registros afectados"),
        ("success", "boolean", "Resultado de la operación"),
        ("timestamp", "datetime", "Fecha y hora del evento"),
        ("analyzed", "boolean", "Indica si el motor ya procesó el evento"),
        ("is_anomalous", "boolean", "Indica si se detectó anomalía"),
        ("anomaly_score", "integer", "Puntaje de anomalía de 0 a 100"),
        ("severity", "string/null", "low, medium, high, critical o null"),
        ("alert_id", "string/null", "Alerta relacionada si corresponde"),
    ],
    "alerts": [
        ("_id", "ObjectId", "Identificador interno de MongoDB"),
        ("alert_id", "string", "Identificador funcional ALT-XXXXXXXX"),
        ("event_id", "string", "Evento que originó la alerta"),
        ("latest_event_id", "string", "Último evento agrupado"),
        ("user_id", "string", "Usuario asociado"),
        ("operation", "string", "Operación relacionada"),
        ("collection", "string", "Colección relacionada"),
        ("database", "string/opcional", "Base del cliente; las alertas solo se agrupan dentro de la misma base"),
        ("cluster", "string/opcional", "Clúster de esa base, sin credenciales"),
        ("records_affected", "integer", "Registros afectados"),
        ("types", "array", "Tipos de anomalía detectados"),
        ("signature", "string", "Firma utilizada para agrupar alertas"),
        ("score", "integer", "Puntaje de anomalía"),
        ("severity", "string", "low, medium, high o critical"),
        ("reasons", "array", "Razones de la detección"),
        ("detections", "array", "Detalle técnico de las reglas activadas"),
        ("status", "string", "pending, reviewed o resolved"),
        ("occurrence_count", "integer", "Cantidad de eventos agrupados"),
        ("event_timestamp", "datetime", "Fecha del evento"),
        ("created_at", "datetime", "Fecha de creación"),
        ("updated_at", "datetime", "Fecha de actualización"),
        ("reviewed_by", "string/opcional", "Cuenta del sistema que cambió el estado de la alerta"),
        ("reviewed_at", "datetime/opcional", "Fecha del último cambio de estado"),
        ("status_source", "string/opcional", "Desde dónde se cambió el estado: web o vscode"),
        ("status_justification", "string/opcional", "Justificación obligatoria del último cambio de estado"),
        ("status_history", "array/opcional", "Últimos 50 cambios: estado anterior y nuevo, usuario, origen, justificación y fecha"),
    ],
    "sessions": [
        ("_id", "ObjectId", "Identificador interno de MongoDB"),
        ("session_id", "string", "Identificador funcional SES-XXXXXXXX incluido en el JWT"),
        ("username", "string", "Cuenta del sistema que inició sesión"),
        ("role", "string", "Rol de la cuenta al iniciar sesión"),
        ("started_at", "datetime", "Inicio de la sesión en UTC"),
        ("expires_at", "datetime", "Vencimiento de la sesión en UTC"),
        ("ended_at", "datetime/null", "Cierre de la sesión, si el usuario la cerró"),
        ("status", "string", "active o closed"),
        ("method", "string", "Forma de ingreso: password o google"),
        ("source", "string", "Origen: web o vscode"),
        ("ip", "string/null", "IP desde la que se inició la sesión"),
        ("device", "string", "Navegador y sistema, o VS Code"),
        ("closed_reason", "string/opcional", "logout, closed_by_user, account_disabled o role_changed"),
    ],
    "activity_log": [
        ("_id", "ObjectId", "Identificador interno de MongoDB"),
        ("username", "string", "Cuenta del sistema que realizó la acción"),
        ("role", "string/null", "Rol de la cuenta en ese momento"),
        ("kind", "string", "session, page, action, extension o failure"),
        ("action", "string", "Qué hizo, por ejemplo «Cambió estado de alerta»"),
        ("detail", "string", "Dato adicional, por ejemplo la alerta o la página"),
        ("source", "string", "Origen: web o vscode"),
        ("ip", "string/null", "IP del cliente"),
        ("device", "string", "Navegador y sistema, o VS Code"),
        ("extra", "object/opcional", "Datos complementarios, como el método de ingreso"),
        ("created_at", "datetime", "Fecha en UTC; índice TTL que la borra a los 90 días"),
    ],
    "integration_history": [
        ("_id", "ObjectId", "Identificador interno del historial"),
        ("alert_id", "string", "Identificador de la alerta vinculada"),
        ("provider", "string", "Proveedor: discord o github"),
        ("status", "string", "sent, created, skipped o failed"),
        ("result", "object", "Respuesta o metadatos de la integración"),
        ("error", "string/null", "Motivo de omisión o error, cuando corresponde"),
        ("executed_by", "string", "system o usuario que invocó la integración"),
        ("created_at", "datetime", "Momento de ejecución registrado en UTC"),
    ],
    "monitor_state": [
        ("_id", "string", "change_stream para la base del servidor o change_stream:<id> para cada base conectada"),
        ("resume_token", "object", "Último resume token procesado de MongoDB Change Streams"),
        ("counters", "object", "Contadores del agente (cambios, lotes enviados y fallidos, últimas fechas)"),
        ("updated_at", "datetime", "Fecha de la última actualización del token en UTC"),
    ],
    "data_sources": [
        ("_id", "string", "Identificador src_XXXXXXXXXXXX de la base conectada"),
        ("name", "string", "Nombre visible, por ejemplo «Tienda del cliente»"),
        ("database", "string", "Base del cliente que se vigila"),
        ("uri", "string", "Cadena de conexión cifrada (Fernet con clave derivada de SECRET_KEY); nunca se devuelve a la web"),
        ("cluster", "string", "Clúster, sin usuario ni contraseña"),
        ("username", "string", "Usuario de Atlas de la cadena"),
        ("can_write", "boolean", "El usuario tiene permiso de escritura (el Explorador puede modificarla)"),
        ("can_watch", "boolean", "El usuario puede abrir Change Streams (el agente puede vigilarla)"),
        ("active", "boolean", "Base activa: la que vigila el agente y modifica el Explorador"),
        ("created_by", "string", "Administrador que la agregó"),
        ("created_at", "datetime", "Fecha de alta en UTC"),
        ("last_check", "object", "Última prueba de conexión: resultado, fecha, ping y colecciones"),
    ],
    "usage_metrics": [
        ("_id", "string", "Identificador fijo del documento: global"),
        ("tracking_since", "string", "Fecha desde la que se acumulan las métricas"),
        ("requests_total", "integer", "Solicitudes HTTP atendidas"),
        ("errors_total", "integer", "Solicitudes con estado 400 o superior"),
        ("total_latency_seconds", "double", "Suma de latencias para calcular el promedio"),
        ("max_latency_seconds", "double", "Latencia máxima registrada"),
        ("by_status", "array", "Pares [estado HTTP, cantidad]"),
        ("by_method", "array", "Pares [método HTTP, cantidad]"),
        ("by_path", "array", "Pares [ruta, cantidad]"),
        ("latency_buckets", "array", "Histograma acumulado de latencias"),
        ("recent", "array", "Solicitudes de los últimos 15 minutos"),
        ("updated_at", "datetime", "Último guardado en UTC"),
    ],
}


def parse_classes() -> list[tuple[str, list[str]]]:
    classes: list[tuple[str, list[str]]] = []
    schema_dir = ROOT / "backend" / "app" / "schemas"

    for path in sorted(schema_dir.glob("*.py")):
        if path.name == "__init__.py":
            continue

        tree = ast.parse(path.read_text(encoding="utf-8"))

        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue

            fields: list[str] = []

            for item in node.body:
                if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    fields.append(item.target.id)

            classes.append((node.name, fields))

    return classes


def class_diagram() -> str:
    lines = ["classDiagram"]

    for class_name, fields in parse_classes():
        lines.append(f"    class {class_name} {{")
        for field in fields:
            lines.append(f"        +{field}")
        lines.append("    }")

    return "\n".join(lines)


def dictionary_markdown() -> str:
    lines: list[str] = []

    for collection, fields in COLLECTIONS.items():
        lines.extend([
            f"### Colección `{collection}`",
            "",
            "| Campo | Tipo | Descripción |",
            "|---|---|---|",
        ])

        for field, field_type, description in fields:
            lines.append(f"| `{field}` | {field_type} | {description} |")

        lines.append("")

    return "\n".join(lines)


README_ADDENDUM = "\n## Reto de integraciones: Discord, GitHub Issues y Visual Studio Code\n\nLa aplicación incorpora **tres puntos de integración demostrables**. Las dos primeras integraciones son acciones automáticas del backend ante una alerta nueva; la tercera es una extensión nativa de VS Code que consume la API existente. **Son integraciones de naturaleza diferente**, no tres sistemas de notificación.\n\n| Integración | Disparador y funcionamiento | Evidencia |\n|---|---|---|\n| **Discord** | Enviar aviso cuando se crea una alerta nueva o cuando una alerta sube de severidad, si hay webhook configurado. | Registro `discord: sent` en `integration_history`. |\n| **GitHub Issues** | Crear Issue automáticamente si la severidad es **high** o **critical**. Para severidad baja/media se omite. | [Issue #6: CRITICAL, ALT-ED529A2F](https://github.com/JuanCalderon1218/Proyecto-Base-de-datos-2/issues/6). |\n| **Visual Studio Code** | La extensión **NoSQL Anomaly Monitor** consulta eventos/alertas y envía pruebas a `POST /events`. | [Código y guía de instalación](vscode-extension/README.md). |\n\n### Flujo verificado desde VS Code\n\n1. Abrir el panel **NoSQL Anomaly Monitor** e iniciar sesión con Google o con usuario y contraseña (JWT) para consultar el dashboard.\n2. Guardar la `EVENT_API_KEY` en **SecretStorage** para enviar eventos.\n3. Enviar una lectura normal (READ de 3 registros): **Score 0, NORMAL**, sin alerta.\n4. Enviar la prueba sintética DELETE de 1 500 registros: **MASS_DELETE, Score 75, CRITICAL**.\n5. Comprobar el evento `EVT-7F5D97E3`, la alerta `ALT-ED529A2F`, la notificación **Discord sent** y la incidencia **GitHub created** ([Issue #6](https://github.com/JuanCalderon1218/Proyecto-Base-de-datos-2/issues/6)).\n\n**Alcance:** las pruebas enviadas desde VS Code **no borran documentos reales**; registran eventos de prueba en la API. El **agente de monitoreo en vivo** (`backend/app/monitor/`) se ejecuta en la nube, dentro del servicio de Render, y utiliza **MongoDB Change Streams** para observar inserciones, actualizaciones y eliminaciones reales de la base del cliente con un usuario de solo lectura; guarda el *resume token* para no perder cambios tras un reinicio. Las lecturas y operaciones fallidas requieren eventos instrumentados o simulados. Detalle: [Monitoreo en vivo](docs/monitoreo.md).\n\n**Publicación:** la extensión está publicada en Visual Studio Marketplace (publicador `calderonmango`, versión 1.2.0) y también puede instalarse por VSIX. Incluye el detalle de cada alerta con sus reglas, el cambio de estado con justificación (visible en la web como «Revisada · VS Code»), el inicio de sesión con Google, el indicador de monitoreo en vivo, el filtro por base de datos, las bases conectadas (cambiar la base vigilada), el Explorador de datos con consultas desde el editor y los avisos de alertas nuevas.\n\n**Documentación adicional:** [Guía técnica e integraciones en GitHub Pages](https://juancalderon1218.github.io/Proyecto-Base-de-datos-2/integraciones/) · [Anexo académico FD05](Documentacion/FD05_Anexo_Integraciones_CALDERON_MANGO_2026.md).\n\n---\n"


def build_readme() -> str:
    return f"""# Sistema web inteligente para la detección de anomalías en bases de datos NoSQL

> Proyecto académico de **Base de Datos 2 - Universidad Privada de Tacna**.

## Estado del proyecto

- Backend: FastAPI.
- Base de datos: MongoDB Atlas.
- Frontend: HTML, CSS y JavaScript.
- Despliegue: Render.
- Autenticación: JWT.
- Ingreso de eventos externos: X-API-Key.
- Documentación técnica: GitHub Pages.
- Backup: GitHub Actions.
- Release y despliegue: GitHub Actions + Render.

**Documentación:** generada desde el código y actualizada en diciembre de 2026 con el Explorador de datos y las bases conectadas.

## Problemática

Las bases de datos NoSQL, como MongoDB, permiten manejar grandes volúmenes de información y múltiples operaciones de forma flexible. Sin embargo, no todas las actividades anormales representan errores directos: un acceso en horario inusual, un incremento repentino de consultas, múltiples operaciones fallidas o una eliminación masiva pueden ser válidas individualmente, pero sospechosas al analizar su comportamiento en conjunto.

El proyecto busca desarrollar una herramienta que no solo registre lo ocurrido, sino que analice los eventos y determine si el comportamiento observado se desvía de los patrones considerados normales, generando alertas que faciliten la supervisión.

### Problema general

**¿Cómo detectar oportunamente anomalías y comportamientos inusuales en las operaciones realizadas sobre una base de datos NoSQL?**

## Objetivos

### Objetivo general de investigación

Analizar patrones de acceso y operaciones en bases de datos NoSQL para establecer criterios que permitan identificar automáticamente comportamientos anómalos.

### Objetivos específicos de investigación

- Identificar al menos 5 tipos de anomalías relevantes en bases de datos NoSQL.
- Determinar variables necesarias para su detección, como usuario, horario, frecuencia y tipo de operación.
- Construir un conjunto de pruebas con eventos normales y anómalos.
- Evaluar el mecanismo buscando una precisión mínima del 80 % en los escenarios definidos.

### Objetivo general de la solución

Desarrollar un sistema web inteligente para detectar anomalías y comportamientos inusuales en bases de datos NoSQL, inicialmente MongoDB, mediante el análisis de eventos y la generación de alertas.

## Arquitectura general

```mermaid
flowchart LR
    subgraph RENDER["Render"]
        AGENTE["Agente de<br/>monitoreo"]
        API["FastAPI"]
        MOTOR["Motor de<br/>detección"]
    end

    subgraph INTEG["Integraciones (3)"]
        DISCORD["Discord<br/>alerta nueva"]
        ISSUES["GitHub Issues<br/>HIGH y CRITICAL"]
        VSC["Extensión VS Code<br/>NoSQL Anomaly Monitor"]
    end

    CLIENTE[("Base del cliente<br/>MongoDB Atlas")] -->|Change Streams| AGENTE
    AGENTE -->|POST /events| API
    SIM["Simulador"] -->|POST /events| API
    WEB["Dashboard web y<br/>Explorador de datos"] <-->|HTTPS + JWT| API
    API -->|consultas y cambios<br/>en la base activa| CLIENTE
    API --> MOTOR
    MOTOR --> REG[("Detector<br/>MongoDB Atlas")]
    MOTOR -->|automática| DISCORD
    MOTOR -->|automática| ISSUES
    VSC <-->|REST + JWT / API Key| API
```

## Estructura principal

```text
backend/
  app/
    auth/          Autenticación JWT y control de roles
    config/        Configuración del sistema
    database/      Conexión a MongoDB
    detection/     Motor y reglas de anomalías
    monitor/       Agente de monitoreo en vivo (Change Streams)
    routes/        Endpoints REST
    schemas/       Modelos Pydantic
    services/      Servicios de alertas
frontend/          Dashboard y vistas web
simulator/         Generador de eventos de prueba
vscode-extension/  Extensión propia para VS Code y pruebas
scripts/           Utilidades y automatizaciones
docs/              Portal de documentación en GitHub Pages
Documentacion/     Informes académicos FD01-FD05 y anexos
.github/workflows/ Automatizaciones GitHub Actions
```

## Diccionario de datos

MongoDB es una base documental y no aplica claves foráneas obligatorias como una base relacional. El siguiente diccionario representa la estructura utilizada por la aplicación.

{dictionary_markdown()}

## Diagrama lógico de entidades

Las relaciones son **lógicas**, basadas en los campos `username`, `event_id`, `alert_id` y `reviewed_by`. El campo `user_id` de `events` y `alerts` identifica al usuario de la **base monitoreada** (por ejemplo, `usuario01`), no a una cuenta del sistema. `usage_metrics` guarda el estado interno de las métricas; `monitor_state` guarda un *resume token* por cada base vigilada y `data_sources` las bases del cliente agregadas desde la web.

```mermaid
erDiagram
    USERS ||--o{{ SESSIONS : "inicia"
    USERS ||--o{{ ACTIVITY_LOG : "registra"
    USERS ||--o{{ REACTIVATION_REQUESTS : "solicita"
    USERS ||--o{{ ALERTS : "revisa (reviewed_by)"
    EVENTS ||--o| ALERTS : "puede originar"
    ALERTS ||--o{{ INTEGRATION_HISTORY : "notifica"
    USERS ||--o{{ DATA_SOURCES : "agrega (created_by)"
    DATA_SOURCES ||--o| MONITOR_STATE : "guarda su resume token"

    USERS {{
        ObjectId _id
        string username
        string password_hash
        string auth_provider
        string email
        string role
        boolean active
        datetime created_at
    }}

    SESSIONS {{
        ObjectId _id
        string session_id
        string username
        string role
        datetime started_at
        datetime expires_at
        datetime ended_at
        string status
    }}

    REACTIVATION_REQUESTS {{
        ObjectId _id
        string request_id
        string username
        string status
        string resolved_by
        datetime created_at
    }}

    ACTIVITY_LOG {{
        ObjectId _id
        string username
        string kind
        string action
        string source
        string ip
        datetime created_at
    }}

    EVENTS {{
        ObjectId _id
        string event_id
        string user_id "usuario de la base monitoreada"
        string operation
        string collection
        string database
        int records_affected
        boolean success
        datetime timestamp
        boolean is_anomalous
        int anomaly_score
        string severity
        string alert_id
    }}

    ALERTS {{
        ObjectId _id
        string alert_id
        string event_id
        string latest_event_id
        string user_id
        string database
        string severity
        int score
        string status
        int occurrence_count
        string reviewed_by
        string status_source
        array status_history
        datetime created_at
    }}

    INTEGRATION_HISTORY {{
        ObjectId _id
        string alert_id
        string provider
        string status
        string executed_by
        datetime created_at
    }}

    DATA_SOURCES {{
        string _id
        string name
        string database
        string uri "cifrada"
        string cluster
        boolean can_write
        boolean active
        string created_by
    }}

    MONITOR_STATE {{
        string _id
        object resume_token
        object counters
        datetime updated_at
    }}

    USAGE_METRICS {{
        string _id
        int requests_total
        int errors_total
        array by_path
        datetime updated_at
    }}
```

## Diagrama de clases

Este diagrama se genera a partir de las clases definidas en `backend/app/schemas`.

```mermaid
{class_diagram()}
```

## Diagrama de componentes

```mermaid
flowchart TB
    UI[Frontend Web]
    AUTH[Autenticación y Roles]
    ROUTES[API Routes]
    DETECTION[Motor de Detección]
    ALERTS[Servicio de Alertas]
    MONITOR[Agente de monitoreo en vivo]
    EXPLORER[Explorador de datos]
    SOURCES[Bases conectadas]
    DB[(MongoDB Atlas)]
    CLIENTDB[(Base activa del cliente)]
    SIM[Simulador]

    subgraph INTEG["Integraciones (3)"]
        DISCORD[Discord]
        ISSUES[GitHub Issues]
        VSC[Extensión VS Code]
    end

    UI --> ROUTES
    VSC --> ROUTES
    ROUTES --> AUTH
    SIM --> ROUTES
    MONITOR --> ROUTES
    UI --> EXPLORER
    EXPLORER -->|consultas y cambios| CLIENTDB
    SOURCES -->|elige la base| MONITOR
    SOURCES -->|elige la base| EXPLORER
    CLIENTDB -->|Change Streams| MONITOR
    ROUTES --> DETECTION
    DETECTION --> ALERTS
    ALERTS --> DISCORD
    ALERTS --> ISSUES
    ROUTES --> DB
    DETECTION --> DB
    ALERTS --> DB
```

## Diagrama de despliegue

```mermaid
flowchart LR
    USER[Usuario / Docente] -->|HTTPS| RENDER[Render Web Service]
    DEV[VS Code con la extensión] -->|HTTPS + JWT / API Key| RENDER
    SIMPC[PC con simulador] -->|HTTPS + API Key| RENDER
    RENDER -->|TLS| ATLAS[(MongoDB Atlas)]
    CLIENTE[(Base del cliente en Atlas)] -->|Change Streams| RENDER
    RENDER -->|Explorador: readWrite solo en la base activa| CLIENTE
    RENDER -->|Webhook| DISCORD[Discord]
    RENDER -->|API REST| ISSUES[GitHub Issues]

    GITHUB[GitHub Repository] --> ACTIONS[GitHub Actions]
    ACTIONS -->|Release + Render API| RENDER
    ACTIONS -->|Ping cada 10 min| RENDER
    ACTIONS -->|Backup seguro| ATLAS
    ACTIONS --> PAGES[GitHub Pages]
```

## Explorador de datos y bases conectadas

La página **Explorador de datos** (`/explorer-page`) trabaja directamente sobre MongoDB Atlas, como un IDE, y muestra en vivo cómo reacciona el detector.

| Función | Detalle |
|---|---|
| Conexión siempre visible | Clúster, base activa, permiso (lectura o escritura), rol y ping. |
| Árbol del clúster | La base activa del cliente con **escritura**; la base del detector y las demás en **solo lectura**, con contraseñas, sesiones y tokens ocultos. |
| Consola | Sintaxis de mongosh (`find`, `countDocuments`, `aggregate`, `insertMany`, `updateMany`, `deleteMany`, `createCollection`, …). Bloquea `$where`, `$function`, `$out`/`$merge` hacia otra base y nombres `system.*`. |
| Confirmación | Los borrados y cambios masivos piden confirmación indicando cuántos documentos afectan; límite configurable con `EXPLORER_MAX_DOCUMENTS`. |
| Documentos, índices e historial | Tabla o JSON con paginación, edición e inserción por documento, índices (TTL, únicos, parciales) e historial de comandos. |
| «Lo que vio el detector» | Change Stream → lote → reglas → alerta → Discord/GitHub, siguiendo la operación recién ejecutada. |
| Autoría real | Las alertas causadas desde el Explorador se firman con el usuario de la web, no con `usuario_monitor`. |
| Roles | El **analista** solo consulta; el **administrador** también modifica, solo en la base activa. Cada cambio e intento rechazado queda en la bitácora. |

**Bases conectadas.** Desde el botón *Cambiar base* el administrador agrega bases de cualquier cuenta de Atlas (nombre, cadena y base), prueba la conexión —que informa lectura, escritura y vigilancia— y marca una como **activa**. El agente pasa a vigilarla en caliente, sin reiniciar el servicio, y cada base conserva su propio *resume token*. Las cadenas se guardan **cifradas** en `data_sources` y nunca se vuelven a mostrar. Si no hay ninguna activa, se usa la configuración del servidor (`SOURCE_MONGO_URI`, `SOURCE_DB` y `EXPLORER_MONGO_URI`).

Los eventos y alertas guardan la **base y el clúster** donde ocurrió el cambio: Eventos y Alertas se pueden filtrar por base, y los avisos de Discord y GitHub la indican.

## Reglas de detección implementadas

| Regla | Condición principal | Resultado |
|---|---|---|
| Operación masiva | DELETE o UPDATE con gran cantidad de registros | Alerta por operación masiva |
| Horario inusual | Operaciones entre 00:00 y 05:59 | Incrementa el puntaje |
| Alta frecuencia | Muchas operaciones del mismo usuario en una ventana corta | Alerta por frecuencia |
| Fallos repetidos | Varias operaciones fallidas recientes | Alerta por fallos |
| Desviación de comportamiento | Valor significativamente diferente al histórico | Alerta estadística |

### Severidad

| Puntaje | Severidad |
|---:|---|
| 1-24 | low |
| 25-49 | medium |
| 50-74 | high |
| 75-100 | critical |

## Seguridad

### JWT

Se utiliza para autenticar a los usuarios de la aplicación. Los roles implementados son:

- `admin`: administración de usuarios y acceso al sistema.
- `analyst`: consulta y análisis de eventos y alertas.

### API Key

El endpoint `POST /events` valida el encabezado `X-API-Key` para evitar que clientes no autorizados inyecten eventos.

Los secretos reales no se almacenan en el repositorio. Se gestionan mediante variables de entorno y GitHub Secrets.

## Automatizaciones de GitHub

| Workflow | Objetivo |
|---|---|
| Terraform infraestructura y costos | Valida y prueba Terraform (`terraform test`), administra el Web Service y el Key Value de Render y genera reportes de pruebas y costos |
| Migraciones MongoDB con Liquibase | Aplica índices y validadores de esquema con Liquibase y genera el reporte de ejecuciones |
| Backup cifrado y restauración MongoDB | Respaldo diario cifrado (AES-256), restauración de prueba en base aislada y reporte |
| Release y despliegue Render | Crea el release, despliega en el Web Service administrado por Terraform y verifica `/health` |
| Documentación automática README | Regenera este README, diccionario y diagramas |
| Documentación técnica - GitHub Pages | Genera y publica la referencia técnica de clases, métodos y propiedades |
| Calidad de código Python | Compila el código y ejecuta las pruebas unitarias |
| Mantener activo el monitoreo | Consulta `/health` cada 10 minutos para que el agente de monitoreo en vivo no se suspenda |

## Ejecución local

1. Crear y activar un entorno virtual.
2. Instalar dependencias:

```bash
pip install -r requirements.txt
```

3. Configurar un archivo `.env` a partir de `.env.example`.
4. Ejecutar:

```bash
uvicorn backend.app.main:app --reload
```

## Simulación

El simulador envía eventos de prueba a `EVENT_API_URL` con la `EVENT_API_KEY` del archivo `.env`. Antes de empezar comprueba que el servidor esté activo (Render Free puede tardar cerca de un minuto en despertar).

| Escenario | Comando | Alerta esperada |
|---|---|---|
| Actividad normal | `python simulator/simulator.py --mode normal --count 20` | Ninguna |
| Eliminación masiva | `python simulator/simulator.py --mode mass-delete` | `MASS_DELETE` (crítica) |
| Fallos repetidos | `python simulator/simulator.py --mode failures --count 10` | `REPEATED_FAILURES` (sube a alta al décimo fallo) |
| Alta frecuencia | `python simulator/simulator.py --mode high-frequency` | `HIGH_FREQUENCY` (120 eventos en paralelo) |
| Horario inusual | `python simulator/simulator.py --mode unusual-hour` | `UNUSUAL_HOUR` |
| Desviación de comportamiento | `python simulator/simulator.py --mode behavior-deviation` | `BEHAVIOR_DEVIATION` |
| Demostración completa | `python simulator/simulator.py --mode demo` | Todas las anteriores |

## Documentación académica

La carpeta `Documentacion/` contiene los documentos académicos (Visión, Factibilidad, SRS, SAD, FD05, estándar y diccionario de datos). También incluye el **[Anexo FD05 de integraciones](Documentacion/FD05_Anexo_Integraciones_CALDERON_MANGO_2026.md)**, complemento posterior que preserva el PDF original.

La [extensión para Visual Studio Code](vscode-extension/README.md) dispone de instalación, configuración, pruebas y empaquetado propios.

## Fuentes base

- OWASP Foundation - NoSQL Security Cheat Sheet.
- MongoDB - Auditing.
- MongoDB Atlas - Monitoring and Alerts.

---

Este README es actualizado mediante una automatización de GitHub Actions a partir de la estructura y documentación técnica del proyecto.
""" + README_ADDENDUM


def main() -> None:
    readme = build_readme()
    README.write_text(readme, encoding="utf-8")

    classes = parse_classes()
    report = [
        "# Reporte de generación de documentación",
        "",
        "- Generación: determinista (consultar el historial de commits)",
        "- Estado: COMPLETADO",
        f"- Clases detectadas: {len(classes)}",
        f"- Colecciones documentadas: {len(COLLECTIONS)}",
        "- Diagramas generados: entidad lógica, clases, componentes y despliegue",
        "- Archivo actualizado: README.md",
        "- Integraciones documentadas: Discord, GitHub Issues y extensión VS Code",
    ]

    REPORT.write_text("\n".join(report), encoding="utf-8")
    print("README.md y reporte generados correctamente")


if __name__ == "__main__":
    main()
