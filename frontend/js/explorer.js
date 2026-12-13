/* Página: Explorador de datos (MongoDB Atlas).
   - Árbol del clúster, documentos, índices e historial.
   - Consola con sintaxis de mongosh (POST /explorer/run).
   - Panel "Lo que vio el detector" con el recorrido de cada escritura. */

const state = {
    status: null,
    tree: [],
    database: null,
    collection: null,
    view: "table",
    lastResult: null,
    pendingCommand: null,
    docsSkip: 0,
    docsLimit: 20,
    docsTotal: 0,
    feedSince: null,
    feedUntil: 0,
    feedTimer: null,
    alertsSeen: new Set(),
    monitorBase: null,
};

const $ = (id) => document.getElementById(id);

function escapeHtml(value) {
    return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

function formatTime(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "—";
    return date.toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function formatNumber(value) {
    return value === null || value === undefined ? "—" : Number(value).toLocaleString("es-PE");
}

async function readJson(response) {
    return response.json().catch(() => ({}));
}

function errorText(data, fallback) {
    if (typeof data.detail === "string") return data.detail;
    if (data.detail && typeof data.detail.message === "string") return data.detail.message;
    if (Array.isArray(data.detail)) return "La solicitud no es válida.";
    return fallback;
}

/* ---------- Valores de MongoDB en pantalla ---------- */

function cell(value) {
    if (value && typeof value === "object" && !Array.isArray(value)) {
        if ("$oid" in value) return value.$oid;
        if ("$date" in value) {
            const date = new Date(value.$date);
            return Number.isNaN(date.getTime()) ? value.$date : date.toLocaleString("es-PE");
        }
        return JSON.stringify(value);
    }
    if (Array.isArray(value)) return JSON.stringify(value);
    if (value === null || value === undefined) return "";
    return String(value);
}

function shortId(value) {
    const text = cell(value);
    return text.length === 24 ? `${text.slice(0, 6)}…${text.slice(-4)}` : text;
}

function renderTable(rows, options = {}) {
    if (!Array.isArray(rows) || !rows.length) {
        return '<p class="ex-muted ex-pad">Sin documentos.</p>';
    }
    if (!rows.every((row) => row && typeof row === "object" && !Array.isArray(row))) {
        return `<pre class="ex-json">${escapeHtml(JSON.stringify(rows, null, 2))}</pre>`;
    }
    const keys = [];
    rows.forEach((row) => Object.keys(row).forEach((key) => {
        if (!keys.includes(key) && keys.length < 8) keys.push(key);
    }));
    const head = keys.map((key) => `<th>${escapeHtml(key)}</th>`).join("") + (options.actions ? "<th></th>" : "");
    const body = rows.map((row, index) => {
        const cells = keys.map((key) => {
            const text = key === "_id" ? shortId(row[key]) : cell(row[key]);
            const full = cell(row[key]);
            return `<td title="${escapeHtml(full)}">${escapeHtml(text.length > 60 ? text.slice(0, 57) + "…" : text)}</td>`;
        }).join("");
        const actions = options.actions
            ? `<td class="ex-row-actions"><button type="button" data-edit="${index}">Editar</button><button type="button" data-delete="${index}">Borrar</button></td>`
            : "";
        return `<tr>${cells}${actions}</tr>`;
    }).join("");
    return `<div class="ex-table-wrap"><table class="ex-table"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

/* ---------- Estado de la conexión ---------- */

const ROLE_NAMES = { admin: "Administrador", analyst: "Analista" };

function canWrite() {
    return Boolean(state.status && state.status.can_write && state.database === state.status.active_database);
}

async function loadStatus() {
    try {
        const response = await apiFetch("/explorer/status");
        const data = await readJson(response);
        if (!response.ok) throw new Error(errorText(data, "No se pudo consultar el estado."));
        state.status = data;
    } catch (error) {
        state.status = null;
        $("exDot").className = "ex-dot ex-dot-off";
        $("exConnText").textContent = error.message;
        return;
    }
    const s = state.status;
    $("exDot").className = "ex-dot " + (s.connected ? "" : "ex-dot-off");
    $("exConnText").innerHTML = s.connected
        ? "Conectado a <b>MongoDB Atlas</b>"
        : "Sin conexión con MongoDB Atlas";
    $("exCluster").textContent = s.cluster;
    $("exActiveDb").textContent = s.active_database;
    $("exRole").textContent = ROLE_NAMES[s.role] || s.role;
    $("exPing").textContent = s.ping_ms !== null && s.ping_ms !== undefined ? `ping ${s.ping_ms} ms` : "";
    const permission = $("exPermission");
    if (s.can_write) {
        permission.textContent = "Lectura y escritura";
        permission.className = "ex-pill ex-pill-write";
    } else if (!s.write_configured) {
        permission.textContent = "Solo lectura · escritura no configurada";
        permission.className = "ex-pill ex-pill-read";
    } else {
        permission.textContent = "Solo lectura · tu rol";
        permission.className = "ex-pill ex-pill-read";
    }
    updateWriteControls();
}

function updateWriteControls() {
    const writable = canWrite();
    document.querySelectorAll(".ex-write-only").forEach((el) => { el.hidden = !writable; });
    $("exRunHint").textContent = writable
        ? `Ctrl + Enter para ejecutar · se ejecuta como ${state.status.role === "admin" ? "administrador" : "analista"} y queda en la bitácora`
        : "Ctrl + Enter para ejecutar · aquí solo puedes consultar";
}

/* ---------- Árbol del clúster ---------- */

async function loadTree() {
    try {
        const response = await apiFetch("/explorer/tree");
        const data = await readJson(response);
        if (!response.ok) throw new Error(errorText(data, "No se pudo leer el clúster."));
        state.tree = data.databases || [];
    } catch (error) {
        $("exTree").innerHTML = `<p class="ex-error">${escapeHtml(error.message)}</p>`;
        return;
    }
    if (!state.database && state.tree.length) {
        const first = state.tree[0];
        state.database = first.name;
        state.collection = first.collections.length ? first.collections[0].name : null;
        updateTarget();
    }
    renderTree();
}

const LOCK = '<svg viewBox="0 0 16 16" class="ex-ic" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="3" y="7" width="10" height="7" rx="1.5"/><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2"/></svg>';
const DB = '<svg viewBox="0 0 16 16" class="ex-ic" fill="none" stroke="currentColor" stroke-width="1.6"><ellipse cx="8" cy="4" rx="5.5" ry="2"/><path d="M2.5 4v8c0 1.1 2.5 2 5.5 2s5.5-.9 5.5-2V4"/></svg>';

function renderTree() {
    const roleText = { cliente: "base del cliente", detector: "base del detector", otra: "otra base" };
    $("exTree").innerHTML = state.tree.map((db) => {
        const badge = db.writable
            ? '<span class="ex-pill ex-pill-write">escritura</span>'
            : '<span class="ex-pill ex-pill-read" title="Solo lectura">lectura</span>';
        const collections = db.accessible
            ? db.collections.map((coll) => {
                const active = db.name === state.database && coll.name === state.collection ? " active" : "";
                return `<button type="button" class="ex-node ex-coll${active}" data-db="${escapeHtml(db.name)}" data-coll="${escapeHtml(coll.name)}">
                    <span>${escapeHtml(coll.name)}</span><small>${formatNumber(coll.count)}</small></button>`;
            }).join("") || '<p class="ex-muted ex-node-empty">Sin colecciones</p>'
            : '<p class="ex-muted ex-node-empty">Sin permiso para leer esta base</p>';
        return `<div class="ex-db ${db.writable ? "ex-db-write" : ""}">
            <div class="ex-node ex-db-name" title="${escapeHtml(roleText[db.role] || "")}">${db.writable ? DB : LOCK}<b>${escapeHtml(db.name)}</b>${badge}</div>
            ${collections}
        </div>`;
    }).join("");
}

function updateTarget() {
    $("exTarget").textContent = state.database
        ? `${state.database}${state.collection ? "." + state.collection : ""}`
        : "—";
    updateWriteControls();
    if (!$("exCommand").value.trim() && state.collection) {
        setCommand(`db.${state.collection}.find({})`);
    }
}

$("exTree").addEventListener("click", (event) => {
    const node = event.target.closest(".ex-coll");
    if (!node) return;
    state.database = node.dataset.db;
    state.collection = node.dataset.coll;
    state.docsSkip = 0;
    renderTree();
    updateTarget();
    const tab = document.querySelector(".ex-tab.active").dataset.tab;
    if (tab === "documents") loadDocuments();
    if (tab === "indexes") loadIndexes();
});

$("exRefreshTree").addEventListener("click", loadTree);

/* ---------- Pestañas ---------- */

document.querySelectorAll(".ex-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
        document.querySelectorAll(".ex-tab").forEach((t) => t.classList.toggle("active", t === tab));
        document.querySelectorAll(".ex-panel").forEach((panel) => {
            panel.hidden = panel.dataset.panel !== tab.dataset.tab;
        });
        if (tab.dataset.tab === "documents") loadDocuments();
        if (tab.dataset.tab === "indexes") loadIndexes();
        if (tab.dataset.tab === "history") renderHistory();
    });
});

/* ---------- Consola ---------- */

const editor = $("exCommand");

function setCommand(text) {
    editor.value = text;
    syncLines();
    editor.focus();
}

function syncLines() {
    const count = editor.value.split("\n").length;
    $("exLines").textContent = Array.from({ length: Math.max(count, 3) }, (_, i) => i + 1).join("\n");
    $("exLines").scrollTop = editor.scrollTop;
}

editor.addEventListener("input", syncLines);
editor.addEventListener("scroll", () => { $("exLines").scrollTop = editor.scrollTop; });
editor.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        runCommand(false);
    }
    if (event.key === "Tab") {
        event.preventDefault();
        const start = editor.selectionStart;
        editor.setRangeText("  ", start, editor.selectionEnd, "end");
        syncLines();
    }
});

function snippets(name) {
    const c = state.collection || "coleccion";
    return {
        find: `db.${c}.find({}).sort({ _id: -1 }).limit(10)`,
        count: `db.${c}.countDocuments({})`,
        insertMany: `db.${c}.insertMany([\n  { "nombre": "Ejemplo 1", "demo": true },\n  { "nombre": "Ejemplo 2", "demo": true }\n])`,
        updateMany: `db.${c}.updateMany({ "demo": true }, { $set: { "revisado": true } })`,
        deleteMany: `db.${c}.deleteMany({ "demo": true })`,
        aggregate: `db.${c}.aggregate([\n  { $group: { _id: "$user_id", total: { $sum: 1 } } },\n  { $sort: { total: -1 } }\n])`,
        demoGenerate: `// Atajo del sistema: crea documentos de prueba con demo: true\ndb.${c}.generarDemo(1000)`,
        demoDelete: `// Borrado masivo: el detector lo marcará como alerta\ndb.${c}.deleteMany({ "demo": true })`,
    }[name];
}

$("exSnippets").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-snippet]");
    if (!button) return;
    setCommand(snippets(button.dataset.snippet));
});

function hideMessages() {
    $("exError").hidden = true;
    $("exConfirm").hidden = true;
}

function showError(message) {
    $("exError").textContent = message;
    $("exError").hidden = false;
}

async function runCommand(confirm) {
    const command = editor.value.trim();
    if (!command) return;
    hideMessages();
    const button = $("exRun");
    button.disabled = true;
    button.textContent = "Ejecutando…";
    try {
        const response = await apiFetch("/explorer/run", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ database: state.database, command, confirm }),
        });
        const data = await readJson(response);
        if (response.status === 409 && data.detail && data.detail.code === "confirm_required") {
            state.pendingCommand = command;
            $("exConfirmText").textContent = data.detail.message;
            $("exConfirm").hidden = false;
            return;
        }
        if (!response.ok) throw new Error(errorText(data, "No se pudo ejecutar el comando."));
        saveHistory(command);
        showResult(data);
        if (data.write) {
            startFeed(data.started_at);
            loadTree();
            if (!$("exDocs").closest(".ex-panel").hidden) loadDocuments();
        }
    } catch (error) {
        showError(error.message);
    } finally {
        button.disabled = false;
        button.textContent = "Ejecutar";
    }
}

$("exRun").addEventListener("click", () => runCommand(false));
$("exConfirmGo").addEventListener("click", () => {
    if (state.pendingCommand && state.pendingCommand === editor.value.trim()) runCommand(true);
    else $("exConfirm").hidden = true;
});
$("exConfirmCancel").addEventListener("click", () => {
    state.pendingCommand = null;
    $("exConfirm").hidden = true;
});

function showResult(data) {
    state.lastResult = data;
    $("exSummary").textContent = `✓ ${data.method}() · ${data.summary} · ${data.took_ms} ms${data.masked ? " · campos sensibles ocultos" : ""}`;
    $("exResult").hidden = false;
    renderResult();
}

function renderResult() {
    const data = state.lastResult;
    if (!data) return;
    const result = data.result;
    const body = $("exResultBody");
    if (state.view === "json" || !Array.isArray(result) || !result.length || typeof result[0] !== "object") {
        if (state.view === "table" && result !== null && typeof result !== "object") {
            body.innerHTML = `<p class="ex-big-value">${escapeHtml(formatNumber(result))}</p>`;
            return;
        }
        body.innerHTML = `<pre class="ex-json">${escapeHtml(JSON.stringify(result, null, 2))}</pre>`;
        return;
    }
    body.innerHTML = renderTable(result);
}

document.querySelectorAll(".ex-seg button").forEach((button) => {
    button.addEventListener("click", () => {
        state.view = button.dataset.view;
        document.querySelectorAll(".ex-seg button").forEach((b) => b.classList.toggle("active", b === button));
        renderResult();
    });
});

/* ---------- Historial (por navegador) ---------- */

function historyKey() {
    return "explorer_history_" + (localStorage.getItem("user_role") || "yo");
}

function readHistory() {
    try {
        return JSON.parse(localStorage.getItem(historyKey()) || "[]");
    } catch {
        return [];
    }
}

function saveHistory(command) {
    try {
        const items = readHistory().filter((item) => item.command !== command);
        items.unshift({ command, at: new Date().toISOString(), target: $("exTarget").textContent });
        localStorage.setItem(historyKey(), JSON.stringify(items.slice(0, 25)));
    } catch {
        /* sin almacenamiento disponible: el historial no se guarda */
    }
}

function renderHistory() {
    const items = readHistory();
    $("exHistory").innerHTML = items.length
        ? items.map((item, index) => `<li><button type="button" data-history="${index}">
            <code>${escapeHtml(item.command.length > 140 ? item.command.slice(0, 137) + "…" : item.command)}</code>
            <small>${escapeHtml(item.target || "")} · ${escapeHtml(formatTime(item.at))}</small></button></li>`).join("")
        : '<li class="ex-muted">Todavía no ejecutaste comandos.</li>';
}

$("exHistory").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-history]");
    if (!button) return;
    const item = readHistory()[Number(button.dataset.history)];
    if (!item) return;
    document.querySelector('.ex-tab[data-tab="console"]').click();
    setCommand(item.command);
});

/* ---------- Documentos ---------- */

let docsCache = [];

async function loadDocuments() {
    $("exDocsError").hidden = true;
    if (!state.database || !state.collection) {
        $("exDocs").innerHTML = '<p class="ex-muted ex-pad">Elige una colección en el árbol.</p>';
        return;
    }
    const params = new URLSearchParams({
        database: state.database,
        collection: state.collection,
        filter: $("exFilter").value.trim(),
        skip: String(state.docsSkip),
        limit: String(state.docsLimit),
    });
    try {
        const response = await apiFetch(`/explorer/documents?${params}`);
        const data = await readJson(response);
        if (!response.ok) throw new Error(errorText(data, "No se pudieron leer los documentos."));
        docsCache = data.documents || [];
        state.docsTotal = data.total || 0;
        $("exDocs").innerHTML = renderTable(docsCache, { actions: canWrite() && !data.masked });
        const from = state.docsTotal ? state.docsSkip + 1 : 0;
        const to = Math.min(state.docsSkip + state.docsLimit, state.docsTotal);
        $("exDocsInfo").textContent = `Mostrando ${formatNumber(from)}–${formatNumber(to)} de ${formatNumber(state.docsTotal)}${data.masked ? " · campos sensibles ocultos" : ""}`;
        $("exPrev").disabled = state.docsSkip === 0;
        $("exNext").disabled = to >= state.docsTotal;
    } catch (error) {
        $("exDocsError").textContent = error.message;
        $("exDocsError").hidden = false;
    }
}

$("exFind").addEventListener("click", () => { state.docsSkip = 0; loadDocuments(); });
$("exFilter").addEventListener("keydown", (event) => {
    if (event.key === "Enter") { state.docsSkip = 0; loadDocuments(); }
});
$("exPrev").addEventListener("click", () => { state.docsSkip = Math.max(0, state.docsSkip - state.docsLimit); loadDocuments(); });
$("exNext").addEventListener("click", () => { state.docsSkip += state.docsLimit; loadDocuments(); });

async function runQuiet(command, confirm = false) {
    const response = await apiFetch("/explorer/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ database: state.database, command, confirm }),
    });
    const data = await readJson(response);
    if (!response.ok) throw new Error(errorText(data, "MongoDB rechazó la operación."));
    saveHistory(command);
    if (data.write) {
        startFeed(data.started_at);
        loadTree();
    }
    return data;
}

$("exDocs").addEventListener("click", async (event) => {
    const editButton = event.target.closest("button[data-edit]");
    const deleteButton = event.target.closest("button[data-delete]");
    if (editButton) openEditor(docsCache[Number(editButton.dataset.edit)]);
    if (deleteButton) {
        const doc = docsCache[Number(deleteButton.dataset.delete)];
        const id = doc && doc._id && doc._id.$oid;
        if (!id) {
            $("exDocsError").textContent = "Solo se pueden borrar desde aquí documentos con _id de tipo ObjectId.";
            $("exDocsError").hidden = false;
            return;
        }
        if (!window.confirm(`¿Borrar el documento ${id} de ${state.database}.${state.collection} en Atlas?`)) return;
        try {
            await runQuiet(`db.${state.collection}.deleteOne({ _id: ObjectId("${id}") })`);
            loadDocuments();
        } catch (error) {
            $("exDocsError").textContent = error.message;
            $("exDocsError").hidden = false;
        }
    }
});

/* Editar o insertar un documento */

let editing = null;

function openEditor(doc) {
    editing = doc || null;
    const copy = doc ? { ...doc } : { nombre: "Nuevo documento", demo: true };
    delete copy._id;
    $("exEditTitle").textContent = doc ? "Editar documento" : "Insertar documento";
    $("exEditSub").textContent = `${state.database}.${state.collection}${doc && doc._id ? " · _id " + cell(doc._id) : ""}`;
    $("exEditText").value = JSON.stringify(copy, null, 2);
    $("exEditError").hidden = true;
    $("exEditModal").classList.add("show");
    $("exEditText").focus();
}

function closeEditor() {
    editing = null;
    $("exEditModal").classList.remove("show");
}

$("exInsertOne").addEventListener("click", () => openEditor(null));
$("exEditClose").addEventListener("click", closeEditor);
$("exEditCancel").addEventListener("click", closeEditor);
$("exEditModal").addEventListener("click", (event) => { if (event.target.id === "exEditModal") closeEditor(); });

$("exEditSave").addEventListener("click", async () => {
    const text = $("exEditText").value.trim();
    try {
        JSON.parse(text);
    } catch {
        $("exEditError").textContent = "El documento no es JSON válido.";
        $("exEditError").hidden = false;
        return;
    }
    const id = editing && editing._id && editing._id.$oid;
    if (editing && !id) {
        $("exEditError").textContent = "Solo se pueden editar desde aquí documentos con _id de tipo ObjectId.";
        $("exEditError").hidden = false;
        return;
    }
    const command = editing
        ? `db.${state.collection}.replaceOne({ _id: ObjectId("${id}") }, ${text})`
        : `db.${state.collection}.insertOne(${text})`;
    try {
        await runQuiet(command);
        closeEditor();
        loadDocuments();
    } catch (error) {
        $("exEditError").textContent = error.message;
        $("exEditError").hidden = false;
    }
});

/* ---------- Índices ---------- */

async function loadIndexes() {
    if (!state.database || !state.collection) {
        $("exIndexes").innerHTML = '<p class="ex-muted ex-pad">Elige una colección en el árbol.</p>';
        return;
    }
    const params = new URLSearchParams({ database: state.database, collection: state.collection });
    try {
        const response = await apiFetch(`/explorer/indexes?${params}`);
        const data = await readJson(response);
        if (!response.ok) throw new Error(errorText(data, "No se pudieron leer los índices."));
        const rows = (data.indexes || []).map((index) => ({
            nombre: index.name,
            campos: Object.entries(index.key || {}).map(([k, v]) => `${k}: ${v}`).join(", "),
            único: index.unique ? "sí" : "",
            ttl: index.expireAfterSeconds !== undefined ? `${Math.round(index.expireAfterSeconds / 86400)} días` : "",
            parcial: index.partialFilterExpression ? JSON.stringify(index.partialFilterExpression) : "",
        }));
        $("exIndexes").innerHTML = renderTable(rows);
    } catch (error) {
        $("exIndexes").innerHTML = `<p class="ex-error">${escapeHtml(error.message)}</p>`;
    }
}

/* ---------- Lo que vio el detector ---------- */

const SEVERITY = { low: "Baja", medium: "Media", high: "Alta", critical: "Crítica" };

async function loadMonitor() {
    try {
        const response = await apiFetch("/monitor/status");
        const data = await readJson(response);
        if (!response.ok) return null;
        $("exChanges").textContent = formatNumber(data.changes_seen);
        $("exBatches").textContent = formatNumber(data.batches_sent);
        $("exMonitorNote").textContent = data.enabled === false
            ? "El agente de monitoreo está desactivado en el servidor: los cambios no se analizarán."
            : data.connected ? `El agente vigila ${data.database} en tiempo real.` : "El agente se está reconectando con Atlas…";
        return data;
    } catch {
        return null;
    }
}

function startFeed(startedAt) {
    const start = new Date(startedAt || Date.now());
    state.feedSince = new Date(start.getTime() - 5000).toISOString();
    state.feedUntil = Date.now() + 90000;
    state.monitorBase = null;
    $("exLiveHint").textContent = "Siguiendo la operación en vivo…";
    $("exPipeline").innerHTML = step("pending", "1", "Esperando el Change Stream…", "El agente agrupa los cambios en lotes (2 s sin cambios o 10 s)");
    if (state.feedTimer) clearInterval(state.feedTimer);
    pollFeed();
    state.feedTimer = setInterval(pollFeed, 3000);
}

function step(kind, badge, title, detail, extra = "") {
    return `<div class="ex-step ex-step-${kind}"><span class="ex-badge">${escapeHtml(badge)}</span>
        <div><p>${title}</p>${detail ? `<small>${escapeHtml(detail)}</small>` : ""}${extra}</div></div>`;
}

async function pollFeed() {
    if (Date.now() > state.feedUntil) {
        clearInterval(state.feedTimer);
        state.feedTimer = null;
        $("exLiveHint").textContent = "Seguimiento terminado. Ejecuta otra escritura para volver a empezar.";
        return;
    }
    const monitor = await loadMonitor();
    if (monitor && state.monitorBase === null) state.monitorBase = monitor.changes_seen || 0;
    let feed;
    try {
        const response = await apiFetch(`/explorer/feed?since=${encodeURIComponent(state.feedSince)}`);
        feed = await readJson(response);
        if (!response.ok) return;
    } catch {
        return;
    }
    const events = feed.events || [];
    const alerts = feed.alerts || [];
    const parts = [];
    const seen = monitor ? Math.max(0, (monitor.changes_seen || 0) - (state.monitorBase || 0)) : 0;

    if (!events.length) {
        parts.push(step("pending", "1", seen ? `Change Stream recibió ${formatNumber(seen)} cambio(s)` : "Esperando el Change Stream…",
            "Agrupando en un lote antes de enviarlo al motor"));
    } else {
        const total = events.reduce((sum, e) => sum + (e.records_affected || 0), 0);
        parts.push(step("done", "1", `Change Stream recibió ${formatNumber(total)} cambio(s)`, `${events[0].collection || ""} · ${formatTime(events[events.length - 1].timestamp && events[events.length - 1].timestamp.$date)}`));
        events.slice(0, 3).forEach((e) => {
            parts.push(step("done", "2", `Lote: ${escapeHtml(e.operation)} de ${formatNumber(e.records_affected)} registro(s)`,
                `${e.event_id} · usuario ${e.user_id}`));
        });
        const anomalous = events.find((e) => e.is_anomalous);
        parts.push(step(anomalous ? "alert" : "done", "3",
            anomalous ? `Reglas evaluadas: ${anomalous.anomaly_score} puntos` : "Reglas evaluadas: operación normal",
            anomalous ? `Severidad ${SEVERITY[anomalous.severity] || anomalous.severity}` : "Ninguna regla se activó"));
    }

    alerts.forEach((alert) => {
        state.alertsSeen.add(alert.alert_id);
        const reasons = (alert.reasons || []).slice(0, 2).map((r) => escapeHtml(r)).join("<br>");
        parts.push(step("alert", "!", `<b>Alerta ${escapeHtml(SEVERITY[alert.severity] || alert.severity)} · ${escapeHtml(alert.score)} pts</b>`, "",
            `<div class="ex-alert"><span class="ex-sev ex-sev-${escapeHtml(alert.severity)}">${escapeHtml((SEVERITY[alert.severity] || alert.severity || "").toUpperCase())}</span>
             <span class="ex-mono">${escapeHtml(alert.alert_id)}</span><br>${reasons}<br>Usuario: <b>${escapeHtml(alert.user_id)}</b>${alert.occurrence_count > 1 ? ` · ${alert.occurrence_count} repeticiones` : ""}<br>
             <a href="/alerts-page">Abrir en Alertas →</a></div>`));
        parts.push(step("done", "✓", "Avisos al equipo", alert.severity === "high" || alert.severity === "critical"
            ? "Discord y GitHub Issue" : "Discord"));
    });
    $("exAlertsCount").textContent = formatNumber(state.alertsSeen.size);
    $("exPipeline").innerHTML = parts.join("");
}

/* ---------- Inicio ---------- */

(async function init() {
    syncLines();
    await loadStatus();
    await loadTree();
    loadMonitor();
    setInterval(loadStatus, 30000);
})();
