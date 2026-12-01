from etiquetas_ga.core.series import generar_serie, serie_desde_parametros


def test_genera_todo_el_rango():
    etiquetas = generar_serie("A", 1, 2, 1, 1, 1, 2)

    assert [e.codigo for e in etiquetas] == [
        "A.1.1.1",
        "A.1.1.2",
        "A.2.1.1",
        "A.2.1.2",
    ]
    assert all(e.descripcion == "Serie GA" for e in etiquetas)
    assert all(e.precio == "" for e in etiquetas)


def test_prefijo_vacio_usa_a():
    etiquetas = generar_serie("  ", 1, 1, 1, 1, 1, 1)

    assert etiquetas[0].codigo == "A.1.1.1"


def test_desde_parametros_de_texto():
    etiquetas = serie_desde_parametros(
        {
            "pref": "B",
            "n2i": "1",
            "n2f": "1",
            "n3i": "3",
            "n3f": "4",
            "n4i": "1",
            "n4f": "1",
        }
    )

    assert [e.codigo for e in etiquetas] == ["B.1.3.1", "B.1.4.1"]


def test_parametros_invalidos_devuelven_lista_vacia():
    assert serie_desde_parametros({"pref": "A", "n2i": "x"}) == []
