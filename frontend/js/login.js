const loginForm = document.getElementById(
    "loginForm"
);

const loginError = document.getElementById(
    "loginError"
);


loginForm.addEventListener(
    "submit",
    async (event) => {

        event.preventDefault();

        loginError.textContent = "";

        const username =
            document.getElementById(
                "username"
            ).value.trim();

        const password =
            document.getElementById(
                "password"
            ).value;

        const body =
            new URLSearchParams();

        body.append(
            "username",
            username
        );

        body.append(
            "password",
            password
        );

        try {

            const response = await fetch(
                "/auth/login",
                {
                    method: "POST",

                    headers: {
                        "Content-Type":
                            "application/x-www-form-urlencoded"
                    },

                    body: body
                }
            );

            if (!response.ok) {

                let message =
                    "Usuario o contraseña incorrectos.";

                const data =
                    await response.json().catch(() => ({}));

                if (response.status === 429) {
                    message =
                        data.detail ||
                        "Demasiados intentos fallidos. Intenta más tarde.";
                }

                if (
                    response.status === 403 &&
                    data.detail &&
                    data.detail.code === "account_disabled"
                ) {
                    showDisabled(data.detail.username, data.detail.ticket);
                    return;
                }

                loginError.textContent = message;

                return;
            }

            const data =
                await response.json();

            saveToken(
                data.access_token
            );

            window.location.href =
                "/dashboard";

        } catch (error) {

            console.error(error);

            loginError.textContent =
                "No se pudo conectar con el servidor.";
        }
    }
);


/* ---------- Cuenta desactivada y solicitud de reactivación ---------- */

let reactivationTicket = null;

function showDisabled(who, ticket) {
    const box = document.getElementById("disabledBox");
    const text = document.getElementById("disabledText");
    box.hidden = false;
    loginError.textContent = "";
    text.textContent = "";
    text.append("Un administrador desactivó el acceso");
    if (who) {
        const b = document.createElement("b");
        b.textContent = who;
        text.append(" de ", b);
    }
    text.append(ticket
        ? ". Si crees que es un error, pide que la reactiven."
        : ". Para pedir que la reactiven, vuelve a iniciar sesión (con tu contraseña o con Google).");
    reactivationTicket = ticket || null;
    document.getElementById("reactivationForm").hidden = !ticket;
    document.getElementById("reactivationResult").hidden = true;
}

document.getElementById("reactivationButton").addEventListener("click", async () => {
    const button = document.getElementById("reactivationButton");
    const result = document.getElementById("reactivationResult");
    if (!reactivationTicket) return;
    button.disabled = true;
    try {
        const response = await fetch("/auth/reactivation-requests", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                ticket: reactivationTicket,
                message: document.getElementById("reactivationMessage").value,
            }),
        });
        const data = await response.json().catch(() => ({}));
        result.hidden = false;
        if (response.ok) {
            result.textContent = "Solicitud enviada. Un administrador la revisará.";
            document.getElementById("reactivationForm").hidden = true;
        } else {
            result.textContent = data.detail || "No se pudo enviar la solicitud.";
            button.disabled = false;
        }
    } catch (error) {
        result.hidden = false;
        result.textContent = "No se pudo conectar con el servidor.";
        button.disabled = false;
    }
});

/* ---------- Inicio con Google ---------- */

const GOOGLE_ERRORS = {
    cancelled: "Cancelaste el inicio de sesión con Google.",
    state: "La sesión con Google expiró. Inténtalo de nuevo.",
    verify: "Google no pudo confirmar tu identidad. Inténtalo de nuevo.",
    disabled: "El inicio de sesión con Google no está disponible.",
};

(function handleGoogleReturn() {
    const hash = new URLSearchParams(window.location.hash.slice(1));
    const query = new URLSearchParams(window.location.search);

    // El token viaja en el fragmento (#), que no se envía al servidor ni queda en los registros.
    const token = hash.get("google_token");
    if (token) {
        history.replaceState(null, "", "/");
        saveToken(token);
        window.location.replace("/dashboard");
        return;
    }

    if (query.get("account_disabled")) {
        const ticket = hash.get("ticket");
        history.replaceState(null, "", "/");
        showDisabled(hash.get("email") || query.get("user"), ticket);
    }

    const error = query.get("google_error");
    if (error) {
        history.replaceState(null, "", "/");
        loginError.textContent = GOOGLE_ERRORS[error] || "No se pudo iniciar sesión con Google.";
    }

    fetch("/auth/google/config")
        .then((r) => (r.ok ? r.json() : null))
        .then((cfg) => {
            if (cfg && cfg.enabled) document.getElementById("googleBlock").hidden = false;
        })
        .catch(() => {});
})();
