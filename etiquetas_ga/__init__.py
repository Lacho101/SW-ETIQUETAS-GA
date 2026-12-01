"""Generador de Etiquetas de Ubicación (Gran Almacén).

Paquete principal de la aplicación. La estructura sigue una separación por capas:

- ``core``: modelos y reglas de negocio sin dependencias de UI.
- ``services``: integraciones con PDF, Excel, impresión, configuración y red.
- ``ui``: widgets, tema y ventana principal de PyQt6.
"""

from .constants import VERSION

__all__ = ["VERSION"]
__version__ = VERSION
