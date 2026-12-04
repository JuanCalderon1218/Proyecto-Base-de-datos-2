"""Catalogo de reglas del motor de deteccion.

Describe cada regla con los umbrales y puntajes que usa realmente el motor
(`config.py` y `rules.py`), para mostrarlos en la interfaz.
"""

from backend.app.detection import config


def describe_rules() -> dict:
    offset = config.BUSINESS_UTC_OFFSET
    zone = f"UTC{offset:+d}"

    rules = [
        {
            "type": "MASS_DELETE",
            "name": "Eliminación masiva",
            "description": "Una sola operación DELETE afecta a muchos registros.",
            "levels": [
                {"condition": "DELETE de 200 o más registros", "score": 50},
                {"condition": "DELETE de 1000 o más registros", "score": 75},
            ],
        },
        {
            "type": "MASS_UPDATE",
            "name": "Modificación masiva",
            "description": "Una sola operación UPDATE modifica muchos registros.",
            "levels": [
                {"condition": "UPDATE de 500 o más registros", "score": 40},
                {"condition": "UPDATE de 2000 o más registros", "score": 60},
            ],
        },
        {
            "type": "HIGH_FREQUENCY",
            "name": "Alta frecuencia",
            "description": "Un usuario ejecuta demasiadas operaciones en poco tiempo.",
            "levels": [
                {
                    "condition": f"{config.HIGH_FREQUENCY_THRESHOLD} o más operaciones en "
                                 f"{config.HIGH_FREQUENCY_WINDOW_SECONDS} segundos",
                    "score": 50,
                },
                {
                    "condition": f"200 o más operaciones en {config.HIGH_FREQUENCY_WINDOW_SECONDS} segundos",
                    "score": 70,
                },
            ],
        },
        {
            "type": "REPEATED_FAILURES",
            "name": "Fallos repetidos",
            "description": "Varias operaciones fallidas seguidas del mismo usuario.",
            "levels": [
                {
                    "condition": f"{config.FAILURE_THRESHOLD} o más fallos en "
                                 f"{config.FAILURE_WINDOW_MINUTES} minutos",
                    "score": 35,
                },
                {
                    "condition": f"10 o más fallos en {config.FAILURE_WINDOW_MINUTES} minutos",
                    "score": 50,
                },
            ],
        },
        {
            "type": "UNUSUAL_HOUR",
            "name": "Horario inusual",
            "description": "Operaciones fuera del horario habitual de trabajo.",
            "levels": [
                {
                    "condition": f"Entre las {config.UNUSUAL_HOUR_START:02d}:00 y las "
                                 f"{config.UNUSUAL_HOUR_END:02d}:00 ({zone})",
                    "score": 20,
                },
            ],
        },
        {
            "type": "BEHAVIOR_DEVIATION",
            "name": "Desviación de comportamiento",
            "description": "La actividad del usuario se aleja de su comportamiento histórico.",
            "levels": [
                {
                    "condition": f"Puntaje z mayor o igual a {config.BEHAVIOR_Z_THRESHOLD:g} "
                                 f"(con al menos {config.BEHAVIOR_MIN_SAMPLES} eventos de historial "
                                 f"y {config.BEHAVIOR_MIN_RECORDS} o más registros afectados)",
                    "score": 30,
                },
            ],
        },
    ]

    severities = [
        {"severity": "low", "label": "Baja", "range": "1 – 24"},
        {"severity": "medium", "label": "Media", "range": "25 – 49"},
        {"severity": "high", "label": "Alta", "range": "50 – 74"},
        {"severity": "critical", "label": "Crítica", "range": "75 – 100"},
    ]

    return {
        "rules": rules,
        "severities": severities,
        "max_score": 100,
        "alert_merge_minutes": config.ALERT_MERGE_MINUTES,
        "timezone": zone,
    }
