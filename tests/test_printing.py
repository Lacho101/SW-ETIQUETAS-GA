import pytest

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
