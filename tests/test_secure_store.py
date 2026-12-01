import pytest

from etiquetas_ga.services.secure_store import desproteger, proteger


@pytest.mark.parametrize("texto", ["", "secreto", "clave con espacios", "áéíóú ñ"])
def test_ida_y_vuelta(texto):
    assert desproteger(proteger(texto)) == texto


def test_no_guarda_el_texto_en_claro():
    cifrado = proteger("mi-password-super-secreta")

    assert cifrado
    assert "mi-password-super-secreta" not in cifrado


def test_valor_vacio():
    assert proteger("") == ""
    assert desproteger("") == ""


def test_texto_plano_legado_se_respeta():
    assert desproteger("password-antigua") == "password-antigua"


def test_valor_corrupto_devuelve_vacio():
    assert desproteger("dpapi:esto-no-es-base64") == ""
    assert desproteger("b64:@@@") == ""
