/* Página: Solicitudes de reactivación (solo administrador). */

const STATUS = {
    pending: ["Pendiente", "status-pending"],
    approved: ["Reactivada", "badge-success"],
    rejected: ["Rechazada", "badge-error"],
};

function toDate(value) {
    if (!value) return null;
    const text = String(value);
    return new Date(/([zZ]|[+-]\d{2}:?\d{2})$/.test(text) ? text : text + "Z");
}

function fmt(value) {
    const d = toDate(value);
    if (!d) return "—";
    const time = d.toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit" });
    if (d.toDateString() === new Date().toDateString()) return "Hoy " + time;
    if (d.toDateString() === new Date(Date.now() - 86400000).toDateString()) return "Ayer " + time;
    return d.toLocaleDateString("es-PE") + " " + time;
}

function message(text) {
    document.getElementById("requestsMsg").textContent = text || "";
}

async function loadSummary() {
    const response = await apiFetch("/users/reactivation-requests/summary");
    if (!response.ok) return;
    const s = await response.json();
    document.getElementById("sumPending").textContent = s.pending;
    document.getElementById("sumApproved").textContent = s.approved_30d;
    document.getElementById("sumRejected").textContent = s.rejected_30d;
}

function emptyRow(text) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 6;
    td.className = "empty-table";
    td.textContent = text;
    tr.appendChild(td);
    document.getElementById("requestsBody").replaceChildren(tr);
}

async function resolve(id, approve, button) {
    const verb = approve ? "reactivar" : "rechazar";
    if (!window.confirm(`¿Deseas ${verb} esta solicitud?`)) return;
    button.disabled = true;
    try {
        const response = await apiFetch(`/users/reactivation-requests/${encodeURIComponent(id)}/${approve ? "approve" : "reject"}`, { method: "POST" });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || "No se pudo atender la solicitud.");
        message(approve ? "Cuenta reactivada. La persona ya puede volver a entrar." : "Solicitud rechazada.");
        await Promise.all([loadSummary(), loadRequests()]);
    } catch (error) {
        button.disabled = false;
        message(error.message);
    }
}

async function loadRequests() {
    const status = document.getElementById("fStatus").value;
    try {
        const response = await apiFetch("/users/reactivation-requests" + (status ? `?status=${status}` : ""));
        const rows = await response.json().catch(() => []);
        if (!response.ok) throw new Error(rows.detail || "No se pudieron cargar las solicitudes.");
        if (!rows.length) {
            emptyRow(status === "pending" ? "No hay solicitudes pendientes." : "No hay solicitudes.");
            return;
        }
        const body = document.getElementById("requestsBody");
        body.replaceChildren();
        for (const r of rows) {
            const tr = document.createElement("tr");
            const add = (v, cls) => {
                const td = document.createElement("td");
                if (cls) td.className = cls;
                if (v instanceof Node) td.appendChild(v); else td.textContent = v ?? "—";
                tr.appendChild(td);
                return td;
            };

            const who = document.createElement("div");
            who.className = "user-names";
            const strong = document.createElement("strong");
            strong.textContent = r.username;
            const small = document.createElement("small");
            small.textContent = r.email || (r.auth_provider === "google" ? "Cuenta de Google" : "Cuenta local");
            who.append(strong, small);
            add(who);
            add(fmt(r.created_at), "nowrap");

            const msg = document.createElement("div");
            msg.textContent = r.message || "(sin mensaje)";
            const meta = document.createElement("small");
            meta.className = "muted-cell";
            meta.style.display = "block";
            meta.textContent = r.disabled_by ? `Desactivada por ${r.disabled_by} · ${fmt(r.disabled_at)}` : "";
            msg.appendChild(meta);
            add(msg);
            add(r.ip || "—", "mono-ip");

            const [label, cls] = STATUS[r.status] || [r.status, "badge-none"];
            const badge = document.createElement("span");
            badge.className = "badge " + cls;
            badge.textContent = label;
            add(badge);

            const actions = add("", "user-actions");
            if (r.status === "pending") {
                const ok = document.createElement("button");
                ok.className = "user-status-button activate-button";
                ok.textContent = "Reactivar";
                ok.addEventListener("click", () => resolve(r.request_id, true, ok));
                const no = document.createElement("button");
                no.className = "user-status-button deactivate-button";
                no.textContent = "Rechazar";
                no.addEventListener("click", () => resolve(r.request_id, false, no));
                actions.append(ok, " ", no);
            } else {
                actions.textContent = r.resolved_by ? `Atendida por ${r.resolved_by}` : "Atendida";
                actions.classList.add("muted-cell");
            }
            body.appendChild(tr);
        }
    } catch (error) {
        emptyRow(error.message);
    }
}

document.addEventListener("DOMContentLoaded", async () => {
    try {
        const user = await getCurrentUser();
        if (user.role !== "admin") {
            window.location.href = "/dashboard";
            return;
        }
        document.getElementById("currentUsername").textContent = user.username;
        document.getElementById("currentRole").textContent = user.role;
        applyRoleVisibility(user);
        document.getElementById("fStatus").addEventListener("change", loadRequests);
        await Promise.all([loadSummary(), loadRequests()]);
    } catch (error) {
        console.error("No se pudieron cargar las solicitudes:", error);
    }
});
