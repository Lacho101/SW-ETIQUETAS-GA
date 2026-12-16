"""Workers de PyQt para comprobar y descargar actualizaciones."""

from __future__ import annotations

import os
import urllib.request

from PyQt6.QtCore import QObject, pyqtSignal

from ..services.odoo import OdooClient, OdooConfig
from ..services.updates import obtener_ultima_publicacion


class CheckUpdateWorker(QObject):
    listo = pyqtSignal(dict)
    fallo = pyqtSignal(str)

    def run(self) -> None:
        try:
            self.listo.emit(obtener_ultima_publicacion())
        except Exception as ex:
            self.fallo.emit(str(ex))


class DescargaWorker(QObject):
    progreso = pyqtSignal(int, int)
    listo = pyqtSignal(str)
    fallo = pyqtSignal(str)

    def __init__(self, url: str, destino: str, esperado: int = 0):
        super().__init__()
        self.url = url
        self.destino = destino
        self.esperado = esperado

    def run(self) -> None:
        try:
            def hook(done: int, block: int, total: int) -> None:
                self.progreso.emit(done * block, total)

            urllib.request.urlretrieve(self.url, self.destino, reporthook=hook)
            if self.esperado and os.path.getsize(self.destino) != self.esperado:
                raise RuntimeError(
                    "La descarga quedó incompleta. Inténtalo de nuevo."
                )
            with open(self.destino, "rb") as archivo:
                if archivo.read(2) != b"MZ":
                    raise RuntimeError(
                        "El archivo descargado no es un ejecutable válido."
                    )
            self.listo.emit(self.destino)
        except Exception as ex:
            self.fallo.emit(str(ex))


class OdooRecepcionesWorker(QObject):
    listo = pyqtSignal(list)
    fallo = pyqtSignal(str)

    def __init__(self, config: dict, busqueda: str = ""):
        super().__init__()
        self.config = config
        self.busqueda = busqueda

    def run(self) -> None:
        try:
            cliente = OdooClient(OdooConfig(**self.config))
            cliente.autenticar()
            self.listo.emit(cliente.listar_recepciones(busqueda=self.busqueda))
        except Exception as ex:
            self.fallo.emit(str(ex))


class OdooLineasWorker(QObject):
    listo = pyqtSignal(int, list)
    fallo = pyqtSignal(str)

    def __init__(self, config: dict, picking_id: int):
        super().__init__()
        self.config = config
        self.picking_id = picking_id

    def run(self) -> None:
        try:
            cliente = OdooClient(OdooConfig(**self.config))
            lineas = cliente.obtener_lineas_recepcion(self.picking_id)
            self.listo.emit(self.picking_id, lineas)
        except Exception as ex:
            self.fallo.emit(str(ex))


class OdooProductosWorker(QObject):
    listo = pyqtSignal(list)
    fallo = pyqtSignal(str)

    def __init__(self, config: dict, busqueda: str = ""):
        super().__init__()
        self.config = config
        self.busqueda = busqueda

    def run(self) -> None:
        try:
            cliente = OdooClient(OdooConfig(**self.config))
            cliente.autenticar()
            self.listo.emit(cliente.buscar_productos(self.busqueda))
        except Exception as ex:
            self.fallo.emit(str(ex))
