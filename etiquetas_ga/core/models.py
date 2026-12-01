"""Modelos de dominio."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class Etiqueta:
    """Datos de una etiqueta individual."""

    descripcion: str = ""
    codigo: str = ""
    precio: str = ""
    cantidad: int = 1
    ubicacion: str = ""

    def __post_init__(self) -> None:
        self.descripcion = str(self.descripcion or "")
        self.codigo = str(self.codigo or "")
        self.precio = str(self.precio or "")
        self.ubicacion = str(self.ubicacion or "")
        try:
            self.cantidad = int(self.cantidad)
        except (TypeError, ValueError):
            self.cantidad = 1
        if self.cantidad < 1:
            self.cantidad = 1

    def expandir(self) -> list["Etiqueta"]:
        """Devuelve una copia por cada unidad indicada en ``cantidad``."""
        return [
            Etiqueta(self.descripcion, self.codigo, self.precio, 1, self.ubicacion)
            for _ in range(self.cantidad)
        ]

    def to_dict(self) -> dict[str, str | int]:
        return {
            "descripcion": self.descripcion,
            "codigo": self.codigo,
            "precio": self.precio,
            "cantidad": self.cantidad,
            "ubicacion": self.ubicacion,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Etiqueta":
        return cls(
            descripcion=data.get("descripcion", ""),
            codigo=data.get("codigo", ""),
            precio=data.get("precio", ""),
            cantidad=data.get("cantidad", 1),
            ubicacion=data.get("ubicacion", ""),
        )
