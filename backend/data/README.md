# Carpeta de Datos Locales

Coloca aquí los 7 archivos CSV iniciales para poblar la base de datos local.
Los archivos necesarios son:
- Ciclos.csv
- Estados.csv
- Hibridos.csv
- Laboratorio.csv
- Municipios.csv
- OpenMeteo.csv
- Terrenos.csv

**Nota:** Estos archivos están ignorados por Git por seguridad. Ejecuta `python manage.py cargar_datos` después de colocarlos aquí.

## Carga masiva de ensayos nuevos (CSV)

Los reportes de ensayos nuevos se cargan desde la página de captura (`/captura/investigador`,
sección "Carga masiva desde CSV") o con `POST /api/ciclos/importar/`. La carga es todo o nada y
omite los ciclos que ya existen (mismo terreno, híbrido, año y condición).

Columnas: `terreno` (id del terreno), `hibrido_marca`, `hibrido_nombre`, `year`, `condicion`
(`Riego` o `Temporal`), `fecha_siembra`, `fecha_cosecha` (AAAA-MM-DD) y los campos de
`ResultadoLaboratorio` que haya (`pem`, `dff`, `ppc`, `ms`, `cen`, `pc`, `gc`, `fdn`, `cnf`, `rms`, …).

`EHMF_2025_Altos_de_Jalisco.csv` (ignorado por Git) contiene los 62 ciclos del reporte
"Evaluación 2025 … Altos de Jalisco" (publicado el 26 de marzo de 2026): Zapotlanejo-Noxtla,
temporal (terreno 25) y Encarnación de Díaz-Santo Domingo, riego (terreno 22).

### Pendiente (SCRUM-44)

El reporte trae columnas que la base todavía no guarda y que la carga omite: almidón (ALM),
digestibilidad del almidón a 7 h (DALM7), de la materia seca a 48 h (DMS48) y de la FDN a 48 h
(DFDN48), energía neta de lactancia (ENL) y sanidad del tallo (ST). Falta:

1. Agregar esos campos a `ResultadoLaboratorio` (migración nueva).
2. Usar el almidón y la digestibilidad medidos en `datos_milk2024()` cuando existan, sin cambiar
   ecuaciones ni constantes; hoy el almidón se estima como min(30, CNF), por eso la leche por
   hectárea no coincide con LecheHA del reporte (NA975 en Zapotlanejo: 33,713 contra 31,210 kg/ha).
3. Agregar las columnas al CSV y al formulario de captura, y volver a cargar EHMF 2025.
4. No mostrar leche por hectárea cuando falta la composición del forraje.
5. Opcional: guardar la precipitación del ciclo en `DatoClimatico` (Zapotlanejo: 721 mm en 134 días).
