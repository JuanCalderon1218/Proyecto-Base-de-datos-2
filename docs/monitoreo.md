# Monitoreo en vivo de la base del cliente

El detector puede vigilar **en tiempo real** una base MongoDB de un cliente,
sin que el cliente instale nada ni modifique su aplicación.

```text
Base del cliente (MongoDB Atlas)
      │  Change Streams (solo lectura)
      ▼
Agente de monitoreo  ──POST /events + X-API-Key──►  Motor de detección
(dentro del servicio FastAPI en Render)                  │
                                     Alertas · Dashboard · Extensión VS Code
                                     Discord · GitHub Issues
```

## Cómo funciona

- El agente (`backend/app/monitor/`) arranca junto con FastAPI y vigila la
  **base activa**: la elegida en el Explorador (*Cambiar base*) o, si no hay,
  la de la variable `SOURCE_MONGO_URI`. Al activar otra base, cambia en caliente.
- Escucha `INSERT`, `UPDATE`, `REPLACE` y `DELETE` con **MongoDB Change Streams**.
- Agrupa los cambios en lotes: un `delete_many` de 550 documentos se envía como
  **un solo evento** con `records_affected = 550`, para que se active `MASS_DELETE`.
- Guarda el *resume token* en la colección `monitor_state` (uno por base): si el
  servicio se reinicia o se suspende, **continúa donde se quedó** y no pierde cambios.
- Cada evento lleva la **base y el clúster** donde ocurrió el cambio.
- El workflow *Mantener activo el monitoreo* consulta `/health` cada 10 minutos
  para que el plan Free de Render no suspenda el servicio.
- `GET /monitor/status` (requiere JWT) muestra el estado; la extensión de
  VS Code lo presenta como **Monitoreo en vivo**.

## Qué hace el cliente (una sola vez)

1. En su MongoDB Atlas crea un **usuario de solo lectura** (rol `read` sobre su base).
   El detector nunca puede modificar ni borrar sus datos.
2. En *Network Access* permite la conexión desde Render.
3. Entrega la cadena de conexión de ese usuario por un medio seguro.

## Qué configura el proveedor

**Opción 1 — desde la web (recomendada):** en el Explorador de datos, *Cambiar base →
Agregar base*, pegar la cadena, probar y activar. Detalle en
[Explorador de datos](explorador.md).

**Opción 2 — variables en Render → Environment** (base por defecto):

| Variable | Ejemplo | Descripción |
|---|---|---|
| `SOURCE_MONGO_URI` | `mongodb+srv://lector:...@cluster.mongodb.net` | Conexión de solo lectura del cliente |
| `SOURCE_DB` | `empresa_demo` | Base a vigilar (no puede ser la del detector) |
| `SOURCE_COLLECTIONS` | `pedidos,clientes` | Opcional. Vacío = toda la base |
| `MONITOR_DEFAULT_USER` | `usuario_monitor` | Usuario asignado cuando el cambio no lo indica |

## Demostración

```bash
python scripts/monitor_demo_prepare.py   # crea 550 documentos de prueba
python scripts/monitor_demo_trigger.py   # los actualiza y elimina
```

El agente en la nube detecta el `UPDATE` y el `DELETE` masivos y se generan
alertas en el dashboard, la extensión, Discord y GitHub Issues, sin ningún
proceso corriendo en la computadora local.

## Limitaciones conocidas

- Change Streams no informa **qué usuario** ejecutó un cambio. Se usa el campo
  `user_id`/`username`/`actor` del documento cuando existe; si el cambio se hizo
  desde el Explorador, se usa el usuario de la web; en otro caso se usa
  `MONITOR_DEFAULT_USER`. Identificar al actor real requiere los registros
  de auditoría de MongoDB (planes de pago) o instrumentar la aplicación del cliente.
- Las lecturas (`READ`) y las operaciones fallidas no generan cambios, por lo que
  no se observan con Change Streams.
- Requiere MongoDB Atlas o un servidor con *replica set*.
- Se vigila **una base activa a la vez**; se pueden guardar varias y cambiar
  entre ellas desde la web. Vigilar varias en paralelo requeriría un agente por base.
