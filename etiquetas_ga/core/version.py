"""Utilidades para comparar versiones semánticas simples."""

from __future__ import annotations


def normalizar_version(version: str) -> str:
    """Quita el prefijo ``v`` y espacios de una versión."""
    return str(version).strip().lstrip("v")


def a_pares(version: str) -> list[int]:
    """Convierte ``v2.1`` o ``2.1.0`` en ``[2, 1, 0]``."""
    resultado: list[int] = []
    for parte in normalizar_version(version).replace("-", ".").split("."):
        try:
            resultado.append(int(parte))
        except ValueError:
            resultado.append(0)
    return resultado


def es_mas_nueva(actual: str, nueva: str) -> bool:
    """Indica si ``nueva`` es estrictamente mayor que ``actual``."""
    pares_actual = a_pares(actual)
    pares_nueva = a_pares(nueva)
    total = max(len(pares_actual), len(pares_nueva))
    for i in range(total):
        x = pares_actual[i] if i < len(pares_actual) else 0
        y = pares_nueva[i] if i < len(pares_nueva) else 0
        if y != x:
            return y > x
    return False
