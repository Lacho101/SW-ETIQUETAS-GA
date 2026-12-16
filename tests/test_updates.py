import json

import pytest

from etiquetas_ga.services.updates import (
    ESTADO_APLICADA,
    ESTADO_DESCARTADA,
    ESTADO_PENDIENTE,
    confirmar_aplicacion,
    debe_avisar,
    descartar,
    entorno_sin_pyinstaller,
    leer_estado,
    limitar_reintentos,
    limpiar_notas,
    obtener_ultima_publicacion,
    registrar_intento,
    ruta_confirmacion,
    ruta_estado,
)


RELEASE = {
    "version": "3.1.4",
    "asset_id": 867110564,
    "asset_name": "ETIQUETAS.GA.exe",
    "asset_size": 61801885,
    "download_url": "https://ejemplo.invalid/app.exe",
    "prerelease": False,
}


@pytest.fixture
def estado(tmp_path):
    return tmp_path / "estado.json"


def test_limpiar_notas_quita_markdown():
    texto = "## Versión 3.0.0\n\n- Impresión\n- Recepción\n\nTexto **importante**."
    assert limpiar_notas(texto) == (
        "Versión 3.0.0\n\n• Impresión\n• Recepción\n\nTexto importante."
    )


def test_limpiar_notas_vacio():
    assert limpiar_notas("") == ""
    assert limpiar_notas(None) == ""


def test_entorno_sin_pyinstaller():
    original = {
        "_MEIPASS2": r"C:\Temp\_MEI123",
        "_PYI_APPLICATION_HOME_DIR": r"C:\Temp\_MEI123",
        "_PYI_ARCHIVE_FILE": "app.exe",
        "PYINSTALLER_RESET_ENVIRONMENT": "1",
        "PYTHONHOME": r"C:\Python",
        "PYTHONPATH": r"C:\Lib",
        "PATH": r"C:\Windows",
        "OTRA": "valor",
    }
    limpio = entorno_sin_pyinstaller(original)
    assert limpio == {"PATH": r"C:\Windows", "OTRA": "valor"}
    assert original["_MEIPASS2"] == r"C:\Temp\_MEI123"


def test_obtener_ultima_publicacion_incluye_identidad_del_asset(monkeypatch):
    payload = json.dumps(
        {
            "tag_name": "v3.1.4",
            "prerelease": False,
            "body": "Cambios",
            "assets": [
                {
                    "id": 867110564,
                    "name": "ETIQUETAS.GA.exe",
                    "size": 61801885,
                    "browser_download_url": "https://ejemplo.invalid/app.exe",
                }
            ],
        }
    ).encode("utf-8")

    class Respuesta:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return payload

    monkeypatch.setattr(
        "etiquetas_ga.services.updates.urllib.request.urlopen",
        lambda *args, **kwargs: Respuesta(),
    )

    datos = obtener_ultima_publicacion()
    assert datos["version"] == "3.1.4"
    assert datos["asset_id"] == 867110564
    assert datos["asset_size"] == 61801885


def test_debe_avisar_version_superior(estado):
    estado.write_text("{}", encoding="utf-8")
    assert debe_avisar("3.1.3", RELEASE, path=estado) is True
    assert debe_avisar("3.1.4", RELEASE, path=estado) is False
    assert debe_avisar("3.1.5", RELEASE, path=estado) is False


def test_no_avisar_release_ya_aplicada_aunque_version_compilada_sea_antigua(estado):
    """Regresión del bucle de la v3.1.4: VERSION quedó en 3.1.3."""
    registrar_intento(RELEASE, path=estado)
    ruta_confirmacion(estado).write_text("aplicada", encoding="utf-8")
    assert confirmar_aplicacion(path=estado) is True

    assert leer_estado(estado)["estado"] == ESTADO_APLICADA
    assert debe_avisar("3.1.3", RELEASE, path=estado) is False
    assert debe_avisar("3.1.3", RELEASE, path=estado, manual=True) is False


def test_reavisar_si_el_asset_fue_reemplazado(estado):
    registrar_intento(RELEASE, path=estado)
    ruta_confirmacion(estado).write_text("aplicada", encoding="utf-8")
    confirmar_aplicacion(path=estado)

    corregido = dict(RELEASE, asset_id=999999999)
    assert debe_avisar("3.1.3", corregido, path=estado) is True


def test_no_reintentar_automaticamente_instalacion_pendiente(estado):
    registrar_intento(RELEASE, path=estado)
    assert leer_estado(estado)["estado"] == ESTADO_PENDIENTE
    assert debe_avisar("3.1.3", RELEASE, path=estado) is False
    assert debe_avisar("3.1.3", RELEASE, path=estado, manual=True) is True


def test_limite_de_reintentos_y_omision(estado):
    for _ in range(3):
        registrar_intento(RELEASE, path=estado)
    limitar_reintentos(path=estado)
    assert leer_estado(estado)["estado"] == ESTADO_DESCARTADA
    assert debe_avisar("3.1.3", RELEASE, path=estado) is False

    descartar(RELEASE, path=estado)
    assert leer_estado(estado)["estado"] == ESTADO_DESCARTADA


def test_estado_danado_no_rompe_la_comprobacion(estado):
    estado.write_text("{json roto", encoding="utf-8")
    assert leer_estado(estado) == {}
    assert debe_avisar("3.1.3", RELEASE, path=estado) is True


def test_prelanzamientos_no_se_avisan(estado):
    assert debe_avisar("3.1.3", dict(RELEASE, prerelease=True), path=estado) is False
