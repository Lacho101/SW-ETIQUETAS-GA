from reportlab.lib.units import mm

from etiquetas_ga.constants import LABEL_W
from etiquetas_ga.core.models import Etiqueta
from etiquetas_ga.services.pdf import (
    BAR_MIN_PT,
    QUIET_MODULOS,
    _ancho_code128_modulos,
    _code128,
    calcular_x_precio,
    generar_pdf,
)


class CanvasFalso:
    def stringWidth(self, texto, fuente, tam):
        return len(texto) * tam * 0.5


def test_genera_un_pdf_valido(tmp_path):
    ruta = tmp_path / "etiquetas.pdf"
    etiquetas = [
        Etiqueta("Estante A", "A.1.1.1", "100"),
        Etiqueta("Estante B", "A.1.1.2", "200"),
    ]

    generar_pdf(
        etiquetas,
        str(ruta),
        copies=2,
        fuente="Helvetica",
        tam1=7,
        tam2=12,
        flags={"desc": True, "cod": True, "precio": True},
    )

    contenido = ruta.read_bytes()
    assert contenido.startswith(b"%PDF")
    assert len(contenido) > 500


def test_genera_pdf_sin_contenido_visible(tmp_path):
    ruta = tmp_path / "vacio.pdf"

    generar_pdf(
        [Etiqueta("Estante A", "A.1.1.1", "100")],
        str(ruta),
        copies=1,
        flags={"desc": False, "cod": False, "precio": False},
    )

    assert ruta.read_bytes().startswith(b"%PDF")


def test_titulo_largo_no_falla(tmp_path):
    ruta = tmp_path / "largo.pdf"

    generar_pdf(
        [Etiqueta("X" * 100, "A.1.1.1", "100")],
        str(ruta),
        flags={"desc": True, "cod": True, "precio": True},
    )

    assert ruta.exists()


def test_genera_pdf_con_ubicacion(tmp_path):
    ruta = tmp_path / "ubicacion.pdf"

    generar_pdf(
        [Etiqueta("Tornillo", "750123", "", 1, "WH/Stock/A1")],
        str(ruta),
        copies=1,
        flags={
            "desc": True,
            "cod": True,
            "precio": True,
            "ubicacion": True,
        },
    )

    assert ruta.read_bytes().startswith(b"%PDF")


def test_precio_se_mueve_al_centro_y_respeta_margen():
    canvas = CanvasFalso()
    texto = "$100"
    tam = 16
    ancho = canvas.stringWidth(texto, "Helvetica-Bold", tam)
    zona_ini = LABEL_W * 0.58 + 0.5 * mm

    x = calcular_x_precio(canvas, texto, "Helvetica-Bold", tam, zona_ini)

    # Antes se alineaba a LABEL_W - 0.4 mm: ahora queda más a la izquierda.
    assert x < LABEL_W - 0.4 * mm - ancho / 2
    assert x + ancho / 2 <= LABEL_W - 2.5 * mm + 1e-6
    assert x - ancho / 2 >= 2.5 * mm - 1e-6


def test_precio_largo_no_se_sale_del_margen_de_impresion():
    canvas = CanvasFalso()
    texto = "$1,234,567.89"
    tam = 16
    ancho = canvas.stringWidth(texto, "Helvetica-Bold", tam)

    x = calcular_x_precio(
        canvas, texto, "Helvetica-Bold", tam, LABEL_W * 0.58 + 0.5 * mm
    )

    assert x + ancho / 2 <= LABEL_W - 2.5 * mm + 1e-6
    assert x - ancho / 2 >= 2.5 * mm - 1e-6


def test_code128_usa_modulos_anchos_y_zona_de_silencio_estandar():
    cod = "GA-2026-0001"
    h_bc = 15 * mm
    avail_w = LABEL_W - 0.8 * mm
    modulos = _ancho_code128_modulos(cod, h_bc)
    bar_w = avail_w / (modulos + 2 * QUIET_MODULOS)

    bc = _code128(cod, h_bc, bar_w, QUIET_MODULOS)

    assert bar_w >= BAR_MIN_PT  # ~2 px a 203 dpi
    assert bc.width <= avail_w + 1e-6
    assert abs(bc.lquiet - bar_w * QUIET_MODULOS) < 1e-6
