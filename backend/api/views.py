
# Create your views here.
from django.contrib.auth import get_user_model
from rest_framework import filters, mixins, status, viewsets
import csv
import io

from django.db import transaction
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from .models import Terreno, Ciclo, ResultadoLaboratorio
from .auth_utils import active_jefe_count, is_initial_jefe
from .permissions import IsInvestigadorOrHigher, IsJefeOrSadmin
from .serializers import (
    AdminUserSerializer,
    CambioRegistroSerializer,
    CicloCapturaSerializer,
    CicloEdicionSerializer,
    CicloSerializer,
    GoogleLoginSerializer,
    LoginSerializer,
    RegisterSerializer,
    TerrenoSerializer,
    UserRoleUpdateSerializer,
    UserSerializer,
)

User = get_user_model()


def _precios_mercado(request):
    """Precios del request con defaults (MXN); 400 si alguno no es numérico."""
    defaults = {
        'precio_ensilaje': ('ensilaje_ton_ms', 2800.0),
        'precio_leche': ('leche_litro', 10.50),
        'costo_produccion': ('costo_produccion', 1800.0),
        'costo_transporte': ('transporte', 150.0),
    }
    precios = {}
    for campo, (clave, default) in defaults.items():
        try:
            precios[clave] = float(request.data.get(campo, default))
        except (TypeError, ValueError):
            raise ValidationError({campo: 'Debe ser un número válido.'})
    return precios


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(serializer.to_representation(user), status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        return Response(serializer.data)


class GoogleLoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = GoogleLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(serializer.to_representation(user))


class LogoutView(APIView):
    def post(self, request):
        refresh = request.data.get('refresh')
        if not refresh:
            return Response({'detail': 'Refresh token requerido.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            RefreshToken(refresh).blacklist()
        except TokenError:
            return Response({'detail': 'Refresh token invalido.'}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)


class UserAdminViewSet(viewsets.ModelViewSet):
    serializer_class = AdminUserSerializer
    permission_classes = [IsJefeOrSadmin]
    filter_backends = [filters.SearchFilter]
    search_fields = ['first_name', 'email']
    http_method_names = ['get', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        queryset = User.objects.exclude(role=User.Role.SADMIN).order_by('-date_joined')
        role = self.request.query_params.get('role')
        is_active = self.request.query_params.get('is_active')
        if role in {User.Role.JEFE, User.Role.INVESTIGADOR}:
            queryset = queryset.filter(role=role)
        if is_active in {'true', 'false'}:
            queryset = queryset.filter(is_active=(is_active == 'true'))
        return queryset

    def update(self, request, *args, **kwargs):
        return Response({'detail': 'Usa endpoints especificos para administrar usuarios.'}, status=405)

    def partial_update(self, request, *args, **kwargs):
        return Response({'detail': 'Usa endpoints especificos para administrar usuarios.'}, status=405)

    def destroy(self, request, *args, **kwargs):
        user = self.get_object()
        if is_initial_jefe(user):
            return Response(
                {'detail': 'El primer JEFE del sistema no puede eliminarse.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if user.role == User.Role.JEFE and active_jefe_count(exclude_user=user) == 0:
            return Response(
                {'detail': 'No se puede eliminar al ultimo JEFE activo.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['patch'], url_path='role')
    def set_role(self, request, pk=None):
        user = self.get_object()
        serializer = UserRoleUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_role = serializer.validated_data['role']
        if is_initial_jefe(user) and new_role == User.Role.INVESTIGADOR:
            return Response(
                {'detail': 'El primer JEFE del sistema no puede cambiarse a INVESTIGADOR.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if user.role == User.Role.JEFE and new_role == User.Role.INVESTIGADOR and active_jefe_count(exclude_user=user) == 0:
            return Response(
                {'detail': 'No se puede degradar al ultimo JEFE activo.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.role = new_role
        user.es_investigador = new_role == User.Role.INVESTIGADOR
        user.save(update_fields=['role', 'es_investigador'])
        return Response(AdminUserSerializer(user).data)

    @action(detail=True, methods=['patch'])
    def activate(self, request, pk=None):
        user = self.get_object()
        user.is_active = True
        user.save(update_fields=['is_active'])
        return Response(AdminUserSerializer(user).data)

    @action(detail=True, methods=['patch'])
    def deactivate(self, request, pk=None):
        user = self.get_object()
        if user.role == User.Role.JEFE and active_jefe_count(exclude_user=user) == 0:
            return Response(
                {'detail': 'No se puede inhabilitar al ultimo JEFE activo.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.is_active = False
        user.save(update_fields=['is_active'])
        return Response(AdminUserSerializer(user).data)

class TerrenoViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Devuelve la lista de terrenos.
    Optimizado con select_related para evitar N+1 queries al cargar municipio y estado.
    """
    permission_classes = [AllowAny]
    queryset = Terreno.objects.select_related('municipio__estado').all()
    serializer_class = TerrenoSerializer

class CicloViewSet(mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.ReadOnlyModelViewSet):
    """
    Devuelve los ciclos agrícolas (público). INVESTIGADOR, JEFE y SADMIN capturan ciclos nuevos
    con POST; JEFE y SADMIN corrigen valores con PATCH y cada campo cambiado queda en
    CambioRegistro (GET /ciclos/{id}/cambios/).
    Optimizado con select_related para cargar híbrido y laboratorio en una sola consulta.
    """
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def get_permissions(self):
        if self.action in ('create', 'importar'):
            return [IsInvestigadorOrHigher()]
        if self.action in ('partial_update', 'cambios'):
            return [IsJefeOrSadmin()]
        return [AllowAny()]

    def get_serializer_class(self):
        if self.action == 'create':
            return CicloCapturaSerializer
        return CicloEdicionSerializer if self.action == 'partial_update' else CicloSerializer

    @action(detail=False, methods=['post'])
    def importar(self, request):
        """
        Carga masiva desde CSV con las columnas de la captura (terreno, hibrido_marca, hibrido_nombre,
        year, condicion, fecha_siembra, fecha_cosecha) más los campos de laboratorio. Todo o nada:
        si una fila falla no se guarda ninguna. Omite los ciclos que ya existen (mismo terreno,
        híbrido, año y condición) para que repetir la carga no duplique datos.
        """
        archivo = request.FILES.get('archivo')
        if archivo is None:
            raise ValidationError({'archivo': 'Adjunta un archivo CSV.'})
        try:
            filas = list(csv.DictReader(io.StringIO(archivo.read().decode('utf-8-sig'))))
        except UnicodeDecodeError:
            raise ValidationError({'archivo': 'El archivo debe estar en UTF-8.'})
        if not filas:
            raise ValidationError({'archivo': 'El archivo no tiene filas.'})

        campos_lab = [f.name for f in ResultadoLaboratorio._meta.fields if f.name not in ('id', 'ciclo')]
        creados, omitidos, errores = [], 0, []
        with transaction.atomic():
            for n, fila in enumerate(filas, start=2):
                fila = {k.strip(): (v or '').strip() for k, v in fila.items() if k}
                datos = {k: fila[k] or None for k in ('terreno', 'year', 'condicion', 'fecha_siembra', 'fecha_cosecha') if k in fila}
                datos['hibrido_nombre'] = fila.get('hibrido_nombre', '')
                datos['hibrido_marca'] = fila.get('hibrido_marca', '')
                datos['laboratorio'] = {k: fila[k] for k in campos_lab if fila.get(k)}
                marca = {'hibrido__marca__iexact': datos['hibrido_marca']} if datos['hibrido_marca'] else {}
                try:
                    existe = Ciclo.objects.filter(
                        terreno_id=datos.get('terreno'), year=datos.get('year'), condicion=datos.get('condicion'),
                        hibrido__nombre__iexact=datos['hibrido_nombre'], **marca,
                    ).exists()
                except (ValueError, TypeError):
                    existe = False  # valores inválidos: el serializer reporta el error de la fila
                if existe:
                    omitidos += 1
                    continue
                serializer = CicloCapturaSerializer(data=datos, context={'request': request})
                if serializer.is_valid():
                    creados.append(serializer.save().pk)
                else:
                    errores.append({'fila': n, 'errores': serializer.errors})
            if errores:
                transaction.set_rollback(True)
                return Response({'creados': 0, 'omitidos': omitidos, 'errores': errores}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'creados': len(creados), 'omitidos': omitidos, 'errores': []}, status=status.HTTP_201_CREATED)

    @action(detail=True)
    def cambios(self, request, pk=None):
        cambios = self.get_object().cambios.select_related('usuario')
        return Response(CambioRegistroSerializer(cambios, many=True).data)

    def get_queryset(self):
        # Cargamos hibrido, laboratorio y datos del terreno (municipio y estado) para máxima velocidad
        queryset = Ciclo.objects.select_related(
            'hibrido',
            'laboratorio',
            'terreno__municipio__estado'
        ).all()
        
        # Permitir filtrar por ID de terreno desde la URL
        terreno_id = self.request.query_params.get('terreno', None)
        if terreno_id is not None:
            queryset = queryset.filter(terreno_id=terreno_id)
        return queryset

from django.db.models import Avg, Count
from .utils.milk_calculator import calcular_metricas_milk2024, calcular_valor_ensilaje, datos_milk2024
from .utils.location_recommender import (
    calcular_relevancia_regional,
    cargar_historial_regional,
    aplicar_relevancia_regional_a_confianza,
    obtener_ubicacion_desde_municipio
)
from .models import Estado, Municipio

class OptimizarSemillaView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        regimen_hidrico = request.data.get('regimen_hidrico')
        
        # Parámetros de ubicación opcionales
        estado_id = request.data.get('estado_id')
        municipio_id = request.data.get('municipio_id')

        if not regimen_hidrico:
            return Response(
                {'detail': 'regimen_hidrico es un campo obligatorio.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if regimen_hidrico not in ['Riego', 'Temporal']:
            return Response(
                {'detail': 'regimen_hidrico debe ser "Riego" o "Temporal".'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Validar los identificadores antes de consultar el historial regional.
        try:
            estado_id = int(estado_id) if estado_id is not None else None
            municipio_id = int(municipio_id) if municipio_id is not None else None
            if (estado_id is not None and estado_id <= 0) or (municipio_id is not None and municipio_id <= 0):
                raise ValueError
        except (ValueError, TypeError, OverflowError):
            return Response(
                {'detail': 'estado_id y municipio_id deben ser enteros positivos.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Obtener coordenadas si se proporciona municipio
        latitud, longitud, altitud = None, None, None
        if municipio_id:
            try:
                latitud, longitud, altitud = obtener_ubicacion_desde_municipio(int(municipio_id))
            except Exception:
                pass

        from django.db.models import Avg, F, ExpressionWrapper, fields, Min, Max, Case, When, Count
        import datetime

        # Primero verificar si hay ciclos con el régimen hídrico solicitado
        ciclos_count = Ciclo.objects.filter(condicion__iexact=regimen_hidrico).count()
        
        if ciclos_count == 0:
            return Response(
                {'detail': f'No se encontraron ciclos con régimen hídrico "{regimen_hidrico}".'},
                status=status.HTTP_404_NOT_FOUND
            )

        # Agrupar y promediar en una sola consulta ORM de alto rendimiento
        # Solo incluir ciclos que tengan resultados de laboratorio
        ciclos_stats = Ciclo.objects.filter(
            condicion__iexact=regimen_hidrico,
            laboratorio__isnull=False
        ).values('hibrido__id', 'hibrido__nombre', 'hibrido__marca') \
            .annotate(
                count_ciclos=Count('id'),
                avg_ms=Avg('laboratorio__ms'),
                avg_cp=Avg('laboratorio__pc'),
                avg_ee=Avg('laboratorio__gc'),
                avg_ash=Avg('laboratorio__cen'),
                avg_ndf=Avg('laboratorio__fdn'),
                avg_cnf=Avg('laboratorio__cnf'),
                avg_dff=Avg('laboratorio__dff'),
                tasa_supervivencia=Avg(
                    Case(
                        When(laboratorio__pem__gt=0, then=ExpressionWrapper(F('laboratorio__ppc') * 1.0 / F('laboratorio__pem'), output_field=fields.FloatField())),
                        default=None,
                        output_field=fields.FloatField()
                    )
                ),
                rendimiento_promedio=Avg('laboratorio__rms'),
                # Duración del ciclo en la base de datos
                avg_duracion=Avg(
                    ExpressionWrapper(
                        F('fecha_cosecha') - F('fecha_siembra'),
                        output_field=fields.DurationField()
                    )
                ),
                # Fechas extremas para calcular las ventanas
                min_siembra=Min('fecha_siembra'),
                max_siembra=Max('fecha_siembra')
            ).filter(count_ciclos__gt=0)

        # Verificar si hay híbridos con datos de laboratorio
        ciclos_stats = list(ciclos_stats)
        if not ciclos_stats:
            return Response(
                {'detail': f'No se encontraron híbridos con resultados de laboratorio bajo el régimen hídrico "{regimen_hidrico}". Por favor, asegúrate de que existan ciclos con datos de laboratorio cargados.'},
                status=status.HTTP_404_NOT_FOUND
            )

        historial_regional = cargar_historial_regional(
            [item['hibrido__id'] for item in ciclos_stats]
        ) if municipio_id or estado_id else {}

        ranking = []
        MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]

        def format_date(d):
            return f"{d.day} de {MESES[d.month - 1]}"

        for item in ciclos_stats:
            avg_dff = item['avg_dff'] or 65.0
            tasa_supervivencia = item['tasa_supervivencia']
            rendimiento_promedio = item['rendimiento_promedio'] or 20.0

            if tasa_supervivencia is not None:
                factor_supervivencia = min(1.0, float(tasa_supervivencia))
            else:
                factor_supervivencia = 1.0

            # RMS ya es el rendimiento medido a la cosecha (solo plantas cosechadas);
            # multiplicarlo por la supervivencia contaría dos veces las pérdidas.
            # factor_supervivencia se reporta solo como información.
            rendimiento_real_esperado = float(rendimiento_promedio)

            # Calcular duración del ciclo promedio con fallbacks según tipo de datos devuelto por la BD
            avg_dur = item['avg_duracion']
            if avg_dur is not None:
                if hasattr(avg_dur, 'days'):
                    duracion_promedio = avg_dur.days
                else:
                    try:
                        duracion_promedio = int(avg_dur.total_seconds() / 86400)
                    except Exception:
                        duracion_promedio = int(avg_dur)
            else:
                duracion_promedio = 140 if regimen_hidrico == 'Riego' else 120

            # Calcular ventanas de fechas
            min_siembra = item['min_siembra']
            max_siembra = item['max_siembra']

            if not min_siembra or not max_siembra:
                ref_siembra = datetime.date(2000, 5, 15) if regimen_hidrico == 'Riego' else datetime.date(2000, 6, 15)
                start_siembra = ref_siembra - datetime.timedelta(days=7)
                end_siembra = ref_siembra + datetime.timedelta(days=7)
            else:
                dummy_min = datetime.date(2000, min_siembra.month, min_siembra.day)
                dummy_max = datetime.date(2000, max_siembra.month, max_siembra.day)
                range_days = (dummy_max - dummy_min).days

                if range_days > 15:
                    start_siembra = dummy_min
                    end_siembra = dummy_max
                else:
                    start_siembra = dummy_min - datetime.timedelta(days=7)
                    end_siembra = dummy_min + datetime.timedelta(days=7)

            ventana_siembra = f"{format_date(start_siembra)} - {format_date(end_siembra)}"
            start_cosecha = start_siembra + datetime.timedelta(days=duracion_promedio)
            end_cosecha = end_siembra + datetime.timedelta(days=duracion_promedio)
            ventana_cosecha = f"{format_date(start_cosecha)} - {format_date(end_cosecha)}"

            datos = datos_milk2024(
                item['avg_ms'], item['avg_cp'], item['avg_ee'],
                item['avg_ash'], item['avg_ndf'], item['avg_cnf'], rendimiento_real_esperado,
            )

            # Calcular métricas MILK2024
            resultados = calcular_metricas_milk2024(datos)
            
            # Calcular relevancia regional si se proporcionó ubicación
            relevancia_regional = None
            if municipio_id or estado_id:
                relevancia_regional = calcular_relevancia_regional(
                    hibrido_id=item['hibrido__id'],
                    estado_id=int(estado_id) if estado_id else None,
                    municipio_id=int(municipio_id) if municipio_id else None,
                    latitud=latitud,
                    longitud=longitud,
                    altitud=altitud,
                    historial=historial_regional[item['hibrido__id']]
                )
                
                # Ajustar confianza basada en relevancia regional
                if relevancia_regional and 'confianza' in resultados:
                    resultados['confianza'] = aplicar_relevancia_regional_a_confianza(
                        resultados['confianza'],
                        relevancia_regional
                    )
            
            # Calcular análisis económico del ensilaje
            precios_mercado = _precios_mercado(request)
            analisis_economico = calcular_valor_ensilaje(datos, resultados, precios_mercado)

            hibrido_data = {
                'hibrido': {
                    'id': item['hibrido__id'],
                    'nombre': item['hibrido__nombre'],
                    'marca': item['hibrido__marca']
                },
                'valores_bromatologicos_promedio': {
                    'ms': round(datos['ms'], 2),
                    'cp': round(datos['cp'], 2),
                    'ee': round(datos['ee'], 2),
                    'ash': round(datos['ash'], 2),
                    'ndf': round(datos['ndf'], 2),
                    'ndfd': datos['ndfd'],
                    'undf240': datos['undf240'],
                    'starch': datos['starch'],
                    'starch_d': datos['starch_d']
                },
                'dff_promedio': round(avg_dff, 1),
                'duracion_ciclo_promedio': duracion_promedio,
                'ventana_siembra': ventana_siembra,
                'ventana_cosecha': ventana_cosecha,
                'regimen_hidrico': regimen_hidrico,
                'factor_supervivencia': round(factor_supervivencia, 4),
                'rendimiento_real_esperado': round(rendimiento_real_esperado, 2),
                **resultados,
                'analisis_economico': analisis_economico
            }
            
            # Agregar relevancia regional si está disponible
            if relevancia_regional:
                hibrido_data['relevancia_regional'] = relevancia_regional
            
            ranking.append(hibrido_data)

        # Ordenar ranking por leche_ha descendente, considerando relevancia regional si está disponible
        if municipio_id or estado_id:
            # Ordenar por combinación de leche_ha y relevancia regional
            max_leche = max(r['leche_ha'] for r in ranking) or 1.0
            ranking.sort(
                key=lambda x: (
                    x.get('relevancia_regional', {}).get('score', 50) * 0.3 +  # 30% peso a relevancia
                    (x['leche_ha'] / max_leche * 100) * 0.7  # 70% peso a producción
                ),
                reverse=True
            )
        else:
            # Ordenar solo por leche_ha si no hay ubicación
            ranking.sort(key=lambda x: x['leche_ha'], reverse=True)

        return Response(ranking, status=status.HTTP_200_OK)

class EstadoListView(APIView):
    """
    Lista todos los estados disponibles en la base de datos.
    """
    permission_classes = [AllowAny]
    
    def get(self, request):
        estados = Estado.objects.all().order_by('nombre').values('id', 'nombre')
        return Response(list(estados), status=status.HTTP_200_OK)


class MunicipioListView(APIView):
    """
    Lista municipios filtrados por estado.
    Si no se proporciona estado_id, devuelve todos los municipios.
    """
    permission_classes = [AllowAny]
    
    def get(self, request):
        estado_id = request.query_params.get('estado_id')
        
        if estado_id:
            municipios = Municipio.objects.filter(
                estado_id=estado_id
            ).order_by('nombre').values('id', 'nombre', 'estado_id')
        else:
            municipios = Municipio.objects.all().select_related('estado').order_by('estado__nombre', 'nombre')
            municipios = [
                {
                    'id': m.id,
                    'nombre': m.nombre,
                    'estado_id': m.estado_id,
                    'estado_nombre': m.estado.nombre
                }
                for m in municipios
            ]
            return Response(municipios, status=status.HTTP_200_OK)
        
        return Response(list(municipios), status=status.HTTP_200_OK)


class MapaEstadisticasView(APIView):
    """
    Endpoint para obtener estadísticas geográficas agregadas por municipio
    para visualización en mapa interactivo.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        
        # Obtener parámetros de filtro opcionales
        year = request.query_params.get('year')
        marca = request.query_params.get('marca')
        condicion = request.query_params.get('condicion')
        
        # Construir queryset base
        queryset = Ciclo.objects.select_related(
            'terreno__municipio__estado',
            'hibrido',
            'laboratorio'
        ).all()
        
        # Aplicar filtros si existen
        if year:
            if not year.isdigit():
                raise ValidationError({'year': 'Debe ser un año numérico.'})
            queryset = queryset.filter(year=int(year))
        if marca:
            queryset = queryset.filter(hibrido__marca__iexact=marca)
        if condicion:
            queryset = queryset.filter(condicion__iexact=condicion)
        
        # Agrupar por municipio y calcular estadísticas
        municipios_stats = queryset.values(
            'terreno__municipio__id',
            'terreno__municipio__nombre',
            'terreno__municipio__estado__nombre'
        ).annotate(
            total_ciclos=Count('id'),
            avg_rms=Avg('laboratorio__rms'),
            avg_ms=Avg('laboratorio__ms'),
            avg_pc=Avg('laboratorio__pc'),
            avg_gc=Avg('laboratorio__gc'),
            avg_cen=Avg('laboratorio__cen'),
            avg_fdn=Avg('laboratorio__fdn'),
            avg_cnf=Avg('laboratorio__cnf'),
            # Calcular coordenadas promedio del municipio
            avg_lat=Avg('terreno__latitud_gps'),
            avg_lon=Avg('terreno__longitud_gps')
        ).filter(total_ciclos__gt=0)

        # Formatear respuesta para el mapa
        features = []
        for stat in municipios_stats:
            datos = datos_milk2024(
                stat['avg_ms'], stat['avg_pc'], stat['avg_gc'],
                stat['avg_cen'], stat['avg_fdn'], stat['avg_cnf'], stat['avg_rms'] or 0.0,
            )
            leche_ha = calcular_metricas_milk2024(datos)['leche_ha']

            feature = {
                'type': 'Feature',
                'geometry': {
                    'type': 'Point',
                    'coordinates': [
                        float(stat['avg_lon']) if stat['avg_lon'] else -103.5,
                        float(stat['avg_lat']) if stat['avg_lat'] else 20.7
                    ]
                },
                'properties': {
                    'municipio_id': stat['terreno__municipio__id'],
                    'municipio': stat['terreno__municipio__nombre'],
                    'estado': stat['terreno__municipio__estado__nombre'],
                    'total_ciclos': stat['total_ciclos'],
                    'avg_rms': round(float(stat['avg_rms'] or 0), 2),
                    'avg_ms': round(float(stat['avg_ms'] or 0), 2),
                    'avg_pc': round(float(stat['avg_pc'] or 0), 2),
                    'avg_fdn': round(float(stat['avg_fdn'] or 0), 2),
                    'leche_ha': round(leche_ha, 2)
                }
            }
            features.append(feature)
        
        # Retornar en formato GeoJSON
        return Response({
            'type': 'FeatureCollection',
            'features': features
        }, status=status.HTTP_200_OK)


# =============================================================================
# SOIL MOISTURE ML PIPELINE  (SMAP + Daymet → LSTM → Recommendation)
# =============================================================================
from .ml.celdas import RADIO_COMPLETO_KM, RADIO_MAX_KM, centro, fila_col, id_celda
from .ml.plot_registry import JALISCO_PLOTS
from .models import PanoramaCelda
from .utils.geospatial_estimator import calcular_distancia_haversine


class PanoramaView(APIView):
    """
    GET /api/panorama/?lat=20.87&lon=-102.71
    Panorama de humedad de la celda SMAP de 9 km que contiene el punto, con el
    alcance según la distancia del punto al ensayo de campo más cercano:
    completo (≤ 25 km), extrapolado (≤ 40 km) o fuera (> 40 km, sin panorama).
    503 si la celda aún no tiene panorama calculado (calcular_panorama).
    """
    permission_classes = [AllowAny]

    def get(self, request):
        try:
            lat = float(request.query_params['lat'])
            lon = float(request.query_params['lon'])
        except (KeyError, TypeError, ValueError):
            return Response({'detail': "Se requieren 'lat' y 'lon' numéricos."}, status=status.HTTP_400_BAD_REQUEST)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return Response({'detail': 'Coordenadas fuera de rango.'}, status=status.HTTP_400_BAD_REQUEST)

        ensayos = Terreno.objects.exclude(latitud_gps=0).exclude(longitud_gps=0).values_list(
            'latitud_gps', 'longitud_gps')
        km = min((calcular_distancia_haversine(lat, lon, t_lat, t_lon) for t_lat, t_lon in ensayos),
                 default=float('inf'))
        alcance = 'completo' if km <= RADIO_COMPLETO_KM else 'extrapolado' if km <= RADIO_MAX_KM else 'fuera'
        base = {'ubicacion': {'lat': lat, 'lon': lon},
                'km_ensayo': round(km, 1) if km != float('inf') else None, 'alcance': alcance}
        if alcance == 'fuera':
            return Response({**base, 'detail': f'Ubicación a más de {RADIO_MAX_KM} km de un ensayo de campo; '
                                               'no hay datos para estimar el panorama.'})

        fila, col = fila_col(lat, lon)
        c_lat, c_lon = centro(fila, col)
        celda = {'id': id_celda(fila, col), 'lat': round(c_lat, 6), 'lon': round(c_lon, 6)}
        panorama = PanoramaCelda.objects.filter(celda_id=celda['id']).first()
        if panorama is None:
            return Response({**base, 'celda': celda,
                             'detail': 'El panorama de humedad de esta celda aún no se ha calculado.'},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({
            **base,
            'celda': celda,
            'periodo': [panorama.anio_inicio, panorama.anio_fin],
            'modelo': panorama.modelo,
            'calculado_en': panorama.calculado_en,
            'indice': 'Índice relativo 0-100 respecto al historial de la propia celda; no es humedad en m³/m³.',
            **panorama.resumen,
        })


class PlotListView(APIView):
    """
    GET /api/soil-moisture/plots/
    Lists all 11 pre-loaded Jalisco municipality plots.
    Useful for frontend map initialisation.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(JALISCO_PLOTS, status=status.HTTP_200_OK)


# =============================================================================
# HYBRID RECOMMENDATION WITH SOIL MOISTURE CONTEXT
# =============================================================================
from .utils.hybrid_recommender import recomendar_hibridos


class RecomendacionHumedadView(APIView):
    """
    POST /api/recomendacion-humedad/
    --------------------------------
    Accepts user plot parameters and returns a ranked list of hybrid varieties
    scored against both MILK2024 performance and estimated soil moisture
    compatibility.

    Request body:
        {
          "lat":           20.74,           # GPS pin latitude
          "lon":           -102.83,         # GPS pin longitude
          "extension_ha":  5.0,             # plot size in hectares
          "has_irrigation": false,          # true = "Riego", false = "Temporal"
          "year":          2024,            # optional, default 2024
          "precio_ensilaje": 2800.0,        # optional market price overrides
          "precio_leche":    10.50,
          "costo_produccion": 1800.0,
          "costo_transporte": 150.0
        }

    Response 200:
        {
          "snapped_plot":    { id, smap_id, name, lat, lon, distance_km },
          "sm_profile":      { annual_mean_sm, growing_mean_sm, stress_index,
                               rainfed_suitability, is_real_data, model_backend },
          "sm_warning":      str | null,
          "condicion":       "Temporal" | "Riego",
          "year":            int,
          "extension_ha":    float,
          "ranking":         [
            {
              "hibrido":               { id, nombre, marca },
              "n_ciclos_historicos":   int,
              "rendimiento":           { historico_dm_ha, total_dm_plot, avg_dff },
              "bromatologia":          { ms, cp, ee, ash, ndf },
              "milk2024":              { ... },
              "analisis_economico":    { ... },
              "score":                 float
            }, …
          ],
          "nota_proyeccion": str | null
        }
    """
    permission_classes = [AllowAny]

    def post(self, request):
        # --- Validate required inputs ---
        try:
            lat          = float(request.data.get("lat"))
            lon          = float(request.data.get("lon"))
            extension_ha = float(request.data.get("extension_ha", 1.0))
        except (TypeError, ValueError):
            return Response(
                {"detail": "Se requieren 'lat', 'lon' y 'extension_ha' numéricos."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        has_irrigation = request.data.get("has_irrigation", False)
        if isinstance(has_irrigation, str):
            has_irrigation = has_irrigation.lower() in ("true", "1", "yes")
        has_irrigation = bool(has_irrigation)

        try:
            year = int(request.data.get("year", 2024))
        except (TypeError, ValueError):
            year = 2024

        if extension_ha <= 0:
            return Response(
                {"detail": "'extension_ha' debe ser mayor que cero."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        precios = _precios_mercado(request)

        try:
            result = recomendar_hibridos(
                lat=lat,
                lon=lon,
                extension_ha=extension_ha,
                has_irrigation=has_irrigation,
                year=year,
                precios_mercado=precios,
            )
        except FileNotFoundError as exc:
            return Response(
                {"detail": f"Archivo de datos no encontrado: {exc}"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception as exc:
            return Response(
                {"detail": f"Error en el motor de recomendación: {str(exc)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(result, status=status.HTTP_200_OK)
