// Las fechas del API llegan en UTC; si no traen zona horaria se marca como UTC.
function toUtcDate(value) {
    const text = String(value);
    return new Date(/([zZ]|[+-]\d{2}:?\d{2})$/.test(text) ? text : text + "Z");
}

/* Pagina: Monitoreo en vivo (GET /monitor/status). */

let monitorTimer;

document.addEventListener("DOMContentLoaded", async () => {
    try {
        const user = await getCurrentUser();
        document.getElementById("currentUsername").textContent = user.username;
        document.getElementById("currentRole").textContent = user.role;
        applyRoleVisibility(user);
        await loadMonitor();
        document.getElementById("refreshMonitor").addEventListener("click", loadMonitor);
        monitorTimer = window.setInterval(loadMonitor, 15000);
        window.addEventListener("beforeunload", () => window.clearInterval(monitorTimer));
    } catch (error) {
        console.error("No se pudo cargar el monitoreo:", error);
    }
});

function setText(id, value) {
    document.getElementById(id).textContent =
        value === null || value === undefined || value === "" ? "—" : String(value);
}

function formatDateTime(value) {
    return value ? toUtcDate(value).toLocaleString("es-PE") : "—";
}

async function loadMonitor() {
    const orb = document.getElementById("monitorOrb");
    try {
        const response = await apiFetch("/monitor/status");
        if (!response.ok) throw new Error("No se pudo obtener el estado del monitoreo.");
        const s = await response.json();

        if (s.enabled && s.connected) {
            orb.className = "status-orb on";
            setText("monitorState", "Activo · vigilando cambios en tiempo real");
            setText("monitorDetail", "Cada operación de la base del cliente se analiza automáticamente.");
        } else if (s.enabled) {
            orb.className = "status-orb warn";
            setText("monitorState", "Reconectando con la base del cliente");
            setText("monitorDetail", s.last_error || "El agente reintentará la conexión en unos segundos.");
        } else {
            orb.className = "status-orb";
            setText("monitorState", "Monitoreo desactivado");
            setText("monitorDetail", s.message || "Configura SOURCE_MONGO_URI en el servidor para activarlo.");
        }

        const collections = Array.isArray(s.collections) ? s.collections : [];
        setText("monChanges", (s.changes_seen ?? 0).toLocaleString("es-PE"));
        setText("monBatches", (s.batches_sent ?? 0).toLocaleString("es-PE"));
        setText("monFailed", (s.batches_failed ?? 0).toLocaleString("es-PE"));
        setText("monCollections", collections.includes("(todas)") ? "Todas" : collections.length);
        setText("monDatabase", s.database);
        setText("monCollList", collections.join(", "));
        setText("monStarted", formatDateTime(s.started_at));
        setText("monLastChange", formatDateTime(s.last_change_at));
        setText("monLastBatch", formatDateTime(s.last_batch_at));
        setText("monError", s.last_error || "Sin errores");
    } catch (error) {
        orb.className = "status-orb warn";
        setText("monitorState", "No se pudo consultar el estado");
        setText("monitorDetail", error.message);
    }
}
