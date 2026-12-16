"""Consulta de releases y control del estado de actualización.

Además de leer la última publicación de GitHub, este módulo guarda un pequeño
archivo junto a ``config.json`` con la última release evaluada. Ese registro
evita el bucle de avisos que aparece cuando un ejecutable compilado conserva
una constante ``VERSION`` antigua (caso ocurrido en la release v3.1.4).
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
import urllib.request
from pathlib import Path

from ..config import CONFIG_PATH
from ..constants import UPDATE_API
from ..core.version import es_mas_nueva, normalizar_version

ESTADO_PENDIENTE = "pendiente"
ESTADO_APLICADA = "aplicada"
ESTADO_DESCARTADA = "descartada"
MAX_REINTENTOS = 3

_RUTA_ESTADO: Path | None = None


def entorno_sin_pyinstaller(entorno: dict[str, str] | None = None) -> dict[str, str]:
    """Copia el entorno quitando las variables del bootloader de PyInstaller.

    Al relanzar otro ejecutable ``--onefile`` hay que evitar que herede
    ``_MEIPASS2``/``_PYI_*``: apuntan a la carpeta ``_MEI`` del proceso actual,
    que se elimina al salir y provoca ``Failed to load Python DLL``.
    """
    limpio = dict(os.environ if entorno is None else entorno)
    for clave in list(limpio):
        if (
            clave == "_MEIPASS2"
            or clave.startswith("_PYI_")
            or clave == "PYINSTALLER_RESET_ENVIRONMENT"
        ):
            limpio.pop(clave, None)
    limpio.pop("PYTHONHOME", None)
    limpio.pop("PYTHONPATH", None)
    return limpio


def limpiar_notas(notas: str) -> str:
    """Convierte el Markdown básico de las notas en texto plano.

    El diálogo de actualización es un ``QMessageBox`` que no interpreta
    Markdown, así que se quitan encabezados (``##``), viñetas y énfasis.
    """
    lineas: list[str] = []
    for linea in (notas or "").splitlines():
        texto = linea.rstrip()
        if not texto.strip():
            lineas.append("")
            continue
        texto = re.sub(r"^\s{0,3}#{1,6}\s*", "", texto)
        texto = re.sub(r"^\s*[-*+]\s+", "• ", texto)
        texto = texto.replace("**", "").replace("__", "")
        lineas.append(texto)
    return "\n".join(lineas).strip()


def obtener_ultima_publicacion() -> dict:
    """Consulta la última release del repositorio configurado."""
    req = urllib.request.Request(
        UPDATE_API,
        headers={
            "User-Agent": "SW-ETIQUETAS-GA",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        # ``json.loads`` acepta bytes y detecta UTF-8/16/32; GitHub siempre
        # responde UTF-8, por lo que no se deja que la plataforma adivine.
        data = json.loads(response.read())

    tag = str(data.get("tag_name", "")).lstrip("v")
    assets = data.get("assets", []) or []
    asset = next(
        (a for a in assets if str(a.get("name", "")).lower().endswith(".exe")),
        None,
    )
    return {
        "version": tag,
        "tag": str(data.get("tag_name", "")),
        "notas": data.get("body") or "",
        "prerelease": bool(data.get("prerelease")),
        "download_url": asset.get("browser_download_url") if asset else None,
        "asset_name": asset.get("name") if asset else None,
        # La identidad del asset permite detectar un re-upload con el mismo
        # tag: GitHub le asigna un id nuevo, por lo que se vuelve a avisar.
        "asset_id": asset.get("id") if asset else None,
        "asset_size": int(asset.get("size") or 0) if asset else 0,
    }


# ── Estado persistente de actualizaciones ──────────────────────────────────
def ruta_estado(path: str | Path | None = None) -> Path:
    """Ruta del archivo de estado (junto a ``config.json`` o en temp)."""
    global _RUTA_ESTADO
    if path is not None:
        return Path(path)
    if _RUTA_ESTADO is not None:
        return _RUTA_ESTADO
    base = CONFIG_PATH.parent
    try:
        base.mkdir(parents=True, exist_ok=True)
        prueba = base / "_estado_actualizacion.tmp"
        prueba.write_text("", encoding="utf-8")
        prueba.unlink()
        _RUTA_ESTADO = base / "_estado_actualizacion.json"
    except OSError:
        _RUTA_ESTADO = (
            Path(tempfile.gettempdir())
            / f"_estado_actualizacion_{Path.home().name}.json"
        )
    return _RUTA_ESTADO


def ruta_confirmacion(path: str | Path | None = None) -> Path:
    """Marcador que escribe el ``.bat`` cuando el reemplazo terminó bien."""
    return ruta_estado(path).with_suffix(".ok")


def leer_estado(path: str | Path | None = None) -> dict:
    """Lee el estado; cualquier archivo dañado se trata como si no existiera."""
    try:
        with open(ruta_estado(path), encoding="utf-8") as archivo:
            datos = json.load(archivo)
        return datos if isinstance(datos, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def guardar_estado(estado: dict, path: str | Path | None = None) -> None:
    """Guarda el estado ignorando errores de disco."""
    try:
        with open(ruta_estado(path), "w", encoding="utf-8") as archivo:
            json.dump(estado, archivo, indent=2, ensure_ascii=False)
    except OSError:
        pass


def identidad(publicacion: dict) -> dict:
    """Versión y asset que identifican de forma única un intento."""
    return {
        "version": normalizar_version(publicacion.get("version", "")),
        "asset_id": publicacion.get("asset_id"),
    }


def _es_mismo_release(estado: dict, publicacion: dict) -> bool:
    ident = identidad(publicacion)
    return bool(ident["version"]) and all(
        estado.get(clave) == valor for clave, valor in ident.items()
    )


def registrar_intento(publicacion: dict, path: str | Path | None = None) -> dict:
    """Marca una release como «en proceso» antes de preparar el ``.bat``."""
    estado = leer_estado(path)
    mismo = _es_mismo_release(estado, publicacion)
    estado.update(identidad(publicacion))
    estado["estado"] = ESTADO_PENDIENTE
    estado["intentos"] = (int(estado.get("intentos", 0)) + 1) if mismo else 1
    estado["fecha"] = time.strftime("%Y-%m-%d %H:%M:%S")
    guardar_estado(estado, path)
    return estado


def confirmar_aplicacion(path: str | Path | None = None) -> bool:
    """Pasa a «aplicada» si el ``.bat`` dejó su marcador de éxito."""
    marcador = ruta_confirmacion(path)
    estado = leer_estado(path)
    if estado.get("estado") != ESTADO_PENDIENTE or not marcador.exists():
        return False
    estado["estado"] = ESTADO_APLICADA
    estado["confirmada_en"] = time.strftime("%Y-%m-%d %H:%M:%S")
    guardar_estado(estado, path)
    try:
        marcador.unlink()
    except OSError:
        pass
    return True


def limitar_reintentos(path: str | Path | None = None) -> None:
    """Deja de insistir tras varios intentos fallidos del mismo instalador."""
    estado = leer_estado(path)
    if (
        estado.get("estado") == ESTADO_PENDIENTE
        and int(estado.get("intentos", 0)) >= MAX_REINTENTOS
    ):
        estado["estado"] = ESTADO_DESCARTADA
        guardar_estado(estado, path)


def descartar(publicacion: dict, path: str | Path | None = None) -> None:
    """El usuario elige no volver a ser molestado con esta release."""
    estado = leer_estado(path)
    estado.update(identidad(publicacion))
    estado["estado"] = ESTADO_DESCARTADA
    estado["intentos"] = 0
    guardar_estado(estado, path)


def debe_avisar(
    actual: str,
    publicacion: dict,
    estado: dict | None = None,
    path: str | Path | None = None,
    manual: bool = False,
) -> bool:
    """Decide si corresponde mostrar el aviso de actualización.

    La comprobación habitual es ``VERSION < release``. El estado persistente
    añade dos guardas: no repetir el aviso de una release ya aplicada o
    descartada (incluso si el ejecutable sigue reportando una versión antigua),
    y no reintentar automáticamente una instalación pendiente.
    """
    nueva = normalizar_version(publicacion.get("version", ""))
    if not nueva or publicacion.get("prerelease"):
        return False
    if not es_mas_nueva(actual, nueva):
        return False

    estado = estado if estado is not None else leer_estado(path)
    if _es_mismo_release(estado, publicacion):
        situacion = estado.get("estado")
        if situacion in (ESTADO_APLICADA, ESTADO_DESCARTADA):
            return False
        if situacion == ESTADO_PENDIENTE and not manual:
            return False
    return True
