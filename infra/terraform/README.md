# Infraestructura Terraform

Esta configuración utiliza el proveedor oficial de Render (`render-oss/render`)
para administrar la infraestructura del Detector de Anomalías NoSQL.

## Recursos administrados

| Recurso | Tipo | Plan | Costo base |
|---|---|---|---|
| `render_web_service.app` | Web Service (FastAPI) | free | USD 0/mes |
| `render_keyvalue.cache` | Key Value (compatible con Redis) | free | USD 0/mes |

- El **Web Service** ya existía: el workflow lo **importa** con su ID, no crea uno nuevo.
  Es el destino del workflow *Release y despliegue Render*.
- El **Key Value** es volátil y se usa solo como caché.

## Protecciones

- `prevent_destroy = true` en ambos recursos: Terraform se niega a eliminarlos o reemplazarlos.
- El workflow analiza el plan y se detiene si alguna acción incluye `delete`.
- `ignore_changes = [env_vars, secret_files]`: las variables de entorno del servicio
  (`MONGO_URI`, `SECRET_KEY`, `EVENT_API_KEY`, etc.) se mantienen en el panel de Render
  y Terraform nunca las borra ni las sobrescribe.
- La variable `web_service_plan` solo admite `free` o `starter` (control de presupuesto).

## Pruebas

`tests/render.tftest.hcl` se ejecuta con `terraform test` usando un proveedor
simulado (`mock_provider`), por lo que no requiere credenciales ni genera costos. Verifica:

- plan free, health check `/health`, runtime python y rama `main` del Web Service;
- plan free, política `allkeys_lru` y persistencia desactivada de la caché;
- que se rechacen planes costosos y regiones inválidas.

## Reportes

Cada ejecución publica el artifact `reportes-terraform-N` con:

- `reporte-terraform.md`: resultado real de fmt, init, validate, test y resumen del plan;
- `reporte-costos.md`: costos calculados desde el plan real (ejecución manual)
  o desde la configuración (ejecución por push).

## Secretos y variables de GitHub

| Nombre | Tipo | Uso |
|---|---|---|
| `RENDER_API_KEY` | Secret | Autenticación del proveedor |
| `RENDER_OWNER_ID` | Secret | Workspace de Render |
| `RENDER_SERVICE_ID` | Secret | ID `srv-...` del Web Service a importar |
| `TF_STATE_PASSPHRASE` | Secret | Cifrado del estado Terraform |
| `RENDER_WEB_SERVICE_REGION` | Variable (opcional) | Región actual del servicio (por defecto `oregon`) |
| `RENDER_WEB_SERVICE_NAME` | Variable (opcional) | Nombre actual del servicio (por defecto `detector-anomalias-nosql`) |

## Ejecución

1. Un push a `infra/terraform/**` ejecuta fmt, init, validate y test, y genera los reportes.
2. La ejecución manual con `apply_infrastructure=false` importa los recursos, muestra
   el plan y guarda el estado cifrado **sin aplicar cambios**. Revisar el plan.
3. Solo si el plan es correcto, ejecutar manualmente con `apply_infrastructure=true`.
