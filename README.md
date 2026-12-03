# Sentineli

Plataforma para comparar híbridos de maíz para ensilaje en Los Altos de Jalisco por su leche e
ingreso por hectárea. Proyecto modular de Ingeniería en Computación, CUAltos (Universidad de
Guadalajara). Antes se llamaba CropAnalytics.

## Qué hace

| Página | Ruta | Qué muestra |
|---|---|---|
| Calculadora de rendimiento | `/calculator` | Leche por hectárea (MILK2024) e ingreso de cada híbrido con los ensayos del municipio y régimen hídrico elegidos. |
| Análisis de suelo | `/soil-analysis` | Para una parcela de temporal marcada en el mapa: su celda SMAP de 9 km, el panorama de humedad 2015-2025 y el ranking de híbridos con los ensayos cercanos, ponderados por distancia, y el rendimiento estimado en el punto según la productividad de los sitios vecinos. |
| Analíticas | `/analytics` | Gráficas, mapa por municipio, vista 3D de investigación y reporte en PDF. |
| Registro | `/registro` | Historial de ciclos y resultados de laboratorio. JEFE y SADMIN corrigen valores y cada cambio queda registrado. |
| Captura | `/captura/investigador`, `/captura/jefe` | Captura de ensayos (también carga masiva por CSV) y configuración de los campos del formulario. Requiere sesión. |
| Usuarios | `/users-management` | Roles y acceso (JEFE y SADMIN). |

- **MILK2024** (`backend/api/utils/milk_calculator.py`): réplica de la hoja oficial de Wisconsin; la
  prueba `test_igual_a_la_hoja_oficial` la compara contra los valores de la hoja.
- **Efecto de sitio** (`backend/api/utils/hybrid_recommender.py`): con todos los ensayos de temporal
  se separa el potencial de cada híbrido de qué tan productivo fue cada sitio, y el rendimiento se
  estima en el punto con los sitios vecinos. Sitio y año aún van juntos (1-3 años por sitio).
  `DEMO_AMPLIFICACION` en `.env` (1 por defecto) multiplica esas diferencias para demostraciones; con
  otro valor la página lo avisa.
- **Alcance**: hasta 25 km de un ensayo el ranking es completo; de 25 a 40 km, extrapolado; más
  lejos no hay datos de ensayos.
- **Humedad del suelo** (`backend/api/ml/`): un LSTM congelado estima la humedad diaria a partir de
  SMAP (SPL3SMP_E, 9 km) y Daymet. Se entrenó con estaciones TxSON (UT Austin; datos no incluidos)
  mediante `train_and_freeze.py`. Acierta el momento de humectación y secado, no el nivel absoluto,
  así que el panorama usa un índice relativo al historial de cada celda. El inicio de lluvias está
  validado contra las fechas de siembra; el riesgo de sequía en floración, no.

## Estructura

- `backend/`: Django 6, Django REST Framework y SimpleJWT. Python 3.12+.
  - `api/utils/`: MILK2024 (`milk_calculator.py`) y ranking en un punto (`hybrid_recommender.py`).
  - `api/ml/`: modelo, celdas SMAP (`celdas.py`) y panorama por celda (`panorama.py`).
  - `api/management/commands/`: carga de datos, celdas, solicitud a NASA AppEEARS y panorama.
- `frontend/`: Angular 21, Tailwind, Leaflet, Plotly y Chart.js.

## Correr en local

Requisitos: Python 3.12+ y Node.js 20.19+, 22.12+ o 24+.

### Backend

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

En `.env`, llena `SADMIN_EMAIL` y `SADMIN_PASSWORD`: la migración `0002` crea con ellos la cuenta
SADMIN. Para desarrollo usa SQLite:

```bash
export DATABASE_URL=sqlite:///db.sqlite3
python manage.py migrate
python manage.py cargar_datos
python manage.py runserver
```

`cargar_datos` necesita los 7 CSV del dataset en `backend/data/` (no se versionan; ver
`backend/data/README.md`). La API queda en `http://127.0.0.1:8000/api`.

Si tu `.env` apunta a la base compartida del equipo, no corras `migrate`, `cargar_datos` ni las
pruebas sin un `DATABASE_URL` local (reglas en `AGENTS.md`). Para PostgreSQL local en lugar de
SQLite: `docker compose --env-file backend/.env up -d` y deja `DATABASE_URL` vacío; el backend usa
las variables `POSTGRES_*`.

### Frontend

```bash
cd frontend
npm install
npm start
```

Abre `http://localhost:4200`. La URL de la API está en `frontend/src/environments/environment.ts`.

### Panorama de humedad (opcional)

Sin panorama, el análisis de suelo da el ranking pero no la curva de humedad. Calcularlo requiere
una cuenta de NASA Earthdata (`EARTHDATA_USERNAME` y `EARTHDATA_PASSWORD` en `.env`):

```bash
python manage.py solicitar_appeears             # envía la solicitud de SMAP y Daymet
python manage.py solicitar_appeears --descargar # descarga y une los CSV en backend/data/
python manage.py calcular_panorama              # guarda PanoramaCelda
```

- `calcular_panorama --vista-previa panorama.json` escribe un JSON sin tocar la base.
- `generar_celdas` regenera `api/ml/celdas_altos.json`; solo hace falta si cambian los terrenos.
- `calibrar_panorama` (solo lectura) compara el inicio de lluvias con las fechas de siembra.

## Pruebas

```bash
cd backend && DATABASE_URL=sqlite:///test.sqlite3 python manage.py test api
```

```bash
cd frontend && npx ng test --watch=false && npx ng build
```

## Reglas del repositorio

`AGENTS.md` reúne las reglas de la base compartida, secretos, dominio y Git. No se versionan
`backend/.env`, los `*.csv`, `backend/data/*.json`, `docs/` ni `references/`.
