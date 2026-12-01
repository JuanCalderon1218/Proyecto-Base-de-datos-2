"""Demo del monitoreo en vivo: actualiza y elimina el lote de prueba para generar alertas reales."""

import os
import time
from datetime import datetime, timezone

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()

uri = os.getenv("SOURCE_MONGO_URI", "").strip()
db_name = os.getenv("SOURCE_DB", "empresa_demo").strip()
collection_name = os.getenv("SOURCE_COLLECTION", "operaciones_demo").strip()
batch_id = os.getenv("DEMO_BATCH_ID", "demo_detector_nosql_2026").strip()

if not uri:
    raise SystemExit("Falta SOURCE_MONGO_URI en .env")

client = MongoClient(uri, serverSelectionTimeoutMS=15000)
try:
    client.admin.command("ping")
    collection = client[db_name][collection_name]
    query = {"demo_batch_id": batch_id}
    total = collection.count_documents(query)
    if total == 0:
        raise SystemExit("No hay documentos del lote. Ejecuta primero prepare_demo.py.")

    print(f"Documentos del lote disponibles: {total}")
    updated = collection.update_many(
        {**query, "demo_updated": False},
        {
            "$set": {
                "demo_updated": True,
                "status": "reviewed",
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    print(f"[UPDATE] Documentos modificados: {updated.modified_count}")
    print("Esperando a que el agente envie el lote de actualizaciones...")
    time.sleep(5)

    deleted = collection.delete_many(query)
    print(f"[DELETE] Documentos eliminados: {deleted.deleted_count}")
    print("Revisa la consola del agente y el dashboard del Detector NoSQL.")
finally:
    client.close()
