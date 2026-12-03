"""
hybrid_recommender.py: ranking de híbridos en el punto que marca el usuario.

1. El punto se convierte a su propia celda SMAP de 9 km (EASE-Grid 2.0, celdas.py), sin
   acercarlo a una parcela de referencia, y se lee su panorama de humedad (PanoramaCelda).
2. Se toman los ensayos de campo del mismo régimen (Riego / Temporal) a no más de
   RADIO_MAX_KM del punto. Alcance: completo hasta RADIO_COMPLETO_KM, extrapolado hasta
   RADIO_MAX_KM, fuera más lejos (sin ranking).
3. Por híbrido se promedian rendimiento y bromatología de esos ensayos, se corre MILK2024
   (datos_milk2024) y se puntúa.

La humedad no ajusta el rendimiento ni los pesos: el LSTM acierta el momento de humectación y
secado, no el nivel absoluto, y la sequía en floración no está validada (panorama.py). El panorama
se devuelve como contexto.
"""
from __future__ import annotations

from typing import Optional

from django.db.models import Avg, Count, StdDev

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


def _celda(lat: float, lon: float) -> dict:
    fila, col = fila_col(lat, lon)
    c_lat, c_lon = centro(fila, col)
    # Esquinas del píxel: la inversa de la proyección acepta medias filas y columnas.
    (n, o), (s, e) = centro(fila - 0.5, col - 0.5), centro(fila + 0.5, col + 0.5)
    return {"id": id_celda(fila, col), "lat": round(c_lat, 6), "lon": round(c_lon, 6),
            "limites": [[round(s, 6), round(o, 6)], [round(n, 6), round(e, 6)]]}


def recomendar_hibridos(lat: float, lon: float, extension_ha: float, has_irrigation: bool,
                        precios_mercado: Optional[dict] = None) -> dict:
    from ..models import Ciclo, PanoramaCelda, Terreno

    condicion = "Riego" if has_irrigation else "Temporal"
    celda = _celda(lat, lon)
    pan = PanoramaCelda.objects.filter(celda_id=celda["id"]).first()
    panorama = {
        "periodo": [pan.anio_inicio, pan.anio_fin],
        "inicio_lluvias": pan.resumen.get("inicio_lluvias"),
        "sequia_floracion": pan.resumen.get("sequia_floracion"),
        "bandas": pan.resumen.get("bandas"),   # P10/P50/P90 del índice por día del año (1-366)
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
        "ranking": [],
    }
    if alcance == "fuera":
        cerca = f" (el más cercano está a {km} km)" if km is not None else ""
        return {**base, "aviso": f"No hay ensayos de {condicion.lower()} a menos de {RADIO_MAX_KM} km "
                                 f"de este punto{cerca}; no se puede estimar un ranking."}
    aviso = None if alcance == "completo" else (
        f"El ensayo de {condicion.lower()} más cercano está a {km} km: el ranking se extrapola "
        f"desde ensayos a más de {RADIO_COMPLETO_KM} km.")

    ciclos_qs = (
        Ciclo.objects
        .filter(
            terreno_id__in=[e["terreno"] for e in cercanos],
            condicion__iexact=condicion,
            laboratorio__isnull=False,
            laboratorio__fdn__gt=20,    # sin FDN, leche_ton sale inflada
            laboratorio__rms__gt=0,
        )
        .values("hibrido__id", "hibrido__nombre", "hibrido__marca")
        .annotate(
            n_ciclos=Count("id"),
            avg_ms=Avg("laboratorio__ms"),
            avg_pc=Avg("laboratorio__pc"),
            avg_gc=Avg("laboratorio__gc"),
            avg_cen=Avg("laboratorio__cen"),
            avg_fdn=Avg("laboratorio__fdn"),
            avg_cnf=Avg("laboratorio__cnf"),
            avg_yield_dm=Avg("laboratorio__rms"),
            std_yield_dm=StdDev("laboratorio__rms"),
            avg_dff=Avg("laboratorio__dff"),
        )
    )

    precios = precios_mercado or {}
    candidates = []
    for item in ciclos_qs:
        hist_yield = float(item["avg_yield_dm"])
        # Con un solo ciclo no hay desviación: se asume CV típico de 0.20.
        n_cy = item["n_ciclos"]
        cv = float(item["std_yield_dm"] or 0.0) / hist_yield if n_cy > 1 else 0.20
        consistency = round(max(0.0, min(1.0, 1.0 - cv)), 4)

        brom = datos_milk2024(item["avg_ms"], item["avg_pc"], item["avg_gc"],
                              item["avg_cen"], item["avg_fdn"], item["avg_cnf"], hist_yield)
        milk = calcular_metricas_milk2024(brom)
        econ = calcular_valor_ensilaje(brom, milk, precios)

        candidates.append({
            "hibrido": {"id": item["hibrido__id"], "nombre": item["hibrido__nombre"],
                        "marca": item["hibrido__marca"]},
            "n_ciclos_historicos": n_cy,
            "rendimiento": {
                "historico_dm_ha": round(hist_yield, 2),
                "total_dm_plot": round(hist_yield * extension_ha, 2),
                "avg_dff": round(float(item["avg_dff"] or 65.0), 1),
            },
            "bromatologia": {k: round(brom[k], 2) for k in ("ms", "cp", "ee", "ash", "ndf")},
            "milk2024": milk,
            "analisis_economico": econ,
            "_leche_ton": milk["leche_ton"],
            "_rendimiento": hist_yield,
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
