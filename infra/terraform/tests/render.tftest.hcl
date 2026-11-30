# Pruebas de Terraform (terraform test).
# Usan un proveedor simulado: no necesitan credenciales de Render
# y no crean ni modifican ningun recurso real.

mock_provider "render" {}

run "web_service_configuracion" {
  command = plan

  assert {
    condition     = render_web_service.app.plan == "free"
    error_message = "El Web Service debe usar el plan free por defecto."
  }

  assert {
    condition     = render_web_service.app.health_check_path == "/health"
    error_message = "El health check debe apuntar a /health."
  }

  assert {
    condition     = render_web_service.app.runtime_source.native_runtime.runtime == "python"
    error_message = "El runtime debe ser python."
  }

  assert {
    condition     = render_web_service.app.runtime_source.native_runtime.branch == "main"
    error_message = "El servicio debe desplegar la rama main."
  }

  assert {
    condition     = strcontains(render_web_service.app.start_command, "backend.app.main:app")
    error_message = "El comando de inicio debe levantar la aplicacion FastAPI."
  }
}

run "cache_configuracion" {
  command = plan

  assert {
    condition     = render_keyvalue.cache.plan == "free"
    error_message = "La cache debe usar el plan free (USD 0/mes)."
  }

  assert {
    condition     = render_keyvalue.cache.max_memory_policy == "allkeys_lru"
    error_message = "La cache debe expulsar claves con allkeys_lru."
  }

  assert {
    condition     = render_keyvalue.cache.persistence_mode == "off"
    error_message = "La cache no debe usar persistencia (es volatil)."
  }
}

run "rechaza_plan_costoso" {
  command = plan

  variables {
    web_service_plan = "pro"
  }

  expect_failures = [
    var.web_service_plan,
  ]
}

run "rechaza_region_invalida" {
  command = plan

  variables {
    web_service_region = "lima"
  }

  expect_failures = [
    var.web_service_region,
  ]
}
