from collections import defaultdict
from datetime import date, timedelta
from statistics import mean, median

import numpy as np
from django.core.management.base import BaseCommand, CommandError

from api.management.commands.calcular_panorama import _mas_reciente
from api.ml import panorama
from api.ml.celdas import fila_col, id_celda
from api.ml.ml_engine import _read_daymet_all, _read_smap_csv, estimar_humedad
from api.models import Ciclo


def _spearman(x, y):
    """Correlación de rangos (sin empates relevantes en estos datos)."""
    rx, ry = np.argsort(np.argsort(x)), np.argsort(np.argsort(y))
    return float(np.corrcoef(rx, ry)[0, 1])


def _dias_secos(fechas, indice, desde, hasta, umbral):
    return sum(1 for f, v in zip(fechas, indice) if desde <= f <= hasta and v < umbral)


class Command(BaseCommand):
    help = ('Solo lectura: compara el inicio de lluvias y la sequía en floración del panorama con las '
            'fechas de siembra y los rendimientos de los ensayos de temporal. Corre con una copia local '
            'de la base (DATABASE_URL=sqlite:///db.sqlite3).')

    def handle(self, *args, **opts):
        smap_path, daymet_path = _mas_reciente('*SPL3SMP-E-006-results.csv'), _mas_reciente('*DAYMET-004-results.csv')
        if not smap_path or not daymet_path:
            raise CommandError('Faltan los CSV de SMAP y Daymet en backend/data/.')

        ciclos = list(Ciclo.objects.filter(condicion='Temporal', fecha_siembra__isnull=False,
                                           laboratorio__rms__isnull=False)
                      .select_related('terreno__municipio', 'laboratorio', 'hibrido'))
        # Anomalía de rendimiento: cada ciclo contra el promedio de su híbrido en todos los ensayos de
        # temporal, para que la mezcla de híbridos de un año no pase por efecto del clima.
        por_hibrido = defaultdict(list)
        for c in ciclos:
            por_hibrido[c.hibrido_id].append(c.laboratorio.rms)
        sitios = defaultdict(list)
        for c in ciclos:
            if len(por_hibrido[c.hibrido_id]) >= 2:
                sitios[(c.terreno_id, c.year)].append(c)

        celdas = {clave: id_celda(*fila_col(cs[0].terreno.latitud_gps, cs[0].terreno.longitud_gps))
                  for clave, cs in sitios.items()}
        smap, daymet = _read_smap_csv(str(smap_path)), _read_daymet_all(str(daymet_path))
        series = {}
        for celda in set(celdas.values()):
            filas = smap[celda]
            sm, _ = estimar_humedad([d for d, _ in filas], np.array([v for _, v in filas], dtype=np.float64),
                                    daymet.get(celda, {}))
            series[celda] = ([date.fromisoformat(d) for d, _ in filas], panorama.indice_relativo(np.asarray(sm)))

        filas = []
        for (terreno, anio), cs in sorted(sitios.items(), key=lambda kv: (kv[0][1], kv[0][0])):
            fechas, indice = series[celdas[(terreno, anio)]]
            inicio = panorama.inicio_lluvias(fechas, indice).get(anio)
            dffs = [c.laboratorio.dff for c in cs if c.laboratorio.dff]
            filas.append({
                'sitio': f'{cs[0].terreno.municipio.nombre[:18]} {anio}', 'n': len(cs),
                'siembra': cs[0].fecha_siembra, 'inicio': inicio,
                'anomalia': mean(c.laboratorio.rms - mean(por_hibrido[c.hibrido_id]) for c in cs),
                'dff': round(median(dffs)) if dffs else panorama.DIAS_A_FLORACION,
                'fechas': fechas, 'indice': indice,
            })

        self.stdout.write(f'{len(ciclos)} ciclos de temporal, {len(filas)} sitio-año, {len(series)} celdas\n')
        self.stdout.write(f'Inicio de lluvias (meses {panorama.MESES_INICIO}) contra la siembra:')
        difs = []
        for f in filas:
            dif = (f['siembra'] - f['inicio']).days if f['inicio'] else None
            difs += [dif] if dif is not None else []
            self.stdout.write(f"  {f['sitio']:24} siembra {f['siembra']}  inicio {f['inicio']}  "
                              f"siembra-inicio {dif} d  anomalía {f['anomalia']:+.1f} t/ha")
        self.stdout.write(f'  mediana siembra-inicio: {median(difs)} d; entre 0 y 21 d: '
                          f'{sum(0 <= d <= 21 for d in difs)}/{len(difs)}\n')

        anomalias = [f['anomalia'] for f in filas]
        self.stdout.write('Días secos en floración contra la anomalía de rendimiento (Spearman; negativo = '
                          'más días secos, menos rendimiento):')
        self.stdout.write('  umbral  ventana=inicio+75±15  ventana=siembra+DFF±15')
        for umbral in (20, 30, 40, 50):
            r_inicio, r_siembra = [], []
            for f in filas:
                centro_i = (f['inicio'] or f['siembra']) + timedelta(days=panorama.DIAS_A_FLORACION)
                centro_s = f['siembra'] + timedelta(days=f['dff'])
                m = timedelta(days=panorama.MEDIA_VENTANA_FLORACION)
                r_inicio.append(_dias_secos(f['fechas'], f['indice'], centro_i - m, centro_i + m, umbral))
                r_siembra.append(_dias_secos(f['fechas'], f['indice'], centro_s - m, centro_s + m, umbral))
            self.stdout.write(f'  {umbral:6}  {_spearman(r_inicio, anomalias):+.2f}'
                              f'{"":17}{_spearman(r_siembra, anomalias):+.2f}')
