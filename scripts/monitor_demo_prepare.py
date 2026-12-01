"""Demo del monitoreo en vivo: crea 550 documentos de prueba en la base del cliente."""

import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()

uri = os.getenv("SOURCE_MONGO_URI", "").strip()
db_name = os.getenv("SOURCE_DB", "empresa_demo").strip()
collection_name = os.getenv("SOURCE_COLLECTION", "operaciones_demo").strip()
batch_id = os.getenv("DEMO_BATCH_ID", "demo_detector_nosql_2026").strip()
document_count = int(os.getenv("DEMO_DOCUMENTS", "550"))
user_id = os.getenv("DEFAULT_USER_ID", "usuario_demo").strip()

if not uri:
    raise SystemExit("Falta SOURCE_MONGO_URI en .env")
if document_count < 500:
    raise SystemExit("Para esta demostracion configura DEMO_DOCUMENTS=550 o mas.")

client = MongoClient(uri, serverSelectionTimeoutMS=15000)
try:
    client.admin.command("ping")
    collection = client[db_name][collection_name]
    existing = collection.count_documents({"demo_batch_id": batch_id})

    if existing:
        print(f"Ya existen {existing} documentos para este lote.")
        print("No se insertaron duplicados. Cambia DEMO_BATCH_ID si necesitas otro lote.")
    else:
        now = datetime.now(timezone.utc)
        docs = [
            {
                "user_id": user_id,
                "demo_batch_id": batch_id,
                "sequence": index,
                "status": "pending",
                "amount": 100 + (index % 50),
                "created_at": now,
                "demo_updated": False,
            }
            for index in range(document_count)
        ]
        result = collection.insert_many(docs, ordered=False)
        print(f"Insertados {len(result.inserted_ids)} documentos de demostracion.")

    print(f"Base: {db_name} | Coleccion: {collection_name} | Lote: {batch_id}")
finally:
    client.close()
