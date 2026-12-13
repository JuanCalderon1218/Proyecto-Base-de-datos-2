// Las fechas del API llegan en UTC; si no traen zona horaria se marca como UTC.
function toUtcDate(value) {
    const text = String(value);
    return new Date(/([zZ]|[+-]\d{2}:?\d{2})$/.test(text) ? text : text + "Z");
}

let selectedAlertId = null;


document.addEventListener(
    "DOMContentLoaded",
    async () => {

        try {

            await loadUser();

            await loadAlerts();

        } catch (error) {

            console.error(
                "Error iniciando alertas:",
                error
            );
        }
    }
);


async function loadUser() {

    const user =
        await getCurrentUser();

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


/* =========================
   CARGAR ALERTAS
========================= */

let alertsPage = 1;


function onlyMyReviews() {
    return new URLSearchParams(window.location.search).get("reviewed_by") === "me";
}


function showMyReviewsChip() {
    if (!onlyMyReviews()) return;
    const summary = document.querySelector(".events-summary span");
    if (!summary || document.getElementById("myReviewsChip")) return;
    const chip = document.createElement("a");
    chip.id = "myReviewsChip";
    chip.className = "filter-chip";
    chip.href = "/alerts-page";
    chip.title = "Quitar filtro";
    chip.textContent = "Solo alertas que revisé ✕";
    summary.after(chip);
}


async function loadAlerts() {
    showMyReviewsChip();

    const tableBody =
        document.getElementById(
            "alertsTableBody"
        );


    tableBody.innerHTML = `
        <tr>
            <td
                colspan="10"
                class="empty-table"
            >
                Cargando alertas...
            </td>
        </tr>
    `;


    const params =
        new URLSearchParams();


    params.append(
        "limit",
        String(PAGE_SIZE)
    );

    params.append(
        "skip",
        String((alertsPage - 1) * PAGE_SIZE)
    );


    const user =
        document.getElementById(
            "filterUser"
        ).value.trim();


    const severity =
        document.getElementById(
            "filterSeverity"
        ).value;


    const status =
        document.getElementById(
            "filterStatus"
        ).value;


    const operation =
        document.getElementById(
            "filterOperation"
        ).value;


    if (user) {

        params.append(
            "user_id",
            user
        );
    }


    if (severity) {

        params.append(
            "severity",
            severity
        );
    }


    if (status) {

        params.append(
            "status",
            status
        );
    }


    if (operation) {

        params.append(
            "operation",
            operation
        );
    }


    const databaseName =
        document.getElementById(
            "filterDatabase"
        ).value;

    if (databaseName) {

        params.append(
            "database",
            databaseName
        );
    }


    // Desde el menú del perfil: «Alertas que revisé».
    if (onlyMyReviews()) {
        params.append("reviewed_by", "me");
    }


    try {

        const response =
            await apiFetch(
                `/alerts?${params.toString()}`
            );


        if (!response.ok) {

            throw new Error(
                "No se pudieron cargar las alertas"
            );
        }


        const alerts =
            await response.json();

        const total =
            readTotalCount(response);


        renderAlerts(alerts);

        renderPagination(
            "alertsTableBody",
            {
                id: "alertsPager",
                page: alertsPage,
                total,
                shown: alerts.length,
                label: "alertas",
                onChange: newPage => {
                    alertsPage = newPage;
                    loadAlerts();
                    document
                        .querySelector(".table-wrapper")
                        ?.scrollIntoView({ behavior: "smooth", block: "start" });
                },
            }
        );

        if (total !== null) {
            document.getElementById(
                "alertCount"
            ).textContent =
                total.toLocaleString("es-PE");
        }


    } catch (error) {

        console.error(error);


        tableBody.innerHTML = `
            <tr>
                <td
                    colspan="10"
                    class="empty-table error-text"
                >
                    Error cargando alertas.
                </td>
            </tr>
        `;
    }
}


/* =========================
   RENDER TABLA
========================= */

function renderAlerts(alerts) {

    const tableBody =
        document.getElementById(
            "alertsTableBody"
        );


    document.getElementById(
        "alertCount"
    ).textContent =
        alerts.length;


    if (alerts.length === 0) {

        tableBody.innerHTML = `
            <tr>
                <td
                    colspan="10"
                    class="empty-table"
                >
                    No se encontraron alertas.
                </td>
            </tr>
        `;

        return;
    }


    tableBody.innerHTML = "";


    alerts.forEach(
        alert => {

            const row =
                document.createElement(
                    "tr"
                );


            const types =
                Array.isArray(alert.types)
                    ? alert.types.join(", ")
                    : "-";


            row.innerHTML = `

                <td>
                    ${formatDate(
                        alert.created_at
                    )}
                </td>

                <td>
                    ${escapeHtml(
                        alert.user_id
                    )}
                </td>

                <td>
                    <strong>
                        ${escapeHtml(
                            alert.operation
                        )}
                    </strong>
                </td>

                <td>
                    ${dataLocationHtml(alert)}
                </td>

                <td>
                    ${escapeHtml(
                        types
                    )}
                </td>

                <td>
                    <strong>
                        ${alert.score ?? 0}
                    </strong>
                </td>

                <td>
                    ${createSeverityBadge(
                        alert.severity
                    )}
                </td>

                <td>
                    ${createStatusBadge(
                        alert.status,
                        alert.status_source
                    )}
                </td>

                <td>
                    ${alert.occurrence_count ?? 1}
                </td>

                <td>
    <button
        class="action-button view-alert-button"
        data-alert-id="${alert.alert_id}"
    >
        Ver detalle
    </button>
</td>
            `;


            tableBody.appendChild(
                row
            );

            const detailButton =
    row.querySelector(
        ".view-alert-button"
    );

detailButton.addEventListener(
    "click",
    () => {

        openAlertDetail(
            detailButton.dataset.alertId
        );
    }
            );
        }
    );
}


/* =========================
   DETALLE ALERTA
========================= */

async function openAlertDetail(
    alertId
) {


    selectedAlertId =
        alertId;


    try {

        const response =
            await apiFetch(
                `/alerts/${alertId}`
            );


        if (!response.ok) {

            const errorText =
                await response.text();

            console.error(
                "Error backend:",
                response.status,
                errorText
            );

            throw new Error(
                "No se pudo cargar la alerta"
            );
        }


        const alertData =
            await response.json();




        document.getElementById(
            "modalAlertId"
        ).textContent =
            alertData.alert_id ?? "-";


        document.getElementById(
            "modalUser"
        ).textContent =
            alertData.user_id ?? "-";


        document.getElementById(
            "modalOperation"
        ).textContent =
            alertData.operation ?? "-";


        document.getElementById(
            "modalDatabase"
        ).textContent =
            alertData.database
                ? `${alertData.database}${alertData.cluster ? ` · ${alertData.cluster}` : ""}`
                : "Sin registrar";


        document.getElementById(
            "modalCollection"
        ).textContent =
            alertData.collection ?? "-";


        document.getElementById(
            "modalRecords"
        ).textContent =
            alertData.records_affected ?? 0;


        document.getElementById(
            "modalScore"
        ).textContent =
            `${alertData.score ?? 0} / 100`;


        document.getElementById(
            "modalSeverity"
        ).innerHTML =
            createSeverityBadge(
                alertData.severity
            );


        document.getElementById(
            "modalStatus"
        ).innerHTML =
            createStatusBadge(
                alertData.status,
                alertData.status_source
            );

        document.getElementById(
            "modalOccurrences"
        ).textContent =
            alertData.occurrence_count ?? 1;

        document.getElementById(
            "modalCreated"
        ).textContent =
            formatDate(alertData.created_at);

        document.getElementById(
            "modalUpdated"
        ).textContent =
            formatDate(alertData.updated_at);

        document.getElementById(
            "modalReviewer"
        ).textContent =
            alertData.reviewed_by || "-";

        renderStatusHistory(alertData.status_history);
        hideStatusForm();

        // Marca el botón del estado actual.
        document.querySelectorAll(
            ".status-button"
        ).forEach(button => {
            const current =
                button.dataset.status === alertData.status;
            button.classList.toggle("is-current", current);
            button.disabled = current;
        });

        renderReasons(
            alertData.reasons
        );


        renderEvidence(
            alertData.detections
        );


        const modal =
            document.getElementById(
                "alertModal"
            );


        modal.classList.add(
            "show"
        );




    } catch (error) {

        console.error(
            "Error abriendo alerta:",
            error
        );

        window.alert(
            "No se pudo cargar el detalle de la alerta."
        );
    }
}


/* =========================
   MOTIVOS
========================= */

function renderReasons(
    reasons
) {

    const container =
        document.getElementById(
            "modalReasons"
        );


    if (
        !Array.isArray(reasons) ||
        reasons.length === 0
    ) {

        container.innerHTML = `
            <p>
                No hay motivos registrados.
            </p>
        `;

        return;
    }


    container.innerHTML = `
        <ul class="reason-list">

            ${reasons.map(
                reason => `
                    <li>
                        ${escapeHtml(reason)}
                    </li>
                `
            ).join("")}

        </ul>
    `;
}


/* =========================
   EVIDENCIA
========================= */

function renderEvidence(
    detections
) {

    const container =
        document.getElementById(
            "modalEvidence"
        );


    if (
        !Array.isArray(detections) ||
        detections.length === 0
    ) {

        container.innerHTML = `
            <p>
                No hay evidencia disponible.
            </p>
        `;

        return;
    }


    container.innerHTML =
        detections.map(
            detection => {

                const evidence =
                    detection.evidence || {};


                const evidenceRows =
                    Object.entries(
                        evidence
                    )
                    .map(
                        ([key, value]) => `
                            <div
                                class="evidence-row"
                            >
                                <span>
                                    ${formatEvidenceKey(
                                        key
                                    )}
                                </span>

                                <strong>
                                    ${escapeHtml(
                                        value
                                    )}
                                </strong>
                            </div>
                        `
                    )
                    .join("");


                return `

                    <div
                        class="evidence-card"
                    >

                        <div
                            class="evidence-title"
                        >
                            ${escapeHtml(
                                detection.type
                            )}

                            <span>
                                +${detection.score}
                                pts
                            </span>
                        </div>

                        ${evidenceRows}

                    </div>
                `;
            }
        )
        .join("");
}


/* =========================
   CAMBIAR ESTADO
========================= */

const STATUS_NAMES = {
    pending: "Pendiente",
    reviewed: "Revisada",
    resolved: "Resuelta"
};

const SOURCE_NAMES = {
    web: "Web",
    vscode: "VS Code"
};

let pendingStatus = null;

function showStatusForm(newStatus) {
    pendingStatus = newStatus;
    const form = document.getElementById("statusForm");
    document.getElementById("statusTarget").textContent = STATUS_NAMES[newStatus] || newStatus;
    document.getElementById("statusError").textContent = "";
    document.querySelectorAll(".status-button").forEach(button => {
        button.classList.toggle("is-chosen", button.dataset.status === newStatus);
    });
    form.hidden = false;
    document.getElementById("statusJustification").focus();
    updateStatusCounter();
}

function hideStatusForm() {
    pendingStatus = null;
    const form = document.getElementById("statusForm");
    form.hidden = true;
    document.getElementById("statusJustification").value = "";
    document.getElementById("statusError").textContent = "";
    document.querySelectorAll(".status-button").forEach(button => button.classList.remove("is-chosen"));
}

function updateStatusCounter() {
    const text = document.getElementById("statusJustification").value;
    document.getElementById("statusCounter").textContent = `${text.length} / 500`;
    document.getElementById("statusSubmit").disabled = text.trim().length < 5;
}

function renderStatusHistory(history) {
    const list = document.getElementById("statusHistory");
    const items = Array.isArray(history) ? [...history].reverse() : [];
    if (!items.length) {
        list.innerHTML = '<li class="state-empty">Sin cambios de estado todavía.</li>';
        return;
    }
    list.innerHTML = items.map(item => `
        <li class="state-item state-to-${escapeHtml(item.to)}">
            <div class="state-line">
                <strong>${escapeHtml(STATUS_NAMES[item.from] || item.from)} → ${escapeHtml(STATUS_NAMES[item.to] || item.to)}</strong>
                <span class="state-source state-source-${escapeHtml(item.source || "web")}">${escapeHtml(SOURCE_NAMES[item.source] || "Web")}</span>
            </div>
            <p>“${escapeHtml(item.justification || "")}”</p>
            <small>${escapeHtml(item.by || "-")} · ${escapeHtml(formatDate(item.at))}</small>
        </li>
    `).join("");
}

async function updateAlertStatus(
    newStatus,
    justification
) {

    if (!selectedAlertId) {
        return;
    }

    const submit = document.getElementById("statusSubmit");
    submit.disabled = true;

    try {

        const response =
            await apiFetch(
                `/alerts/${selectedAlertId}/status`,
                {
                    method: "PATCH",

                    headers: {
                        "Content-Type":
                            "application/json"
                    },

                    body: JSON.stringify(
                        {
                            status: newStatus,
                            justification
                        }
                    )
                }
            );

        const data = await response.json().catch(() => ({}));

        if (!response.ok) {
            const detail = typeof data.detail === "string"
                ? data.detail
                : "Escribe una justificación de al menos 5 caracteres.";
            throw new Error(detail);
        }


        await loadAlerts();


        await openAlertDetail(
            selectedAlertId
        );


    } catch (error) {

        document.getElementById("statusError").textContent =
            error.message || "No se pudo actualizar el estado.";
        submit.disabled = false;
    }
}


/* =========================
   BADGES
========================= */

function createSeverityBadge(
    severity
) {

    const labels = {
        low: "Baja",
        medium: "Media",
        high: "Alta",
        critical: "Crítica"
    };


    if (!labels[severity]) {
        return "-";
    }


    return `
        <span
            class="badge severity-${severity}"
        >
            ${labels[severity]}
        </span>
    `;
}


function createStatusBadge(
    status,
    source
) {

    const labels = {
        pending: "Pendiente",
        reviewed: "Revisada",
        resolved: "Resuelta"
    };


    if (!labels[status]) {
        return "-";
    }


    return `
        <span
            class="badge alert-status-${status}"
        >
            ${labels[status]}${status !== "pending" && SOURCE_NAMES[source] ? ` · ${SOURCE_NAMES[source]}` : ""}
        </span>
    `;
}


/* =========================
   UTILIDADES
========================= */

function formatDate(
    timestamp
) {

    if (!timestamp) {
        return "-";
    }


    return toUtcDate(timestamp).toLocaleString(
        "es-PE",
        {
            year: "numeric",
            month: "2-digit",
            day: "2-digit",
            hour: "2-digit",
            minute: "2-digit"
        }
    );
}


function formatEvidenceKey(
    key
) {

    return key
        .replaceAll("_", " ")
        .replace(
            /\b\w/g,
            char => char.toUpperCase()
        );
}


function escapeHtml(
    value
) {

    if (
        value === null ||
        value === undefined
    ) {

        return "";
    }


    const div =
        document.createElement(
            "div"
        );


    div.textContent =
        String(value);


    return div.innerHTML;
}


/* =========================
   EVENTOS UI
========================= */

document.getElementById(
    "applyFilters"
).addEventListener(
    "click",
    () => {
        alertsPage = 1;
        loadAlerts();
    }
);


document.getElementById(
    "refreshAlerts"
).addEventListener(
    "click",
    loadAlerts
);


document.getElementById(
    "clearFilters"
).addEventListener(
    "click",
    async () => {

        document.getElementById(
            "filterUser"
        ).value = "";

        document.getElementById(
            "filterSeverity"
        ).value = "";

        document.getElementById(
            "filterStatus"
        ).value = "";

        document.getElementById(
            "filterOperation"
        ).value = "";

        document.getElementById(
            "filterDatabase"
        ).value = "";


        alertsPage = 1;
        await loadAlerts();
    }
);


document.getElementById(
    "closeModal"
).addEventListener(
    "click",
    () => {

        document.getElementById(
            "alertModal"
        ).classList.remove(
            "show"
        );
    }
);


document.querySelectorAll(
    ".status-button"
).forEach(
    button => {

        button.addEventListener(
            "click",
            () => {

                showStatusForm(
                    button.dataset.status
                );
            }
        );
    }
);


document.getElementById(
    "alertModal"
).addEventListener(
    "click",
    event => {

        if (
            event.target.id ===
            "alertModal"
        ) {

            event.currentTarget
                .classList.remove(
                    "show"
                );
        }
    }
);

document.getElementById("statusJustification").addEventListener("input", updateStatusCounter);

document.getElementById("statusCancel").addEventListener("click", hideStatusForm);

document.getElementById("statusForm").addEventListener("submit", event => {
    event.preventDefault();
    const justification = document.getElementById("statusJustification").value.trim();
    if (!pendingStatus || justification.length < 5) return;
    updateAlertStatus(pendingStatus, justification);
});


fillDatabaseFilter(
    document.getElementById(
        "filterDatabase"
    )
);
