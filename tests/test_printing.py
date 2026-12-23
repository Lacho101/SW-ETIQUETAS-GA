import ctypes
import sys
from types import SimpleNamespace

import pytest
from PIL import Image

from etiquetas_ga.services import printing


def test_get_printers_usa_winspool(monkeypatch):
    monkeypatch.setattr(printing, "_impresoras_winspool", lambda: ["A", "B"])

    assert printing.get_printers() == ["A", "B"]


def test_get_printers_recurre_a_powershell(monkeypatch):
    monkeypatch.setattr(printing, "_impresoras_winspool", lambda: [])
    monkeypatch.setattr(printing, "_impresoras_powershell", lambda: ["Red"])
    monkeypatch.setattr(printing, "_impresoras_wmic", lambda: [])

    assert printing.get_printers() == ["Red"]


def test_get_printers_tolera_errores(monkeypatch):
    def falla():
        raise OSError("sin acceso")

    monkeypatch.setattr(printing, "_impresoras_winspool", falla)
    monkeypatch.setattr(printing, "_impresoras_powershell", falla)
    monkeypatch.setattr(printing, "_impresoras_wmic", lambda: [])

    assert printing.get_printers() == []


def test_get_default_printer_usa_winspool(monkeypatch):
    monkeypatch.setattr(printing, "_predeterminada_winspool", lambda: "Principal")

    assert printing.get_default_printer() == "Principal"


def test_get_default_printer_recurre_al_registro(monkeypatch):
    monkeypatch.setattr(printing, "_predeterminada_winspool", lambda: "")
    monkeypatch.setattr(printing, "_predeterminada_powershell", lambda: "")
    monkeypatch.setattr(printing, "_predeterminada_registro", lambda: "Vieja")

    assert printing.get_default_printer() == "Vieja"


def test_lineas_limpias_ignora_cabecera_y_vacias():
    salida = "Name\r\n\r\n  Uno  \r\nname\r\nDos\r\n"

    assert printing._lineas_limpias(salida, ignorar="name") == ["Uno", "Dos"]


def test_calcular_destino_conserva_tamano_y_centra():
    x, y, ancho, alto = printing._calcular_destino(1210, 590, 5100, 6600)

    assert (ancho, alto) == (1210, 590)
    assert x == (5100 - 1210) // 2
    assert y == (6600 - 590) // 2


def test_calcular_destino_reduce_si_no_cabe():
    x, y, ancho, alto = printing._calcular_destino(4000, 2000, 1000, 1000)

    assert ancho <= 1000
    assert alto <= 1000
    assert (ancho, alto) == (1000, 500)
    assert (x, y) == (0, 250)


def test_imprimir_exige_impresora(monkeypatch, tmp_path):
    pdf = tmp_path / "etiquetas.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(printing, "get_default_printer", lambda: "")

    with pytest.raises(RuntimeError, match="ninguna impresora"):
        printing.imprimir_pdf_windows(str(pdf))


def test_imprimir_valida_que_exista_el_pdf(monkeypatch, tmp_path):
    monkeypatch.setattr(printing, "get_default_printer", lambda: "Principal")

    with pytest.raises(FileNotFoundError):
        printing.imprimir_pdf_windows(str(tmp_path / "no-existe.pdf"))


def test_imprimir_usa_gdi_por_defecto(monkeypatch, tmp_path):
    pdf = tmp_path / "etiquetas.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    llamadas = []

    monkeypatch.setattr(printing, "get_default_printer", lambda: "Principal")
    monkeypatch.setattr(
        printing,
        "_imprimir_gdi",
        lambda ruta, impresora, salida=None: llamadas.append(impresora),
    )

    printing.imprimir_pdf_windows(str(pdf))

    assert llamadas == ["Principal"]


def test_imprimir_respeta_la_impresora_elegida(monkeypatch, tmp_path):
    pdf = tmp_path / "etiquetas.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    llamadas = []

    monkeypatch.setattr(printing, "get_default_printer", lambda: "Principal")
    monkeypatch.setattr(
        printing,
        "_imprimir_gdi",
        lambda ruta, impresora, salida=None: llamadas.append(impresora),
    )

    printing.imprimir_pdf_windows(str(pdf), impresora="Etiquetas")

    assert llamadas == ["Etiquetas"]


def test_imprimir_recurre_a_sumatra_si_gdi_falla(monkeypatch, tmp_path):
    pdf = tmp_path / "etiquetas.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    usado = []

    def falla_gdi(*_args, **_kwargs):
        raise RuntimeError("sin driver")

    monkeypatch.setattr(printing, "get_default_printer", lambda: "Principal")
    monkeypatch.setattr(printing, "_imprimir_gdi", falla_gdi)
    monkeypatch.setattr(
        printing,
        "_imprimir_sumatra",
        lambda ruta, impresora: usado.append(impresora) or True,
    )

    printing.imprimir_pdf_windows(str(pdf))

    assert usado == ["Principal"]


def test_imprimir_no_reintenta_si_ya_se_envio_parte_del_trabajo(
    monkeypatch, tmp_path
):
    pdf = tmp_path / "etiquetas.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    usado = []

    def falla_gdi(*_args, **_kwargs):
        raise printing._ErrorImpresion("corte a mitad", reintentable=False)

    monkeypatch.setattr(printing, "get_default_printer", lambda: "Principal")
    monkeypatch.setattr(printing, "_imprimir_gdi", falla_gdi)
    monkeypatch.setattr(
        printing,
        "_imprimir_sumatra",
        lambda *_: usado.append("sumatra") or True,
    )

    with pytest.raises(RuntimeError, match="corte a mitad"):
        printing.imprimir_pdf_windows(str(pdf))

    assert usado == []


def test_blanco_negro_elimina_grises_antialiased():
    imagen = Image.new("RGB", (3, 1))
    imagen.putpixel((0, 0), (0, 0, 0))
    imagen.putpixel((1, 0), (128, 128, 128))
    imagen.putpixel((2, 0), (255, 255, 255))

    resultado = printing._blanco_negro(imagen)

    assert set(resultado.tobytes()) == {0, 255}


def test_imprimir_gdi_envia_barras_binarizadas_sin_tramado(monkeypatch, tmp_path):
    pdf = tmp_path / "etiquetas.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    metodos = []

    class _Fn:
        def __init__(self, fn):
            self.fn = fn
            self.argtypes = None
            self.restype = None

        def __call__(self, *args):
            return self.fn(*args)

    class GdiFalso:
        def __init__(self):
            for nombre in (
                "CreateDCW", "GetDeviceCaps", "StartDocW", "StartPage",
                "EndPage", "EndDoc", "AbortDoc", "DeleteDC",
                "SetStretchBltMode", "StretchDIBits",
            ):
                setattr(self, nombre, _Fn(getattr(self, nombre)))

        def CreateDCW(self, *_args):
            return 1

        def AbortDoc(self, *_args):
            return 1

        def DeleteDC(self, *_args):
            return 1

        def GetDeviceCaps(self, _hdc, cap):
            return {88: 203, 90: 203, 8: 409, 10: 200}[cap]

        def StartDocW(self, *_args):
            return 1

        def StartPage(self, *_args):
            return 1

        def EndPage(self, *_args):
            return 1

        def EndDoc(self, *_args):
            return 1

        def SetStretchBltMode(self, _hdc, modo):
            metodos.append(modo)
            return 1

        def StretchDIBits(
            self,
            _hdc, _x, _y, _dw, _dh, _sx, _sy, sw, sh, datos,
            _info, _usage, _rop,
        ):
            buffer = ctypes.string_at(datos, sw * sh * 4)
            metodos.append(set(buffer))
            return 1

    class _Bitmap:
        def to_pil(self):
            return Image.new("RGB", (409, 200), (150, 150, 150))

        def close(self):
            pass

    class _Pagina:
        def render(self, scale):
            return _Bitmap()

        def close(self):
            pass

    class _Doc:
        def __len__(self):
            return 1

        def __getitem__(self, _idx):
            return _Pagina()

        def close(self):
            pass

    monkeypatch.setitem(
        sys.modules,
        "pypdfium2",
        SimpleNamespace(PdfDocument=lambda _ruta: _Doc()),
    )
    monkeypatch.setattr(printing.ctypes, "WinDLL", lambda *_a, **_k: GdiFalso())

    printing._imprimir_gdi(str(pdf), "Etiquetas")

    assert metodos[0] == printing._COLORONCOLOR
    assert metodos[1].issubset({0, 255})


def test_sumatra_desactiva_la_rotacion_automatica(monkeypatch):
    comandos = []
    monkeypatch.setattr(printing.os.path, "exists", lambda _p: True)
    monkeypatch.setattr(
        printing.subprocess, "Popen", lambda cmd, **_kw: comandos.append(cmd)
    )

    printing._imprimir_sumatra("etiquetas.pdf", "Etiquetas")

    assert len(comandos) == 1
    assert comandos[0][comandos[0].index("-print-settings") + 1] == (
        "disable-auto-rotation,shrink"
    )


def test_imprimir_informa_el_error_final(monkeypatch, tmp_path):
    pdf = tmp_path / "etiquetas.pdf"
    pdf.write_bytes(b"%PDF-1.4")

    def falla(*_args, **_kwargs):
        raise RuntimeError("motivo")

    monkeypatch.setattr(printing, "get_default_printer", lambda: "Principal")
    monkeypatch.setattr(printing, "_imprimir_gdi", falla)
    monkeypatch.setattr(printing, "_imprimir_sumatra", lambda *_: False)
    monkeypatch.setattr(printing, "_imprimir_shell", lambda *_: False)

    with pytest.raises(RuntimeError) as info:
        printing.imprimir_pdf_windows(str(pdf))

    assert "Principal" in str(info.value)
    assert "motivo" in str(info.value)
