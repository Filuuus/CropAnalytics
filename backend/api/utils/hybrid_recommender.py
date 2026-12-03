"""
hybrid_recommender.py: ranking de híbridos en el punto que marca el usuario.

1. El punto se convierte a su propia celda SMAP de 9 km (EASE-Grid 2.0, celdas.py), sin
   acercarlo a una parcela de referencia, y se lee su panorama de humedad (PanoramaCelda).
2. Se toman los ensayos de campo de temporal a no más de
   RADIO_MAX_KM del punto. Alcance: completo hasta RADIO_COMPLETO_KM, extrapolado hasta
   RADIO_MAX_KM, fuera más lejos (sin ranking).
3. Por híbrido se promedia la bromatología de esos ensayos, ponderando cada ciclo por la
   distancia de su ensayo al punto (peso_distancia).
4. El rendimiento se estima en el punto con el efecto de sitio (_ajustar_sitios): con todos los
   ensayos de temporal se ajusta log(rms) = g_h + e_s + r_hs, donde g_h es el potencial del
   híbrido en un sitio promedio, e_s qué tan productivo fue el sitio con los híbridos que tuvo
   (centrado en 0) y r_hs lo que el híbrido rindió de más o de menos en ese sitio. En el punto,
   e se interpola entre los sitios cercanos (peso_entorno) y r entre los sitios del híbrido,
   encogido hacia 0 con PESO_PREVIO. Rendimiento = exp(g_h + k·(e_punto + r_punto)), con
   k = settings.DEMO_AMPLIFICACION (1 sin amplificar).
5. Se corre MILK2024 (datos_milk2024) con ese rendimiento y se puntúa.

La humedad no ajusta el rendimiento ni los pesos: el LSTM acierta el momento de humectación y
secado, no el nivel absoluto, y la sequía en floración no está validada (panorama.py). El panorama
se devuelve como contexto.
"""
from __future__ import annotations

from typing import Optional

import math
from collections import defaultdict

from django.conf import settings

from ..ml.celdas import RADIO_COMPLETO_KM, RADIO_MAX_KM, centro, fila_col, id_celda
from ..utils.geospatial_estimator import calcular_distancia_haversine
from ..utils.milk_calculator import calcular_metricas_milk2024, calcular_valor_ensilaje, datos_milk2024

# Pesos del puntaje (suman 1). Cada señal se normaliza min-max entre los candidatos.
# leche_ton: calidad nutricional; rendimiento: t MS/ha de los ensayos cercanos;
# ndf: FDN invertida (más digestible); consistencia: 1 - CV del rendimiento.
_W_QUALITY = 0.30
_W_YIELD = 0.35
_W_NDF = 0.20
_W_CONSISTENCY = 0.15

# Peso de cada ciclo según la distancia de su ensayo al punto: núcleo gaussiano
# exp(-(km / BANDA_KM)²). Con BANDA_KM = RADIO_COMPLETO_KM: mismo sitio 1, 10 km 0.85,
# 25 km 0.37, 40 km 0.08. Se normaliza por híbrido, así que solo importan los pesos relativos.
# ponytail: banda fija sin calibrar; ajustarla con validación cruzada por sitio si se necesita.
BANDA_KM = RADIO_COMPLETO_KM
_CAMPOS_LAB = ("ms", "pc", "gc", "cen", "fdn", "cnf", "rms", "dff")


def peso_distancia(km: float) -> float:
    return math.exp(-(km / BANDA_KM) ** 2)


# Efecto de sitio en el punto: núcleo más estrecho que el de la bromatología para que el
# ambiente sea el de los sitios vecinos (6 km 0.78, 12 km 0.37, 20 km 0.06). PESO_PREVIO
# encoge r hacia 0: con un ensayo del híbrido en el mismo sitio cuenta 2/3 de su r.
# ponytail: sitio y año van juntos en e_s (cada sitio tiene 1-3 años); separarlos y calibrar
# la banda con validación cruzada por sitio cuando haya más años por sitio.
BANDA_ENTORNO_KM = 12
PESO_PREVIO = 0.5


def peso_entorno(km: float) -> float:
    return math.exp(-(km / BANDA_ENTORNO_KM) ** 2)


def _ajustar_sitios(filas: list[tuple[int, int, float]]) -> tuple[dict, dict, dict]:
    """log(rms) = g[híbrido] + e[sitio] + r[(híbrido, sitio)] por mínimos cuadrados alternados.
    filas: (sitio, híbrido, rms > 0). e se centra en 0."""
    if not filas:
        return {}, {}, {}
    e: dict = defaultdict(float)
    g: dict = {}
    for _ in range(30):
        por_h = defaultdict(list)
        for s, h, y in filas:
            por_h[h].append(math.log(y) - e[s])
        g = {h: sum(v) / len(v) for h, v in por_h.items()}
        por_s = defaultdict(list)
        for s, h, y in filas:
            por_s[s].append(math.log(y) - g[h])
        e = {s: sum(v) / len(v) for s, v in por_s.items()}
        media = sum(e.values()) / len(e)
        e = defaultdict(float, {s: v - media for s, v in e.items()})
    por_h = defaultdict(list)
    for s, h, y in filas:
        por_h[h].append(math.log(y) - e[s])
    g = {h: sum(v) / len(v) for h, v in por_h.items()}
    res = defaultdict(list)
    for s, h, y in filas:
        res[(h, s)].append(math.log(y) - g[h] - e[s])
    return g, e, {k: sum(v) / len(v) for k, v in res.items()}


def _promedio_ponderado(valores: list, pesos: list[float]) -> float | None:
    """Media ponderada ignorando valores nulos (como Avg del ORM)."""
    pares = [(float(v), w) for v, w in zip(valores, pesos) if v is not None]
    total = sum(w for _, w in pares)
    return sum(v * w for v, w in pares) / total if total else None


def _celda(lat: float, lon: float) -> dict:
    fila, col = fila_col(lat, lon)
    c_lat, c_lon = centro(fila, col)
    # Esquinas del píxel: la inversa de la proyección acepta medias filas y columnas.
    (n, o), (s, e) = centro(fila - 0.5, col - 0.5), centro(fila + 0.5, col + 0.5)
    return {"id": id_celda(fila, col), "lat": round(c_lat, 6), "lon": round(c_lon, 6),
            "limites": [[round(s, 6), round(o, 6)], [round(n, 6), round(e, 6)]]}


def recomendar_hibridos(lat: float, lon: float, extension_ha: float,
                        precios_mercado: Optional[dict] = None) -> dict:
    from ..models import Ciclo, PanoramaCelda, Terreno

    # Solo temporal: el panorama de humedad no aplica a parcelas de riego, que usan la Calculadora.
    condicion = "Temporal"
    celda = _celda(lat, lon)
    pan = PanoramaCelda.objects.filter(celda_id=celda["id"]).first()
    panorama = {
        "periodo": [pan.anio_inicio, pan.anio_fin],
        "inicio_lluvias": pan.resumen.get("inicio_lluvias"),
        "sequia_floracion": pan.resumen.get("sequia_floracion"),
        "bandas": pan.resumen.get("bandas"),   # P10/P50/P90 del índice por día del año (1-366)
        "clima": pan.resumen.get("clima"),     # lluvia de junio a octubre (Daymet) contra la región
    } if pan else None

    terrenos = (Terreno.objects.filter(ciclos__condicion__iexact=condicion)
                .exclude(latitud_gps=0).exclude(longitud_gps=0).distinct()
                .values_list("id", "municipio__nombre", "latitud_gps", "longitud_gps"))
    ensayos = sorted(({"terreno": t_id, "municipio": mun, "lat": t_lat, "lon": t_lon,
                       "km": round(calcular_distancia_haversine(lat, lon, t_lat, t_lon), 1)}
                      for t_id, mun, t_lat, t_lon in terrenos), key=lambda e: e["km"])
    km = ensayos[0]["km"] if ensayos else None
    alcance = ("fuera" if km is None or km > RADIO_MAX_KM
               else "completo" if km <= RADIO_COMPLETO_KM else "extrapolado")
    cercanos = [e for e in ensayos if e["km"] <= RADIO_MAX_KM]

    base = {
        "ubicacion": {"lat": lat, "lon": lon},
        "celda": celda,
        "panorama": panorama,
        "condicion": condicion,
        "alcance": alcance,
        "km_ensayo": km,
        "ensayos": cercanos,
        "extension_ha": extension_ha,
        "entorno": None,
        "ranking": [],
    }
    if alcance == "fuera":
        cerca = f" (el más cercano está a {km} km)" if km is not None else ""
        return {**base, "aviso": f"No hay ensayos de {condicion.lower()} a menos de {RADIO_MAX_KM} km "
                                 f"de este punto{cerca}; no se puede estimar un ranking."}
    aviso = None if alcance == "completo" else (
        f"El ensayo de {condicion.lower()} más cercano está a {km} km: el ranking se extrapola "
        f"desde ensayos a más de {RADIO_COMPLETO_KM} km.")

    km_terreno = {e["terreno"]: e["km"] for e in cercanos}
    filas = (
        Ciclo.objects
        .filter(
            terreno_id__in=km_terreno,
            condicion__iexact=condicion,
            laboratorio__isnull=False,
            laboratorio__fdn__gt=20,    # sin FDN, leche_ton sale inflada
            laboratorio__rms__gt=0,
        )
        .values("terreno_id", "hibrido__id", "hibrido__nombre", "hibrido__marca",
                *(f"laboratorio__{c}" for c in _CAMPOS_LAB))
    )
    por_hibrido = defaultdict(list)
    for f in filas:
        por_hibrido[(f["hibrido__id"], f["hibrido__nombre"], f["hibrido__marca"])].append(f)

    # Efecto de sitio con todos los ensayos de temporal (mismos filtros de laboratorio).
    g, e, r = _ajustar_sitios(list(
        Ciclo.objects.filter(condicion__iexact=condicion, laboratorio__isnull=False,
                             laboratorio__fdn__gt=20, laboratorio__rms__gt=0)
        .values_list("terreno_id", "hibrido_id", "laboratorio__rms")))
    amp = settings.DEMO_AMPLIFICACION
    w_sitio = {t: peso_entorno(d) for t, d in km_terreno.items() if t in e}
    e_punto = sum(w * e[t] for t, w in w_sitio.items()) / sum(w_sitio.values()) if w_sitio else 0.0
    base["entorno"] = {"indice": round(math.exp(amp * e_punto), 3), "amplificacion": amp}

    precios = precios_mercado or {}
    candidates = []
    for (h_id, h_nombre, h_marca), ciclos in por_hibrido.items():
        pesos = [peso_distancia(km_terreno[c["terreno_id"]]) for c in ciclos]
        prom = {k: _promedio_ponderado([c[f"laboratorio__{k}"] for c in ciclos], pesos) for k in _CAMPOS_LAB}
        hist_yield = prom["rms"]
        local = [(w_sitio[s], r[(h_id, s)]) for s in {c["terreno_id"] for c in ciclos} if (h_id, s) in r]
        r_punto = sum(w * v for w, v in local) / (sum(w for w, _ in local) + PESO_PREVIO)
        estimado = math.exp(g[h_id] + amp * (e_punto + r_punto))
        # Con un solo ciclo no hay desviación: se asume CV típico de 0.20.
        n_cy = len(ciclos)
        if n_cy > 1:
            var = sum(w * (c["laboratorio__rms"] - hist_yield) ** 2 for c, w in zip(ciclos, pesos)) / sum(pesos)
            cv = math.sqrt(var) / hist_yield
        else:
            cv = 0.20
        consistency = round(max(0.0, min(1.0, 1.0 - cv)), 4)

        brom = datos_milk2024(prom["ms"], prom["pc"], prom["gc"], prom["cen"], prom["fdn"], prom["cnf"], estimado)
        milk = calcular_metricas_milk2024(brom)
        econ = calcular_valor_ensilaje(brom, milk, precios)

        candidates.append({
            "hibrido": {"id": h_id, "nombre": h_nombre, "marca": h_marca},
            "n_ciclos_historicos": n_cy,
            "km_ensayo_mas_cercano": min(km_terreno[c["terreno_id"]] for c in ciclos),
            "rendimiento": {
                "estimado_dm_ha": round(estimado, 2),
                "historico_dm_ha": round(hist_yield, 2),
                "total_dm_plot": round(estimado * extension_ha, 2),
                "avg_dff": round(prom["dff"] or 65.0, 1),
            },
            "bromatologia": {k: round(brom[k], 2) for k in ("ms", "cp", "ee", "ash", "ndf")},
            "milk2024": milk,
            "analisis_economico": econ,
            "_leche_ton": milk["leche_ton"],
            "_rendimiento": estimado,
            "_ndf": brom["ndf"],
            "_consistency": consistency,
        })

    if not candidates:
        aviso = f"Los ensayos de {condicion.lower()} cercanos no tienen análisis de laboratorio completos."
    return {**base, "aviso": aviso, "ranking": _puntuar(candidates) if candidates else []}


# ---------------------------------------------------------------------------
# Composite score
# ---------------------------------------------------------------------------
def _minmax(vals: list[float]) -> list[float]:
    lo, hi = min(vals), max(vals)
    rng = hi - lo
    if rng < 1e-9:
        return [0.5] * len(vals)
    return [(v - lo) / rng for v in vals]


def _puntuar(candidates: list[dict]) -> list[dict]:
    """Normaliza cada señal entre los candidatos (min-max) y ordena por el puntaje ponderado."""
    lt_norms = _minmax([c["_leche_ton"] for c in candidates])
    y_norms = _minmax([c["_rendimiento"] for c in candidates])
    ndf_norms = _minmax([-c["_ndf"] for c in candidates])   # menos FDN, mejor
    con_norms = _minmax([c["_consistency"] for c in candidates])
    w_quality, w_yield, w_ndf, w_consistency = _W_QUALITY, _W_YIELD, _W_NDF, _W_CONSISTENCY

    ranking = []
    for c, lt_n, y_n, ndf_n, con_n in zip(candidates, lt_norms, y_norms, ndf_norms, con_norms):
        composite = (
            w_quality     * lt_n
            + w_yield       * y_n
            + w_ndf         * ndf_n
            + w_consistency * con_n
        )
        # Scale to a legible 0–10000 range (matches previous leche_ha score magnitude)
        score = round(composite * 10000, 1)

        entry = {k: v for k, v in c.items() if not k.startswith("_")}
        entry["score"] = score
        entry["score_breakdown"] = {
            "calidad_nutricional": round(lt_n * 10000 * w_quality, 1),
            "productividad":       round(y_n  * 10000 * w_yield,   1),
            "digestibilidad_ndf":  round(ndf_n * 10000 * w_ndf,    1),
            "consistencia":        round(con_n  * 10000 * w_consistency, 1),
        }
        ranking.append(entry)

    ranking.sort(key=lambda x: x["score"], reverse=True)
    return ranking
