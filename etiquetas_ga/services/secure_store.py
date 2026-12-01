"""Cifrado local de credenciales.

En Windows usa DPAPI (``CryptProtectData``), de modo que solo el usuario de
Windows que guardó la contraseña puede descifrarla. En otros sistemas usa
Base64 como respaldo para no romper las pruebas, sin ser cifrado real.
"""

from __future__ import annotations

import base64
import sys

PREFIJO_DPAPI = "dpapi:"
PREFIJO_B64 = "b64:"


def proteger(texto: str) -> str:
    """Cifra un texto y devuelve una cadena lista para ``config.json``."""
    if not texto:
        return ""
    datos = texto.encode("utf-8")
    if sys.platform != "win32":
        return PREFIJO_B64 + base64.b64encode(datos).decode("ascii")
    cifrado = _dpapi_proteger(datos)
    return PREFIJO_DPAPI + base64.b64encode(cifrado).decode("ascii")


def desproteger(valor: str) -> str:
    """Descifra un valor creado por :func:`proteger`.

    Si el valor no tiene un prefijo conocido se devuelve tal cual, permitiendo
    migrar configuraciones antiguas con contraseña en texto plano.
    """
    if not valor:
        return ""
    if valor.startswith(PREFIJO_DPAPI):
        if sys.platform != "win32":
            return ""
        try:
            return _dpapi_desproteger(
                base64.b64decode(valor[len(PREFIJO_DPAPI) :])
            ).decode("utf-8")
        except Exception:
            return ""
    if valor.startswith(PREFIJO_B64):
        try:
            return base64.b64decode(valor[len(PREFIJO_B64) :]).decode("utf-8")
        except Exception:
            return ""
    return valor


# ── DPAPI (solo Windows) ──────────────────────────────────────────────────────
if sys.platform == "win32":  # pragma: no branch
    import ctypes
    from ctypes import wintypes

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    def _blob_entrada(datos: bytes) -> tuple[_DATA_BLOB, ctypes.Array]:
        buffer = ctypes.create_string_buffer(datos, len(datos))
        blob = _DATA_BLOB(len(datos), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
        return blob, buffer

    def _crypt32():
        libreria = ctypes.WinDLL("crypt32", use_last_error=True)
        libreria.CryptProtectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB),
            wintypes.LPCWSTR,
            ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DATA_BLOB),
        ]
        libreria.CryptProtectData.restype = wintypes.BOOL
        libreria.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB),
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DATA_BLOB),
        ]
        libreria.CryptUnprotectData.restype = wintypes.BOOL
        return libreria

    def _liberar_memoria(puntero) -> None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        kernel32.LocalFree(ctypes.cast(puntero, ctypes.c_void_p))

    def _dpapi_proteger(datos: bytes) -> bytes:
        crypt32 = _crypt32()
        blob_in, _buffer = _blob_entrada(datos)
        blob_out = _DATA_BLOB()
        ok = crypt32.CryptProtectData(
            ctypes.byref(blob_in),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(blob_out),
        )
        if not ok:
            raise OSError(ctypes.get_last_error(), "No se pudo cifrar con DPAPI")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            _liberar_memoria(blob_out.pbData)

    def _dpapi_desproteger(datos: bytes) -> bytes:
        crypt32 = _crypt32()
        blob_in, _buffer = _blob_entrada(datos)
        blob_out = _DATA_BLOB()
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(blob_in),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(blob_out),
        )
        if not ok:
            raise OSError(ctypes.get_last_error(), "No se pudo descifrar con DPAPI")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            _liberar_memoria(blob_out.pbData)
