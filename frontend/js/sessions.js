/* Pagina: Mis sesiones (GET /auth/sessions/me). */

document.addEventListener("DOMContentLoaded", async () => {
    try {
        const user = await getCurrentUser();
        document.getElementById("currentUsername").textContent = user.username;
        document.getElementById("currentRole").textContent = user.role;
        document.getElementById("sesRole").textContent = user.role === "admin" ? "Admin" : "Analista";
        applyRoleVisibility(user);
        await loadSessions();
    } catch (error) {
        console.error("No se pudieron cargar las sesiones:", error);
    }
});

// MongoDB devuelve las fechas en UTC sin zona horaria: se leen como UTC.
function toDate(value) {
    if (!value) return null;
    const text = String(value);
    return new Date(/([zZ]|[+-]\d{2}:?\d{2})$/.test(text) ? text : text + "Z");
}

function fmt(value) {
    const d = toDate(value);
    return d ? d.toLocaleString("es-PE") : "—";
}

async function loadSessions() {
    const body = document.getElementById("sessionsBody");
    try {
        const response = await apiFetch("/auth/sessions/me");
        if (!response.ok) throw new Error("No se pudieron obtener las sesiones.");
        let sessions = await response.json();
        if (!Array.isArray(sessions)) sessions = [];

        const now = Date.now();
        const isActive = s => s.status === "active" && (!s.expires_at || toDate(s.expires_at).getTime() > now);
        document.getElementById("sesTotal").textContent = sessions.length;
        document.getElementById("sesActive").textContent = sessions.filter(isActive).length;
        document.getElementById("sesClosed").textContent = sessions.filter(s => !isActive(s)).length;

        body.replaceChildren();
        if (!sessions.length) {
            const tr = document.createElement("tr");
            const td = document.createElement("td");
            td.colSpan = 5;
            td.className = "empty-table";
            td.textContent = "No hay sesiones registradas.";
            tr.appendChild(td);
            body.appendChild(tr);
            return;
        }

        for (const s of sessions) {
            const tr = document.createElement("tr");
            const add = (v) => { const td = document.createElement("td"); if (v instanceof Node) td.appendChild(v); else td.textContent = v; tr.appendChild(td); };
            add(fmt(s.started_at));
            add(fmt(s.expires_at));
            add(fmt(s.ended_at));
            const badge = document.createElement("span");
            const active = isActive(s);
            const expired = s.status === "active" && !active;
            badge.className = "badge " + (active ? "badge-success" : "badge-none");
            badge.textContent = active ? "Activa" : expired ? "Expirada" : "Cerrada";
            add(badge);
            add(s.session_id ? String(s.session_id).slice(0, 8) + "…" : "—");
            body.appendChild(tr);
        }
    } catch (error) {
        body.innerHTML = "";
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 5;
        td.className = "empty-table error-text";
        td.textContent = error.message;
        tr.appendChild(td);
        body.appendChild(tr);
    }
}
