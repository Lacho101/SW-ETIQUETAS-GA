from etiquetas_ga.core.models import Etiqueta
from etiquetas_ga.services.pdf import generar_pdf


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
