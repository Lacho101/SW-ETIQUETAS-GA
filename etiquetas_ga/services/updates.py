"""Consulta de la última release publicada en GitHub."""

from __future__ import annotations

import json
import urllib.request

from ..constants import UPDATE_API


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
        data = json.loads(response.read().decode("utf-8"))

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
