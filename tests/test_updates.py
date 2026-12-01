from etiquetas_ga.services.updates import (
    entorno_sin_pyinstaller,
    limpiar_notas,
)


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
