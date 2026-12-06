/* Página: Mis sesiones (GET /auth/sessions/me). */

document.addEventListener("DOMContentLoaded", async () => {
    try {
        const user = await getCurrentUser();
        document.getElementById("currentUsername").textContent = user.username;
        document.getElementById("currentRole").textContent = user.role;
        applyRoleVisibility(user);
        document.getElementById("closeOthers").addEventListener("click", closeOthers);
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
    if (!d) return "—";
    const today = new Date();
    const yesterday = new Date(Date.now() - 86400000);
    const time = d.toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit" });
    if (d.toDateString() === today.toDateString()) return "Hoy " + time;
    if (d.toDateString() === yesterday.toDateString()) return "Ayer " + time;
    return d.toLocaleDateString("es-PE", { day: "2-digit", month: "2-digit" }) + " " + time;
}

function minutesBetween(a, b) {
    const start = toDate(a), end = toDate(b);
    if (!start || !end) return null;
    return Math.max(0, Math.round((end - start) / 60000));
}

function durationText(minutes) {
    if (minutes == null) return "";
    return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

const METHOD = { password: "Contraseña", google: "Google" };

function statusInfo(s) {
    if (s.status === "active") return s.current ? ["Activa · esta sesión", "badge-success"] : ["Activa", "badge-success"];
    if (s.status === "expired") return ["Expirada", "badge-error"];
    if (s.closed_reason === "account_disabled") return ["Cerrada · cuenta desactivada", "badge-none"];
    return ["Cerrada", "badge-none"];
}

function showMessage(text) {
    document.getElementById("sessionsMsg").textContent = text || "";
}

async function closeSession(sessionId, button) {
    button.disabled = true;
    try {
        const response = await apiFetch(`/auth/sessions/${encodeURIComponent(sessionId)}/close`, { method: "POST" });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || "No se pudo cerrar la sesión.");
        showMessage("Sesión cerrada.");
        await loadSessions();
    } catch (error) {
        button.disabled = false;
        showMessage(error.message);
    }
}

async function closeOthers() {
    const button = document.getElementById("closeOthers");
    button.disabled = true;
    try {
        const response = await apiFetch("/auth/sessions/close-others", { method: "POST" });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || "No se pudieron cerrar las sesiones.");
        showMessage(data.closed ? `Se cerraron ${data.closed} sesión(es).` : "No había otras sesiones abiertas.");
        await loadSessions();
    } catch (error) {
        showMessage(error.message);
        button.disabled = false;
    }
}

async function loadSessions() {
    const body = document.getElementById("sessionsBody");
    try {
        const response = await apiFetch("/auth/sessions/me");
        if (!response.ok) throw new Error("No se pudieron obtener las sesiones.");
        let sessions = await response.json();
        if (!Array.isArray(sessions)) sessions = [];

        const active = sessions.filter(s => s.status === "active");
        const finished = sessions.map(s => minutesBetween(s.started_at, s.ended_at || (s.status === "expired" ? s.expires_at : null))).filter(m => m != null);
        const avg = finished.length ? Math.round(finished.reduce((a, b) => a + b, 0) / finished.length) : null;
        document.getElementById("sesActive").textContent = active.length;
        document.getElementById("sesTotal").textContent = sessions.length;
        document.getElementById("sesAvg").textContent = avg == null ? "—" : durationText(avg);
        document.getElementById("sesIps").textContent = new Set(sessions.map(s => s.ip).filter(Boolean)).size || "—";
        document.getElementById("closeOthers").disabled = !active.some(s => !s.current);

        body.replaceChildren();
        if (!sessions.length) {
            const tr = document.createElement("tr");
            const td = document.createElement("td");
            td.colSpan = 7;
            td.className = "empty-table";
            td.textContent = "No hay sesiones registradas.";
            tr.appendChild(td);
            body.appendChild(tr);
            return;
        }

        for (const s of sessions) {
            const tr = document.createElement("tr");
            const add = (v, cls) => { const td = document.createElement("td"); if (cls) td.className = cls; if (v instanceof Node) td.appendChild(v); else td.textContent = v; tr.appendChild(td); return td; };
            const [label, cls] = statusInfo(s);
            const badge = document.createElement("span");
            badge.className = "badge " + cls;
            badge.textContent = label;
            add(badge);
            add(fmt(s.started_at));
            const end = s.ended_at || (s.status === "expired" ? s.expires_at : null);
            const mins = minutesBetween(s.started_at, end);
            add(end ? `${fmt(end)} · ${durationText(mins)}` : "—");
            add(METHOD[s.method] || "Contraseña");
            const origin = s.source === "vscode" ? "VS Code" : (s.device ? `Web · ${s.device}` : "Web");
            add(s.device || s.source ? origin : "—");
            add(s.ip || "—", "mono-ip");
            if (s.status === "active" && !s.current) {
                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = "danger-button";
                btn.textContent = "Cerrar esta sesión";
                btn.addEventListener("click", () => closeSession(s.session_id, btn));
                add(btn);
            } else {
                add("");
            }
            body.appendChild(tr);
        }
    } catch (error) {
        body.replaceChildren();
        const tr = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = 7;
        td.className = "empty-table error-text";
        td.textContent = error.message;
        tr.appendChild(td);
        body.appendChild(tr);
    }
}
