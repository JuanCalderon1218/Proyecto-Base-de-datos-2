/* =====================================================
   Paginador reutilizable para las tablas (Eventos, Alertas).
   Usa el encabezado X-Total-Count que devuelve la API.
   ===================================================== */

const PAGE_SIZE = 25;


/**
 * Lee el total de registros desde la respuesta de la API.
 * Devuelve null si el servidor no lo informa.
 */
function readTotalCount(response) {
    const value = response.headers.get("X-Total-Count");
    const total = parseInt(value, 10);
    return Number.isFinite(total) ? total : null;
}


/**
 * Calcula los numeros de pagina a mostrar, con "…" cuando hay muchas.
 * Ejemplo: 1 … 4 5 [6] 7 8 … 20
 */
function pageNumbers(page, totalPages) {
    if (totalPages <= 7) {
        return Array.from({ length: totalPages }, (_, i) => i + 1);
    }

    const pages = [1];
    const start = Math.max(2, page - 2);
    const end = Math.min(totalPages - 1, page + 2);

    if (start > 2) pages.push("…");
    for (let p = start; p <= end; p++) pages.push(p);
    if (end < totalPages - 1) pages.push("…");

    pages.push(totalPages);
    return pages;
}


/**
 * Dibuja el paginador debajo de la tabla que contiene `tableBodyId`.
 *
 * options:
 *   id        identificador del paginador
 *   page      pagina actual (desde 1)
 *   total     total de registros (o null si se desconoce)
 *   shown     registros recibidos en esta pagina
 *   label     nombre de los registros ("eventos", "alertas")
 *   onChange  funcion(nuevaPagina)
 */
function renderPagination(tableBodyId, options) {
    const { id, page, total, shown, label, onChange } = options;
    const tbody = document.getElementById(tableBodyId);
    if (!tbody) return;

    const table = tbody.closest("table");
    const host = table.closest(".table-wrapper") || table;

    let pager = document.getElementById(id);
    if (!pager) {
        pager = document.createElement("nav");
        pager.id = id;
        pager.className = "pagination";
        pager.setAttribute("aria-label", `Paginación de ${label}`);
        host.insertAdjacentElement("afterend", pager);
    }

    const knownTotal = total !== null && total !== undefined;
    const totalPages = knownTotal
        ? Math.max(1, Math.ceil(total / PAGE_SIZE))
        : (shown === PAGE_SIZE ? page + 1 : page);
    const first = shown ? (page - 1) * PAGE_SIZE + 1 : 0;
    const last = (page - 1) * PAGE_SIZE + shown;

    pager.replaceChildren();

    const info = document.createElement("span");
    info.className = "pagination-info";
    info.textContent = knownTotal
        ? `${first}–${last} de ${total.toLocaleString("es-PE")} ${label}`
        : `${first}–${last} ${label}`;
    pager.appendChild(info);

    const controls = document.createElement("div");
    controls.className = "pagination-controls";
    pager.appendChild(controls);

    const addButton = (text, target, { disabled = false, current = false, aria } = {}) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "page-button" + (current ? " is-current" : "");
        button.textContent = text;
        button.disabled = disabled;
        if (aria) button.setAttribute("aria-label", aria);
        if (current) button.setAttribute("aria-current", "page");
        if (!disabled && !current) {
            button.addEventListener("click", () => onChange(target));
        }
        controls.appendChild(button);
    };

    addButton("‹", page - 1, { disabled: page <= 1, aria: "Página anterior" });

    if (knownTotal) {
        for (const p of pageNumbers(page, totalPages)) {
            if (p === "…") {
                const gap = document.createElement("span");
                gap.className = "page-gap";
                gap.textContent = "…";
                controls.appendChild(gap);
            } else {
                addButton(String(p), p, { current: p === page, aria: `Página ${p}` });
            }
        }
    } else {
        addButton(String(page), page, { current: true, aria: `Página ${page}` });
    }

    addButton("›", page + 1, { disabled: page >= totalPages, aria: "Página siguiente" });
}
