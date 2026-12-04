/* Pagina: Reglas de deteccion (GET /detection/rules). */

const RULE_COLORS = {
    MASS_DELETE: "#f87171",
    MASS_UPDATE: "#fb923c",
    HIGH_FREQUENCY: "#818cf8",
    REPEATED_FAILURES: "#facc15",
    UNUSUAL_HOUR: "#38bdf8",
    BEHAVIOR_DEVIATION: "#c084fc",
};

document.addEventListener("DOMContentLoaded", async () => {
    try {
        const user = await getCurrentUser();
        document.getElementById("currentUsername").textContent = user.username;
        document.getElementById("currentRole").textContent = user.role;
        applyRoleVisibility(user);
        await loadRules();
    } catch (error) {
        console.error("No se pudieron cargar las reglas:", error);
    }
});

function el(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (className) node.className = className;
    return node;
}

async function loadRules() {
    const grid = document.getElementById("rulesGrid");
    try {
        const response = await apiFetch("/detection/rules");
        if (!response.ok) throw new Error("No se pudieron obtener las reglas.");
        const data = await response.json();

        document.getElementById("rulesIntro").textContent =
            `Cada regla que se activa suma puntos al evento (máximo ${data.max_score}). ` +
            `Según el puntaje total se asigna la severidad. Las alertas equivalentes del mismo usuario ` +
            `se agrupan durante ${data.alert_merge_minutes} minutos. Zona horaria: ${data.timezone}.`;

        const scale = document.getElementById("severityScale");
        scale.replaceChildren();
        for (const s of data.severities) {
            const box = el("div");
            box.appendChild(el("span", `Score ${s.range}`));
            box.appendChild(el("strong", s.label, "severity-" + s.severity + " badge"));
            scale.appendChild(box);
        }

        grid.replaceChildren();
        for (const rule of data.rules) {
            const card = el("article", null, "info-card rule-card");
            card.style.setProperty("--rule-color", RULE_COLORS[rule.type] || "#2dd4bf");
            card.appendChild(el("div", rule.type, "rule-type"));
            card.appendChild(el("h2", rule.name));
            card.appendChild(el("p", rule.description));
            const list = el("ul", null, "rule-levels");
            for (const level of rule.levels) {
                const li = el("li");
                li.appendChild(el("span", level.condition));
                li.appendChild(el("span", `+${level.score} pts`, "score-chip"));
                list.appendChild(li);
            }
            card.appendChild(list);
            grid.appendChild(card);
        }
    } catch (error) {
        grid.replaceChildren(el("article", error.message, "info-card"));
    }
}
