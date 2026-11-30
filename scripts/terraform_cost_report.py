"""Genera el reporte de costos de la infraestructura Terraform.

Fuente de datos (en orden de preferencia):
1. El plan real de Terraform en JSON (`terraform show -json tfplan`),
   disponible en las ejecuciones manuales con credenciales de Render.
2. Los archivos .tf del modulo, cuando no hay plan (ejecuciones por push).

Uso:
    python scripts/terraform_cost_report.py --tf-dir infra/terraform \
        [--plan-json plan.json] --output reporte-costos.md
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

# Precios mensuales de referencia en USD (https://render.com/pricing).
PRICES_USD = {
    ("render_web_service", "free"): 0.0,
    ("render_web_service", "starter"): 7.0,
    ("render_web_service", "standard"): 25.0,
    ("render_keyvalue", "free"): 0.0,
}

RESOURCE_LABELS = {
    "render_web_service": "Render Web Service",
    "render_keyvalue": "Render Key Value",
}


def resources_from_plan(plan_path: Path) -> list[dict]:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    resources = []

    for change in plan.get("resource_changes", []):
        actions = change.get("change", {}).get("actions", [])
        after = change.get("change", {}).get("after") or {}
        before = change.get("change", {}).get("before") or {}
        values = after or before

        resources.append(
            {
                "address": change["address"],
                "type": change["type"],
                "plan": values.get("plan", "desconocido"),
                "actions": "/".join(actions),
            }
        )

    return resources


def variable_defaults(tf_dir: Path) -> dict[str, str]:
    defaults = {}
    text = "\n".join(p.read_text(encoding="utf-8") for p in tf_dir.glob("*.tf"))

    for match in re.finditer(r'variable\s+"([^"]+)"\s*\{(.*?)\n\}', text, re.S):
        default = re.search(r'default\s*=\s*"([^"]*)"', match.group(2))
        if default:
            defaults[match.group(1)] = default.group(1)

    return defaults


def resources_from_config(tf_dir: Path) -> list[dict]:
    defaults = variable_defaults(tf_dir)
    text = "\n".join(p.read_text(encoding="utf-8") for p in tf_dir.glob("*.tf"))
    resources = []

    for match in re.finditer(r'resource\s+"([^"]+)"\s+"([^"]+)"\s*\{', text):
        rtype, name = match.group(1), match.group(2)
        body = text[match.end(): match.end() + 2000]
        plan_match = re.search(r'^\s*plan\s*=\s*(\S+)', body, re.M)
        plan = "desconocido"

        if plan_match:
            raw = plan_match.group(1)
            if raw.startswith('"'):
                plan = raw.strip('"')
            elif raw.startswith("var."):
                plan = defaults.get(raw[4:], "desconocido")

        resources.append(
            {
                "address": f"{rtype}.{name}",
                "type": rtype,
                "plan": plan,
                "actions": "configuracion",
            }
        )

    return resources


def build_report(resources: list[dict], source: str) -> str:
    lines = [
        "# Reporte de costos estimados",
        "",
        f"- Fuente: {source}",
        "- Precios de referencia: https://render.com/pricing (USD por mes)",
        "",
        "| Recurso | Tipo | Plan | Accion | Costo mensual (USD) |",
        "|---|---|---|---|---|",
    ]

    total = 0.0
    unknown = []

    for item in resources:
        price = PRICES_USD.get((item["type"], item["plan"]))
        if price is None:
            unknown.append(item["address"])
            price_text = "consultar"
        else:
            total += price
            price_text = f"{price:.2f}"

        lines.append(
            f"| `{item['address']}` | {RESOURCE_LABELS.get(item['type'], item['type'])} "
            f"| {item['plan']} | {item['actions']} | {price_text} |"
        )

    lines.extend(
        [
            "",
            f"**Total estimado de recursos Terraform: USD {total:.2f}/mes**",
            "",
            "Servicios externos no administrados por Terraform:",
            "",
            "- MongoDB Atlas: cluster existente, administrado fuera de Terraform.",
            "- GitHub Actions: incluido en los minutos gratuitos de GitHub.",
        ]
    )

    if unknown:
        lines.extend(["", "Recursos sin precio de referencia: " + ", ".join(unknown)])

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tf-dir", default="infra/terraform")
    parser.add_argument("--plan-json")
    parser.add_argument("--output", default="reporte-costos.md")
    args = parser.parse_args()

    plan_path = Path(args.plan_json) if args.plan_json else None

    if plan_path and plan_path.is_file() and plan_path.stat().st_size > 0:
        resources = resources_from_plan(plan_path)
        source = "plan real de Terraform (terraform show -json)"
    else:
        resources = resources_from_config(Path(args.tf_dir))
        source = "configuracion Terraform (sin plan: ejecucion sin credenciales)"

    report = build_report(resources, source)
    Path(args.output).write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
