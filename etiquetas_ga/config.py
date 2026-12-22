"""Persistencia y resolución de rutas de configuración.

La configuración se mantiene en ``config.json`` junto al ejecutable (en modo
compilado) o junto al punto de entrada del proyecto (en modo desarrollo), tal
como lo hacía la versión monolítica original.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any, Mapping

DEFAULT_CFG: dict[str, Any] = {
    "fuente": "Helvetica",
    "tam_linea1": 9,
    "tam_linea2": 18,
    "copias": 1,
    "abrir_pdf": True,
    "auto_update": True,
    "modo": "manual",
    "mostrar_desc": True,
    "mostrar_cod": True,
    "mostrar_precio": True,
    "mostrar_ubicacion": True,
    "mostrar_vista_previa": True,
    "mostrar_opciones": True,
    "impresora": "",
    "serie": {
        "pref": "A",
        "n2i": "1",
        "n2f": "1",
        "n3i": "1",
        "n3f": "6",
        "n4i": "1",
        "n4f": "5",
    },
    "odoo": {
        "url": "",
        "db": "",
        "usuario": "",
        "password_cifrada": "",
        "guardar_password": True,
    },
    "red_impresion": {
        "compartir": False,
        "puerto": 8765,
        "clave_cifrada": "",
        "host_manual": "",
    },
}

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent


def es_frozen() -> bool:
    """Indica si la aplicación se ejecuta empaquetada con PyInstaller."""
    return bool(getattr(sys, "frozen", False))


def _config_path() -> Path:
    """Devuelve la ruta de ``config.json`` según el modo de ejecución."""
    if es_frozen():
        return Path(sys.executable).parent / "config.json"
    return PROJECT_DIR / "config.json"


CONFIG_PATH = _config_path()


def resolver_ruta(ruta_relativa: str) -> str:
    """Resuelve un recurso empaquetado por PyInstaller o del proyecto."""
    base = getattr(sys, "_MEIPASS", None)
    if base is None:
        base = Path(sys.executable).parent if es_frozen() else PROJECT_DIR
    return str(Path(base) / ruta_relativa)


def combinar_cfg(cfg: Mapping[str, Any] | None) -> dict[str, Any]:
    """Combina una configuración cargada con los valores por defecto.

    Los valores anidados (``serie``) también se completan, evitando que una
    configuración antigua o incompleta deje claves sin definir.
    """
    resultado = copy.deepcopy(DEFAULT_CFG)
    if not isinstance(cfg, Mapping):
        return resultado

    for clave, valor in cfg.items():
        if isinstance(resultado.get(clave), dict) and isinstance(valor, Mapping):
            resultado[clave].update(valor)
        else:
            resultado[clave] = valor
    return resultado


def cargar_cfg(path: str | Path | None = None) -> dict[str, Any]:
    """Carga la configuración desde disco, aplicando valores por defecto."""
    ruta = Path(path) if path is not None else CONFIG_PATH
    if ruta.exists():
        try:
            with open(ruta, encoding="utf-8") as archivo:
                return combinar_cfg(json.load(archivo))
        except (OSError, json.JSONDecodeError):
            pass
    return copy.deepcopy(DEFAULT_CFG)


def guardar_cfg(cfg: Mapping[str, Any], path: str | Path | None = None) -> None:
    """Guarda la configuración en disco ignorando errores de escritura."""
    ruta = Path(path) if path is not None else CONFIG_PATH
    try:
        with open(ruta, "w", encoding="utf-8") as archivo:
            json.dump(cfg, archivo, indent=2, ensure_ascii=False)
    except OSError:
        pass
