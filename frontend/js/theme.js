/* =====================================================
   Mejoras visuales del tema (no cambian la logica).
   - Graficos con barras redondeadas y degradados.
   - Iconos en las tarjetas de metricas.
   - Conteo animado de los numeros.
   - Indicador real de "Monitoreo en vivo" (GET /monitor/status).
   - Reloj en la barra superior.
   ===================================================== */
(function () {
    "use strict";

    /* ---------- Graficos (Chart.js) ---------- */
    function withAlpha(color, alpha) {
        const ctx = document.createElement("canvas").getContext("2d");
        ctx.fillStyle = color;
        const c = ctx.fillStyle;
        if (c.startsWith("#")) {
            const n = parseInt(c.slice(1), 16);
            return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
        }
        return c.replace(/rgba?\(([^)]+)\)/, (_, v) => {
            const p = v.split(",").slice(0, 3).join(",");
            return `rgba(${p}, ${alpha})`;
        });
    }

    if (window.Chart && window.Chart.defaults) {
        const d = window.Chart.defaults;
        d.color = "#8b98b4";
        d.borderColor = "rgba(148, 163, 184, 0.08)";
        d.font.family = "Inter, system-ui, sans-serif";
        if (d.plugins && d.plugins.legend) {
            d.plugins.legend.labels.usePointStyle = true;
            d.plugins.legend.labels.boxWidth = 8;
        }
        if (d.plugins && d.plugins.tooltip) {
            Object.assign(d.plugins.tooltip, {
                backgroundColor: "rgba(10, 15, 28, 0.95)",
                borderColor: "rgba(45, 212, 191, 0.35)",
                borderWidth: 1,
                padding: 12,
                cornerRadius: 10,
                titleColor: "#ffffff",
                bodyColor: "#cbd5e1",
            });
        }
        if (d.elements && d.elements.bar) {
            d.elements.bar.borderRadius = 8;
            d.elements.bar.borderSkipped = false;
        }
        if (d.elements && d.elements.line) {
            d.elements.line.tension = 0.4;
            d.elements.line.borderWidth = 3;
        }
        if (d.elements && d.elements.point) {
            d.elements.point.radius = 3;
            d.elements.point.hoverRadius = 6;
        }
        if (d.datasets && d.datasets.bar) d.datasets.bar.maxBarThickness = 46;

        if (typeof window.Chart.register === "function") window.Chart.register({
            id: "themeGradients",
            beforeDatasetsDraw(chart) {
                const area = chart.chartArea;
                if (!area) return;
                chart.data.datasets.forEach((ds, i) => {
                    const meta = chart.getDatasetMeta(i);
                    if (meta.type !== "bar" && meta.type !== "line") return;
                    if (!ds._themeBase) ds._themeBase = ds.backgroundColor;
                    const base = ds._themeBase;
                    const make = (col) => {
                        if (typeof col !== "string") return col;
                        const g = chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
                        g.addColorStop(0, withAlpha(col, 0.95));
                        g.addColorStop(1, withAlpha(col, meta.type === "line" ? 0.02 : 0.35));
                        return g;
                    };
                    meta.data.forEach((el, j) => {
                        const col = Array.isArray(base) ? base[j % base.length] : base;
                        if (el.options && typeof col === "string") el.options.backgroundColor = make(col);
                    });
                });
            },
        });
    }

    /* ---------- Iconos de las tarjetas ---------- */
    const ICONS = {
        evento: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
        crit: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
        alerta: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
        pend: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
        ok: '<path d="M20 6 9 17l-5-5"/>',
        user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
        bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
        git: '<circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><circle cx="18" cy="9" r="2.5"/><path d="M6 8.5v7M18 11.5c0 4-6 3-10 5.5"/>',
        skip: '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
        lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
        speed: '<path d="M12 14l4-4"/><path d="M3.3 19a10 10 0 1 1 17.4 0"/>',
        layers: '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>',
        data: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    };
    function iconFor(text) {
        const t = text.toLowerCase();
        if (t.includes("discord") || t.includes("aviso")) return "bell";
        if (t.includes("github") || t.includes("issue")) return "git";
        if (t.includes("omitid")) return "skip";
        if (t.includes("fallid") || t.includes("error")) return "crit";
        if (t.includes("sesi") || t.includes("rol de")) return "lock";
        if (t.includes("latencia")) return "speed";
        if (t.includes("tasa")) return "data";
        if (t.includes("lote") || t.includes("coleccion") || t.includes("colección")) return "layers";
        if (t.includes("cambio") || t.includes("solicitud")) return "evento";
        if (t.includes("crít") || t.includes("crit")) return "crit";
        if (t.includes("pend")) return "pend";
        if (t.includes("resuel") || t.includes("revis") || t.includes("activo")) return "ok";
        if (t.includes("usuario")) return "user";
        if (t.includes("alerta") || t.includes("anóm") || t.includes("anom")) return "alerta";
        if (t.includes("evento") || t.includes("operac")) return "evento";
        return "data";
    }
    function decorateCards() {
        document.querySelectorAll(".metric-card").forEach((card) => {
            if (card.querySelector(".mc-icon")) return;
            const label = card.querySelector("span");
            const key = iconFor(label ? label.textContent : "");
            const ic = document.createElement("div");
            ic.className = "mc-icon mc-" + key;
            ic.setAttribute("aria-hidden", "true");
            ic.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[key]}</svg>`;
            card.appendChild(ic);
            card.classList.add("mc-tone-" + key);
        });
    }

    /* ---------- Conteo animado ---------- */
    // Anima el numero cuando la pagina lo actualiza. Los valores que escribe
    // la propia animacion se ignoran para no reiniciarla.
    function animateNumber(el) {
        const text = String(el.textContent).trim();
        if (text === el._themeWritten) return;
        const target = parseInt(text.replace(/[^\d]/g, ""), 10);
        if (!Number.isFinite(target) || target === 0) return;
        if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
        const token = (el._themeToken || 0) + 1;
        el._themeToken = token;
        const start = performance.now();
        const dur = 900;
        const write = (v) => { el._themeWritten = v; el.textContent = v; };
        const step = (now) => {
            if (el._themeToken !== token) return;
            const p = Math.min(1, (now - start) / dur);
            const eased = 1 - Math.pow(1 - p, 3);
            write(p < 1 ? Math.round(target * eased).toLocaleString("es-PE") : text);
            if (p < 1) requestAnimationFrame(step);
        };
        requestAnimationFrame(step);
    }
    function watchNumbers() {
        document.querySelectorAll(".metric-card strong").forEach((el) => {
            animateNumber(el);
            new MutationObserver(() => animateNumber(el))
                .observe(el, { childList: true, characterData: true, subtree: true });
        });
    }

    /* ---------- Barra superior: reloj y monitoreo en vivo ---------- */
    function addTopbarWidgets() {
        const topbar = document.querySelector(".topbar");
        const userBox = document.querySelector(".user-box");
        if (!topbar || !userBox || topbar.querySelector(".topbar-tools")) return;

        const tools = document.createElement("div");
        tools.className = "topbar-tools";

        const live = document.createElement("div");
        live.className = "live-pill is-off";
        live.title = "Estado del agente de monitoreo en vivo";
        live.innerHTML = '<span class="live-dot"></span><span class="live-text">Monitoreo en vivo</span>';

        const clock = document.createElement("div");
        clock.className = "clock-pill";
        const tick = () => {
            clock.textContent = new Date().toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit" });
        };
        tick();
        setInterval(tick, 30000);

        userBox.parentNode.insertBefore(tools, userBox);
        tools.appendChild(live);
        tools.appendChild(clock);
        tools.appendChild(userBox);

        const token = localStorage.getItem("access_token");
        if (!token) return;
        fetch("/monitor/status", { headers: { Authorization: `Bearer ${token}`, Accept: "application/json" } })
            .then((r) => (r.ok ? r.json() : null))
            .then((s) => {
                if (!s) return;
                const text = live.querySelector(".live-text");
                if (s.enabled && s.connected) {
                    live.className = "live-pill is-on";
                    text.textContent = `En vivo · ${s.database}`;
                } else if (s.enabled) {
                    live.className = "live-pill is-warn";
                    text.textContent = "Reconectando…";
                } else {
                    text.textContent = "Monitoreo inactivo";
                }
            })
            .catch(() => {});
    }

    /* ---------- Icono de la pestana ---------- */
    function addFavicon() {
        if (document.querySelector('link[rel="icon"]')) return;
        const link = document.createElement("link");
        link.rel = "icon";
        link.type = "image/svg+xml";
        link.href = "/static/img/logo.svg";
        document.head.appendChild(link);
    }

    /* ---------- Menu lateral agrupado (igual en todas las paginas) ---------- */
    const DOCS_URL = "https://juancalderon1218.github.io/Proyecto-Base-de-datos-2/";
    const NAV_GROUPS = [
        { title: "Monitoreo", items: [
            ["/dashboard", "Dashboard"],
            ["/monitor-page", "Monitoreo en vivo"],
            ["/explorer-page", "Explorador de datos"],
            ["/events-page", "Eventos"],
            ["/alerts-page", "Alertas"],
        ] },
        { title: "Análisis", items: [
            ["/statistics-page", "Estadísticas"],
            ["/activity-analysis", "Análisis de actividad"],
            ["/rules-page", "Reglas de detección"],
        ] },
        { title: "Integraciones", items: [
            ["/integrations-page", "Discord y GitHub"],
            ["https://marketplace.visualstudio.com/items?itemName=calderonmango.nosql-anomaly-monitor", "Extensión VS Code", false, true],
        ] },
        { title: "Administración", admin: true, items: [
            ["/users-page", "Usuarios", true],
            ["/usage-page", "Utilización", true],
            ["/activity-page", "Bitácora", true],
        ] },
        { title: "Ayuda", items: [
            [DOCS_URL, "Documentación", false, true],
        ] },
    ];

    // El menu se muestra completo desde el primer instante: recuerda el rol
    // del usuario y lo confirma con /auth/me en todas las paginas.
    function setAdminVisible(isAdmin) {
        document.querySelectorAll(".admin-nav-item").forEach((el) => {
            el.style.display = isAdmin ? "block" : "none";
        });
    }

    function syncRole() {
        const token = localStorage.getItem("access_token");
        if (!token) return;
        fetch("/auth/me", { headers: { Authorization: `Bearer ${token}`, Accept: "application/json" } })
            .then((r) => (r.ok ? r.json() : null))
            .then((user) => {
                if (!user || !user.role) return;
                localStorage.setItem("user_role", user.role);
                setAdminVisible(user.role === "admin");
                currentUserInfo = user;
                applyUserInfo();
            })
            .catch(() => {});
    }

    function buildNav() {
        const nav = document.querySelector(".sidebar-nav");
        if (!nav || nav.dataset.built) return;
        nav.dataset.built = "1";
        nav.replaceChildren();
        const here = window.location.pathname;
        const cachedAdmin = localStorage.getItem("user_role") === "admin";
        for (const group of NAV_GROUPS) {
            const title = document.createElement("div");
            title.className = "nav-group-title" + (group.admin ? " admin-nav-item" : "");
            if (group.admin) title.style.display = cachedAdmin ? "block" : "none";
            title.textContent = group.title;
            nav.appendChild(title);
            for (const [href, label, adminOnly, external] of group.items) {
                const a = document.createElement("a");
                a.href = href;
                a.textContent = label;
                a.className = "nav-item" + (adminOnly ? " admin-nav-item" : "") + (href === here ? " active" : "");
                if (adminOnly) a.style.display = cachedAdmin ? "block" : "none";
                if (href === here) a.setAttribute("aria-current", "page");
                if (external) {
                    a.target = "_blank";
                    a.rel = "noopener";
                    a.classList.add("nav-external");
                }
                nav.appendChild(a);
            }
        }
    }

    /* ---------- Menú de perfil (arriba a la derecha) ---------- */
    const ROLE_LABELS = { admin: "Administrador", analyst: "Analista" };

    function initials(name) {
        const parts = String(name || "").replace(/[^a-zA-Z0-9 ._-]/g, "").split(/[ ._-]+/).filter(Boolean);
        const text = parts.length > 1 ? parts[0][0] + parts[1][0] : String(name || "?").slice(0, 2);
        return text.toUpperCase();
    }

    function buildUserMenu() {
        const box = document.querySelector(".user-box");
        if (!box || box.dataset.menu) return;
        box.dataset.menu = "1";

        const nameEl = box.querySelector("#currentUsername");
        const roleEl = box.querySelector("#currentRole");

        const wrap = document.createElement("div");
        wrap.className = "umenu";
        box.parentNode.insertBefore(wrap, box);
        wrap.appendChild(box);

        box.classList.add("uchip");
        box.setAttribute("role", "button");
        box.setAttribute("tabindex", "0");
        box.setAttribute("aria-haspopup", "menu");
        box.setAttribute("aria-expanded", "false");
        box.title = "Abrir menú de perfil";

        const avatar = document.createElement("span");
        avatar.className = "uav";
        avatar.setAttribute("aria-hidden", "true");
        const names = document.createElement("span");
        names.className = "uname";
        if (nameEl) names.appendChild(nameEl);
        if (roleEl) names.appendChild(roleEl);
        const caret = document.createElement("span");
        caret.className = "ucaret";
        caret.setAttribute("aria-hidden", "true");
        caret.textContent = "▾";
        box.replaceChildren(avatar, names, caret);

        const drop = document.createElement("div");
        drop.className = "udrop";
        drop.setAttribute("role", "menu");
        drop.hidden = true;
        drop.innerHTML = `
            <div class="uhead"><span class="uav uav-lg" aria-hidden="true"></span>
                <div><b class="uh-name"></b><span class="uh-role"></span><span class="uh-method">Cuenta local · contraseña</span></div></div>
            <a class="uitem" role="menuitem" href="/my-activity-page"><i aria-hidden="true">☰</i>Mi bitácora</a>
            <a class="uitem" role="menuitem" href="/alerts-page?reviewed_by=me"><i aria-hidden="true">✓</i>Alertas que revisé<span class="ucount" hidden></span></a>
            <a class="uitem" role="menuitem" href="/sessions-page"><i aria-hidden="true">⏱</i>Mis sesiones</a>
            <div class="uadmin" hidden>
                <div class="usep" role="separator"></div>
                <div class="usect">Administración</div>
                <a class="uitem" role="menuitem" href="/reactivation-page"><i aria-hidden="true">↺</i>Solicitudes de reactivación<span class="ucount warnc" hidden></span></a>
            </div>
            <div class="usep" role="separator"></div>
            <button type="button" class="uitem uout" role="menuitem"><i aria-hidden="true">⎋</i>Cerrar sesión</button>`;
        wrap.appendChild(drop);
        drop.querySelector(".uout").addEventListener("click", () => {
            if (typeof logout === "function") logout();
        });

        // Los scripts de cada página escriben el usuario y el rol: se reflejan aquí.
        const refresh = () => {
            const info = currentUserInfo || {};
            const name = info.display_name || (nameEl && nameEl.textContent.trim()) || "Usuario";
            const rawRole = roleEl ? roleEl.textContent.trim().toLowerCase() : "";
            const label = ROLE_LABELS[rawRole] || roleEl?.textContent.trim() || "";
            if (roleEl && ROLE_LABELS[rawRole]) roleEl.textContent = label;
            avatar.textContent = initials(name);
            drop.querySelector(".uav-lg").textContent = initials(name);
            drop.querySelector(".uh-name").textContent = name;
            const login = info.username || (nameEl && nameEl.textContent.trim()) || name;
            drop.querySelector(".uh-role").textContent = label ? `${login} · ${label}` : login;
            drop.querySelector(".uh-method").textContent = info.auth_provider === "google"
                ? `Cuenta de Google · ${info.email || ""}`
                : "Cuenta local · contraseña";
            if (info.display_name && nameEl && nameEl.textContent.trim() !== info.display_name) {
                nameEl.textContent = info.display_name;
            }
            drop.querySelector(".uadmin").hidden = (info.role || localStorage.getItem("user_role")) !== "admin";
        };
        applyUserInfo = () => { refresh(); loadPendingRequests(drop.querySelector(".warnc")); };
        refresh();
        applyUserInfo();
        [nameEl, roleEl].forEach((el) => {
            if (el) new MutationObserver(refresh).observe(el, { childList: true, characterData: true, subtree: true });
        });

        const open = (show) => {
            drop.hidden = !show;
            box.setAttribute("aria-expanded", String(show));
            wrap.classList.toggle("open", show);
            if (show) loadReviewCount(drop.querySelector(".ucount"));
        };
        box.addEventListener("click", (e) => { e.stopPropagation(); open(drop.hidden); });
        box.addEventListener("keydown", (e) => {
            if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(drop.hidden); }
        });
        document.addEventListener("click", (e) => { if (!wrap.contains(e.target)) open(false); });
        document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !drop.hidden) { open(false); box.focus(); } });
    }

    let currentUserInfo = null;
    let applyUserInfo = () => {};
    let pendingLoaded = false;

    function loadPendingRequests(el) {
        const token = localStorage.getItem("access_token");
        const isAdmin = ((currentUserInfo && currentUserInfo.role) || localStorage.getItem("user_role")) === "admin";
        if (!token || !el || !isAdmin || pendingLoaded) return;
        pendingLoaded = true;
        fetch("/users/reactivation-requests/summary", { headers: { Authorization: `Bearer ${token}`, Accept: "application/json" } })
            .then((r) => (r.ok ? r.json() : null))
            .then((data) => {
                if (!data || !data.pending) return;
                el.textContent = String(data.pending);
                el.hidden = false;
                // Aviso también en el chip del perfil.
                const chip = document.querySelector(".user-box.uchip");
                if (chip && !chip.querySelector(".udot")) {
                    const dot = document.createElement("span");
                    dot.className = "udot";
                    dot.title = `${data.pending} solicitud(es) de reactivación pendiente(s)`;
                    chip.appendChild(dot);
                }
            })
            .catch(() => {});
    }

    let reviewCountLoaded = false;
    function loadReviewCount(el) {
        const token = localStorage.getItem("access_token");
        if (!token || !el || reviewCountLoaded) return;
        reviewCountLoaded = true;
        fetch("/activity/me/summary", { headers: { Authorization: `Bearer ${token}`, Accept: "application/json" } })
            .then((r) => (r.ok ? r.json() : null))
            .then((data) => {
                if (!data || !data.alerts_reviewed) return;
                el.textContent = String(data.alerts_reviewed);
                el.hidden = false;
            })
            .catch(() => {});
    }

    /* ---------- Bitácora: página visitada ---------- */
    function logPageView() {
        const token = localStorage.getItem("access_token");
        if (!token || window.location.pathname === "/") return;
        fetch("/activity/page", {
            method: "POST",
            headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
            body: JSON.stringify({ path: window.location.pathname }),
            keepalive: true,
        }).catch(() => {});
    }

    function init() {
        buildNav();
        syncRole();
        addFavicon();
        decorateCards();
        watchNumbers();
        addTopbarWidgets();
        buildUserMenu();
        logPageView();
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
    else init();
})();

/* ---------- Base de datos de eventos y alertas ---------- */

/* "base.colección" con la base resaltada; los registros antiguos sin base
   muestran solo la colección. */
function dataLocationHtml(item) {
    const esc = (value) => {
        const div = document.createElement("div");
        div.textContent = value === null || value === undefined ? "" : String(value);
        return div.innerHTML;
    };
    const collection = item && item.collection ? esc(item.collection) : "-";
    if (!item || !item.database) return collection;
    const title = item.cluster ? ` title="Clúster ${esc(item.cluster)}"` : "";
    return `<span class="db-loc"${title}><span class="db-loc-coll">${collection}</span><small class="db-loc-db">${esc(item.database)}</small></span>`;
}

function dataLocationText(item) {
    if (!item) return "-";
    const collection = item.collection || "-";
    return item.database ? `${item.database}.${collection}` : collection;
}

/* Llena un <select> con las bases que aparecen en eventos y alertas. */
async function fillDatabaseFilter(select) {
    if (!select || typeof apiFetch !== "function") return;
    try {
        const response = await apiFetch("/events/databases");
        if (!response.ok) return;
        const data = await response.json();
        const current = select.value;
        select.querySelectorAll("option[data-db]").forEach((option) => option.remove());
        (data.databases || []).forEach((name) => {
            const option = document.createElement("option");
            option.value = name;
            option.textContent = name;
            option.dataset.db = "1";
            select.appendChild(option);
        });
        if (data.has_unknown) {
            const option = document.createElement("option");
            option.value = "-";
            option.textContent = "Sin base registrada";
            option.dataset.db = "1";
            select.appendChild(option);
        }
        select.value = current;
    } catch (error) {
        /* El filtro es opcional: si falla, se muestran todas las bases. */
    }
}
