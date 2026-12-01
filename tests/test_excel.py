import openpyxl

from etiquetas_ga.services.excel import (
    autodetectar_columnas,
    cargar_libro,
    extraer_etiquetas,
    leer_cabeceras,
)


def _crear_libro(tmp_path):
    ruta = tmp_path / "etiquetas.xlsx"
    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.append(["Descripción", "Código", "Precio", "Cantidad"])
    hoja.append(["Estante A", "A.1.1.1", 100, 2])
    hoja.append([None, None, None, None])
    hoja.append(["Estante B", "A.1.1.2", None, "x"])
    hoja.append([None, "A.1.1.3", 50, 0])
    libro.save(ruta)
    return ruta


def test_leer_cabeceras_con_nombres_y_columnas_vacias(tmp_path):
    hoja = cargar_libro(str(_crear_libro(tmp_path))).active

    assert leer_cabeceras(hoja) == [
        "Descripción",
        "Código",
        "Precio",
        "Cantidad",
    ]


def test_autodetectar_columnas():
    indices = autodetectar_columnas(
        ["Descripción", "Código", "Precio", "Cantidad"]
    )

    assert indices == {
        "descripcion": 0,
        "codigo": 1,
        "precio": 2,
        "cantidad": 3,
    }


def test_autodetectar_sin_coincidencias():
    assert autodetectar_columnas(["A", "B"]) == {
        "descripcion": None,
        "codigo": None,
        "precio": None,
        "cantidad": None,
    }


def test_extraer_etiquetas_omite_filas_vacias_y_normaliza(tmp_path):
    hoja = cargar_libro(str(_crear_libro(tmp_path))).active

    etiquetas = extraer_etiquetas(
        hoja, idx_desc=0, idx_cod=1, idx_precio=2, idx_cant=3
    )

    assert len(etiquetas) == 3
    assert etiquetas[0].descripcion == "Estante A"
    assert etiquetas[0].precio == "100"
    assert etiquetas[0].cantidad == 2
    assert etiquetas[1].cantidad == 1
    assert etiquetas[2].descripcion == ""
    assert etiquetas[2].cantidad == 1


def test_columnas_no_seleccionadas_quedan_vacias(tmp_path):
    hoja = cargar_libro(str(_crear_libro(tmp_path))).active

    etiquetas = extraer_etiquetas(hoja, idx_cod=1)

    assert [e.codigo for e in etiquetas] == ["A.1.1.1", "A.1.1.2", "A.1.1.3"]
    assert all(e.descripcion == "" for e in etiquetas)
    assert all(e.precio == "" for e in etiquetas)
