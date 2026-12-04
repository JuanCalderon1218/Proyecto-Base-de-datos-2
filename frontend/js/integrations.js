// Las fechas del API llegan en UTC; si no traen zona horaria se marca como UTC.
function toUtcDate(value) {
    const text = String(value);
    return new Date(/([zZ]|[+-]\d{2}:?\d{2})$/.test(text) ? text : text + "Z");
}

/* Pagina: Integraciones (GET /integrations/history). */

let integrationRows = [];
let integrationsPage = 1;

const STATUS_LABELS = {
    sent: ["Enviado", "badge-success"],
    created: ["Creado", "badge-success"],
    skipped: ["Omitido", "badge-none"],
    failed: ["Fallido", "badge-error"],
};


document.addEventListener("DOMContentLoaded", async () => {
    try {
        const user = await getCurrentUser();
        document.getElementById("currentUsername").textContent = user.username;
        document.getElementById("currentRole").textContent = user.role;
        applyRoleVisibility(user);
        await loadIntegrations();
        document.getElementById("refreshIntegrations").addEventListener("click", loadIntegrations);
        document.getElementById("intProvider").addEventListener("change", () => {
            integrationsPage = 1;
            renderIntegrations();
        });
    } catch (error) {
        console.error("No se pudo cargar el historial:", error);
    }
});

async function loadIntegrations() {
    const body = document.getElementById("integrationsBody");
    try {
        const response = await apiFetch("/integrations/history");
        if (!response.ok) throw new Error("No se pudo obtener el historial de integraciones.");
        integrationRows = await response.json();
        if (!Array.isArray(integrationRows)) integrationRows = [];

        const count = (provider, statuses) => integrationRows.filter(
            r => (!provider || r.provider === provider) && statuses.includes(r.status)
        ).length;
        document.getElementById("intDiscord").textContent = count("discord", ["sent"]);
        document.getElementById("intGithub").textContent = count("github", ["created"]);
        document.getElementById("intSkipped").textContent = count(null, ["skipped"]);
        document.getElementById("intFailed").textContent = count(null, ["failed"]);

        renderIntegrations();
    } catch (error) {
        body.innerHTML = "";
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 6;
        td.className = "empty-table error-text";
        td.textContent = error.message;
        tr.appendChild(td);
        body.appendChild(tr);
    }
}

function cell(tr, content) {
    const td = document.createElement("td");
    if (content instanceof Node) td.appendChild(content);
    else td.textContent = content === null || content === undefined || content === "" ? "—" : String(content);
    tr.appendChild(td);
    return td;
}

function renderIntegrations() {
    const body = document.getElementById("integrationsBody");
    const provider = document.getElementById("intProvider").value;
    const rows = integrationRows.filter(r => !provider || r.provider === provider);
    body.replaceChildren();

    if (!rows.length) {
        const tr = document.createElement("tr");
        const td = cell(tr, "No hay registros de integraciones.");
        td.colSpan = 6;
        td.className = "empty-table";
        body.appendChild(tr);
    }

    const start = (integrationsPage - 1) * PAGE_SIZE;
    for (const row of rows.slice(start, start + PAGE_SIZE)) {
        const tr = document.createElement("tr");
        cell(tr, row.created_at ? toUtcDate(row.created_at).toLocaleString("es-PE") : "—");

        const prov = document.createElement("span");
        prov.className = "provider " + (row.provider || "");
        prov.textContent = row.provider === "github" ? "GitHub Issues" : row.provider === "discord" ? "Discord" : (row.provider || "—");
        cell(tr, prov);

        const [label, cls] = STATUS_LABELS[row.status] || [row.status || "—", "badge-none"];
        const badge = document.createElement("span");
        badge.className = "badge " + cls;
        badge.textContent = label;
        cell(tr, badge);

        cell(tr, row.alert_id);

        const result = row.result || {};
        const url = result.url || result.html_url;
        if (url && /^https:\/\/github\.com\//.test(url)) {
            const a = document.createElement("a");
            a.href = url;
            a.target = "_blank";
            a.rel = "noopener";
            a.className = "link-out";
            a.textContent = result.external_id ? `Issue #${result.external_id} ↗` : "Ver Issue ↗";
            cell(tr, a);
        } else if (row.status === "skipped") {
            cell(tr, row.error || "Omitido por configuración");
        } else if (row.status === "failed") {
            cell(tr, row.error || "Error al ejecutar la integración");
        } else {
            cell(tr, row.provider === "discord" ? "Mensaje enviado al canal" : "Registrado");
        }

        cell(tr, row.executed_by || "system");
        body.appendChild(tr);
    }

    renderPagination("integrationsBody", {
        id: "integrationsPager",
        page: integrationsPage,
        total: rows.length,
        shown: Math.min(PAGE_SIZE, Math.max(0, rows.length - start)),
        label: "registros",
        onChange: newPage => {
            integrationsPage = newPage;
            renderIntegrations();
        },
    });
}
