"""Reglas de negocio y modelos del dominio de etiquetas."""

from .models import Etiqueta
from .series import generar_serie, serie_desde_parametros
from .version import a_pares, es_mas_nueva, normalizar_version

__all__ = [
    "Etiqueta",
    "generar_serie",
    "serie_desde_parametros",
    "a_pares",
    "es_mas_nueva",
    "normalizar_version",
]
