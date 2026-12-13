"""Intérprete de comandos con sintaxis de mongosh para el Explorador de datos.

No ejecuta JavaScript: reconoce un subconjunto seguro de comandos y convierte
sus argumentos (JSON relajado, como se escribe en mongosh) a objetos de Python.

Ejemplos aceptados::

    db.operaciones_demo.find({ demo: true }).sort({ _id: -1 }).limit(5)
    db.operaciones_demo.deleteMany({ "demo": true })
    db.getCollection("pedidos").countDocuments()
    db.createCollection("clientes")
    db.getCollectionNames()
    show collections
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

# ----------------------------------------------------------------------------
# Métodos permitidos
# ----------------------------------------------------------------------------

READ_METHODS = {
    "find",
    "findOne",
    "countDocuments",
    "estimatedDocumentCount",
    "distinct",
    "aggregate",
    "getIndexes",
}

WRITE_METHODS = {
    "insertOne",
    "insertMany",
    "updateOne",
    "updateMany",
    "replaceOne",
    "deleteOne",
    "deleteMany",
    "drop",
    "generarDemo",
}

DATABASE_READ = {"getCollectionNames"}
DATABASE_WRITE = {"createCollection"}

CHAIN_METHODS = {"limit", "skip", "sort"}

# Operación que verá el detector para cada método de escritura.
OPERATION_OF = {
    "insertOne": "INSERT",
    "insertMany": "INSERT",
    "generarDemo": "INSERT",
    "updateOne": "UPDATE",
    "updateMany": "UPDATE",
    "replaceOne": "UPDATE",
    "deleteOne": "DELETE",
    "deleteMany": "DELETE",
    "drop": "DELETE",
}

COLLECTION_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,119}$")
IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")


class ShellError(ValueError):
    """Comando que no se puede interpretar; el mensaje se muestra al usuario."""


@dataclass
class ParsedCommand:
    collection: str | None
    method: str
    args: list
    chain: dict = field(default_factory=dict)

    @property
    def is_write(self) -> bool:
        if self.method in WRITE_METHODS or self.method in DATABASE_WRITE:
            return True
        if self.method == "aggregate" and self.args:
            pipeline = self.args[0] if isinstance(self.args[0], list) else []
            return any(
                isinstance(stage, dict) and ("$out" in stage or "$merge" in stage)
                for stage in pipeline
            )
        return False

    @property
    def operation(self) -> str | None:
        if self.method == "aggregate" and self.is_write:
            return "INSERT"
        return OPERATION_OF.get(self.method)


# ----------------------------------------------------------------------------
# Lectura del texto
# ----------------------------------------------------------------------------


def _skip_string(text: str, start: int) -> int:
    """Devuelve la posición siguiente al cierre de la cadena que empieza en ``start``."""
    quote = text[start]
    i = start + 1
    while i < len(text):
        char = text[i]
        if char == "\\":
            i += 2
            continue
        if char == quote:
            return i + 1
        i += 1
    raise ShellError("Hay una cadena de texto sin cerrar.")


def _matching_paren(text: str, start: int) -> int:
    """Posición del paréntesis que cierra el que está en ``start``."""
    depth = 0
    i = start
    while i < len(text):
        char = text[i]
        if char in "\"'":
            i = _skip_string(text, i)
            continue
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
            if depth == 0:
                if char != ")":
                    raise ShellError("Los paréntesis no están balanceados.")
                return i
        i += 1
    raise ShellError("Falta cerrar un paréntesis.")


def _split_calls(text: str) -> list[tuple[str, str]]:
    """Divide ``a(x).b(y).c()`` en [(a, x), (b, y), (c, "")]."""
    calls = []
    i = 0
    while i < len(text):
        match = IDENTIFIER.match(text, i)
        if not match:
            raise ShellError("No se reconoce el comando. Usa la forma db.coleccion.metodo(...).")
        name = match.group(0)
        i = match.end()
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text) or text[i] != "(":
            raise ShellError(f"Falta «(» después de {name}.")
        end = _matching_paren(text, i)
        calls.append((name, text[i + 1:end]))
        i = end + 1
        while i < len(text) and text[i].isspace():
            i += 1
        if i < len(text):
            if text[i] != ".":
                raise ShellError("Sobra texto después del comando.")
            i += 1
            while i < len(text) and text[i].isspace():
                i += 1
    return calls


# ----------------------------------------------------------------------------
# JSON relajado → Python
# ----------------------------------------------------------------------------

_SPECIAL = [
    (re.compile(r"ObjectId\(\s*([\"'])([0-9a-fA-F]{24})\1\s*\)"), lambda m: '{"$oid":"%s"}' % m.group(2)),
    (re.compile(r"(?:new\s+Date|ISODate)\(\s*([\"'])([^\"']+)\1\s*\)"), lambda m: '{"$date":"%s"}' % m.group(2)),
    (re.compile(r"new\s+Date\(\s*\)"), lambda m: '{"$date":"%s"}' % datetime.now(timezone.utc).isoformat()),
]


def _relaxed_to_json(text: str) -> str:
    """Convierte la escritura de mongosh (claves sin comillas, comillas simples) a JSON."""
    out = []
    i = 0
    last_significant = ""
    while i < len(text):
        char = text[i]
        if char in "\"'":
            end = _skip_string(text, i)
            body = text[i + 1:end - 1]
            if char == "'":
                body = body.replace('\\"', '"').replace('"', '\\"').replace("\\'", "'")
            out.append('"' + body + '"')
            last_significant = '"'
            i = end
            continue
        if char == "/" and text.startswith("//", i):
            newline = text.find("\n", i)
            i = len(text) if newline == -1 else newline
            continue
        match = IDENTIFIER.match(text, i)
        if match and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] in "_$.")):
            word = match.group(0)
            j = match.end()
            k = j
            while k < len(text) and text[k].isspace():
                k += 1
            if k < len(text) and text[k] == ":" and last_significant in ("{", ",", ""):
                out.append('"' + word + '"')
            elif word in ("true", "false", "null"):
                out.append(word)
            elif word == "undefined":
                out.append("null")
            elif word in ("Infinity", "NaN"):
                raise ShellError(f"El valor {word} no está permitido.")
            else:
                raise ShellError(f"No se reconoce «{word}». Solo se aceptan datos JSON, ObjectId(...) y ISODate(...).")
            last_significant = "w"
            i = j
            continue
        if not char.isspace():
            last_significant = char
        out.append(char)
        i += 1
    result = "".join(out)
    # Comas finales que mongosh tolera: { a: 1, }
    return re.sub(r",\s*([}\]])", r"\1", result)


def _object_hook(value: dict):
    if len(value) == 1:
        if "$oid" in value and isinstance(value["$oid"], str):
            from bson import ObjectId

            try:
                return ObjectId(value["$oid"])
            except Exception as exc:  # noqa: BLE001
                raise ShellError(f"ObjectId no válido: {value['$oid']}") from exc
        if "$date" in value and isinstance(value["$date"], str):
            try:
                parsed = datetime.fromisoformat(value["$date"].replace("Z", "+00:00"))
            except ValueError as exc:
                raise ShellError(f"Fecha no válida: {value['$date']}") from exc
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return value


def parse_arguments(text: str) -> list:
    text = text.strip()
    if not text:
        return []
    for pattern, replacement in _SPECIAL:
        text = pattern.sub(replacement, text)
    try:
        return json.loads("[" + _relaxed_to_json(text) + "]", object_hook=_object_hook)
    except ShellError:
        raise
    except json.JSONDecodeError as exc:
        raise ShellError(f"Los argumentos no son JSON válido (columna {exc.colno}).") from exc


# ----------------------------------------------------------------------------
# Comando completo
# ----------------------------------------------------------------------------


def parse_command(command: str) -> ParsedCommand:
    text = (command or "").strip().rstrip(";").strip()
    # Se ignoran las líneas de comentario completas.
    text = "\n".join(line for line in text.splitlines() if not line.strip().startswith("//")).strip()

    if not text:
        raise ShellError("Escribe un comando, por ejemplo db.operaciones_demo.find().")
    if len(text) > 200_000:
        raise ShellError("El comando es demasiado largo.")

    if re.fullmatch(r"show\s+collections", text, flags=re.I):
        return ParsedCommand(None, "getCollectionNames", [])

    if not text.startswith("db."):
        raise ShellError("Los comandos empiezan con db., por ejemplo db.operaciones_demo.find().")
    rest = text[3:]

    # db.getCollection("nombre").metodo(...)
    get_collection = re.match(r"getCollection\(\s*([\"'])([^\"']+)\1\s*\)\s*\.", rest)
    if get_collection:
        collection = get_collection.group(2)
        rest = rest[get_collection.end():]
    else:
        calls = _split_calls(rest) if re.match(r"[A-Za-z_$][\w$]*\s*\(", rest) else None
        if calls:
            name, args = calls[0]
            if len(calls) > 1:
                raise ShellError(f"{name}() no admite métodos encadenados.")
            if name not in DATABASE_READ | DATABASE_WRITE:
                raise ShellError(f"db.{name}() no está disponible. Usa db.coleccion.metodo(...).")
            parsed = parse_arguments(args)
            if name == "createCollection":
                if len(parsed) != 1 or not isinstance(parsed[0], str):
                    raise ShellError('Usa db.createCollection("nombre").')
                _check_collection(parsed[0])
            return ParsedCommand(None, name, parsed)

        match = re.match(r"([A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z_][A-Za-z0-9_-]*)*?)\.(?=[A-Za-z_$][\w$]*\s*\()", rest)
        if not match:
            raise ShellError("No se reconoce el comando. Usa la forma db.coleccion.metodo(...).")
        collection = match.group(1)
        rest = rest[match.end():]

    _check_collection(collection)
    calls = _split_calls(rest)
    method, raw_args = calls[0]

    if method not in READ_METHODS | WRITE_METHODS:
        raise ShellError(f"El método {method}() no está disponible en el Explorador.")

    chain = {}
    for name, raw in calls[1:]:
        if method != "find" or name not in CHAIN_METHODS:
            raise ShellError(f".{name}() solo se puede usar después de find().")
        values = parse_arguments(raw)
        if len(values) != 1:
            raise ShellError(f".{name}() recibe un argumento.")
        chain[name] = values[0]

    args = parse_arguments(raw_args)
    _check_arguments(method, args, chain)
    _check_operators(args)
    _check_operators(chain)
    return ParsedCommand(collection, method, args, chain)


# Operadores que ejecutan JavaScript en el servidor o que llegan a otras bases.
FORBIDDEN_OPERATORS = {"$where", "$function", "$accumulator", "$currentOp", "$listSessions", "$unionWith"}


def _check_operators(value) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key in FORBIDDEN_OPERATORS:
                raise ShellError(f"El operador {key} no está permitido en el Explorador.")
            if key in ("$out", "$merge"):
                target = item.get("into", item) if isinstance(item, dict) else item
                if isinstance(target, dict) or (isinstance(item, dict) and "db" in item):
                    raise ShellError(f"{key} solo puede escribir en una colección de la misma base.")
            if key == "$lookup" and isinstance(item, dict) and isinstance(item.get("from"), dict):
                raise ShellError("$lookup solo puede leer colecciones de la misma base.")
            _check_operators(item)
    elif isinstance(value, list):
        for item in value:
            _check_operators(item)


def _check_collection(name) -> None:
    if not isinstance(name, str) or not COLLECTION_NAME.match(name) or name.startswith("system."):
        raise ShellError(f"Nombre de colección no válido: {name!r}.")


def _check_arguments(method: str, args: list, chain: dict) -> None:
    def need(count_min: int, count_max: int, usage: str) -> None:
        if not count_min <= len(args) <= count_max:
            raise ShellError(f"Uso: {usage}")

    def is_doc(value) -> bool:
        return isinstance(value, dict)

    if method in ("find", "findOne"):
        need(0, 2, f"{method}(filtro, proyección)")
        if any(not is_doc(arg) for arg in args):
            raise ShellError("El filtro y la proyección deben ser objetos { }.")
    elif method == "countDocuments":
        need(0, 1, "countDocuments(filtro)")
        if args and not is_doc(args[0]):
            raise ShellError("El filtro debe ser un objeto { }.")
    elif method in ("estimatedDocumentCount", "getIndexes", "drop"):
        need(0, 0, f"{method}()")
    elif method == "distinct":
        need(1, 2, 'distinct("campo", filtro)')
        if not isinstance(args[0], str) or (len(args) == 2 and not is_doc(args[1])):
            raise ShellError('Uso: distinct("campo", { filtro })')
    elif method == "aggregate":
        need(1, 1, "aggregate([ etapas ])")
        if not isinstance(args[0], list) or not all(is_doc(stage) for stage in args[0]):
            raise ShellError("aggregate() recibe una lista de etapas [ { ... } ].")
    elif method == "insertOne":
        need(1, 1, "insertOne({ documento })")
        if not is_doc(args[0]):
            raise ShellError("insertOne() recibe un documento { }.")
    elif method == "insertMany":
        need(1, 1, "insertMany([ documentos ])")
        if not isinstance(args[0], list) or not args[0] or not all(is_doc(doc) for doc in args[0]):
            raise ShellError("insertMany() recibe una lista de documentos [ { }, { } ].")
    elif method in ("updateOne", "updateMany"):
        need(2, 2, f"{method}(filtro, cambios)")
        if not is_doc(args[0]) or not (is_doc(args[1]) or isinstance(args[1], list)):
            raise ShellError(f"Uso: {method}({{ filtro }}, {{ $set: {{ ... }} }})")
        if is_doc(args[1]) and not all(key.startswith("$") for key in args[1]):
            raise ShellError("Los cambios deben usar operadores, por ejemplo { $set: { campo: valor } }.")
    elif method == "replaceOne":
        need(2, 2, "replaceOne(filtro, documento)")
        if not is_doc(args[0]) or not is_doc(args[1]):
            raise ShellError("Uso: replaceOne({ filtro }, { documento })")
    elif method in ("deleteOne", "deleteMany"):
        need(1, 1, f"{method}(filtro)")
        if not is_doc(args[0]):
            raise ShellError(f"{method}() recibe un filtro {{ }}. Para borrar todo usa {{ }}.")
    elif method == "generarDemo":
        need(1, 1, "generarDemo(cantidad)")
        if not isinstance(args[0], int) or isinstance(args[0], bool) or args[0] < 1:
            raise ShellError("generarDemo() recibe un número entero mayor que 0.")

    for key in ("limit", "skip"):
        if key in chain and (not isinstance(chain[key], int) or isinstance(chain[key], bool) or chain[key] < 0):
            raise ShellError(f".{key}() recibe un número entero.")
    if "sort" in chain and not is_doc(chain["sort"]):
        raise ShellError(".sort() recibe un objeto, por ejemplo { _id: -1 }.")


# ----------------------------------------------------------------------------
# Python → JSON para la respuesta
# ----------------------------------------------------------------------------

SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "google_sub",
    "session_id",
    "resume_token",
    "ticket",
    "token",
    "secret",
    "api_key",
}
MASK = "••••••"


def to_jsonable(value, mask: bool = False):
    """Convierte ObjectId, fechas y binarios a JSON; con ``mask`` oculta campos sensibles."""
    if isinstance(value, dict):
        return {
            str(key): (MASK if mask and str(key).lower() in SENSITIVE_KEYS else to_jsonable(item, mask))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item, mask) for item in value]
    if isinstance(value, datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return {"$date": moment.isoformat()}
    if isinstance(value, (bytes, bytearray)):
        return {"$binary": f"{len(value)} bytes"}
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if type(value).__name__ == "ObjectId":
        return {"$oid": str(value)}
    return str(value)
