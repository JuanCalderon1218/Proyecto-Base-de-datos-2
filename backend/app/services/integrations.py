import asyncio
import re

import httpx

from backend.app.config.settings import settings


# Las URL de webhook de Discord incluyen un token secreto.
_WEBHOOK_PATTERN = re.compile(
    r"https?://(?:[\w-]+\.)?discord(?:app)?\.com/api/webhooks/\S+",
    re.IGNORECASE,
)


class IntegrationError(RuntimeError):
    """Error de una integración externa con un mensaje seguro de mostrar."""


def safe_error_message(exc: Exception) -> str:
    """Devuelve el mensaje del error sin URL ni tokens de webhook."""
    message = str(exc) or type(exc).__name__
    message = _WEBHOOK_PATTERN.sub("[webhook de Discord oculto]", message)
    if settings.discord_webhook_url:
        message = message.replace(settings.discord_webhook_url, "[webhook de Discord oculto]")
    if settings.github_token:
        message = message.replace(settings.github_token, "[token oculto]")
    return message[:1000]


def build_alert_text(alert: dict, note: str | None = None) -> str:
    lines = []
    if note:
        lines.append(note)
    lines.extend([
        f"Alerta {alert['alert_id']}",
        f"Usuario: {alert.get('user_id')}",
        f"Operacion: {alert.get('operation')}",
        *([f"Base: {alert['database']}" + (f" (clúster {alert['cluster']})" if alert.get("cluster") else "")]
          if alert.get("database") else []),
        f"Coleccion: {alert.get('collection')}",
        f"Score: {alert.get('score')}",
        f"Severidad: {alert.get('severity')}",
        f"Tipos: {', '.join(alert.get('types', []))}",
    ])
    if (alert.get("occurrence_count") or 1) > 1:
        lines.append(f"Repeticiones: {alert.get('occurrence_count')}")
    return "\n".join(lines)


async def create_github_issue(alert: dict, note: str | None = None) -> dict:
    if not settings.github_token:
        raise IntegrationError(
            "GITHUB_TOKEN no esta configurado"
        )

    url = (
        "https://api.github.com/repos/"
        f"{settings.github_repo}/issues"
    )

    payload = {
        "title": (
            f"[{str(alert.get('severity') or 'unknown').upper()}] "
            f"Alerta {alert['alert_id']}"
        ),
        "body": build_alert_text(alert, note),
    }

    headers = {
        "Authorization": (
            f"Bearer {settings.github_token}"
        ),
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    async with httpx.AsyncClient(
        timeout=20.0
    ) as client:
        response = await client.post(
            url,
            json=payload,
            headers=headers,
        )
        if response.is_error:
            raise IntegrationError(
                f"GitHub respondio con el estado HTTP {response.status_code}"
            )
        data = response.json()

    return {
        "provider": "github",
        "external_id": data.get("number"),
        "url": data.get("html_url"),
    }


async def send_discord_alert(
    alert: dict,
    note: str | None = None,
) -> dict:
    if not settings.discord_webhook_url:
        raise IntegrationError(
            "DISCORD_WEBHOOK_URL no esta configurado"
        )

    payload = {
        "content": (
            "**Detector de Anomalias NoSQL**\n"
            + build_alert_text(alert, note)
        )
    }

    async with httpx.AsyncClient(
        timeout=20.0
    ) as client:
        # Discord limita la cantidad de mensajes por segundo.
        # Si responde 429 se espera lo indicado y se reintenta una vez.
        for attempt in range(2):
            try:
                response = await client.post(
                    settings.discord_webhook_url,
                    json=payload,
                )
            except httpx.HTTPError as exc:
                raise IntegrationError(
                    f"No se pudo conectar con Discord ({type(exc).__name__})"
                ) from None

            if response.status_code == 429 and attempt == 0:
                try:
                    wait = float(response.json().get("retry_after", 1))
                except Exception:
                    wait = 1.0
                await asyncio.sleep(min(max(wait, 0.5), 5.0))
                continue

            if response.is_error:
                raise IntegrationError(
                    f"Discord respondio con el estado HTTP {response.status_code}"
                )
            break

    return {
        "provider": "discord",
        "status": "sent",
    }
