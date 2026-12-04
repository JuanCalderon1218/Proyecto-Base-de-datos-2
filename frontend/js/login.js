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

                if (response.status === 429) {
                    const data =
                        await response.json().catch(() => ({}));
                    message =
                        data.detail ||
                        "Demasiados intentos fallidos. Intenta más tarde.";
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