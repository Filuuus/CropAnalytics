import { Routes } from "@angular/router";

import { Auth } from "./components/auth/Auth";

const routes: Routes = [
  {
    path: "login",
    title: "Iniciar sesión · Sentineli",
    component: Auth,
    data: { mode: "login" },
  },
  {
    path: "register",
    title: "Crear cuenta · Sentineli",
    component: Auth,
    data: { mode: "register" },
  },
];

export default routes;
