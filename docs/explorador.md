# Explorador de datos y bases conectadas

El **Explorador de datos** (`/explorer-page`) permite trabajar sobre MongoDB Atlas
desde la web, como un IDE: ver bases y colecciones, consultar y modificar
documentos, y observar en vivo cómo el detector reacciona a cada operación.
No es un simulador: los cambios se hacen de verdad en Atlas y los detecta el
agente con Change Streams.

```text
Explorador (web) ──consulta / modifica──► Base activa del cliente (Atlas)
                                                 │ Change Streams
                                                 ▼
                                Agente → POST /events → Motor de detección
                                                 │
                        «Lo que vio el detector» · Alertas · Discord · GitHub
```

## Pantalla

| Zona | Qué muestra |
|---|---|
| Barra de conexión | Clúster, base activa, permiso (lectura o escritura), rol, ping y el botón **Cambiar base**. |
| Árbol del clúster | La base activa con **escritura**; la base del detector y las demás con **lectura** y los campos sensibles ocultos (`password_hash`, `session_id`, `resume_token`, tokens…). |
| Consola | Comandos con sintaxis de mongosh, botones de ejemplo y `Ctrl + Enter`. |
| Documentos | Tabla con filtro y paginación; editar, insertar y borrar documentos. |
| Índices | Nombre, campos, único, TTL y filtro parcial. |
| Historial | Últimos comandos ejecutados en este navegador. |
| Lo que vio el detector | Change Stream → lote → reglas → alerta → avisos, de la operación recién ejecutada. |

## Comandos admitidos

| Tipo | Comandos |
|---|---|
| Lectura | `find` (con `sort`, `skip`, `limit`), `findOne`, `countDocuments`, `estimatedDocumentCount`, `distinct`, `aggregate`, `getIndexes`, `show collections`, `db.getCollectionNames()` |
| Escritura | `insertOne`, `insertMany`, `updateOne`, `updateMany`, `replaceOne`, `deleteOne`, `deleteMany`, `drop`, `db.createCollection("nombre")`, `generarDemo(n)` |

Se aceptan claves sin comillas, comillas simples, comentarios `//`,
`ObjectId("…")` e `ISODate("…")`.

**Bloqueado:** `$where`, `$function`, `$accumulator`, `$out` o `$merge` hacia otra
base, `$lookup` con `from` de otra base, colecciones `system.*` y cualquier
operación sobre la base del detector.

## Seguridad y roles

- **Analista:** solo consultas.
- **Administrador:** consultas y cambios, **solo en la base activa**.
- Los borrados y cambios masivos (y las inserciones de más de 100 documentos)
  piden confirmación indicando cuántos documentos afectan. El máximo por
  operación es `EXPLORER_MAX_DOCUMENTS` (20 000 por defecto).
- Cada cambio y cada intento rechazado queda en la **bitácora** con usuario, IP,
  base, colección, método y cantidad.
- La alerta que provoca un cambio hecho desde el Explorador se firma con el
  **usuario real de la web**, no con `usuario_monitor`.

## Bases conectadas

Con **Cambiar base** el administrador gestiona las bases del cliente sin entrar
a Render:

1. **Agregar base:** nombre visible, cadena de conexión (Atlas → Connect →
   Drivers) y nombre de la base.
2. **Probar conexión:** informa si conecta, las colecciones y los permisos del
   usuario: **Lectura**, **Escritura** y **Vigilancia** (Change Streams).
3. **Guardar** y, opcionalmente, **activar**.

Al activar una base:

- el agente deja de vigilar la anterior y empieza a vigilar la nueva **en
  caliente**, sin reiniciar el servicio;
- cada base conserva su propio *resume token* en `monitor_state`
  (`change_stream:<id>`);
- el Explorador pasa a trabajar sobre esa base (escritura solo si el usuario de
  la cadena tiene permiso).

Las cadenas se guardan **cifradas** en la colección `data_sources` (Fernet, con
una clave derivada de `SECRET_KEY`) y nunca se devuelven al navegador: solo se
muestran el clúster y el usuario. Si `SECRET_KEY` cambia, hay que volver a
agregarlas. La entrada **Configuración del servidor** corresponde a las
variables de Render y no se puede eliminar desde la web.

### Base de otra cuenta de Atlas

En la cuenta del cliente:

1. Crear un usuario con `readWrite` (o solo `read`) sobre su base.
2. En **Network Access**, permitir la conexión desde Render (`0.0.0.0/0` o las
   IP de salida del servicio).
3. Copiar su cadena y agregarla en **Cambiar base**.

No se modifica nada en Render. Las alertas, eventos y bitácora siguen guardándose
en la base del detector.

## Base de datos en eventos y alertas

El agente envía en cada evento la **base** y el **clúster** donde ocurrió el
cambio:

- Eventos y Alertas tienen un filtro **Base de datos** (incluye «Sin base
  registrada» para los registros anteriores).
- Las alertas solo se agrupan dentro de la misma base.
- Los avisos de Discord y GitHub incluyen la línea `Base: …`.

## Configuración

| Variable | Descripción |
|---|---|
| `EXPLORER_MONGO_URI` | Usuario de Atlas con `readWrite` solo sobre `SOURCE_DB`. Vacío = el Explorador de la base del servidor es de solo lectura. |
| `EXPLORER_MAX_DOCUMENTS` | Máximo de documentos por operación (20 000). |

## Demostración sugerida

1. En el Explorador, `find` y las pestañas **Documentos** e **Índices**.
2. **Demo: generar 1000** y confirmar.
3. **Demo: borrado masivo** y confirmar: el panel muestra la alerta **Crítica**
   con el usuario real y la base.
4. Abrir **Alertas** y filtrar por la base.
5. Con una cuenta de analista, intentar borrar: el sistema lo rechaza y queda en
   la bitácora.
6. **Cambiar base**, activar otra base y repetir.
