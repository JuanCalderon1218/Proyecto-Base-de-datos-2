let severityChart;
let operationChart;
let dailyChart;
let userChart;


document.addEventListener(
    "DOMContentLoaded",
    async () => {

        try {

            await loadUser();

            await Promise.all([
                loadSummary(),
                loadDailyChart(),
                loadLiveStatus(),
                loadRecentAlerts(),
                loadRecentIntegrations()
            ]);

        } catch (error) {

            console.error(
                "Error cargando dashboard:",
                error
            );
        }
    }
);


async function loadUser() {

    const user =
        await getCurrentUser();


    console.log(
        "Usuario autenticado:",
        user
    );


    document.getElementById(
        "currentUsername"
    ).textContent =
        user.username;


    document.getElementById(
        "currentRole"
    ).textContent =
        user.role;


    applyRoleVisibility(
        user
    );
}


/* ========================
   RESUMEN
======================== */

async function loadSummary() {

    const response =
        await apiFetch(
            "/dashboard/summary"
        );

    if (!response.ok) {
        throw new Error(
            "Error cargando resumen"
        );
    }

    const data =
        await response.json();

    document.getElementById(
        "totalEvents"
    ).textContent =
        data.events.total;

    document.getElementById(
        "totalAlerts"
    ).textContent =
        data.alerts.total;

    document.getElementById(
        "criticalAlerts"
    ).textContent =
        data.alerts.critical;

    document.getElementById(
        "pendingAlerts"
    ).textContent =
        data.alerts.pending;
}


/* ========================
   SEVERIDAD
======================== */

async function loadSeverityChart() {

    const response =
        await apiFetch(
            "/statistics/alerts-by-severity"
        );

    const data =
        await response.json();

    const labels =
        data.map(
            item => item.severity
        );

    const values =
        data.map(
            item => item.count
        );

    severityChart =
        new Chart(
            document.getElementById(
                "severityChart"
            ),
            {
                type: "doughnut",

                data: {
                    labels: labels,

                    datasets: [
                        {
                            data: values,

                            backgroundColor: [
                                "#22c55e",
                                "#eab308",
                                "#f97316",
                                "#dc2626"
                            ]
                        }
                    ]
                },

                options: {
                    responsive: true,
                    maintainAspectRatio: false
                }
            }
        );
}


/* ========================
   OPERACIONES
======================== */

async function loadOperationChart() {

    const response =
        await apiFetch(
            "/statistics/events-by-operation"
        );

    const data =
        await response.json();

    operationChart =
        new Chart(
            document.getElementById(
                "operationChart"
            ),
            {
                type: "bar",

                data: {
                    labels:
                        data.map(
                            item =>
                                item.operation
                        ),

                    datasets: [
                        {
                            label:
                                "Eventos",

                            data:
                                data.map(
                                    item =>
                                        item.count
                                ),

                            backgroundColor:
                                "#2563eb"
                        }
                    ]
                },

                options: {
                    responsive: true,
                    maintainAspectRatio: false,

                    plugins: {
                        legend: {
                            display: false
                        }
                    },

                    scales: {
                        y: {
                            beginAtZero: true
                        }
                    }
                }
            }
        );
}


/* ========================
   ACTIVIDAD DIARIA
======================== */

async function loadDailyChart() {

    const response =
        await apiFetch(
            "/statistics/daily-activity?days=7"
        );

    const data =
        await response.json();

    dailyChart =
        new Chart(
            document.getElementById(
                "dailyChart"
            ),
            {
                type: "line",

                data: {
                    labels:
                        data.map(
                            item =>
                                item.date
                        ),

                    datasets: [
                        {
                            label:
                                "Eventos",

                            data:
                                data.map(
                                    item =>
                                        item.events
                                ),

                            borderColor:
                                "#2563eb",

                            backgroundColor:
                                "#2563eb",

                            tension: 0.3
                        },

                        {
                            label:
                                "Anomalías",

                            data:
                                data.map(
                                    item =>
                                        item.anomalies
                                ),

                            borderColor:
                                "#dc2626",

                            backgroundColor:
                                "#dc2626",

                            tension: 0.3
                        }
                    ]
                },

                options: {
                    responsive: true,
                    maintainAspectRatio: false,

                    scales: {
                        y: {
                            beginAtZero: true
                        }
                    }
                }
            }
        );
}


/* ========================
   USUARIOS
======================== */

async function loadUserChart() {

    const response =
        await apiFetch(
            "/statistics/activity-by-user?limit=5"
        );

    const data =
        await response.json();

    userChart =
        new Chart(
            document.getElementById(
                "userChart"
            ),
            {
                type: "bar",

                data: {
                    labels:
                        data.map(
                            item =>
                                item.user_id
                        ),

                    datasets: [
                        {
                            label:
                                "Eventos",

                            data:
                                data.map(
                                    item =>
                                        item.events
                                ),

                            backgroundColor:
                                "#2563eb"
                        },

                        {
                            label:
                                "Anomalías",

                            data:
                                data.map(
                                    item =>
                                        item.anomalies
                                ),

                            backgroundColor:
                                "#dc2626"
                        }
                    ]
                },

                options: {
                    responsive: true,
                    maintainAspectRatio: false,

                    scales: {
                        y: {
                            beginAtZero: true
                        }
                    }
                }
            }
        );
}


/* ---------- Resumen del dashboard ---------- */

const SEVERITY_LABELS = {
    critical: "Crítica",
    high: "Alta",
    medium: "Media",
    low: "Baja",
};

function dashDate(value) {
    if (!value) return "—";
    const text = String(value);
    const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(text);
    return new Date(hasZone ? text : text + "Z").toLocaleString("es-PE", {
        day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
    });
}

function dashItem(list, main, sub, badgeText, badgeClass, href) {
    const li = document.createElement("li");
    const left = document.createElement("div");
    const strong = document.createElement("strong");
    strong.textContent = main;
    const small = document.createElement("small");
    small.textContent = sub;
    left.append(strong, small);
    li.appendChild(left);
    if (badgeText) {
        const badge = document.createElement(href ? "a" : "span");
        badge.className = "badge " + badgeClass;
        badge.textContent = badgeText;
        if (href) {
            badge.href = href;
            badge.target = "_blank";
            badge.rel = "noopener";
        }
        li.appendChild(badge);
    }
    list.appendChild(li);
}

function dashEmpty(list, text) {
    list.replaceChildren();
    const li = document.createElement("li");
    li.className = "dash-empty";
    li.textContent = text;
    list.appendChild(li);
}

async function loadLiveStatus() {
    const orb = document.getElementById("dashLiveOrb");
    const state = document.getElementById("dashLiveState");
    const detail = document.getElementById("dashLiveDetail");
    try {
        const response = await apiFetch("/monitor/status");
        if (!response.ok) throw new Error();
        const s = await response.json();
        if (s.enabled && s.connected) {
            orb.className = "status-orb on";
            state.textContent = "Activo";
            detail.textContent = `${(s.changes_seen ?? 0).toLocaleString("es-PE")} cambios detectados · ${(s.batches_sent ?? 0).toLocaleString("es-PE")} lotes analizados`;
        } else if (s.enabled) {
            orb.className = "status-orb warn";
            state.textContent = "Reconectando";
            detail.textContent = s.last_error || "El agente reintentará la conexión.";
        } else {
            orb.className = "status-orb";
            state.textContent = "Desactivado";
            detail.textContent = "Configura SOURCE_MONGO_URI para activarlo.";
        }
        document.getElementById("dashLiveDb").textContent = s.database || "—";
        document.getElementById("dashLiveLast").textContent = dashDate(s.last_change_at);
    } catch {
        orb.className = "status-orb warn";
        state.textContent = "No disponible";
        detail.textContent = "No se pudo consultar el estado del agente.";
    }
}

async function loadRecentAlerts() {
    const list = document.getElementById("dashAlerts");
    try {
        const response = await apiFetch("/alerts?limit=5");
        if (!response.ok) throw new Error();
        const alerts = await response.json();
        if (!alerts.length) return dashEmpty(list, "No hay alertas registradas.");
        list.replaceChildren();
        for (const a of alerts) {
            const types = (a.types || []).join(" + ") || "Alerta";
            dashItem(
                list,
                types,
                `${a.user_id || "—"} · ${dashDate(a.created_at)} · Score ${a.score ?? 0}`,
                SEVERITY_LABELS[a.severity] || a.severity,
                "severity-" + a.severity,
            );
        }
    } catch {
        dashEmpty(list, "No se pudieron cargar las alertas.");
    }
}

async function loadRecentIntegrations() {
    const list = document.getElementById("dashIntegrations");
    try {
        const response = await apiFetch("/integrations/history");
        if (!response.ok) throw new Error();
        const rows = (await response.json()).slice(0, 5);
        if (!rows.length) return dashEmpty(list, "Todavía no hay integraciones registradas.");
        list.replaceChildren();
        const labels = { sent: "Enviado", created: "Creado", skipped: "Omitido", failed: "Fallido" };
        const classes = { sent: "badge-success", created: "badge-success", skipped: "badge-none", failed: "badge-error" };
        for (const r of rows) {
            const name = r.provider === "github" ? "GitHub Issues" : "Discord";
            const url = r.result && r.result.url && /^https:\/\/github\.com\//.test(r.result.url) ? r.result.url : null;
            dashItem(
                list,
                `${name} · ${r.alert_id || "—"}`,
                dashDate(r.created_at),
                url ? `Issue #${r.result.external_id || ""} ↗` : (labels[r.status] || r.status),
                classes[r.status] || "badge-none",
                url,
            );
        }
    } catch {
        dashEmpty(list, "No se pudo cargar el historial.");
    }
}
