# Las credenciales del proveedor se inyectan desde GitHub Secrets:
# RENDER_API_KEY y RENDER_OWNER_ID. Ninguna variable contiene secretos.

variable "web_service_name" {
  description = "Nombre del Web Service existente en Render."
  type        = string
  default     = "detector-anomalias-nosql"
}

variable "web_service_plan" {
  description = "Plan del Web Service. Limitado a planes de bajo costo para controlar el presupuesto."
  type        = string
  default     = "free"

  validation {
    condition     = contains(["free", "starter"], var.web_service_plan)
    error_message = "Solo se permiten los planes free o starter para mantener el presupuesto del proyecto."
  }
}

variable "web_service_region" {
  description = "Region del Web Service (debe coincidir con la region actual del servicio en Render)."
  type        = string
  default     = "oregon"

  validation {
    condition     = contains(["frankfurt", "ohio", "oregon", "singapore", "virginia"], var.web_service_region)
    error_message = "Region no valida para Render."
  }
}

variable "repo_url" {
  description = "Repositorio de GitHub desde el que Render construye la aplicacion."
  type        = string
  default     = "https://github.com/JuanCalderon1218/Proyecto-Base-de-datos-2"
}
