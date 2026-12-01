from etiquetas_ga.core.models import Etiqueta


def test_valores_por_defecto():
    etiqueta = Etiqueta()

    assert etiqueta.descripcion == ""
    assert etiqueta.codigo == ""
    assert etiqueta.precio == ""
    assert etiqueta.cantidad == 1
    assert etiqueta.ubicacion == ""


def test_normaliza_tipos_y_cantidad_invalida():
    etiqueta = Etiqueta(descripcion=None, codigo=123, precio=4.5, cantidad="0")

    assert etiqueta.descripcion == ""
    assert etiqueta.codigo == "123"
    assert etiqueta.precio == "4.5"
    assert etiqueta.cantidad == 1


def test_expandir_genera_una_copia_por_cantidad():
    etiqueta = Etiqueta("Estante", "A.1.2.3", "10", cantidad=3)

    copias = etiqueta.expandir()

    assert len(copias) == 3
    assert all(copia.codigo == "A.1.2.3" for copia in copias)
    assert all(copia.cantidad == 1 for copia in copias)


def test_dict_ida_y_vuelta():
    original = Etiqueta("Desc", "COD", "99", cantidad=2)

    recuperada = Etiqueta.from_dict(original.to_dict())

    assert recuperada == original


def test_ubicacion_se_conserva_al_expandir_y_serializar():
    etiqueta = Etiqueta("Tornillo", "750123", "", 2, "WH/Stock/A1")

    copias = etiqueta.expandir()

    assert all(copia.ubicacion == "WH/Stock/A1" for copia in copias)
    assert Etiqueta.from_dict(etiqueta.to_dict()).ubicacion == "WH/Stock/A1"


def test_ubicacion_none_se_normaliza_a_texto_vacio():
    assert Etiqueta(ubicacion=None).ubicacion == ""
