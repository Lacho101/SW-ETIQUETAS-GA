"""Servicios de infraestructura (PDF, Excel, impresión, red)."""

from .pdf import generar_pdf
from .printing import (
    abrir_pdf,
    get_default_printer,
    get_printers,
    imprimir_pdf_windows,
)
from .updates import obtener_ultima_publicacion

__all__ = [
    "generar_pdf",
    "abrir_pdf",
    "get_default_printer",
    "get_printers",
    "imprimir_pdf_windows",
    "obtener_ultima_publicacion",
]
