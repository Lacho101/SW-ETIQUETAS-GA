import pytest

from etiquetas_ga.core.version import a_pares, es_mas_nueva, normalizar_version


@pytest.mark.parametrize(
    ("version", "esperado"),
    [
        ("2.2.3", [2, 2, 3]),
        ("v2.1", [2, 1]),
        ("2.1.0", [2, 1, 0]),
        ("v2.2-beta.1", [2, 2, 0, 1]),
    ],
)
def test_a_pares(version, esperado):
    assert a_pares(version) == esperado


@pytest.mark.parametrize(
    ("actual", "nueva", "esperado"),
    [
        ("2.2.3", "2.2.4", True),
        ("2.2.3", "2.3.0", True),
        ("v2.2.3", "v2.2.3", False),
        ("2.2.3", "2.2.2", False),
        ("2.2", "2.2.0", False),
        ("2.2", "2.2.1", True),
    ],
)
def test_es_mas_nueva(actual, nueva, esperado):
    assert es_mas_nueva(actual, nueva) is esperado


def test_normalizar_version():
    assert normalizar_version("  v2.2.3 ") == "2.2.3"
    assert normalizar_version("2.2.3") == "2.2.3"
