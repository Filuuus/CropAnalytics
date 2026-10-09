from django.db import models
from django.contrib.auth.models import AbstractUser
from django.db.models import Q

# --- 1. USUARIOS ---
class UsuarioCustom(AbstractUser):
    class Role(models.TextChoices):
        SADMIN = 'SADMIN', 'SADMIN'
        JEFE = 'JEFE', 'JEFE'
        INVESTIGADOR = 'INVESTIGADOR', 'INVESTIGADOR'

    class Provider(models.TextChoices):
        LOCAL = 'local', 'Local'
        GOOGLE = 'google', 'Google'

    email = models.EmailField('email address', unique=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.INVESTIGADOR)
    provider = models.CharField(max_length=20, choices=Provider.choices, default=Provider.LOCAL)
    avatar = models.URLField(blank=True, null=True)
    es_investigador = models.BooleanField(default=False)
    institucion = models.CharField(max_length=150, blank=True, null=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username']

    class Meta:
        verbose_name = 'user'
        verbose_name_plural = 'users'
        constraints = [
            models.UniqueConstraint(
                fields=['role'],
                condition=Q(role='SADMIN'),
                name='unique_sadmin_user',
            )
        ]

    @property
    def is_sadmin(self):
        return self.role == self.Role.SADMIN

    @property
    def is_jefe_or_higher(self):
        return self.role in {self.Role.SADMIN, self.Role.JEFE}

    def __str__(self):
        return self.email or self.username

# --- 2. CATÁLOGOS GEOGRÁFICOS ---
class Estado(models.Model):
    nombre = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.nombre

class Municipio(models.Model):
    estado = models.ForeignKey(Estado, on_delete=models.CASCADE, related_name='municipios')
    nombre = models.CharField(max_length=100)

    # class Meta:
    #     unique_together = ('estado', 'nombre')

    def __str__(self):
        return f"{self.nombre}, {self.estado.nombre}"

# --- 3. TERRENOS ---
class Terreno(models.Model):
    municipio = models.ForeignKey(Municipio, on_delete=models.PROTECT, related_name='terrenos')
    latitud_norte_dms = models.CharField(max_length=50, blank=True, null=True)
    longitud_oeste_dms = models.CharField(max_length=50, blank=True, null=True)
    latitud_gps = models.FloatField(help_text="Coordenada Y")
    longitud_gps = models.FloatField(help_text="Coordenada X")
    altitud = models.FloatField(null=True, blank=True)

    def __str__(self):
        return f"Terreno {self.id} - {self.municipio.nombre}"

# --- 4. CATÁLOGOS AGRÍCOLAS ---
class Hibrido(models.Model):
    marca = models.CharField(max_length=100, blank=True, null=True)
    nombre = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.marca} - {self.nombre}"

# --- 5. CICLOS ---
class Ciclo(models.Model):
    CONDICION_CHOICES = [
        ('Riego', 'Riego'),
        ('Temporal', 'Temporal'),
    ]
    terreno = models.ForeignKey(Terreno, on_delete=models.CASCADE, related_name='ciclos')
    hibrido = models.ForeignKey(Hibrido, on_delete=models.CASCADE, related_name='ciclos')
    year = models.IntegerField()
    fecha_siembra = models.DateField(null=True, blank=True)
    fecha_cosecha = models.DateField(null=True, blank=True)
    condicion = models.CharField(max_length=20, choices=CONDICION_CHOICES)

    def __str__(self):
        return f"Ciclo {self.year} - {self.terreno.municipio.nombre} ({self.hibrido.nombre})"

# --- 6. RESULTADOS ---
class ResultadoLaboratorio(models.Model):
    METODOLOGIA_CHOICES = [
        ('Química Húmeda', 'Química Húmeda'),
        ('NIRS', 'NIRS'),
    ]
    ciclo = models.OneToOneField(Ciclo, on_delete=models.CASCADE, related_name='laboratorio')
    metodologia = models.CharField(max_length=50, choices=METODOLOGIA_CHOICES, null=True, blank=True)
    
    pem = models.FloatField(null=True, blank=True)
    pff = models.FloatField(null=True, blank=True)
    dff = models.FloatField(null=True, blank=True)
    ucaff = models.FloatField(null=True, blank=True)
    npc = models.FloatField(null=True, blank=True)
    ppc = models.FloatField(null=True, blank=True)
    rmf = models.FloatField(null=True, blank=True)
    ms = models.FloatField(null=True, blank=True)
    cen = models.FloatField(null=True, blank=True)
    gc = models.FloatField(null=True, blank=True)
    pc = models.FloatField(null=True, blank=True)
    fdn = models.FloatField(null=True, blank=True)
    cnf = models.FloatField(null=True, blank=True)
    rms = models.FloatField(null=True, blank=True)

    def __str__(self):
        return f"Lab: {self.ciclo}"

class DatoClimatico(models.Model):
    ciclo = models.OneToOneField(Ciclo, on_delete=models.CASCADE, related_name='clima')
    dco = models.IntegerField(null=True, blank=True)
    pp_anual = models.FloatField(null=True, blank=True)
    pp_co = models.FloatField(null=True, blank=True)
    tm_anual = models.FloatField(null=True, blank=True)
    tmax_anual = models.FloatField(null=True, blank=True)
    tmin_anual = models.FloatField(null=True, blank=True)
    tm_co = models.FloatField(null=True, blank=True)
    tmax_co = models.FloatField(null=True, blank=True)
    tmin_co = models.FloatField(null=True, blank=True)
    uca_co = models.FloatField(null=True, blank=True)
    horas_calor_30 = models.FloatField(null=True, blank=True)
    horas_frio_5 = models.FloatField(null=True, blank=True)
    ghi = models.FloatField(null=True, blank=True)
    ss = models.FloatField(null=True, blank=True)

    def __str__(self):
        return f"Clima: {self.ciclo}"


# --- 7. SOIL MOISTURE ML RESULTS ---
class SoilMoisturePlot(models.Model):
    """
    Stores the result of a single LSTM soil moisture inference run for one of
    the 11 pre-defined Jalisco municipality plots.  One row is inserted each
    time a user pins a location and requests an analysis; subsequent requests
    for the same plot within the same calendar day are served from the cache.
    """
    plot_id = models.CharField(
        max_length=50,
        help_text="Slug from plot_registry (e.g. 'guadalajara')"
    )
    plot_name = models.CharField(max_length=100)
    latitude = models.FloatField()
    longitude = models.FloatField()
    analysis_date = models.DateField(auto_now_add=True)

    # Aggregated metrics (fast-read columns)
    mean_sm = models.FloatField(null=True, blank=True, help_text="Annual mean soil moisture m³/m³")
    min_sm  = models.FloatField(null=True, blank=True)
    max_sm  = models.FloatField(null=True, blank=True)
    dry_days = models.IntegerField(null=True, blank=True, help_text="Days with sm < 0.15")
    wet_days = models.IntegerField(null=True, blank=True, help_text="Days with sm > 0.35")
    model_backend = models.CharField(max_length=30, default="lstm_frozen")

    # Full time-series stored as JSON text (avoids extra table for PoC)
    timeseries_json = models.TextField(
        blank=True,
        help_text="JSON array [{date, soil_moisture}, …]"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        # One cached result per plot per day
        unique_together = [("plot_id", "analysis_date")]

    def __str__(self):
        return f"SoilMoisture({self.plot_id}, {self.analysis_date})"


# --- 8. PANORAMA DE HUMEDAD POR CELDA ---
class PanoramaCelda(models.Model):
    """
    Panorama de humedad de una celda SMAP de 9 km (api/ml/celdas_altos.json),
    calculado con `manage.py calcular_panorama` sobre el historial 2015-2025.
    `resumen` es la salida de api.ml.panorama.resumir_celda.
    """
    celda_id = models.CharField(max_length=20, unique=True)
    anio_inicio = models.IntegerField()
    anio_fin = models.IntegerField()
    modelo = models.CharField(max_length=30)
    resumen = models.JSONField()
    calculado_en = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Panorama({self.celda_id}, {self.anio_inicio}-{self.anio_fin})"


# --- 9. BITÁCORA DE CORRECCIONES DEL REGISTRO ---
class CambioRegistro(models.Model):
    """Un campo corregido desde el registro; `campo` es 'year' o 'laboratorio.ms'."""
    ciclo = models.ForeignKey(Ciclo, on_delete=models.CASCADE, related_name='cambios')
    usuario = models.ForeignKey(UsuarioCustom, null=True, on_delete=models.SET_NULL, related_name='+')
    campo = models.CharField(max_length=50)
    valor_anterior = models.TextField(null=True, blank=True)
    valor_nuevo = models.TextField(null=True, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f"Cambio({self.ciclo_id}, {self.campo})"
