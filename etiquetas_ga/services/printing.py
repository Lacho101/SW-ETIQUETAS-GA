"""Impresión y apertura de PDFs en Windows.

El listado de impresoras usa la API nativa de Windows (``winspool.drv``) y no
depende de ``wmic``, que ya no está disponible en Windows 11. La impresión a
una impresora concreta se hace por GDI: el PDF se renderiza con PDFium y cada
página se envía directamente al driver de la impresora, respetando el tamaño
físico de la etiqueta.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
from ctypes import wintypes

# EnumPrinters: impresoras locales y conexiones de red.
PRINTER_ENUM_LOCAL = 0x00000002
PRINTER_ENUM_CONNECTIONS = 0x00000004

# Constantes GDI que usamos.
_LOGPIXELSX = 88
_LOGPIXELSY = 90
_HORZRES = 8
_VERTRES = 10
_SRCCOPY = 0x00CC0020
_COLORONCOLOR = 3  # sin tramado: conserva bordes negros/blancos nítidos
_DIB_RGB_COLORS = 0
_MAX_DPI_RENDER = 300

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class _ErrorImpresion(Exception):
    """Error de impresión con indicación de si es seguro reintentar."""

    def __init__(self, mensaje: str, reintentable: bool = True):
        super().__init__(mensaje)
        self.reintentable = reintentable


class _PRINTER_INFO_4W(ctypes.Structure):
    _fields_ = [
        ("pPrinterName", wintypes.LPWSTR),
        ("pServerName", wintypes.LPWSTR),
        ("Attributes", wintypes.DWORD),
    ]


class _DOCINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_int),
        ("lpszDocName", wintypes.LPCWSTR),
        ("lpszOutput", wintypes.LPCWSTR),
        ("lpszDatatype", wintypes.LPCWSTR),
        ("fwType", wintypes.DWORD),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


# ── Listado de impresoras ─────────────────────────────────────────────────────


def get_printers() -> list[str]:
    """Devuelve las impresoras instaladas en Windows (locales y de red)."""
    for fuente in (
        _impresoras_winspool,
        _impresoras_powershell,
        _impresoras_wmic,
    ):
        try:
            nombres = fuente()
        except Exception:
            nombres = []
        if nombres:
            return nombres
    return []


def get_default_printer() -> str:
    """Devuelve el nombre de la impresora predeterminada del sistema."""
    for fuente in (
        _predeterminada_winspool,
        _predeterminada_powershell,
        _predeterminada_registro,
    ):
        try:
            nombre = fuente()
        except Exception:
            nombre = ""
        if nombre:
            return nombre
    return ""


def _impresoras_winspool() -> list[str]:
    """Enumera impresoras con la API nativa (rápida y sin procesos externos)."""
    if os.name != "nt":
        return []
    winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
    flags = PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS
    needed = wintypes.DWORD()
    returned = wintypes.DWORD()

    winspool.EnumPrintersW(
        flags,
        None,
        4,
        None,
        0,
        ctypes.byref(needed),
        ctypes.byref(returned),
    )
    if not needed.value:
        return []

    buffer = ctypes.create_string_buffer(needed.value)
    ok = winspool.EnumPrintersW(
        flags,
        None,
        4,
        buffer,
        needed.value,
        ctypes.byref(needed),
        ctypes.byref(returned),
    )
    if not ok:
        return []

    info = ctypes.cast(buffer, ctypes.POINTER(_PRINTER_INFO_4W))
    nombres: list[str] = []
    for i in range(returned.value):
        nombre = info[i].pPrinterName
        if nombre and nombre not in nombres:
            nombres.append(nombre)
    return nombres


def _impresoras_powershell() -> list[str]:
    """Alternativa mediante PowerShell (Windows 8/10/11)."""
    if os.name != "nt":
        return []
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "Get-Printer | Select-Object -ExpandProperty Name",
        ],
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=_CREATE_NO_WINDOW,
    )
    return _lineas_limpias(result.stdout)


def _impresoras_wmic() -> list[str]:
    """Último recurso para equipos antiguos que todavía tengan wmic."""
    try:
        result = subprocess.run(
            ["wmic", "printer", "get", "name"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=_CREATE_NO_WINDOW,
        )
    except Exception:
        return []
    return _lineas_limpias(result.stdout, ignorar="name")


def _predeterminada_winspool() -> str:
    if os.name != "nt":
        return ""
    winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
    size = wintypes.DWORD()
    winspool.GetDefaultPrinterW(None, ctypes.byref(size))
    if not size.value:
        return ""
    buffer = ctypes.create_unicode_buffer(size.value)
    if not winspool.GetDefaultPrinterW(buffer, ctypes.byref(size)):
        return ""
    return buffer.value


def _predeterminada_powershell() -> str:
    if os.name != "nt":
        return ""
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "(Get-CimInstance Win32_Printer | Where-Object Default "
            "| Select-Object -First 1 -ExpandProperty Name)",
        ],
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=_CREATE_NO_WINDOW,
    )
    nombres = _lineas_limpias(result.stdout)
    return nombres[0] if nombres else ""


def _predeterminada_registro() -> str:
    """Lee la impresora predeterminada del registro del usuario actual."""
    if os.name != "nt":
        return ""
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows NT\CurrentVersion\Windows",
        ) as clave:
            valor, _ = winreg.QueryValueEx(clave, "Device")
    except Exception:
        return ""
    # El valor tiene la forma "Nombre,driver,puerto"; algunos nombres llevan
    # comas, así que separamos solo las dos últimas partes.
    return str(valor).rsplit(",", 2)[0].strip()


def _lineas_limpias(salida: str, ignorar: str = "") -> list[str]:
    ignorar = ignorar.strip().lower()
    return [
        linea.strip()
        for linea in salida.splitlines()
        if linea.strip() and linea.strip().lower() != ignorar
    ]


# ── Impresión ─────────────────────────────────────────────────────────────────


def imprimir_pdf_windows(ruta: str, impresora: str = "") -> None:
    """Envía el PDF a la impresora indicada o a la predeterminada del sistema.

    Prioriza la impresión directa por GDI (sin visores externos). Si no se
    puede, intenta SumatraPDF y, por último, el verbo ``printto`` de Windows.
    """
    destino = (impresora or "").strip() or get_default_printer()
    if not destino:
        raise RuntimeError(
            "No se encontró ninguna impresora disponible en Windows."
        )
    if not os.path.exists(ruta):
        raise FileNotFoundError(f"No existe el archivo PDF: {ruta}")

    errores: list[str] = []

    try:
        _imprimir_gdi(ruta, destino)
        return
    except _ErrorImpresion as ex:
        if not ex.reintentable:
            raise RuntimeError(
                f"No se pudo imprimir en «{destino}». Detalle: {ex}"
            ) from ex
        errores.append(f"GDI: {ex}")
    except Exception as ex:
        errores.append(f"GDI: {ex}")

    try:
        if _imprimir_sumatra(ruta, destino):
            return
    except Exception as ex:
        errores.append(f"SumatraPDF: {ex}")

    try:
        if _imprimir_shell(ruta, destino):
            return
    except Exception as ex:
        errores.append(f"Windows: {ex}")

    detalle = " | ".join(errores) if errores else "sin detalles"
    raise RuntimeError(
        f"No se pudo imprimir en «{destino}». Detalle: {detalle}"
    )


def _imprimir_gdi(ruta: str, impresora: str, salida: str | None = None) -> None:
    """Renderiza el PDF y lo envía al driver de la impresora mediante GDI."""
    if os.name != "nt":
        raise _ErrorImpresion(
            "La impresión GDI solo está disponible en Windows."
        )

    try:
        import pypdfium2 as pdfium
    except Exception as ex:  # pragma: no cover - depende del entorno
        raise _ErrorImpresion(
            "No se encontró el motor PDF (pypdfium2)."
        ) from ex

    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _configurar_gdi(gdi32)

    hdc = gdi32.CreateDCW("WINSPOOL", impresora, None, None)
    if not hdc:
        raise _ErrorImpresion(
            _mensaje_error(f"No se pudo abrir la impresora «{impresora}»")
        )

    doc = None
    try:
        doc = pdfium.PdfDocument(ruta)
        dpi_x = max(72, int(gdi32.GetDeviceCaps(hdc, _LOGPIXELSX)))
        dpi_y = max(72, int(gdi32.GetDeviceCaps(hdc, _LOGPIXELSY)))
        ancho_area = max(1, int(gdi32.GetDeviceCaps(hdc, _HORZRES)))
        alto_area = max(1, int(gdi32.GetDeviceCaps(hdc, _VERTRES)))
        dpi_render = min(max(dpi_x, dpi_y), _MAX_DPI_RENDER)

        info = _DOCINFOW()
        info.cbSize = ctypes.sizeof(_DOCINFOW)
        info.lpszDocName = "Etiquetas GA"
        info.lpszOutput = salida
        if gdi32.StartDocW(hdc, ctypes.byref(info)) <= 0:
            raise _ErrorImpresion(
                _mensaje_error("No se pudo iniciar el trabajo")
            )

        try:
            for indice in range(len(doc)):
                pagina = doc[indice]
                try:
                    bitmap = pagina.render(scale=dpi_render / 72)
                    try:
                        imagen = _blanco_negro(bitmap.to_pil())
                        # BGRX es el orden que espera un DIB de 32 bits.
                        datos = imagen.tobytes("raw", "BGRX")
                        ancho = imagen.width
                        alto = imagen.height
                    finally:
                        bitmap.close()
                finally:
                    pagina.close()

                dest_w = max(1, round(ancho * dpi_x / dpi_render))
                dest_h = max(1, round(alto * dpi_y / dpi_render))
                x, y, dest_w, dest_h = _calcular_destino(
                    dest_w, dest_h, ancho_area, alto_area
                )

                if gdi32.StartPage(hdc) <= 0:
                    raise RuntimeError(
                        _mensaje_error("No se pudo iniciar la página")
                    )
                try:
                    gdi32.SetStretchBltMode(hdc, _COLORONCOLOR)
                    _stretch_dib(
                        gdi32, hdc, x, y, dest_w, dest_h, ancho, alto, datos
                    )
                finally:
                    if gdi32.EndPage(hdc) <= 0:
                        raise RuntimeError(
                            _mensaje_error("No se pudo finalizar la página")
                        )
            if gdi32.EndDoc(hdc) <= 0:
                raise RuntimeError(_mensaje_error("No se pudo enviar a la cola"))
        except Exception as ex:
            gdi32.AbortDoc(hdc)
            if isinstance(ex, _ErrorImpresion):
                raise
            # Ya se pudo haber enviado parte del trabajo: no reintentar para
            # evitar etiquetas duplicadas.
            raise _ErrorImpresion(str(ex), reintentable=False) from ex
    finally:
        try:
            if doc is not None:
                doc.close()
        finally:
            gdi32.DeleteDC(hdc)


def _blanco_negro(imagen):
    """Convierte la página a blanco/negro puro antes de enviarla a GDI.

    Las impresoras térmicas de etiquetas son de 1 bit: si reciben los grises
    del antialiasing del PDF, el driver aplica tramado y los módulos finos del
    código de barras se ensanchan o se cierran (un «-» puede llegar a leerse
    como «'» / «´»). Binarizar mantiene las barras y espacios exactos.
    """
    gris = imagen.convert("L")
    return gris.point(lambda p: 0 if p < 160 else 255).convert("RGB")


def _calcular_destino(
    ancho: int, alto: int, ancho_area: int, alto_area: int
) -> tuple[int, int, int, int]:
    """Ajusta la página al área imprimible sin ampliarla ni deformarla."""
    ancho = max(1, int(ancho))
    alto = max(1, int(alto))
    ancho_area = max(1, int(ancho_area))
    alto_area = max(1, int(alto_area))
    escala = min(1.0, ancho_area / ancho, alto_area / alto)
    dest_w = max(1, round(ancho * escala))
    dest_h = max(1, round(alto * escala))
    x = max(0, (ancho_area - dest_w) // 2)
    y = max(0, (alto_area - dest_h) // 2)
    return x, y, dest_w, dest_h


def _configurar_gdi(gdi32) -> None:
    """Declara las firmas para que los punteros de 64 bits no se trunquen."""
    gdi32.CreateDCW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        ctypes.c_void_p,
    ]
    gdi32.CreateDCW.restype = wintypes.HDC
    gdi32.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.GetDeviceCaps.restype = ctypes.c_int
    gdi32.StartDocW.argtypes = [wintypes.HDC, ctypes.POINTER(_DOCINFOW)]
    gdi32.StartDocW.restype = ctypes.c_int
    gdi32.StartPage.argtypes = [wintypes.HDC]
    gdi32.StartPage.restype = ctypes.c_int
    gdi32.EndPage.argtypes = [wintypes.HDC]
    gdi32.EndPage.restype = ctypes.c_int
    gdi32.EndDoc.argtypes = [wintypes.HDC]
    gdi32.EndDoc.restype = ctypes.c_int
    gdi32.AbortDoc.argtypes = [wintypes.HDC]
    gdi32.AbortDoc.restype = ctypes.c_int
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL
    gdi32.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.SetStretchBltMode.restype = ctypes.c_int


def _stretch_dib(
    gdi32,
    hdc,
    x: int,
    y: int,
    dest_w: int,
    dest_h: int,
    ancho: int,
    alto: int,
    datos: bytes,
) -> None:
    gdi32.StretchDIBits.argtypes = [
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.UINT,
        wintypes.DWORD,
    ]
    gdi32.StretchDIBits.restype = ctypes.c_int

    info = _BITMAPINFOHEADER()
    info.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
    info.biWidth = ancho
    info.biHeight = -alto  # negativo = filas de arriba hacia abajo
    info.biPlanes = 1
    info.biBitCount = 32
    info.biCompression = 0  # BI_RGB
    info.biSizeImage = len(datos)

    buffer = (ctypes.c_char * len(datos)).from_buffer_copy(datos)
    resultado = gdi32.StretchDIBits(
        hdc,
        x,
        y,
        dest_w,
        dest_h,
        0,
        0,
        ancho,
        alto,
        ctypes.cast(buffer, ctypes.c_void_p),
        ctypes.byref(info),
        _DIB_RGB_COLORS,
        _SRCCOPY,
    )
    if resultado <= 0:
        raise RuntimeError(_mensaje_error("No se pudo dibujar la página"))


def _imprimir_sumatra(ruta: str, impresora: str) -> bool:
    """Imprime con SumatraPDF si está instalado (soporta impresora directa)."""
    rutas = [
        r"C:\Program Files\SumatraPDF\SumatraPDF.exe",
        r"C:\Program Files (x86)\SumatraPDF\SumatraPDF.exe",
        os.path.expandvars(
            r"%LOCALAPPDATA%\SumatraPDF\SumatraPDF.exe"
        ),
    ]
    sumatra = next((p for p in rutas if os.path.exists(p)), None)
    if not sumatra:
        return False
    subprocess.Popen(
        [
            sumatra,
            "-print-to",
            impresora,
            "-print-settings",
            # El PDF de etiqueta es apaisado (51,20 x 25,00 mm): sin esto
            # SumatraPDF lo rota 90° para ajustarlo a papel vertical.
            "disable-auto-rotation,shrink",
            "-silent",
            ruta,
        ],
        creationflags=_CREATE_NO_WINDOW,
    )
    return True


def _imprimir_shell(ruta: str, impresora: str) -> bool:
    """Fallback mediante el verbo ``printto`` del visor PDF predeterminado."""
    if os.name != "nt":
        return False
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)

    class _SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", ctypes.c_ulong),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIcon", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    info = _SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(_SHELLEXECUTEINFOW)
    info.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "printto"
    info.lpFile = ruta
    info.lpParameters = f'"{impresora}"'
    info.nShow = 0  # SW_HIDE
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_SHELLEXECUTEINFOW)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    return bool(shell32.ShellExecuteExW(ctypes.byref(info)))


def _mensaje_error(prefijo: str) -> str:
    codigo = ctypes.get_last_error()
    if not codigo:
        return prefijo
    try:
        detalle = ctypes.FormatError(codigo).strip()
    except Exception:
        detalle = ""
    return f"{prefijo} (código {codigo}{': ' + detalle if detalle else ''})"


def abrir_pdf(ruta: str) -> None:
    """Abre el PDF con Brave si está instalado o con el visor predeterminado."""
    brave_paths = [
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
        os.path.expandvars(
            r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"
        ),
    ]
    for bpath in brave_paths:
        if os.path.exists(bpath):
            try:
                subprocess.Popen([bpath, ruta])
                return
            except Exception:
                pass
    # Fallback: abrir con el navegador/visor predeterminado
    try:
        os.startfile(ruta)
    except Exception:
        pass
