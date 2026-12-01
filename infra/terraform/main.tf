# -----------------------------------------------------------------
# Cache Render Key Value (Free) utilizada por la aplicacion.
# -----------------------------------------------------------------
resource "render_keyvalue" "cache" {
  name              = "laboratorio03-bd2-redis"
  plan              = "free"
  region            = "virginia"
  max_memory_policy = "allkeys_lru"
  persistence_mode  = "off"

  ip_allow_list = [
    {
      cidr_block  = "0.0.0.0/0"
      description = "GitHub Actions - Laboratorio 03"
    }
  ]

  lifecycle {
    # Evita que un plan elimine o reemplace la cache por error.
    prevent_destroy = true
  }
}

# -----------------------------------------------------------------
# Web Service de la aplicacion (FastAPI) en Render.
# El servicio ya existe: el workflow lo IMPORTA con su ID
# (secreto RENDER_SERVICE_ID); Terraform no crea un segundo servicio.
# -----------------------------------------------------------------
resource "render_web_service" "app" {
  name              = var.web_service_name
  plan              = var.web_service_plan
  region            = var.web_service_region
  start_command     = "uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT"
  health_check_path = "/health"

  runtime_source = {
    native_runtime = {
      branch        = "main"
      build_command = "pip install -r requirements.txt"
      repo_url      = var.repo_url
      runtime       = "python"
    }
  }

  lifecycle {
    # Nunca destruir ni reemplazar el servicio en produccion.
    prevent_destroy = true

    # En el plan Free de Render, la API rechaza cualquier actualizacion
    # del servicio hecha por el proveedor ("maintenance mode can only be
    # configured for non-free tier services"). Por eso Terraform administra
    # el servicio importado (estado, outputs y destino del release) sin
    # enviarle cambios. Ademas, asi nunca toca las variables de entorno
    # (MONGO_URI, SECRET_KEY...) ni el proyecto de Render del servicio.
    # Al pasar a un plan de pago se puede reducir esta lista.
    ignore_changes = all
  }
}
