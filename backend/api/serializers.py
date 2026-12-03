from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken
from .models import Terreno, Ciclo, ResultadoLaboratorio, DatoClimatico, Municipio, Hibrido, CambioRegistro
from .auth_utils import create_user, is_initial_jefe
from .utils.milk_calculator import calcular_metricas_milk2024, datos_milk2024

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source='first_name')

    class Meta:
        model = User
        fields = ['id', 'name', 'email', 'role', 'provider', 'avatar', 'is_active', 'date_joined']
        read_only_fields = fields


def auth_payload(user):
    refresh = RefreshToken.for_user(user)
    return {
        'access': str(refresh.access_token),
        'refresh': str(refresh),
        'user': UserSerializer(user).data,
        'role': user.role,
    }


class RegisterSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150, min_length=2)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, validators=[validate_password])

    def validate_email(self, value):
        email = value.lower().strip()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError('Ya existe una cuenta con este correo.')
        return email

    def create(self, validated_data):
        return create_user(
            name=validated_data['name'],
            email=validated_data['email'],
            password=validated_data['password'],
            provider=User.Provider.LOCAL,
        )

    def to_representation(self, instance):
        return auth_payload(instance)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        email = attrs['email'].lower().strip()
        user = User.objects.filter(email__iexact=email).first()
        if user and not user.is_active:
            raise serializers.ValidationError('La cuenta esta inhabilitada.')

        user = authenticate(
            request=self.context.get('request'),
            username=email,
            password=attrs['password'],
        )
        if not user:
            raise serializers.ValidationError('Correo o contrasena incorrectos.')
        attrs['user'] = user
        return attrs

    def to_representation(self, instance):
        return auth_payload(instance['user'])


class GoogleLoginSerializer(serializers.Serializer):
    credential = serializers.CharField(write_only=True)

    def validate(self, attrs):
        if not settings.GOOGLE_CLIENT_ID:
            raise serializers.ValidationError('GOOGLE_CLIENT_ID no esta configurado.')

        try:
            payload = id_token.verify_oauth2_token(
                attrs['credential'],
                google_requests.Request(),
                settings.GOOGLE_CLIENT_ID,
            )
        except ValueError as exc:
            raise serializers.ValidationError('Token de Google invalido.') from exc

        email = (payload.get('email') or '').lower().strip()
        if not email or not payload.get('email_verified'):
            raise serializers.ValidationError('Google no verifico este correo.')

        attrs['google_payload'] = payload
        attrs['email'] = email
        return attrs

    def save(self, **kwargs):
        payload = self.validated_data['google_payload']
        email = self.validated_data['email']
        user = User.objects.filter(email__iexact=email).first()
        if user:
            if not user.is_active:
                raise serializers.ValidationError('La cuenta esta inhabilitada.')
            changed = False
            if user.provider != User.Provider.GOOGLE:
                user.provider = User.Provider.GOOGLE
                changed = True
            picture = payload.get('picture')
            if picture and user.avatar != picture:
                user.avatar = picture
                changed = True
            if changed:
                user.save(update_fields=['provider', 'avatar'])
            return user

        return create_user(
            name=payload.get('name') or email.split('@')[0],
            email=email,
            provider=User.Provider.GOOGLE,
            avatar=payload.get('picture'),
        )

    def to_representation(self, instance):
        return auth_payload(instance)


class AdminUserSerializer(UserSerializer):
    is_initial_jefe = serializers.SerializerMethodField()
    can_change_role = serializers.SerializerMethodField()

    class Meta(UserSerializer.Meta):
        fields = UserSerializer.Meta.fields + ['is_initial_jefe', 'can_change_role']

    def get_is_initial_jefe(self, obj):
        return is_initial_jefe(obj)

    def get_can_change_role(self, obj):
        return not is_initial_jefe(obj)


class UserRoleUpdateSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=[User.Role.JEFE, User.Role.INVESTIGADOR])

class MunicipioSerializer(serializers.ModelSerializer):
    estado_nombre = serializers.CharField(source='estado.nombre', read_only=True)

    class Meta:
        model = Municipio
        fields = ['id', 'nombre', 'estado_nombre']

class TerrenoSerializer(serializers.ModelSerializer):
    municipio_info = MunicipioSerializer(source='municipio', read_only=True)

    class Meta:
        model = Terreno
        fields = ['id', 'latitud_gps', 'longitud_gps', 'altitud', 'municipio_info']

class ResultadoLaboratorioSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResultadoLaboratorio
        fields = '__all__'

class CicloSerializer(serializers.ModelSerializer):
    hibrido_nombre = serializers.CharField(source='hibrido.nombre', read_only=True)
    hibrido_marca = serializers.CharField(source='hibrido.marca', read_only=True)
    laboratorio_info = ResultadoLaboratorioSerializer(source='laboratorio', read_only=True)
    terreno_municipio = serializers.CharField(source='terreno.municipio.nombre', read_only=True)
    terreno_estado = serializers.CharField(source='terreno.municipio.estado.nombre', read_only=True)
    leche_ha = serializers.SerializerMethodField()

    class Meta:
        model = Ciclo
        fields = '__all__'

    def get_leche_ha(self, obj):
        # Sin proteína, ceniza y FDN medidas, MILK2024 trabajaría casi solo con valores por defecto.
        lab = getattr(obj, 'laboratorio', None)
        if lab is None or None in (lab.rms, lab.pc, lab.cen, lab.fdn):
            return None
        datos = datos_milk2024(lab.ms, lab.pc, lab.gc, lab.cen, lab.fdn, lab.cnf, lab.rms, lab.alm)
        return calcular_metricas_milk2024(datos)['leche_ha']


class LaboratorioEdicionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResultadoLaboratorio
        exclude = ['id', 'ciclo']


def _texto(valor):
    return None if valor is None else str(valor)


class CicloEdicionSerializer(serializers.ModelSerializer):
    """Corrección parcial de un ciclo y su resultado de laboratorio; registra cada campo cambiado."""
    laboratorio = LaboratorioEdicionSerializer(required=False)

    class Meta:
        model = Ciclo
        fields = ['terreno', 'hibrido', 'year', 'fecha_siembra', 'fecha_cosecha', 'condicion', 'laboratorio']

    @transaction.atomic
    def update(self, ciclo, validated_data):
        usuario = self.context['request'].user
        cambios = []

        def aplicar(obj, valores, prefijo=''):
            for campo, nuevo in valores.items():
                anterior = getattr(obj, campo)
                if anterior != nuevo:
                    cambios.append(CambioRegistro(
                        ciclo=ciclo, usuario=usuario, campo=prefijo + campo,
                        valor_anterior=_texto(anterior), valor_nuevo=_texto(nuevo),
                    ))
                    setattr(obj, campo, nuevo)

        lab_data = validated_data.pop('laboratorio', None)
        aplicar(ciclo, validated_data)
        if cambios:
            ciclo.save()
        if lab_data:
            lab = ResultadoLaboratorio.objects.filter(ciclo=ciclo).first() or ResultadoLaboratorio(ciclo=ciclo)
            n = len(cambios)
            aplicar(lab, lab_data, 'laboratorio.')
            if len(cambios) > n:
                lab.save()
        CambioRegistro.objects.bulk_create(cambios)
        return ciclo

    def to_representation(self, instance):
        ciclo = Ciclo.objects.select_related('hibrido', 'laboratorio', 'terreno__municipio__estado').get(pk=instance.pk)
        return CicloSerializer(ciclo, context=self.context).data


class CicloCapturaSerializer(serializers.ModelSerializer):
    """Alta de un ciclo de ensayo desde la captura de campo, con su resultado de laboratorio opcional."""
    hibrido_nombre = serializers.CharField(max_length=100)
    hibrido_marca = serializers.CharField(max_length=100, required=False, allow_blank=True)
    laboratorio = LaboratorioEdicionSerializer(required=False)

    class Meta:
        model = Ciclo
        fields = ['terreno', 'hibrido_nombre', 'hibrido_marca', 'year', 'fecha_siembra',
                  'fecha_cosecha', 'condicion', 'laboratorio']

    def validate(self, attrs):
        siembra, cosecha = attrs.get('fecha_siembra'), attrs.get('fecha_cosecha')
        if siembra and cosecha and cosecha < siembra:
            raise serializers.ValidationError({'fecha_cosecha': 'La cosecha no puede ser antes de la siembra.'})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        nombre = validated_data.pop('hibrido_nombre').strip()
        marca = validated_data.pop('hibrido_marca', '').strip().upper() or None
        lab_data = validated_data.pop('laboratorio', None)
        hibrido = (Hibrido.objects.filter(nombre__iexact=nombre, marca__iexact=marca).first() if marca
                   else Hibrido.objects.filter(nombre__iexact=nombre).first())
        if hibrido is None:
            hibrido = Hibrido.objects.create(nombre=nombre, marca=marca)
        ciclo = Ciclo.objects.create(hibrido=hibrido, **validated_data)
        if lab_data and any(v is not None for v in lab_data.values()):
            ResultadoLaboratorio.objects.create(ciclo=ciclo, **lab_data)
        return ciclo

    def to_representation(self, instance):
        ciclo = Ciclo.objects.select_related('hibrido', 'laboratorio', 'terreno__municipio__estado').get(pk=instance.pk)
        return CicloSerializer(ciclo, context=self.context).data


class CambioRegistroSerializer(serializers.ModelSerializer):
    usuario = serializers.StringRelatedField()

    class Meta:
        model = CambioRegistro
        fields = ['id', 'campo', 'valor_anterior', 'valor_nuevo', 'usuario', 'fecha']
