"""Generación de etiquetas a partir de parámetros de serie."""

from __future__ import annotations

from typing import Mapping

from .models import Etiqueta


def generar_serie(
    pref: str = "A",
    n2i: int = 1,
    n2f: int = 1,
    n3i: int = 1,
    n3f: int = 1,
    n4i: int = 1,
    n4f: int = 1,
) -> list[Etiqueta]:
    """Genera la lista de etiquetas ``pref.n2.n3.n4`` del rango indicado."""
    pref = str(pref).strip() or "A"
    etiquetas: list[Etiqueta] = []
    for n2 in range(int(n2i), int(n2f) + 1):
        for n3 in range(int(n3i), int(n3f) + 1):
            for n4 in range(int(n4i), int(n4f) + 1):
                etiquetas.append(
                    Etiqueta(
                        descripcion="Serie GA",
                        codigo=f"{pref}.{n2}.{n3}.{n4}",
                        precio="",
                    )
                )
    return etiquetas


def serie_desde_parametros(params: Mapping[str, str]) -> list[Etiqueta]:
    """Convierte los campos de texto de la UI en etiquetas de serie.

    Devuelve una lista vacía si algún campo numérico no es válido, igual que
    hacía el comportamiento original.
    """

    def entero(clave: str) -> int:
        return int(str(params[clave]).strip())

    try:
        return generar_serie(
            pref=str(params.get("pref", "A")),
            n2i=entero("n2i"),
            n2f=entero("n2f"),
            n3i=entero("n3i"),
            n3f=entero("n3f"),
            n4i=entero("n4i"),
            n4f=entero("n4f"),
        )
    except (KeyError, TypeError, ValueError):
        return []
