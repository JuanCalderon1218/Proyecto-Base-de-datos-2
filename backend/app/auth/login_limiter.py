"""Limite de intentos fallidos de inicio de sesion.

Despues de ``max_attempts`` fallos en ``window_seconds`` para el mismo
usuario y direccion IP, el inicio de sesion se bloquea durante
``block_seconds``. Se guarda en memoria: el servicio corre en un solo
proceso.
"""

from __future__ import annotations

import time
from collections import deque


class LoginLimiter:
    def __init__(
        self,
        max_attempts: int = 5,
        window_seconds: int = 300,
        block_seconds: int = 300,
        clock=time.monotonic,
    ):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.block_seconds = block_seconds
        self._clock = clock
        self._failures: dict[str, deque[float]] = {}
        self._blocked_until: dict[str, float] = {}

    @staticmethod
    def key(username: str, client_ip: str | None) -> str:
        return f"{(username or '').strip().lower()}|{client_ip or 'desconocida'}"

    def retry_after(self, key: str) -> int:
        """Segundos que faltan para poder intentarlo de nuevo (0 si no hay bloqueo)."""
        until = self._blocked_until.get(key)
        if until is None:
            return 0
        remaining = until - self._clock()
        if remaining <= 0:
            self._blocked_until.pop(key, None)
            return 0
        return int(remaining) + 1

    def register_failure(self, key: str) -> None:
        now = self._clock()
        failures = self._failures.setdefault(key, deque())
        failures.append(now)
        while failures and now - failures[0] > self.window_seconds:
            failures.popleft()
        if len(failures) >= self.max_attempts:
            self._blocked_until[key] = now + self.block_seconds
            failures.clear()
        # Limpieza para que el diccionario no crezca sin limite.
        if len(self._failures) > 5000:
            self._failures = {k: v for k, v in self._failures.items() if v}

    def register_success(self, key: str) -> None:
        self._failures.pop(key, None)
        self._blocked_until.pop(key, None)


login_limiter = LoginLimiter()
