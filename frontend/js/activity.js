/* Páginas: Bitácora (admin, GET /activity) y Mi bitácora (GET /activity/me). */

const SCOPE = document.body.dataset.scope === "all" ? "all" : "me";
const KIND_LABELS = {
    session: "Sesión",
    page: "Página",
    action: "Acción",
    extension: "Extensión",
    failure: "Fallo",
};
let activityPage = 1;

// MongoDB devuelve las fechas en UTC sin zona horaria: se leen como UTC.
function toDate(value) {
    if (!value) return null;
    const text = String(value);
    return new Date(/([zZ]|[+-]\d{2}:?\d{2})$/.test(text) ? text : text + "Z");
}

function fmtDateTime(value) {
    const d = toDate(value);
    if (!d) return "—";
    return d.toLocaleDateString("es-PE", { day: "2-digit", month: "2-digit" }) + " " +
        d.toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function fmtShort(value) {
    const d = toDate(value);
    if (!d) return "—";
    const time = d.toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit" });
    if (d.toDateString() === new Date().toDateString()) return "Hoy " + time;
    if (d.toDateString() === new Date(Date.now() - 86400000).toDateString()) return "Ayer " + time;
    return d.toLocaleDateString("es-PE", { day: "2-digit", month: "2-digit" }) + " " + time;
}

function setText(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value ?? "—";
}

function readFilters() {
    const value = (id) => (document.getElementById(id)?.value || "").trim();
    const params = new URLSearchParams();
    if (SCOPE === "all" && value("fUser")) params.set("username", value("fUser"));
    if (value("fKind")) params.set("kind", value("fKind"));
    if (value("fSource")) params.set("source", value("fSource"));
    if (value("fFrom")) params.set("date_from", value("fFrom"));
    if (value("fTo")) params.set("date_to", value("fTo"));
    return params;
}

async function loadSummary() {
    try {
        const response = await apiFetch(SCOPE === "all" ? "/activity/summary" : "/activity/me/summary");
        if (!response.ok) return;
        const s = await response.json();
        setText("sumToday", s.actions_today);
        setText("sumFailures", SCOPE === "all" ? s.failures_today : s.failures_7d);
        if (SCOPE === "all") {
            setText("sumUsers", s.active_users_today);
            setText("sumGoogle", s.google_logins_today);
        } else {
            setText("sumReviewed", s.alerts_reviewed);
            setText("sumLast", s.last_login ? fmtShort(s.last_login) : "—");
        }
    } catch (error) {
        console.error("No se pudo cargar el resumen de la bitácora:", error);
    }
}

function emptyRow(text, isError) {
    const body = document.getElementById("activityBody");
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = SCOPE === "all" ? 7 : 6;
    td.className = "empty-table" + (isError ? " error-text" : "");
    td.textContent = text;
    tr.appendChild(td);
    body.replaceChildren(tr);
}

async function loadActivity() {
    const params = readFilters();
    params.set("limit", String(PAGE_SIZE));
    params.set("skip", String((activityPage - 1) * PAGE_SIZE));
    try {
        const response = await apiFetch(`${SCOPE === "all" ? "/activity" : "/activity/me"}?${params}`);
        const data = await response.json().catch(() => []);
        if (!response.ok) throw new Error(data.detail || "No se pudo cargar la bitácora.");
        const rows = Array.isArray(data) ? data : [];
        const total = readTotalCount(response);
        setText("activityCount", total ?? rows.length);

        if (!rows.length) {
            emptyRow("No hay registros con esos filtros.");
        } else {
            const body = document.getElementById("activityBody");
            body.replaceChildren();
            for (const r of rows) {
                const tr = document.createElement("tr");
                const add = (v, cls) => {
                    const td = document.createElement("td");
                    if (cls) td.className = cls;
                    if (v instanceof Node) td.appendChild(v); else td.textContent = v ?? "—";
                    tr.appendChild(td);
                };
                add(fmtDateTime(r.created_at), "mono-ip");
                if (SCOPE === "all") {
                    const b = document.createElement("b");
                    b.textContent = r.username || "—";
                    add(b);
                }
                const kind = document.createElement("span");
                kind.className = "kind kind-" + (KIND_LABELS[r.kind] ? r.kind : "action");
                kind.textContent = KIND_LABELS[r.kind] || r.kind || "—";
                add(kind);
                add(r.action);
                add(r.detail || "—", "muted-cell");
                add(r.source === "vscode" ? "VS Code" : "Web");
                add(r.ip || "—", "mono-ip");
                body.appendChild(tr);
            }
        }

        renderPagination("activityBody", {
            id: "activityPagination",
            page: activityPage,
            total,
            shown: rows.length,
            label: "registros",
            onChange: (page) => { activityPage = page; loadActivity(); },
        });
    } catch (error) {
        emptyRow(error.message, true);
    }
}

function applyFilters() {
    activityPage = 1;
    loadActivity();
}

document.addEventListener("DOMContentLoaded", async () => {
    try {
        const user = await getCurrentUser();
        document.getElementById("currentUsername").textContent = user.username;
        document.getElementById("currentRole").textContent = user.role;
        applyRoleVisibility(user);
        if (SCOPE === "all" && user.role !== "admin") {
            window.location.href = "/my-activity-page";
            return;
        }
        // Desde Usuarios → «Ver bitácora» llega ?username=...
        const fromUrl = new URLSearchParams(window.location.search).get("username");
        const userInput = document.getElementById("fUser");
        if (fromUrl && userInput) userInput.value = fromUrl;

        document.getElementById("applyFilters").addEventListener("click", applyFilters);
        document.getElementById("refreshActivity").addEventListener("click", () => { loadSummary(); loadActivity(); });
        document.getElementById("clearFilters").addEventListener("click", () => {
            ["fUser", "fKind", "fSource", "fFrom", "fTo"].forEach((id) => {
                const el = document.getElementById(id);
                if (el) el.value = "";
            });
            applyFilters();
        });
        document.querySelectorAll(".filters-card input").forEach((el) =>
            el.addEventListener("keydown", (e) => { if (e.key === "Enter") applyFilters(); })
        );

        await Promise.all([loadSummary(), loadActivity()]);
    } catch (error) {
        console.error("No se pudo cargar la bitácora:", error);
    }
});
