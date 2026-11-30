output "key_value_id" {
  description = "ID del recurso Key Value gratuito administrado por Terraform."
  value       = render_keyvalue.cache.id
}

output "internal_connection_string" {
  description = "Conexion interna del Key Value para servicios de la misma region."
  value       = render_keyvalue.cache.connection_info.internal_connection_string
  sensitive   = true
}

output "web_service_id" {
  description = "ID del Web Service administrado por Terraform (destino del despliegue)."
  value       = render_web_service.app.id
}

output "web_service_url" {
  description = "URL publica de la aplicacion."
  value       = render_web_service.app.url
}
