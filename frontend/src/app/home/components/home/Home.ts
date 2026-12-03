import { Component, ChangeDetectionStrategy } from "@angular/core";
import { RouterLink } from "@angular/router";
import { Header } from "../../../shared/components/header/Header";
import { Footer } from "../../../shared/components/footer/Footer";

@Component({
  selector: "home",
  imports: [RouterLink, Header, Footer],
  templateUrl: "./Home.html",
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { "[style.display]": "'contents'" },
})
export class Home {
  readonly secciones = [
    {
      ruta: "/calculator", titulo: "Calculadora de rendimiento",
      texto: "Leche por hectárea (MILK2024) e ingreso estimado de cada híbrido con los ensayos de tu municipio y régimen hídrico.",
      icono: "M9 7h6m0 10v-3m-3 3h.01M9 17h.01M9 14h.01M12 14h.01M15 11h.01M12 11h.01M9 11h.01M7 21h10a2 2 0 002-2V5a2 2 0 00-2-2H7a2 2 0 00-2 2v14a2 2 0 002 2z",
    },
    {
      ruta: "/soil-analysis", titulo: "Análisis de suelo por satélite",
      texto: "Marca tu parcela de temporal: humedad SMAP de 2015 a 2025 con el modelo LSTM, inicio de lluvias y ranking con los ensayos cercanos.",
      icono: "M17.657 16.657L13.414 20.9a2 2 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0zM15 11a3 3 0 11-6 0 3 3 0 016 0z",
    },
    {
      ruta: "/analytics", titulo: "Analíticas",
      texto: "Compara híbridos en gráficas, en el mapa de ensayos y en la vista 3D de investigación; exporta el reporte en PDF.",
      icono: "M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z",
    },
    {
      ruta: "/registro", titulo: "Registro y captura",
      texto: "Historial de ciclos y resultados de laboratorio. Los investigadores capturan ensayos nuevos; el jefe corrige valores y cada cambio queda registrado.",
      icono: "M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4",
    },
  ];
}
