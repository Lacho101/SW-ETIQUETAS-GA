import json

from etiquetas_ga.config import (
    DEFAULT_CFG,
    cargar_cfg,
    combinar_cfg,
    guardar_cfg,
)


def test_combinar_completa_los_valores_por_defecto():
    cfg = combinar_cfg({"fuente": "Arial", "serie": {"pref": "B"}})

    assert cfg["fuente"] == "Arial"
    assert cfg["serie"]["pref"] == "B"
    assert cfg["serie"]["n4f"] == DEFAULT_CFG["serie"]["n4f"]
    assert cfg["copias"] == DEFAULT_CFG["copias"]


def test_combinar_no_muta_los_defaults():
    combinada = combinar_cfg({"serie": {"pref": "Z"}})
    combinada["serie"]["n2i"] = "99"

    assert DEFAULT_CFG["serie"]["pref"] == "A"
    assert DEFAULT_CFG["serie"]["n2i"] == "1"


def test_guardar_y_cargar_alrededor_de_un_archivo(tmp_path):
    ruta = tmp_path / "config.json"
    cfg = combinar_cfg({"modo": "excel", "copias": 3})

    guardar_cfg(cfg, ruta)
    recuperada = cargar_cfg(ruta)

    assert recuperada["modo"] == "excel"
    assert recuperada["copias"] == 3
    assert recuperada["serie"] == cfg["serie"]


def test_archivo_corrupto_devuelve_defaults(tmp_path):
    ruta = tmp_path / "config.json"
    ruta.write_text("{ no es json", encoding="utf-8")

    assert cargar_cfg(ruta) == DEFAULT_CFG


def test_archivo_inexistente_devuelve_defaults(tmp_path):
    assert cargar_cfg(tmp_path / "no-existe.json") == DEFAULT_CFG


def test_json_parcial_se_completa(tmp_path):
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps({"serie": {"n2f": "9"}}), encoding="utf-8")

    recuperada = cargar_cfg(ruta)

    assert recuperada["serie"]["n2f"] == "9"
    assert recuperada["serie"]["pref"] == "A"
    assert recuperada["fuente"] == DEFAULT_CFG["fuente"]


def test_combinar_completa_la_seccion_odoo():
    cfg = combinar_cfg({"odoo": {"url": "https://demo.odoo.com"}})

    assert cfg["odoo"]["url"] == "https://demo.odoo.com"
    assert cfg["odoo"]["usuario"] == ""
    assert cfg["odoo"]["guardar_password"] is True


def test_mostrar_ubicacion_esta_activo_por_defecto():
    assert DEFAULT_CFG["mostrar_ubicacion"] is True


def test_secciones_visibles_por_defecto_y_persistencia(tmp_path):
    assert DEFAULT_CFG["mostrar_vista_previa"] is True
    assert DEFAULT_CFG["mostrar_opciones"] is True

    ruta = tmp_path / "config.json"
    cfg = combinar_cfg(
        {
            "mostrar_vista_previa": False,
            "mostrar_opciones": False,
        }
    )
    guardar_cfg(cfg, ruta)
    recuperada = cargar_cfg(ruta)

    assert recuperada["mostrar_vista_previa"] is False
    assert recuperada["mostrar_opciones"] is False
