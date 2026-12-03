from datetime import date

from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIRequestFactory

from .models import CambioRegistro, Ciclo, Estado, Hibrido, Municipio, ResultadoLaboratorio, Terreno
from .utils.location_recommender import cargar_historial_regional, calcular_relevancia_regional
from .views import OptimizarSemillaView
from .serializers import CicloSerializer
from .utils.milk_calculator import calcular_metricas_milk2024, datos_milk2024


class Milk2024Tests(SimpleTestCase):
    def test_igual_a_la_hoja_oficial(self):
        # Muestras de MILK2024-Spreadsheet.xlsx (hoja MILK2024_Metric): fila, entradas C..K
        # (rend. Mg/ha, almidón, starchD 7h, EE, PC, NDFom, NDFDom 30h, uNDF240, ceniza) y
        # resultado AW (kg leche / t MS). Cada fila varía una entrada respecto a la 38.
        muestras = [
            (38, (10, 37.1, 76.8, 3.5, 7.4, 35.6, 64.2, 7.9, 3.8), 1625.7882),
            (46, (10, 37.1, 76.8, 3.5, 7.4, 35.6, 55, 7.9, 3.8), 1568.5695),
            (44, (10, 37.1, 76.8, 3.5, 7.4, 35.6, 75, 7.9, 3.8), 1717.2485),
            (40, (10, 37.1, 76.8, 3.5, 7.4, 39, 64.2, 7.9, 3.8), 1594.7453),
            (62, (10, 37.1, 76.8, 3.5, 7.4, 35.6, 64.2, 7.9, 5), 1599.8214),
            (54, (10, 37.1, 65, 3.5, 7.4, 35.6, 64.2, 7.9, 3.8), 1612.5387),
            (56, (10, 37.1, 76.8, 3, 7.4, 35.6, 64.2, 7.9, 3.8), 1614.5322),
            (50, (10, 33, 76.8, 3.5, 7.4, 35.6, 64.2, 7.9, 3.8), 1616.9469),
            (60, (10, 37.1, 76.8, 3.5, 6.5, 35.6, 64.2, 7.9, 3.8), 1620.5183),
        ]
        for fila, (rend, almidon, almidon_d, ee, pc, fdn, fdnd, undf, ceniza), leche_ton in muestras:
            with self.subTest(fila=fila):
                r = calcular_metricas_milk2024(dict(
                    yield_dm=rend, starch=almidon, starch_d=almidon_d, ee=ee, cp=pc,
                    ndf=fdn, ndfd=fdnd, undf240=undf, ash=ceniza,
                ))
                self.assertAlmostEqual(r['leche_ton'], leche_ton, delta=0.01)
                self.assertAlmostEqual(r['leche_ha'], leche_ton * rend, delta=0.1)

    def test_serializer_usa_el_mismo_calculo(self):
        # GC falta en 126 filas del dataset: debe caer al fallback, igual que en las vistas.
        ciclo = Ciclo()
        ResultadoLaboratorio(ciclo=ciclo, ms=40.0, pc=7.5, gc=None, cen=5.0, fdn=48.0, cnf=38.0, rms=21.0)
        esperado = calcular_metricas_milk2024(datos_milk2024(40.0, 7.5, None, 5.0, 48.0, 38.0, 21.0))
        self.assertEqual(datos_milk2024(40.0, 7.5, None, 5.0, 48.0, 38.0, 21.0)['ee'], 3.2)
        self.assertEqual(CicloSerializer().get_leche_ha(ciclo), esperado['leche_ha'])
        self.assertIsNone(CicloSerializer().get_leche_ha(Ciclo()))

    def test_almidon_no_supera_cnf(self):
        # 163 de 965 muestras tienen CNF < 30 %: el almidón no puede exceder los CNF.
        self.assertEqual(datos_milk2024(40, 7, 2, 5, 60, 25.0, 20)['starch'], 25.0)
        self.assertEqual(datos_milk2024(40, 7, 2, 5, 45, 40.0, 20)['starch'], 30.0)
        self.assertEqual(datos_milk2024(40, 7, 2, 5, 45, None, 20)['starch'], 30.0)


class AlmidonMedidoTests(SimpleTestCase):
    def test_usa_el_almidon_medido_y_si_no_lo_estima(self):
        from .utils.milk_calculator import datos_milk2024
        self.assertEqual(datos_milk2024(56.1, 6.72, 2.57, 4.04, 40.5, 46.2, 22.9, alm=27.7)['starch'], 27.7)
        self.assertEqual(datos_milk2024(56.1, 6.72, 2.57, 4.04, 40.5, 25.0, 22.9)['starch'], 25.0)  # min(30, CNF)


class ValidacionPreciosTests(SimpleTestCase):
    def test_precio_no_numerico_da_400(self):
        from rest_framework.test import APIRequestFactory
        from .views import RecomendacionHumedadView
        req = APIRequestFactory().post(
            '/api/recomendacion-humedad/', {'lat': 20.7, 'lon': -102.8, 'precio_leche': 'abc'}, format='json'
        )
        resp = RecomendacionHumedadView.as_view()(req)
        self.assertEqual(resp.status_code, 400)
        self.assertIn('precio_leche', resp.data)


class EconomiaEnsilajeTests(SimpleTestCase):
    def test_escenarios_con_precios_por_defecto(self):
        from .utils.milk_calculator import calcular_valor_ensilaje
        # 20 t MS/ha, 30 000 kg leche/ha; precios por defecto (MXN): ensilaje 2800/t,
        # costo 1800/t, leche 10.50, transporte 150/t, costo lechería 3.5 por litro.
        r = calcular_valor_ensilaje({'yield_dm': 20.0}, {'leche_ha': 30000.0, 'leche_ton': 1500.0})
        self.assertEqual(r['escenario_venta']['utilidad_neta_ha'], 20000.0)        # 56000 - 36000
        self.assertEqual(r['escenario_uso_propio']['utilidad_neta_ha'], 174000.0)  # 315000 - 36000 - 105000
        self.assertEqual(r['escenario_compra']['utilidad_neta_ha'], 151000.0)      # 315000 - 59000 - 105000
        self.assertEqual(r['recomendacion']['mejor_opcion'], 'uso_propio')


class PuntuacionHibridosTests(SimpleTestCase):
    @staticmethod
    def candidato(nombre, leche_ton, rendimiento):
        return {'hibrido': {'nombre': nombre}, '_leche_ton': leche_ton, '_rendimiento': rendimiento,
                '_ndf': 45.0, '_consistency': 0.8}

    def test_pesos_fijos(self):
        from .utils.hybrid_recommender import _puntuar
        # A rinde más, B tiene mejor calidad nutricional: rendimiento 0.35 > calidad 0.30.
        ranking = _puntuar([self.candidato('A', 1300, 25), self.candidato('B', 1500, 18)])
        self.assertEqual([h['hibrido']['nombre'] for h in ranking], ['A', 'B'])

    def test_mejor_en_todo_obtiene_puntaje_maximo(self):
        from .utils.hybrid_recommender import _puntuar
        mejor = dict(self.candidato('M', 1500, 25), _ndf=40.0, _consistency=0.9)
        ranking = _puntuar([mejor, self.candidato('P', 1300, 18)])
        self.assertEqual(ranking[0]['score'], 10000.0)  # los pesos suman 1
        self.assertEqual(ranking[1]['score'], 0.0)


class RecomendacionEnPuntoTests(TestCase):
    """Ensayo de temporal en (21.0, -102.5) y otro a ~111 km en (22.0, -102.5)."""

    @classmethod
    def setUpTestData(cls):
        from .ml.celdas import fila_col, id_celda
        from .models import PanoramaCelda
        municipio = Municipio.objects.create(estado=Estado.objects.create(nombre='Jalisco'), nombre='San Miguel el Alto')
        for lat, nombre in ((21.0, 'Cerca'), (22.0, 'Lejos')):
            terreno = Terreno.objects.create(municipio=municipio, latitud_gps=lat, longitud_gps=-102.5)
            ciclo = Ciclo.objects.create(terreno=terreno, hibrido=Hibrido.objects.create(nombre=nombre),
                                         year=2024, condicion='Temporal')
            ResultadoLaboratorio.objects.create(ciclo=ciclo, rms=24, ms=35, pc=8.5, gc=3.2, cen=4, fdn=42, cnf=38)
        cls.celda = id_celda(*fila_col(21.05, -102.5))
        PanoramaCelda.objects.create(celda_id=cls.celda, anio_inicio=2015, anio_fin=2025, modelo='lstm_frozen',
                                     resumen={'inicio_lluvias': {'mediana': '06-24'}})

    def post(self, **datos):
        from rest_framework.test import APIClient
        return APIClient().post('/api/recomendacion-humedad/', {'extension_ha': 2, **datos}, format='json')

    def test_usa_la_celda_del_punto_y_solo_ensayos_cercanos(self):
        r = self.post(lat=21.05, lon=-102.5)  # ~5.6 km del ensayo cercano
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['celda']['id'], self.celda)
        self.assertEqual(r.data['panorama']['inicio_lluvias']['mediana'], '06-24')
        self.assertEqual(r.data['alcance'], 'completo')
        self.assertEqual([h['hibrido']['nombre'] for h in r.data['ranking']], ['Cerca'])
        self.assertEqual(r.data['ranking'][0]['rendimiento']['total_dm_plot'], 48.0)

    def test_extrapolado_y_fuera(self):
        r = self.post(lat=21.3, lon=-102.5)  # ~33 km
        self.assertEqual(r.data['alcance'], 'extrapolado')
        self.assertIsNone(r.data['panorama'])
        self.assertEqual(len(r.data['ranking']), 1)
        self.assertEqual(self.post(lat=21.5, lon=-102.5).data['ranking'], [])  # ~55 km de ambos

    def test_ignora_ensayos_de_riego(self):
        terreno = Terreno.objects.create(municipio=Municipio.objects.first(), latitud_gps=21.5, longitud_gps=-102.5)
        ciclo = Ciclo.objects.create(terreno=terreno, hibrido=Hibrido.objects.create(nombre='Riego'),
                                     year=2024, condicion='Riego')
        ResultadoLaboratorio.objects.create(ciclo=ciclo, rms=30, ms=35, pc=8.5, gc=3.2, cen=4, fdn=42, cnf=38)
        r = self.post(lat=21.5, lon=-102.5)  # sobre el ensayo de riego, ~55 km de los de temporal
        self.assertEqual(r.data['alcance'], 'fuera')
        self.assertEqual(r.data['ranking'], [])

    def test_coordenadas_fuera_de_rango(self):
        self.assertEqual(self.post(lat=95, lon=-102.5).status_code, 400)


class GestionUsuariosTests(TestCase):
    def test_registro_nuevo_es_investigador(self):
        from .auth_utils import create_user
        self.assertEqual(create_user(name='Ana', email='Ana@Ejemplo.mx', password='x').role, 'INVESTIGADOR')

    def test_primer_jefe_no_se_puede_eliminar(self):
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIClient
        User = get_user_model()
        primero = User.objects.create(username='a@x.mx', email='a@x.mx', role='JEFE')
        otro = User.objects.create(username='b@x.mx', email='b@x.mx', role='JEFE')
        client = APIClient()
        client.force_authenticate(User.objects.get(role='SADMIN'))
        self.assertEqual(client.delete(f'/api/users/{primero.pk}/').status_code, 400)
        self.assertEqual(client.delete(f'/api/users/{otro.pk}/').status_code, 204)


class LstmBatchTests(SimpleTestCase):
    def test_batch_igual_a_un_dia_a_la_vez(self):
        import numpy as np
        from .ml import ml_engine as E
        if not E._TORCH:
            self.skipTest('torch no instalado')
        import torch
        torch.manual_seed(0)
        model = E._SoilMoistureLSTM().eval()
        X = np.random.default_rng(0).random((30, E.N_FEATURES), dtype=np.float32)
        esperado = []
        with torch.no_grad():
            for t in range(len(X)):  # los 14 días ANTERIORES a t (como en el entrenamiento), ceros al inicio
                w = np.vstack([np.zeros((E.LOOKBACK, E.N_FEATURES), np.float32), X[:t]])[-E.LOOKBACK:]
                esperado.append(float(model(torch.from_numpy(w)[None])[0, -1, 0]) * 0.31 + 0.04)
        np.testing.assert_allclose(E._lstm_predict(model, X, None), np.clip(esperado, 0.01, 0.70), atol=1e-6)


class CeldasEaseGridTests(SimpleTestCase):
    def test_pixel_igual_al_de_appeears(self):
        from .ml.celdas import centro, fila_col
        # (lat, lon) -> (Line_Y, Sample_X) que reportó AppEEARS para SPL3SMP_E 9 km en 2024
        referencia = [
            (20.740333, -102.834666, 524, 826), (21.479897, -102.280986, 514, 832),
            (21.131055, -102.454666, 519, 830), (21.2645, -102.036666, 517, 835),
            (21.393667, -102.341833, 515, 831), (20.951, -102.168, 521, 833),
            (21.042833, -102.949666, 520, 825), (20.876222, -102.715194, 522, 827),
            (21.047, -102.623333, 520, 828), (20.753597, -103.113566, 524, 823),
            (20.6945, -102.5865, 525, 829),
        ]
        for lat, lon, fila, col in referencia:
            self.assertEqual(fila_col(lat, lon), (fila, col))
            self.assertEqual(fila_col(*centro(fila, col)), (fila, col))


class SolicitudAppeearsTests(SimpleTestCase):
    def test_tareas_bajo_el_limite_y_sin_huecos(self):
        from datetime import date, datetime, timedelta
        from .management.commands.solicitar_appeears import CAPAS, MAX_VALORES, dividir_tareas
        celdas = [{'id': f'M09_{i}', 'lat': 21.0, 'lon': -102.5} for i in range(311)]
        tareas = dividir_tareas(celdas, date(2015, 4, 1), date(2025, 12, 31), 'prueba')
        leer = lambda t, k: datetime.strptime(t['params']['dates'][0][k], '%m-%d-%Y').date()  # MM-DD-AAAA
        for producto in {p for p, _ in CAPAS}:
            propias = [t for t in tareas if t['params']['layers'][0]['product'] == producto]
            self.assertTrue(all({l['product'] for l in t['params']['layers']} == {producto} for t in propias))
            self.assertEqual(leer(propias[0], 'startDate'), date(2015, 4, 1))
            self.assertEqual(leer(propias[-1], 'endDate'), date(2025, 12, 31))
            for a, b in zip(propias, propias[1:]):
                self.assertEqual(leer(b, 'startDate'), leer(a, 'endDate') + timedelta(days=1))
            for t in propias:
                dias = (leer(t, 'endDate') - leer(t, 'startDate')).days + 1
                self.assertLessEqual(len(celdas) * len(t['params']['layers']) * dias, MAX_VALORES)
        self.assertEqual(tareas[0]['params']['coordinates'][0],
                         {'id': 'M09_0', 'category': 'altos', 'latitude': 21.0, 'longitude': -102.5})


class PanoramaTests(SimpleTestCase):
    def test_inicio_de_lluvias_y_racha_seca(self):
        from datetime import date, timedelta
        import numpy as np
        from .ml.panorama import resumir_celda
        # Tres años secos (0.10) que se humedecen (0.30) desde una fecha conocida hasta el 31 oct;
        # en 2018 una racha seca de 12 días cae en la floración (inicio + 75 días).
        humedo_desde = {2017: date(2017, 6, 20), 2018: date(2018, 7, 1), 2019: date(2019, 6, 25)}
        fechas = [date(2017, 1, 1) + timedelta(days=i) for i in range(365 * 3)]
        sm = np.array([0.30 if humedo_desde[f.year] <= f <= date(f.year, 10, 31) else 0.10 for f in fechas])
        sequia = date(2018, 7, 4) + timedelta(days=70)
        sm[[i for i, f in enumerate(fechas) if sequia <= f < sequia + timedelta(days=12)]] = 0.10

        r = resumir_celda(fechas, sm)
        # La media de 7 días cruza 50 al 4.º día húmedo
        self.assertEqual(r['inicio_lluvias']['por_anio'], {'2017': '2017-06-23', '2018': '2018-07-04', '2019': '2019-06-28'})
        self.assertEqual((r['inicio_lluvias']['temprana'], r['inicio_lluvias']['tardia']), ('06-23', '07-04'))
        self.assertEqual(r['sequia_floracion']['por_anio'], {'2017': False, '2018': True, '2019': False})
        self.assertEqual(r['sequia_floracion']['probabilidad'], 0.33)
        self.assertEqual(r['bandas']['p50'][date(2017, 8, 15).timetuple().tm_yday - 1], 100.0)  # agosto: húmedo
        self.assertEqual(r['bandas']['p50'][14], 0.0)                                           # enero: seco


# Pruebas de Ramón Toribio (rama arreglos del repo del hackathon IBM, a1b3fb5)
class OptimizarSemillaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.estado = Estado.objects.create(nombre='Jalisco')
        cls.municipio = Municipio.objects.create(estado=cls.estado, nombre='Tepatitlán de Morelos')
        cls.vecino = Municipio.objects.create(estado=cls.estado, nombre='Arandas')
        cls.local = Terreno.objects.create(municipio=cls.municipio, latitud_gps=20.8, longitud_gps=-102.7, altitud=1800)
        cls.regional = Terreno.objects.create(municipio=cls.vecino, latitud_gps=20.7, longitud_gps=-102.3, altitud=1900)
        cls.hibrido = cls.agregar_hibrido('Inicial')

    @classmethod
    def agregar_hibrido(cls, nombre):
        hibrido = Hibrido.objects.create(nombre=nombre)
        for terreno in (cls.local, cls.regional):
            ciclo = Ciclo.objects.create(
                hibrido=hibrido, terreno=terreno, year=2024, condicion='Riego',
                fecha_siembra=date(2024, 5, 15), fecha_cosecha=date(2024, 9, 15),
            )
            ResultadoLaboratorio.objects.create(ciclo=ciclo, rms=24, ms=35, pc=8.5, gc=3.2, cen=4, fdn=42)
        return hibrido

    def consultar(self, **ubicacion):
        request = APIRequestFactory().post('/optimizar-semilla/', {'regimen_hidrico': 'Riego', **ubicacion}, format='json')
        return OptimizarSemillaView.as_view()(request)

    def test_historial_se_carga_en_una_consulta_y_calculo_no_consulta_bd(self):
        with self.assertNumQueries(1):
            historial = cargar_historial_regional([self.hibrido.pk])
        with self.assertNumQueries(0):
            relevancia = calcular_relevancia_regional(
                self.hibrido.pk, self.estado.pk, self.municipio.pk,
                20.8, -102.7, 1800, historial=historial[self.hibrido.pk],
            )
        self.assertEqual(relevancia['muestras_locales'], 1)
        self.assertEqual(relevancia['muestras_regionales'], 1)
        self.assertEqual(relevancia['desglose_scores'], {'local': 55.0, 'regional': 63.2, 'climatico': 100.0, 'altitud': 100.0})
        self.assertEqual(relevancia['score'], 71.0)

    def test_consultas_no_crecen_con_numero_de_hibridos(self):
        ubicacion = {'estado_id': self.estado.pk, 'municipio_id': self.municipio.pk}
        with self.assertNumQueries(4):
            respuesta = self.consultar(**ubicacion)
        self.assertEqual(respuesta.status_code, 200)
        for indice in range(10):
            self.agregar_hibrido(f'Híbrido {indice}')
        with self.assertNumQueries(4):
            respuesta = self.consultar(**ubicacion)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.data), 11)
        self.assertTrue(all('relevancia_regional' in h for h in respuesta.data))

    def test_sin_ubicacion(self):
        with self.assertNumQueries(2):
            respuesta = self.consultar()
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn('relevancia_regional', respuesta.data[0])

    def test_solo_estado(self):
        with self.assertNumQueries(3):
            respuesta = self.consultar(estado_id=self.estado.pk)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data[0]['relevancia_regional']['muestras_regionales'], 2)

    def test_municipio_sin_historial(self):
        municipio = Municipio.objects.create(estado=self.estado, nombre='Sin muestras')
        respuesta = self.consultar(estado_id=self.estado.pk, municipio_id=municipio.pk)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data[0]['relevancia_regional']['muestras_locales'], 0)

    def test_identificadores_invalidos(self):
        for valor in ('invalido', -1, 0, {}):
            with self.assertNumQueries(0):
                respuesta = self.consultar(municipio_id=valor)
            self.assertEqual(respuesta.status_code, 400)


class RegistroCiclosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from .auth_utils import create_user
        municipio = Municipio.objects.create(estado=Estado.objects.create(nombre='Jalisco'), nombre='Arandas')
        terreno = Terreno.objects.create(municipio=municipio, latitud_gps=20.7, longitud_gps=-102.3)
        cls.ciclo = Ciclo.objects.create(hibrido=Hibrido.objects.create(nombre='H1'), terreno=terreno,
                                         year=2023, condicion='Riego')
        ResultadoLaboratorio.objects.create(ciclo=cls.ciclo, rms=24, ms=35, pc=8.5, gc=3.2, cen=4, fdn=42)
        cls.investigador = create_user(name='Ana', email='ana@ejemplo.mx', password='x')
        cls.jefe = create_user(name='Beto', email='beto@ejemplo.mx', password='x')
        cls.jefe.role = 'JEFE'
        cls.jefe.save()

    def patch(self, usuario, datos):
        from rest_framework.test import APIClient
        client = APIClient()
        if usuario:
            client.force_authenticate(usuario)
        return client.patch(f'/api/ciclos/{self.ciclo.pk}/', datos, format='json'), client

    def test_solo_jefe_o_sadmin_corrige(self):
        self.assertEqual(self.patch(None, {'year': 2024})[0].status_code, 401)
        self.assertEqual(self.patch(self.investigador, {'year': 2024})[0].status_code, 403)
        self.assertEqual(CambioRegistro.objects.count(), 0)

    def test_correccion_registra_solo_campos_cambiados(self):
        resp, client = self.patch(self.jefe, {'year': 2024, 'condicion': 'Riego', 'laboratorio': {'ms': 36, 'pc': 8.5}})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['year'], 2024)
        self.assertEqual(resp.data['laboratorio_info']['ms'], 36)
        self.assertIsNotNone(resp.data['leche_ha'])
        cambios = client.get(f'/api/ciclos/{self.ciclo.pk}/cambios/').data
        self.assertEqual(sorted((c['campo'], c['valor_anterior'], c['valor_nuevo']) for c in cambios),
                         [('laboratorio.ms', '35.0', '36.0'), ('year', '2023', '2024')])
        self.assertEqual(cambios[0]['usuario'], 'beto@ejemplo.mx')

    def test_valor_invalido_no_cambia_nada(self):
        resp, _ = self.patch(self.jefe, {'year': 2025, 'laboratorio': {'ms': 'abc'}})
        self.assertEqual(resp.status_code, 400)
        self.ciclo.refresh_from_db()
        self.assertEqual(self.ciclo.year, 2023)
        self.assertEqual(CambioRegistro.objects.count(), 0)


class CapturaCiclosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from .auth_utils import create_user
        municipio = Municipio.objects.create(estado=Estado.objects.create(nombre='Jalisco'), nombre='Arandas')
        cls.terreno = Terreno.objects.create(municipio=municipio, latitud_gps=20.7, longitud_gps=-102.3)
        Hibrido.objects.create(nombre='P4082W', marca='Pioneer')
        cls.investigador = create_user(name='Ana', email='ana@ejemplo.mx', password='x')

    def post(self, usuario, datos):
        from rest_framework.test import APIClient
        client = APIClient()
        if usuario:
            client.force_authenticate(usuario)
        return client.post('/api/ciclos/', datos, format='json')

    def datos(self, **extra):
        return {'terreno': self.terreno.pk, 'hibrido_nombre': 'p4082w', 'hibrido_marca': 'pioneer',
                'year': 2026, 'condicion': 'Temporal', 'fecha_siembra': '2026-06-20', **extra}

    def test_requiere_sesion(self):
        self.assertEqual(self.post(None, self.datos()).status_code, 401)
        self.assertEqual(Ciclo.objects.count(), 0)

    def test_captura_con_laboratorio_reusa_hibrido(self):
        lab = {'rms': 24, 'ms': 35, 'pc': 8.5, 'gc': 3.2, 'cen': 4, 'fdn': 42, 'cnf': 38}
        resp = self.post(self.investigador, self.datos(laboratorio=lab))
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(Hibrido.objects.count(), 1)
        self.assertEqual(resp.data['hibrido_nombre'], 'P4082W')
        self.assertEqual(resp.data['laboratorio_info']['ms'], 35)
        self.assertIsNotNone(resp.data['leche_ha'])

    def test_sin_composicion_no_estima_leche(self):
        resp = self.post(self.investigador, self.datos(laboratorio={'ms': 51.8, 'rms': 20.5}))
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['laboratorio_info']['rms'], 20.5)
        self.assertIsNone(resp.data['leche_ha'])

    def test_hibrido_nuevo_y_sin_laboratorio(self):
        resp = self.post(self.investigador, self.datos(hibrido_nombre='Experimental 1', hibrido_marca='',
                                                       laboratorio={'ms': None}))
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(Hibrido.objects.count(), 2)
        self.assertFalse(ResultadoLaboratorio.objects.exists())

    def test_cosecha_antes_de_siembra_no_guarda(self):
        resp = self.post(self.investigador, self.datos(fecha_cosecha='2026-05-01'))
        self.assertEqual(resp.status_code, 400)
        self.assertIn('fecha_cosecha', resp.data)
        self.assertEqual(Ciclo.objects.count(), 0)


class ImportarCiclosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from .auth_utils import create_user
        municipio = Municipio.objects.create(estado=Estado.objects.create(nombre='Jalisco'), nombre='Zapotlanejo')
        cls.terreno = Terreno.objects.create(municipio=municipio, latitud_gps=20.75, longitud_gps=-103.11)
        cls.investigador = create_user(name='Ana', email='ana@ejemplo.mx', password='x')

    def importar(self, texto):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(self.investigador)
        archivo = SimpleUploadedFile('datos.csv', texto.encode('utf-8'), content_type='text/csv')
        return client.post('/api/ciclos/importar/', {'archivo': archivo}, format='multipart')

    def csv(self, *filas):
        cab = 'terreno,hibrido_marca,hibrido_nombre,year,condicion,fecha_siembra,fecha_cosecha,pem,dff,ms,pc,gc,cen,fdn,cnf,rms\n'
        return cab + ''.join(f'{self.terreno.pk},{f}\n' for f in filas)

    def test_importa_y_no_duplica(self):
        datos = self.csv('NOVASEM,NA975,2025,Temporal,2025-07-06,2025-11-17,90.2,69,56.1,6.72,2.57,4.04,40.5,46.2,22.9',
                         'ASPROS,Cromo,2025,Temporal,2025-07-06,2025-11-17,90.9,71,51.8,,,,,,20.5')
        resp = self.importar(datos)
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['creados'], 2)
        self.assertEqual(ResultadoLaboratorio.objects.get(ciclo__hibrido__nombre='Cromo').rms, 20.5)
        self.assertEqual(self.importar(datos).data, {'creados': 0, 'omitidos': 2, 'errores': []})
        self.assertEqual(Ciclo.objects.count(), 2)

    def test_fila_invalida_no_guarda_nada(self):
        resp = self.importar(self.csv('NOVASEM,NA975,2025,Temporal,,,,,,,,,,,22.9',
                                      'ASPROS,Cromo,2025,Sequía,,,,,,,,,,,20.5'))
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['errores'][0]['fila'], 3)
        self.assertEqual(Ciclo.objects.count(), 0)


class DaymetOrnlTests(SimpleTestCase):
    def test_bisiesto_omite_31_de_diciembre(self):
        from .management.commands.solicitar_appeears import filas_ornl
        datos = {'data': {'year': [2016.0, 2016.0, 2016.0], 'yday': [60.0, 365.0, 1.0],
                          'prcp (mm/day)': [1.5, 0.0, 2.0], 'tmax (deg c)': [25.0, 20.0, 21.0],
                          'tmin (deg c)': [8.0, 2.0, 3.0]}}
        filas = list(filas_ornl({'id': 'M09_1_2', 'lat': 21.0, 'lon': -102.0}, datos))
        self.assertEqual([f[4] for f in filas], ['2016-02-29', '2016-12-30', '2016-01-01'])

    def test_parte_ornl_se_une_y_se_lee_como_appeears(self):
        import csv
        import tempfile
        from pathlib import Path
        from .management.commands.solicitar_appeears import ENCABEZADO_DAYMET, filas_ornl, unir_partes
        from .ml.ml_engine import _read_daymet_all
        datos = {'data': {'year': [2024.0], 'yday': [18.0], 'prcp (mm/day)': [3.2],
                          'tmax (deg c)': [24.1], 'tmin (deg c)': [6.5]}}
        with tempfile.TemporaryDirectory() as d:
            ornl, appeears, unido = Path(d) / 'p1.csv', Path(d) / 'p2.csv', Path(d) / 'unido.csv'
            with open(ornl, 'w', newline='') as fh:
                w = csv.writer(fh); w.writerow(ENCABEZADO_DAYMET)
                w.writerows(filas_ornl({'id': 'M09_1_2', 'lat': 21.0, 'lon': -102.0}, datos))
            appeears.write_text(','.join(ENCABEZADO_DAYMET) + '\n'
                                'altos,M09_1_2,21.0,-102.0,2024-01-19,na,7212.0,4311.0,0.0,24.85,6.77\n')
            unir_partes([ornl, appeears], unido)
            dias = _read_daymet_all(str(unido))['M09_1_2']
        self.assertEqual(dias['2024-01-18'], {'Precipitation': 3.2, 'T_Max': 24.1, 'T_Min': 6.5})
        self.assertEqual(dias['2024-01-19']['T_Max'], 24.85)


class DescargaAppeearsTests(SimpleTestCase):
    def test_une_un_producto_solo_cuando_tiene_todas_sus_partes(self):
        import os
        import tempfile
        from pathlib import Path
        from unittest import mock
        from django.core.management.base import OutputWrapper
        from .management.commands import solicitar_appeears as m

        estados = {'t1': 'done', 't2': 'processing'}
        partes = {'t1': b'ID,Date,v\nA,2015-04-01,1\n', 't2': b'ID,Date,v\nA,2021-11-06,2\n'}

        def get(url, **kw):
            r = mock.MagicMock(status_code=200)
            if '/task/' in url:
                tid = url.rsplit('/', 1)[1]
                r.json.return_value = {'status': estados[tid], 'task_name': f'X-SPL3SMP_E-{tid}'}
            elif url.endswith(('/t1', '/t2')):
                r.json.return_value = {'files': [{'file_id': 'f', 'file_name': 'X-SPL3SMP-E-006-results.csv'}]}
            else:
                tid = url.split('/bundle/')[1].split('/')[0]
                r.__enter__.return_value = r
                r.iter_content.return_value = [partes[tid]]
            return r

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(m, 'DATA_DIR', Path(d)), mock.patch.object(m, 'PARTES_DIR', Path(d) / 'partes'), \
                mock.patch.object(m.requests, 'get', side_effect=get):
            cmd = m.Command(); cmd.stdout = OutputWrapper(open(os.devnull, 'w'))
            self.assertFalse(cmd._avanzar(['t1', 't2'], 'X', {}))          # t2 sin terminar: no se une
            self.assertFalse((Path(d) / 'X-SPL3SMP-E-006-results.csv').exists())
            estados['t2'] = 'done'
            self.assertTrue(cmd._avanzar(['t1', 't2'], 'X', {}))           # t1 no se vuelve a descargar
            unido = (Path(d) / 'X-SPL3SMP-E-006-results.csv').read_text()
            self.assertEqual(unido, 'ID,Date,v\nA,2015-04-01,1\nA,2021-11-06,2\n')


class PanoramaApiTests(TestCase):
    """Ensayo en (21.0, -102.5); 0.01° de latitud ≈ 1.11 km."""

    @classmethod
    def setUpTestData(cls):
        from .ml.celdas import fila_col, id_celda
        from .models import PanoramaCelda
        estado = Estado.objects.create(nombre='Jalisco')
        municipio = Municipio.objects.create(estado=estado, nombre='San Miguel el Alto')
        Terreno.objects.create(municipio=municipio, latitud_gps=21.0, longitud_gps=-102.5, altitud=1900)
        Terreno.objects.create(municipio=municipio, latitud_gps=0, longitud_gps=0)  # sin coordenadas: se ignora
        cls.celda_cercana = id_celda(*fila_col(21.09, -102.5))
        PanoramaCelda.objects.create(celda_id=cls.celda_cercana, anio_inicio=2015, anio_fin=2025, modelo='lstm_frozen',
                                     resumen={'bandas': {'p50': [50.0] * 366}, 'inicio_lluvias': {'mediana': '06-24'},
                                              'sequia_floracion': {'probabilidad': 0.18}})

    def get(self, **params):
        from rest_framework.test import APIClient
        return APIClient().get('/api/panorama/', params)

    def test_completo_con_panorama(self):
        r = self.get(lat=21.09, lon=-102.5)  # ~10 km
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['alcance'], 'completo')
        self.assertAlmostEqual(r.data['km_ensayo'], 10.0, delta=0.2)
        self.assertEqual(r.data['celda']['id'], self.celda_cercana)
        self.assertEqual(r.data['inicio_lluvias']['mediana'], '06-24')
        self.assertEqual(r.data['periodo'], [2015, 2025])

    def test_extrapolado_sin_panorama_calculado(self):
        r = self.get(lat=21.30, lon=-102.5)  # ~33 km, otra celda sin panorama
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.data['alcance'], 'extrapolado')

    def test_fuera_del_area(self):
        r = self.get(lat=22.0, lon=-102.5)  # ~111 km
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['alcance'], 'fuera')
        self.assertNotIn('celda', r.data)

    def test_coordenadas_invalidas(self):
        self.assertEqual(self.get(lat='abc', lon=-102.5).status_code, 400)
        self.assertEqual(self.get(lon=-102.5).status_code, 400)
        self.assertEqual(self.get(lat=95, lon=-102.5).status_code, 400)


class MapaEstadisticasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        municipio = Municipio.objects.create(estado=Estado.objects.create(nombre='Jalisco'), nombre='Acatic')
        terreno = Terreno.objects.create(municipio=municipio, latitud_gps=20.74, longitud_gps=-102.83)
        hibrido = Hibrido.objects.create(nombre='H1', marca='Asgrow')
        for anio in (2022, 2023, 2024):
            Ciclo.objects.create(terreno=terreno, hibrido=hibrido, year=anio, condicion='Temporal')

    def total(self, **params):
        from rest_framework.test import APIClient
        r = APIClient().get('/api/mapa-estadisticas/', params)
        self.assertEqual(r.status_code, 200)
        return sum(f['properties']['total_ciclos'] for f in r.data['features'])

    def test_filtros_con_varios_valores(self):
        self.assertEqual(self.total(), 3)
        self.assertEqual(self.total(year='2023'), 1)
        self.assertEqual(self.total(year='2022,2024'), 2)
        self.assertEqual(self.total(year='2024', marca='asgrow,Pioneer', condicion='Temporal'), 1)
        self.assertEqual(self.total(condicion='Riego'), 0)


class PonderacionPorDistanciaTests(TestCase):
    """Un híbrido en dos ensayos a ~22 km entre sí: 20 t/ha en (21.0, -102.5) y 30 t/ha en (21.2, -102.5)."""

    @classmethod
    def setUpTestData(cls):
        municipio = Municipio.objects.create(estado=Estado.objects.create(nombre='Jalisco'), nombre='Jalostotitlán')
        hibrido = Hibrido.objects.create(nombre='H')
        for lat, rms in ((21.0, 20), (21.2, 30)):
            terreno = Terreno.objects.create(municipio=municipio, latitud_gps=lat, longitud_gps=-102.5)
            ciclo = Ciclo.objects.create(terreno=terreno, hibrido=hibrido, year=2024, condicion='Temporal')
            ResultadoLaboratorio.objects.create(ciclo=ciclo, rms=rms, ms=35, pc=8.5, gc=3.2, cen=4, fdn=42, cnf=38)

    def rendimiento(self, lat):
        from .utils.hybrid_recommender import recomendar_hibridos
        return recomendar_hibridos(lat, -102.5, 1)['ranking'][0]['rendimiento']['historico_dm_ha']

    def test_pesos(self):
        from .utils.hybrid_recommender import peso_distancia
        self.assertEqual(peso_distancia(0), 1.0)
        self.assertAlmostEqual(peso_distancia(25), 0.368, places=3)

    def test_el_ensayo_cercano_pesa_mas(self):
        cerca_a, medio, cerca_b = self.rendimiento(21.0), self.rendimiento(21.1), self.rendimiento(21.2)
        # A 22 km el otro ensayo pesa exp(-(22.2/25)²) = 0.45: (20 + 30·0.45) / 1.45 = 23.1
        self.assertAlmostEqual(cerca_a, 23.1, delta=0.1)
        self.assertAlmostEqual(medio, 25, delta=0.1)  # a la misma distancia de ambos
        self.assertAlmostEqual(cerca_b, 26.9, delta=0.1)


class EfectoDeSitioTests(TestCase):
    """Dos híbridos en dos ensayos a ~22 km: X rinde más en A (21.0) y Y en B (21.2); A rindió más en conjunto."""

    @classmethod
    def setUpTestData(cls):
        municipio = Municipio.objects.create(estado=Estado.objects.create(nombre='Jalisco'), nombre='Acatic')
        x, y = Hibrido.objects.create(nombre='X'), Hibrido.objects.create(nombre='Y')
        for lat, rms_x, rms_y in ((21.0, 33, 22), (21.2, 20, 30)):
            terreno = Terreno.objects.create(municipio=municipio, latitud_gps=lat, longitud_gps=-102.5)
            for hibrido, rms in ((x, rms_x), (y, rms_y)):
                ciclo = Ciclo.objects.create(terreno=terreno, hibrido=hibrido, year=2024, condicion='Temporal')
                ResultadoLaboratorio.objects.create(ciclo=ciclo, rms=rms, ms=35, pc=8.5, gc=3.2, cen=4, fdn=42, cnf=38)

    def test_el_orden_y_el_indice_cambian_con_el_sitio(self):
        from .utils.hybrid_recommender import _ajustar_sitios, recomendar_hibridos
        a, b = recomendar_hibridos(21.0, -102.5, 1), recomendar_hibridos(21.2, -102.5, 1)
        self.assertEqual([h['hibrido']['nombre'] for h in a['ranking']], ['X', 'Y'])
        self.assertEqual([h['hibrido']['nombre'] for h in b['ranking']], ['Y', 'X'])
        self.assertGreater(a['entorno']['indice'], 1)
        self.assertLess(b['entorno']['indice'], 1)
        self.assertEqual(_ajustar_sitios([]), ({}, {}, {}))

    def test_amplificacion_de_demostracion(self):
        from django.test import override_settings
        from .utils.hybrid_recommender import recomendar_hibridos
        with override_settings(DEMO_AMPLIFICACION=1):
            x1 = recomendar_hibridos(21.0, -102.5, 1)
        with override_settings(DEMO_AMPLIFICACION=2):
            x2 = recomendar_hibridos(21.0, -102.5, 1)
        self.assertAlmostEqual(x2['entorno']['indice'], x1['entorno']['indice'] ** 2, places=2)
        self.assertEqual(x2['entorno']['amplificacion'], 2)
        self.assertGreater(x2['ranking'][0]['rendimiento']['estimado_dm_ha'],
                           x1['ranking'][0]['rendimiento']['estimado_dm_ha'])


class NormalizarMarcasTests(TestCase):
    def test_mayusculas_pionner_y_duplicados(self):
        import importlib
        from django.apps import apps
        migracion = importlib.import_module('api.migrations.0007_normalizar_marcas')
        municipio = Municipio.objects.create(estado=Estado.objects.create(nombre='Jalisco'), nombre='Acatic')
        terreno = Terreno.objects.create(municipio=municipio, latitud_gps=21.0, longitud_gps=-102.5)
        alce = Hibrido.objects.create(nombre='Alce', marca='Asgrow ')
        p1 = Hibrido.objects.create(nombre='P32208W', marca='PIONNER')
        p2 = Hibrido.objects.create(nombre='P32208W', marca='PIONEER')
        sin_marca = Hibrido.objects.create(nombre='CRM77', marca=None)
        Ciclo.objects.create(terreno=terreno, hibrido=p2, year=2024, condicion='Temporal')
        migracion.normalizar_marcas(apps, None)
        self.assertEqual(Hibrido.objects.get(pk=alce.pk).marca, 'ASGROW')
        self.assertEqual(Hibrido.objects.get(pk=p1.pk).marca, 'PIONEER')
        self.assertFalse(Hibrido.objects.filter(pk=p2.pk).exists())
        self.assertEqual(Ciclo.objects.get().hibrido_id, p1.pk)   # el ciclo pasa al híbrido que queda
        self.assertIsNone(Hibrido.objects.get(pk=sin_marca.pk).marca)
