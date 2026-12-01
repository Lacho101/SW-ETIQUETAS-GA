"""Consulta de la última release publicada en GitHub."""

from __future__ import annotations

import json
import os
import re
import urllib.request

from ..constants import UPDATE_API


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
        "notas": data.get("body") or "",
        "prerelease": bool(data.get("prerelease")),
        "download_url": asset.get("browser_download_url") if asset else None,
        "asset_name": asset.get("name") if asset else None,
    }
