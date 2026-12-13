"""Arranca, detiene y cambia en caliente el agente de monitoreo.

Cuando el administrador activa otra base desde la web, el agente actual se
detiene y se crea uno nuevo que vigila la base elegida, sin reiniciar el
servicio. Cada base guarda su propio resume token y sus contadores.
"""

from __future__ import annotations

import asyncio

from backend.app.config.settings import settings
from backend.app.monitor.agent import DISABLED_STATUS, build_monitor


class MonitorManager:
    def __init__(self):
        self.monitor = None
        self.state_database = None
        self.logger = None
        self._lock = asyncio.Lock()

    def configure(self, state_database, logger=None) -> None:
        self.state_database = state_database
        self.logger = logger

    async def apply(self, source) -> None:
        """Detiene el agente actual y vigila ``source`` (None = la del servidor)."""
        async with self._lock:
            if self.monitor is not None:
                await self.monitor.stop()
                self.monitor = None
            web_source = source if source is not None and source.origin == "web" else None
            self.monitor = build_monitor(settings, self.state_database, self.logger, source=web_source)
            if self.monitor is not None:
                self.monitor.start()
                if self.logger is not None:
                    self.logger.info(f"Monitoreo en vivo vigilando {self.monitor.source_db}")

    async def stop(self) -> None:
        async with self._lock:
            if self.monitor is not None:
                await self.monitor.stop()
                self.monitor = None

    def status(self) -> dict:
        return self.monitor.status if self.monitor is not None else DISABLED_STATUS


manager = MonitorManager()
