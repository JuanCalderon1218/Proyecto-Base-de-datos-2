"""Quién hizo cada cambio que llega por Change Streams.

MongoDB no informa qué usuario hizo un cambio, y en un DELETE ni siquiera queda
el documento para leer su campo ``user_id``. Cuando el cambio sale del
Explorador de datos, el backend sí sabe quién ejecutó el comando: lo anota aquí
y el agente lo usa para firmar el lote en lugar de ``usuario_monitor``.
"""

from __future__ import annotations

import time
from collections import deque
from threading import Lock

WINDOW_SECONDS = 60.0

_recent: deque = deque(maxlen=200)
_lock = Lock()


def remember(collection: str, operation: str, username: str, now: float | None = None) -> None:
    """Anota que ``username`` ejecutó ``operation`` sobre ``collection``."""
    with _lock:
        _recent.append((now if now is not None else time.monotonic(), collection, operation, username))


def who_did(collection: str, operation: str, now: float | None = None) -> str | None:
    """Usuario del Explorador que hizo esa operación en el último minuto, si lo hubo."""
    moment = now if now is not None else time.monotonic()
    with _lock:
        for stamp, coll, op, username in reversed(_recent):
            if moment - stamp > WINDOW_SECONDS:
                break
            if coll == collection and op == operation:
                return username
    return None


def clear() -> None:
    with _lock:
        _recent.clear()
