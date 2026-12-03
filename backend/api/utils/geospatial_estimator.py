"""
Módulo de Estimación Geoespacial para Sentineli
Proporciona ajustes de rendimiento basados en ubicación geográfica del campo.
"""
import math
from typing import Dict, Optional, Any


def calcular_distancia_haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calcula la distancia en kilómetros entre dos puntos geográficos usando la fórmula de Haversine.
    
    Args:
        lat1, lon1: Coordenadas del primer punto (grados)
        lat2, lon2: Coordenadas del segundo punto (grados)
    
    Returns:
        Distancia en kilómetros
    """
    R = 6371  # Radio de la Tierra en km
    
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)
    
    a = math.sin(delta_lat / 2) ** 2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lon / 2) ** 2
    c = 2 * math.asin(math.sqrt(a))
    
    return R * c


def clasificar_zona_climatica(latitud: float, altitud: Optional[float] = None) -> Dict[str, Any]:
    """
    Clasifica la zona climática basada en latitud y altitud.
    
    Args:
        latitud: Latitud en grados
        altitud: Altitud en metros sobre el nivel del mar (opcional)
    
    Returns:
        Diccionario con clasificación climática y factores de ajuste
    """
    lat_abs = abs(latitud)
    
    # Clasificación por latitud (México está entre 14°N y 32°N)
    if lat_abs < 18:
        zona_lat = "Tropical"
        factor_lat = 0.92  # Menor rendimiento por calor excesivo
    elif lat_abs < 24:
        zona_lat = "Subtropical"
        factor_lat = 1.00  # Zona óptima
    elif lat_abs < 28:
        zona_lat = "Templada"
        factor_lat = 1.05  # Ligeramente mejor por temperaturas moderadas
    else:
        zona_lat = "Templada-Fría"
        factor_lat = 0.95  # Menor rendimiento por temperaturas más bajas
    
    # Ajuste por altitud si está disponible
    factor_alt = 1.0
    zona_alt = "No especificada"
    
    if altitud is not None:
        if altitud < 500:
            zona_alt = "Tierras bajas"
            factor_alt = 0.95  # Calor excesivo puede afectar
        elif altitud < 1500:
            zona_alt = "Tierras medias"
            factor_alt = 1.05  # Zona óptima para maíz
        elif altitud < 2500:
            zona_alt = "Tierras altas"
            factor_alt = 1.00  # Buena zona
        else:
            zona_alt = "Tierras muy altas"
            factor_alt = 0.90  # Temperaturas bajas limitan crecimiento
    
    # Factor combinado
    factor_combinado = factor_lat * factor_alt
    
    return {
        'zona_latitud': zona_lat,
        'zona_altitud': zona_alt,
        'factor_latitud': round(factor_lat, 3),
        'factor_altitud': round(factor_alt, 3),
        'factor_combinado': round(factor_combinado, 3),
        'descripcion': f"Zona {zona_lat}" + (f" - {zona_alt}" if altitud else "")
    }
