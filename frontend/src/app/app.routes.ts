import { Routes } from "@angular/router";

import HomeRoutes from "./home/Home.routes";
import AnalyticsRoutes from "./analytics/Analytics.routes";
import AuthRoutes from "./auth/Auth.routes";
import { authGuard } from "./auth/guards/auth.guard";
import { roleGuard } from "./auth/guards/role.guard";
export const routes: Routes = [
  {
    path: "",
    children: HomeRoutes,
    title: "Sentineli · Inteligencia agrícola",
  },
  {
    path: "analytics",
    children: AnalyticsRoutes,
    title: "Analíticas · Sentineli",
  },
  {
    path: "auth",
    children: [{ path: "", redirectTo: "login", pathMatch: "full" }, ...AuthRoutes],
  },
  {
    path: "captura",
    canActivate: [authGuard],
    children: [
      {
        path: "jefe",
        title: "Configuración de captura · Sentineli",
        loadComponent: () => import('./upload/jefe/jefe.component').then(m => m.JefeComponent),
        canActivate: [roleGuard],
        data: { roles: ["JEFE", "SADMIN"] },
      },
      {
        path: "investigador",
        title: "Captura de ensayos · Sentineli",
        loadComponent: () => import('./upload/investigador/investigador.component').then(m => m.InvestigadorComponent),
        canActivate: [roleGuard],
        data: { roles: ["INVESTIGADOR", "JEFE", "SADMIN"] },
      }
    ]
  },
  {
    path: "users-management",
    title: "Usuarios · Sentineli",
    loadComponent: () => import("./users/components/users-management/users-management.component").then(m => m.UsersManagementComponent),
    canActivate: [roleGuard],
    data: { roles: ["JEFE", "SADMIN"] },
  },
  {
    path: "calculator",
    title: "Calculadora de rendimiento · Sentineli",
    loadComponent: () => import("./calculator/calculator.component").then(m => m.CalculatorComponent),
  },
  {
    path: "soil-analysis",
    title: "Análisis de suelo · Sentineli",
    loadComponent: () => import("./soil-analysis/soil-analysis.component").then(m => m.SoilAnalysisComponent),
  },
  {
    path: "registro",
    title: "Registro de ensayos · Sentineli",
    loadComponent: () => import("./registro/registro.component").then(m => m.RegistroComponent),
  },
  {
    path: "about",
    title: "Equipo · Sentineli",
    loadComponent: () => import("./about/components/about/About").then(m => m.About),
  },
  { path: "**", redirectTo: "" },
];
