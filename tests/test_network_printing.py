import pytest

from etiquetas_ga.services import network_printing as net


def test_sumatra_servidor_desactiva_la_rotacion_automatica(monkeypatch):
    comandos = []
    monkeypatch.setattr(net, "_find_sumatra", lambda: r"C:\SumatraPDF.exe")
    monkeypatch.setattr(
        net.subprocess,
        "run",
        lambda cmd, **_kw: comandos.append(cmd) or type("R", (), {"returncode": 0})(),
    )

    net._run_sumatra_print("etiquetas.pdf", "Etiquetas", copies=2)

    assert len(comandos) == 2
    assert comandos[0][comandos[0].index("-print-settings") + 1] == (
        "disable-auto-rotation,shrink"
    )


def test_impresion_remota_usa_gdi_igual_que_local(monkeypatch):
    llamadas = []
    monkeypatch.setattr(
        net, "_imprimir_gdi", lambda ruta, impresora: llamadas.append((ruta, impresora))
    )
    monkeypatch.setattr(net, "_run_sumatra_print", lambda *_a, **_k: pytest.fail("No debió usar SumatraPDF"))

    net._imprimir_en_servidor("etiquetas.pdf", "Etiquetas", copies=3)

    assert llamadas == [
        ("etiquetas.pdf", "Etiquetas"),
        ("etiquetas.pdf", "Etiquetas"),
        ("etiquetas.pdf", "Etiquetas"),
    ]


def test_impresion_remota_recurre_a_sumatra_si_gdi_falla(monkeypatch):
    respaldo = []
    monkeypatch.setattr(
        net,
        "_imprimir_gdi",
        lambda *_a, **_k: (_ for _ in ()).throw(net._ErrorImpresion("sin driver")),
    )
    monkeypatch.setattr(
        net,
        "_run_sumatra_print",
        lambda ruta, impresora, copies: respaldo.append((ruta, impresora, copies)),
    )

    net._imprimir_en_servidor("etiquetas.pdf", "Etiquetas", copies=2)

    assert respaldo == [("etiquetas.pdf", "Etiquetas", 2)]


def test_impresion_remota_no_reintenta_si_gdi_ya_envio_el_trabajo(monkeypatch):
    monkeypatch.setattr(
        net,
        "_imprimir_gdi",
        lambda *_a, **_k: (_ for _ in ()).throw(
            net._ErrorImpresion("corte a mitad", reintentable=False)
        ),
    )
    monkeypatch.setattr(
        net, "_run_sumatra_print", lambda *_a, **_k: pytest.fail("No debió reintentar")
    )

    with pytest.raises(net.NetworkPrintError, match="corte a mitad"):
        net._imprimir_en_servidor("etiquetas.pdf", "Etiquetas", copies=1)
