// Las fechas del API llegan en UTC; si no traen zona horaria se marca como UTC.
function toUtcDate(value) {
    const text = String(value);
    return new Date(/([zZ]|[+-]\d{2}:?\d{2})$/.test(text) ? text : text + "Z");
}

let selectedPasswordUser = null;


document.addEventListener(
    "DOMContentLoaded",
    async () => {

        try {

            const user =
                await getCurrentUser();


            if (
                user.role !== "admin"
            ) {

                window.location.href =
                    "/dashboard";

                return;
            }


            CURRENT_ADMIN = user.username;

            document.getElementById(
                "currentUsername"
            ).textContent =
                user.username;


            document.getElementById(
                "currentRole"
            ).textContent =
                user.role;


            await loadUsers();


        } catch (error) {

            console.error(
                "Error iniciando usuarios:",
                error
            );

        }

    }
);


async function loadUsers() {

    const body =
        document.getElementById(
            "usersTableBody"
        );


    body.innerHTML = `
        <tr>
            <td
                colspan="6"
                class="empty-table"
            >
                Cargando usuarios...
            </td>
        </tr>
    `;


    try {

        const response =
            await apiFetch(
                "/users"
            );


        if (response.status === 403) {

            window.location.href =
                "/dashboard";

            return;
        }


        if (!response.ok) {

            throw new Error(
                "No se pudieron cargar usuarios"
            );
        }


        const users =
            await response.json();


        renderUsers(
            users
        );


    } catch (error) {

        console.error(error);


        body.innerHTML = `
            <tr>
                <td
                    colspan="6"
                    class="empty-table error-text"
                >
                    Error cargando usuarios.
                </td>
            </tr>
        `;

    }
}


let CURRENT_ADMIN = null;


function userInitials(name) {
    const parts = String(name || "").split(/[ ._-]+/).filter(Boolean);
    const text = parts.length > 1 ? parts[0][0] + parts[1][0] : String(name || "?").slice(0, 2);
    return text.toUpperCase();
}


function formatLastAccess(value) {
    if (!value) return "Nunca";
    const d = toUtcDate(value);
    const time = d.toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit" });
    if (d.toDateString() === new Date().toDateString()) return "Hoy " + time;
    if (d.toDateString() === new Date(Date.now() - 86400000).toDateString()) return "Ayer " + time;
    return d.toLocaleDateString("es-PE") + " " + time;
}


function renderUsers(
    users
) {

    const body =
        document.getElementById(
            "usersTableBody"
        );

    body.innerHTML = "";
    // Eliminar se confirma con la contraseña del administrador; las cuentas de Google no tienen.
    const me = users.find(user => user.username === CURRENT_ADMIN);
    const canDelete = Boolean(me) && me.auth_provider !== "google";

    users.forEach(
        user => {

            const row = document.createElement("tr");
            const isSelf = user.username === CURRENT_ADMIN;
            const isGoogle = user.auth_provider === "google";
            const name = user.display_name || user.username;
            const subtitle = isGoogle
                ? (user.email || "Cuenta de Google")
                : (user.display_name ? user.username : "Cuenta local");

            const access = isGoogle
                ? '<span class="badge access-google"><span class="google-dot" aria-hidden="true"></span>Google</span>'
                : '<span class="badge access-local">Contraseña</span>';

            const role = isSelf
                ? `<span class="badge access-local">${formatRole(user.role)}</span>`
                : `<select class="role-select" data-username="${escapeHtml(user.username)}" data-current="${escapeHtml(user.role)}" aria-label="Rol de ${escapeHtml(user.username)}">
                        <option value="analyst"${user.role === "analyst" ? " selected" : ""}>Analista</option>
                        <option value="admin"${user.role === "admin" ? " selected" : ""}>Administrador</option>
                   </select>`;

            const statusBadge = user.active
                ? '<span class="badge badge-success">Activo</span>'
                : '<span class="badge badge-error">Inactivo</span>';

            let actions = `
                <a class="action-button" href="/activity-page?username=${encodeURIComponent(user.username)}">Ver bitácora</a>
            `;

            if (!isGoogle && !isSelf && user.role !== "admin") {
                actions += `
                    <button class="action-button" data-action="password" data-username="${escapeHtml(user.username)}">Contraseña</button>
                `;
            }

            if (!isSelf) {
                actions += `
                    <button
                        class="user-status-button ${user.active ? "deactivate-button" : "activate-button"}"
                        data-action="active"
                        data-username="${escapeHtml(user.username)}"
                        data-active="${user.active}"
                    >${user.active ? "Desactivar" : "Activar"}</button>
                `;
            } else {
                actions += '<span class="admin-protected-label">Tu cuenta</span>';
            }

            // Solo las cuentas locales desactivadas se pueden eliminar;
            // las de Google se quedan desactivadas.
            if (canDelete && !isSelf && !isGoogle && !user.active) {
                actions += `
                    <button class="action-button delete-user-button" data-action="delete" data-username="${escapeHtml(user.username)}">Eliminar</button>
                `;
            }

            row.innerHTML = `
                <td>
                    <div class="user-cell">
                        <span class="user-avatar" aria-hidden="true">${escapeHtml(userInitials(name))}</span>
                        <div class="user-names">
                            <strong>${escapeHtml(name)}</strong>
                            <small>${escapeHtml(subtitle)}</small>
                        </div>
                    </div>
                </td>
                <td>${access}</td>
                <td>${role}</td>
                <td>${statusBadge}</td>
                <td class="nowrap">${escapeHtml(formatLastAccess(user.last_login_at))}</td>
                <td class="user-actions">${actions}</td>
            `;

            body.appendChild(row);
        }
    );

    bindUserButtons();
}


async function changeUserRole(select) {
    const username = select.dataset.username;
    const role = select.value;
    const previous = select.dataset.current;
    const label = role === "admin" ? "Administrador" : "Analista";
    if (!window.confirm(`¿Cambiar el rol de ${username} a ${label}? Sus sesiones abiertas se cerrarán.`)) {
        select.value = previous;
        return;
    }
    try {
        const response = await apiFetch(`/users/${encodeURIComponent(username)}/role`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ role }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || "No se pudo cambiar el rol");
        await loadUsers();
    } catch (error) {
        select.value = previous;
        window.alert(error.message);
    }
}


function bindUserButtons() {

    document.querySelectorAll('[data-action="delete"]').forEach(button => {
        button.addEventListener("click", () => openDeleteModal(button.dataset.username));
    });

    document.querySelectorAll(".role-select").forEach(select => {
        select.addEventListener("change", () => changeUserRole(select));
    });

    document.querySelectorAll(
        '[data-action="active"]'
    ).forEach(
        button => {

            button.addEventListener(
                "click",
                async () => {

                    const username =
                        button.dataset.username;


                    const currentActive =
                        button.dataset.active
                        === "true";


                    await changeUserStatus(
                        username,
                        !currentActive
                    );

                }
            );

        }
    );


    document.querySelectorAll(
        '[data-action="password"]'
    ).forEach(
        button => {

            button.addEventListener(
                "click",
                () => {

                    openPasswordModal(
                        button.dataset.username
                    );

                }
            );

        }
    );
}


async function changeUserStatus(
    username,
    active
) {

    const action =
        active
            ? "activar"
            : "desactivar";


    const confirmed =
        window.confirm(
            `¿Deseas ${action} al usuario ${username}?`
        );


    if (!confirmed) {

        return;

    }


    try {

        const response =
            await apiFetch(
                `/users/${encodeURIComponent(username)}/active`,
                {

                    method:
                        "PATCH",

                    headers: {

                        "Content-Type":
                            "application/json"

                    },

                    body:
                        JSON.stringify(
                            {
                                active: active
                            }
                        )

                }
            );


        if (!response.ok) {

            const data =
                await response.json();


            throw new Error(
                data.detail
                ?? "No se pudo actualizar"
            );

        }


        await loadUsers();


    } catch (error) {

        console.error(error);

        window.alert(
            error.message
        );

    }
}


function openPasswordModal(
    username
) {

    selectedPasswordUser =
        username;


    document.getElementById(
        "passwordUsername"
    ).textContent =
        username;


    document.getElementById(
        "resetPassword"
    ).value = "";


    document.getElementById(
        "passwordError"
    ).textContent = "";


    document.getElementById(
        "passwordModal"
    ).classList.add(
        "show"
    );
}


document.getElementById(
    "openCreateUser"
).addEventListener(
    "click",
    () => {

        document.getElementById(
            "createUserForm"
        ).reset();


        document.getElementById(
            "createUserError"
        ).textContent = "";


        document.getElementById(
            "createUserModal"
        ).classList.add(
            "show"
        );

    }
);


document.getElementById(
    "closeCreateUser"
).addEventListener(
    "click",
    () => {

        document.getElementById(
            "createUserModal"
        ).classList.remove(
            "show"
        );

    }
);


document.getElementById(
    "closePasswordModal"
).addEventListener(
    "click",
    () => {

        document.getElementById(
            "passwordModal"
        ).classList.remove(
            "show"
        );

    }
);


document.getElementById(
    "createUserForm"
).addEventListener(
    "submit",
    async event => {

        event.preventDefault();


        const username =
            document.getElementById(
                "newUsername"
            ).value.trim();


        const password =
            document.getElementById(
                "newPassword"
            ).value;


        const confirmation =
            document.getElementById(
                "confirmPassword"
            ).value;


        const error =
            document.getElementById(
                "createUserError"
            );


        error.textContent = "";


        if (
            password !== confirmation
        ) {

            error.textContent =
                "Las contraseñas no coinciden.";

            return;
        }


        try {

            const response =
                await apiFetch(
                    "/users",
                    {

                        method:
                            "POST",

                        headers: {

                            "Content-Type":
                                "application/json"

                        },

                        body:
                            JSON.stringify(
                                {
                                    username:
                                        username,

                                    password:
                                        password,

                                    role:
                                        "analyst"
                                }
                            )

                    }
                );


            if (!response.ok) {

                const data =
                    await response.json();


                error.textContent =
                    data.detail
                    ?? "No se pudo crear el usuario";

                return;

            }


            document.getElementById(
                "createUserModal"
            ).classList.remove(
                "show"
            );


            await loadUsers();


        } catch (requestError) {

            console.error(
                requestError
            );


            error.textContent =
                "Error de conexión.";

        }

    }
);


document.getElementById(
    "passwordForm"
).addEventListener(
    "submit",
    async event => {

        event.preventDefault();


        if (!selectedPasswordUser) {

            return;

        }


        const password =
            document.getElementById(
                "resetPassword"
            ).value;


        const error =
            document.getElementById(
                "passwordError"
            );


        error.textContent = "";


        try {

            const response =
                await apiFetch(
                    `/users/${encodeURIComponent(
                        selectedPasswordUser
                    )}/password`,
                    {

                        method:
                            "PATCH",

                        headers: {

                            "Content-Type":
                                "application/json"

                        },

                        body:
                            JSON.stringify(
                                {
                                    password:
                                        password
                                }
                            )

                    }
                );


            if (!response.ok) {

                const data =
                    await response.json();


                error.textContent =
                    data.detail
                    ?? "No se pudo cambiar la contraseña";

                return;

            }


            document.getElementById(
                "passwordModal"
            ).classList.remove(
                "show"
            );


            window.alert(
                "Contraseña actualizada correctamente."
            );


        } catch (requestError) {

            console.error(
                requestError
            );


            error.textContent =
                "Error de conexión.";

        }

    }
);


function formatRole(
    role
) {

    return role === "admin"
        ? "Administrador"
        : "Analista";
}


function formatDate(
    value
) {

    if (!value) {

        return "-";

    }


    return toUtcDate(value).toLocaleString(
        "es-PE",
        {
            year:
                "numeric",

            month:
                "2-digit",

            day:
                "2-digit",

            hour:
                "2-digit",

            minute:
                "2-digit"
        }
    );
}


function escapeHtml(
    value
) {

    if (
        value === null
        || value === undefined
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
   ELIMINAR USUARIO
========================= */

let selectedDeleteUser = null;

function openDeleteModal(username) {
    selectedDeleteUser = username;
    document.getElementById("deleteUsername").textContent = username;
    document.getElementById("deleteConfirm").value = "";
    document.getElementById("deleteError").textContent = "";
    document.getElementById("deleteSubmit").disabled = false;
    document.getElementById("deleteModal").classList.add("show");
    document.getElementById("deleteConfirm").focus();
}

function closeDeleteModal() {
    selectedDeleteUser = null;
    document.getElementById("deleteModal").classList.remove("show");
}


document.getElementById("closeDeleteModal").addEventListener("click", closeDeleteModal);

document.getElementById("deleteModal").addEventListener("click", event => {
    if (event.target.id === "deleteModal") closeDeleteModal();
});

document.getElementById("deleteForm").addEventListener("submit", async event => {
    event.preventDefault();
    if (!selectedDeleteUser) return;
    const password = document.getElementById("deleteConfirm").value;
    if (!password) {
        document.getElementById("deleteError").textContent = "Escribe tu contraseña de administrador.";
        return;
    }
    const submit = document.getElementById("deleteSubmit");
    submit.disabled = true;
    try {
        const response = await apiFetch(`/users/${encodeURIComponent(selectedDeleteUser)}`, {
            method: "DELETE",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ admin_password: password }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || "No se pudo eliminar el usuario");
        closeDeleteModal();
        await loadUsers();
    } catch (error) {
        document.getElementById("deleteError").textContent = error.message;
        document.getElementById("deleteConfirm").value = "";
        document.getElementById("deleteConfirm").focus();
        submit.disabled = false;
    }
});
