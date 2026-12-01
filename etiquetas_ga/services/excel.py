"""Lectura y normalización de etiquetas desde libros de Excel."""

from __future__ import annotations

from collections.abc import Sequence

import openpyxl

from ..core.models import Etiqueta


def cargar_libro(ruta: str, data_only: bool = True):
    """Carga un libro de Excel conservando la hoja activa."""
    return openpyxl.load_workbook(ruta, data_only=data_only)


def leer_cabeceras(hoja) -> list[str]:
    """Devuelve los nombres de la primera fila de la hoja."""
    cabeceras: list[str] = []
    for cell in hoja[1]:
        valor = str(cell.value).strip() if cell.value else f"Col {cell.column}"
        cabeceras.append(valor)
    return cabeceras


def autodetectar_columnas(cabeceras: Sequence[str]) -> dict[str, int | None]:
    """Sugiere qué columna corresponde a cada campo.

    Devuelve índices base 0 o ``None`` cuando no hay coincidencia.
    """
    indices: dict[str, int | None] = {
        "descripcion": None,
        "codigo": None,
        "precio": None,
        "cantidad": None,
    }
    for i, cabecera in enumerate(cabeceras):
        texto = str(cabecera).lower()
        if "desc" in texto:
            indices["descripcion"] = i
        elif "cód" in texto or "cod" in texto:
            indices["codigo"] = i
        elif "pre" in texto:
            indices["precio"] = i
        elif "cant" in texto or "nº" in texto or "num" in texto:
            indices["cantidad"] = i
    return indices


def _valor_fila(fila: Sequence, indice: int) -> str:
    if 0 <= indice < len(fila) and fila[indice] is not None:
        return str(fila[indice])
    return ""


def _cantidad_fila(fila: Sequence, indice: int) -> int:
    if not (0 <= indice < len(fila)) or fila[indice] is None:
        return 1
    try:
        cantidad = int(float(str(fila[indice]).replace(",", ".")))
    except (ValueError, TypeError):
        return 1
    return cantidad if cantidad >= 1 else 1


def extraer_etiquetas(
    hoja,
    idx_desc: int = -1,
    idx_cod: int = -1,
    idx_precio: int = -1,
    idx_cant: int = -1,
) -> list[Etiqueta]:
    """Lee las filas de datos y construye las etiquetas.

    Los índices son base 0 y ``-1`` significa "columna no seleccionada".
    """
    etiquetas: list[Etiqueta] = []
    for fila in hoja.iter_rows(min_row=2, values_only=True):
        descripcion = _valor_fila(fila, idx_desc)
        codigo = _valor_fila(fila, idx_cod)
        precio = _valor_fila(fila, idx_precio)
        cantidad = _cantidad_fila(fila, idx_cant)

        if descripcion or codigo or precio:
            etiquetas.append(
                Etiqueta(
                    descripcion=descripcion,
                    codigo=codigo,
                    precio=precio,
                    cantidad=cantidad,
                )
            )
    return etiquetas
