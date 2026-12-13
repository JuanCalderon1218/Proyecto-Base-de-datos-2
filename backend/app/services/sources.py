"""Bases de datos del cliente que el detector puede vigilar.

El administrador agrega bases desde la web (nombre, cadena de conexión y base),
las prueba y marca una como activa. La base activa es la que:

- vigila el agente de monitoreo (Change Streams), y
- se puede modificar desde el Explorador de datos.

Las cadenas de conexión se guardan cifradas en la colección ``data_sources`` y
nunca se devuelven al navegador: solo se muestran el clúster y el usuario.
Si no hay ninguna base activa elegida desde la web, se usa la configuración del
servidor (SOURCE_MONGO_URI, SOURCE_DB y EXPLORER_MONGO_URI en Render).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import inspect
import re
import time
from dataclasses import dataclass
from urllib.parse import unquote

from backend.app.config.settings import settings

SOURCES_COLLECTION = "data_sources"
SERVER_SOURCE_ID = "servidor"
MAX_URI_LENGTH = 1500
URI_PATTERN = re.compile(r"^mongodb(\+srv)?://[^\s]+$")
DATABASE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
RESERVED_DATABASES = {"admin", "local", "config"}
PROBE_TIMEOUT_MS = 8000

READ_ACTIONS = {"find"}
WRITE_ACTIONS = {"insert", "update", "remove"}
WATCH_ACTIONS = {"changeStream"}


class SourceError(ValueError):
    """Error que se puede mostrar al usuario tal cual (nunca incluye la cadena)."""


# ----------------------------------------------------------------------------
# Cifrado de las cadenas de conexión
# ----------------------------------------------------------------------------


def _fernet():
    from cryptography.fernet import Fernet

    digest = hashlib.sha256(f"data-sources:{settings.secret_key}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(uri: str) -> str:
    return _fernet().encrypt(uri.encode()).decode()


def decrypt(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except Exception:  # noqa: BLE001 - SECRET_KEY cambió o el dato está dañado
        return None


# ----------------------------------------------------------------------------
# Datos de una cadena sin exponerla
# ----------------------------------------------------------------------------


def cluster_name(uri: str | None) -> str:
    """Nombre corto del clúster a partir de la URI, sin usuario ni contraseña."""
    if not uri:
        return "local"
    match = re.search(r"@([^/?,]+)", uri) or re.search(r"//([^/?,@]+)", uri)
    if not match:
        return "desconocido"
    host = match.group(1).split(":")[0]
    return host.split(".")[0] if "." in host and not host.replace(".", "").isdigit() else host


def uri_username(uri: str | None) -> str | None:
    match = re.search(r"//([^:@/]+)(?::[^@]*)?@", uri or "")
    return unquote(match.group(1)) if match else None


def check_uri(uri: str) -> str:
    uri = (uri or "").strip()
    if not uri:
        raise SourceError("Pega la cadena de conexión de MongoDB Atlas.")
    if len(uri) > MAX_URI_LENGTH or not URI_PATTERN.match(uri):
        raise SourceError("La cadena debe empezar con mongodb+srv:// o mongodb:// y no llevar espacios.")
    if "<" in uri or ">" in uri:
        raise SourceError("Reemplaza <db_username> y <db_password> por el usuario y la contraseña reales.")
    if not uri_username(uri):
        raise SourceError("La cadena no tiene usuario. Usa la de Atlas → Connect → Drivers.")
    return uri


def check_database(name: str) -> str:
    name = (name or "").strip()
    if not DATABASE_PATTERN.match(name) or name in RESERVED_DATABASES:
        raise SourceError("Nombre de base de datos no válido.")
    if name == settings.mongo_db:
        raise SourceError("Esa es la base del propio detector; elige la base del cliente.")
    return name


# ----------------------------------------------------------------------------
# Base activa
# ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    database: str
    read_uri: str | None
    write_uri: str | None
    origin: str  # "servidor" (variables de Render) o "web"

    @property
    def cluster(self) -> str:
        return cluster_name(self.write_uri or self.read_uri or settings.mongo_uri)

    @property
    def state_id(self) -> str:
        return "change_stream" if self.id == SERVER_SOURCE_ID else f"change_stream:{self.id}"


def server_source() -> Source:
    write_uri = settings.explorer_mongo_uri if settings.source_db != settings.mongo_db else None
    return Source(
        id=SERVER_SOURCE_ID,
        name="Configuración del servidor",
        database=settings.source_db,
        read_uri=settings.source_mongo_uri,
        write_uri=write_uri,
        origin="servidor",
    )


_active: dict[str, Source | None] = {"source": None}


def active() -> Source:
    """Base del cliente con la que trabajan el agente y el Explorador."""
    return _active["source"] or server_source()


def set_active(source: Source | None) -> None:
    _active["source"] = None if source is None or source.id == SERVER_SOURCE_ID else source


def source_from_document(document: dict) -> Source | None:
    uri = decrypt(document.get("uri"))
    if not uri:
        return None
    return Source(
        id=document["_id"],
        name=document.get("name") or document.get("database"),
        database=document["database"],
        read_uri=uri,
        write_uri=uri if document.get("can_write") else None,
        origin="web",
    )


async def load_active(database, logger=None) -> Source:
    """Al arrancar, recupera la base marcada como activa en la web."""
    try:
        document = await database[SOURCES_COLLECTION].find_one({"active": True})
    except Exception:  # noqa: BLE001
        document = None
    source = source_from_document(document) if document else None
    if document and source is None and logger is not None:
        logger.warning("[bases] No se pudo descifrar la base activa; se usa la del servidor.")
    set_active(source)
    return active()


# ----------------------------------------------------------------------------
# Prueba de conexión
# ----------------------------------------------------------------------------


async def _maybe_await(value):
    return await value if inspect.isawaitable(value) else value


def _privileges_on(privileges: list[dict], database: str) -> set[str]:
    actions: set[str] = set()
    for privilege in privileges or []:
        resource = privilege.get("resource") or {}
        if resource.get("anyResource") or resource.get("db") in ("", database):
            actions.update(privilege.get("actions") or [])
    return actions


def _friendly_error(exc: Exception) -> str:
    name = type(exc).__name__
    code = getattr(exc, "code", None)
    text = str(exc).lower()
    if code == 18 or "authentication failed" in text or "bad auth" in text:
        return "Usuario o contraseña incorrectos."
    if name == "ConfigurationError" or "dns" in text or "srv" in text:
        return "No se encontró el clúster. Revisa la dirección de la cadena."
    if name in ("ServerSelectionTimeoutError", "NetworkTimeout", "AutoReconnect", "ConnectionFailure"):
        return "No se pudo llegar al clúster. En Atlas → Network Access permite 0.0.0.0/0."
    if name == "InvalidURI":
        return "La cadena de conexión no es válida."
    return f"MongoDB rechazó la conexión ({name})."


async def probe(uri: str, database: str | None = None, client_factory=None) -> dict:
    """Prueba la cadena y dice qué permisos tiene el usuario sobre la base."""
    uri = check_uri(uri)
    if database:
        database = check_database(database)
    if client_factory is None:
        from pymongo import AsyncMongoClient

        client_factory = lambda value: AsyncMongoClient(  # noqa: E731
            value, serverSelectionTimeoutMS=PROBE_TIMEOUT_MS, appname="detector-bases"
        )

    result = {
        "ok": False,
        "cluster": cluster_name(uri),
        "username": uri_username(uri),
        "database": database,
        "databases": [],
        "collections": [],
        "can_read": False,
        "can_write": False,
        "can_watch": False,
        "ping_ms": None,
        "error": None,
        "warnings": [],
    }
    client = None
    try:
        client = client_factory(uri)
        started = time.perf_counter()
        await asyncio.wait_for(_maybe_await(client["admin"].command("ping")), timeout=PROBE_TIMEOUT_MS / 1000 + 2)
        result["ping_ms"] = round((time.perf_counter() - started) * 1000)

        try:
            names = await _maybe_await(client.list_database_names(authorizedDatabases=True))
            result["databases"] = sorted(n for n in names if n not in RESERVED_DATABASES and n != settings.mongo_db)
        except Exception:  # noqa: BLE001 - sin permiso para listar bases
            pass

        privileges = None
        try:
            status = await _maybe_await(
                client["admin"].command({"connectionStatus": 1, "showPrivileges": True})
            )
            privileges = (status.get("authInfo") or {}).get("authenticatedUserPrivileges")
        except Exception:  # noqa: BLE001
            privileges = None

        if database:
            db = client[database]
            try:
                collections = await _maybe_await(db.list_collection_names())
                result["collections"] = sorted(n for n in collections if not n.startswith("system."))
                result["can_read"] = True
            except Exception:  # noqa: BLE001
                result["can_read"] = False

            if privileges is not None:
                actions = _privileges_on(privileges, database)
                result["can_read"] = result["can_read"] and bool(READ_ACTIONS & actions)
                result["can_write"] = WRITE_ACTIONS <= actions
                result["can_watch"] = bool(WATCH_ACTIONS & actions) and result["can_read"]
            else:
                # Sin detalle de privilegios: se asume lectura y vigilancia si se pudo listar.
                result["can_watch"] = result["can_read"]
                result["warnings"].append("No se pudieron leer los permisos exactos del usuario.")

            if result["databases"] and database not in result["databases"]:
                result["warnings"].append(
                    f"La base {database} todavía no existe; se creará con el primer documento."
                )
            if not result["can_read"]:
                result["error"] = f"El usuario no puede leer la base {database}."
            elif not result["can_write"]:
                result["warnings"].append("Solo lectura: el Explorador no podrá modificar esta base.")
            if result["can_read"] and not result["can_watch"]:
                result["warnings"].append("El usuario no tiene permiso de Change Streams: no se podrá vigilar.")

        result["ok"] = result["error"] is None
    except SourceError:
        raise
    except Exception as exc:  # noqa: BLE001
        result["error"] = _friendly_error(exc)
    finally:
        if client is not None:
            try:
                await _maybe_await(client.close())
            except Exception:  # noqa: BLE001
                pass
    return result
