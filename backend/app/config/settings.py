from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # MongoDB
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "anomaly_detector"
    redis_url: str | None = None

    # JWT
    secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    # API de eventos
    event_api_key: str

    # Integraciones externas
    github_token: str | None = None
    github_repo: str = "JuanCalderon1218/Proyecto-Base-de-datos-2"
    discord_webhook_url: str | None = None

    # Inicio de sesión con Google (OAuth 2.0). Sin estos valores el botón no aparece.
    google_client_id: str | None = None
    google_client_secret: str | None = None
    public_base_url: str = "https://detector-anomalias-nosql.onrender.com"

    # Monitoreo en vivo de la base del cliente (opcional).
    # Si SOURCE_MONGO_URI esta vacio, el agente no se inicia.
    source_mongo_uri: str | None = None
    source_db: str = "empresa_demo"
    source_collections: str = ""
    monitor_default_user: str = "usuario_monitor"
    monitor_batch_idle_seconds: float = 2.0
    monitor_batch_max_seconds: float = 10.0
    monitor_event_api_url: str | None = None

    # Explorador de datos: conexión con permiso de escritura SOLO sobre SOURCE_DB.
    # Sin este valor el Explorador funciona en solo lectura.
    explorer_mongo_uri: str | None = None
    explorer_max_documents: int = 20000

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()