"""Despliega la aplicacion en el Web Service de Render administrado por Terraform.

1. Dispara un deploy mediante la API de Render.
2. Espera hasta que Render marque el deploy como `live`.
3. Verifica que la aplicacion responda en /health.
4. Escribe los datos del despliegue en un archivo JSON para el reporte.

Variables de entorno:
    RENDER_API_KEY     API Key de Render.
    RENDER_SERVICE_ID  ID srv-... del Web Service (el mismo que importa Terraform).
    DEPLOY_OUTPUT      Archivo de salida (por defecto deploy-result.json).
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://api.render.com/v1"
FINAL_OK = {"live"}
FINAL_FAIL = {
    "build_failed",
    "update_failed",
    "canceled",
    "deactivated",
    "pre_deploy_failed",
}
DEPLOY_TIMEOUT_SECONDS = 25 * 60
HEALTH_TIMEOUT_SECONDS = 5 * 60


def request(method: str, path: str, api_key: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{API}{path}",
        data=data,
        method=method,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read().decode("utf-8") or "{}")


def wait_for_health(url: str) -> tuple[bool, str]:
    deadline = time.time() + HEALTH_TIMEOUT_SECONDS
    last_error = ""

    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/health", timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
                if response.status == 200 and payload.get("status") == "ok":
                    return True, json.dumps(payload)
                last_error = f"Respuesta inesperada: {payload}"
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            last_error = str(exc)

        # Los servicios Free pueden tardar en "despertar".
        time.sleep(15)

    return False, last_error


def main() -> int:
    api_key = os.environ.get("RENDER_API_KEY", "").strip()
    service_id = os.environ.get("RENDER_SERVICE_ID", "").strip()
    output = os.environ.get("DEPLOY_OUTPUT", "deploy-result.json")

    if not api_key or not service_id:
        print("Faltan los secretos RENDER_API_KEY o RENDER_SERVICE_ID.")
        return 1

    result: dict = {"service_id": service_id}

    service = request("GET", f"/services/{service_id}", api_key)
    result["service_name"] = service.get("name")
    url = (service.get("serviceDetails") or {}).get("url", "")
    result["url"] = url
    print(f"Servicio destino: {result['service_name']} ({url})")

    deploy = request(
        "POST",
        f"/services/{service_id}/deploys",
        api_key,
        {"clearCache": "do_not_clear"},
    )
    deploy_id = deploy.get("id")
    result["deploy_id"] = deploy_id
    print(f"Deploy iniciado: {deploy_id}")

    status = deploy.get("status", "created")
    deadline = time.time() + DEPLOY_TIMEOUT_SECONDS

    while status not in FINAL_OK | FINAL_FAIL and time.time() < deadline:
        time.sleep(20)
        deploy = request("GET", f"/services/{service_id}/deploys/{deploy_id}", api_key)
        status = deploy.get("status", "desconocido")
        print(f"Estado del deploy: {status}")

    result["deploy_status"] = status
    result["commit"] = (deploy.get("commit") or {}).get("id")

    healthy = False
    if status in FINAL_OK and url:
        healthy, detail = wait_for_health(url)
        result["health_detail"] = detail
    result["health"] = "OK" if healthy else "FALLIDO"

    with open(output, "w", encoding="utf-8") as file:
        json.dump(result, file, indent=2)

    print(json.dumps(result, indent=2))

    if status not in FINAL_OK:
        print("El deploy no llego al estado live.")
        return 1
    if not healthy:
        print("La aplicacion no respondio correctamente en /health.")
        return 1

    print("Despliegue verificado correctamente.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
