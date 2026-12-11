from etiquetas_ga.services.odoo import (
    LineaRecepcion,
    OdooClient,
    OdooConfig,
    Recepcion,
    _separar_terminos,
)


def test_separa_varios_numeros_por_coma_o_espacio():
    assert _separar_terminos("00312977, 37058") == ["00312977", "37058"]
    assert _separar_terminos("00312977 37058") == ["00312977", "37058"]
    assert _separar_terminos("Proveedor SA") == ["Proveedor SA"]
    assert _separar_terminos("  ") == []


class FakeOdoo(OdooClient):
    """Cliente sin red para probar el mapeo de datos."""

    CAMPOS_POR_DEFECTO = {
        "product_id": {},
        "location_dest_id": {},
        "quantity": {},
        "lot_id": {},
        "state": {},
    }
    CAMPOS_PICKING = {
        "name": {},
        "origin": {},
        "state": {},
        "partner_id": {},
        "scheduled_date": {},
        "date_done": {},
        "location_dest_id": {},
    }
    PICKING_POR_DEFECTO = {
        "id": 7,
        "name": "WH/IN/00007",
        "origin": "PO0007",
        "state": "assigned",
        "partner_id": [3, "Proveedor SA"],
        "scheduled_date": "2026-11-30 10:00:00",
        "date_done": False,
        "location_dest_id": [8, "WH/Stock"],
    }

    def __init__(
        self,
        lineas=None,
        lineas_move=None,
        campos_linea=None,
        campos_move=None,
        campos_picking=None,
        productos=None,
        picking=None,
        datos=None,
    ):
        super().__init__(OdooConfig("https://demo.odoo.com", "db", "user", "pwd"))
        self.lineas = lineas or []
        self.lineas_move = lineas_move or []
        self.campos_linea = (
            dict(self.CAMPOS_POR_DEFECTO) if campos_linea is None else campos_linea
        )
        self.campos_move = (
            dict(self.CAMPOS_POR_DEFECTO) if campos_move is None else campos_move
        )
        self.campos_picking = (
            dict(self.CAMPOS_PICKING) if campos_picking is None else campos_picking
        )
        self.productos = productos or []
        self.picking = dict(self.PICKING_POR_DEFECTO) if picking is None else picking
        self.datos = datos or {}
        self.ultimo_dominio = None
        self.dominios = []

    def _campos(self, model):
        if model == "stock.picking":
            return self.campos_picking
        return self.campos_linea if model == "stock.move.line" else self.campos_move

    def _validar(self, model, kwargs):
        # Simula a Odoo: pedir un campo inexistente lanza "Invalid field".
        solicitados = (kwargs or {}).get("fields") or []
        disponibles = self._campos(model)
        for campo in solicitados:
            if campo not in disponibles:
                raise ValueError(
                    f"Invalid field '{campo}' on model '{model}'"
                )

    def _texto(self, registro, ruta):
        partes = ruta.split(".")
        valor = registro.get(partes[0]) if isinstance(registro, dict) else None
        for parte in partes[1:]:
            if isinstance(valor, (list, tuple)):
                valor = valor[1] if len(valor) > 1 else None
            if isinstance(valor, dict):
                valor = valor.get(parte)
            elif isinstance(valor, str):
                # Campo relacionado many2one: se usa su nombre mostrado.
                return valor
            else:
                return ""
        if isinstance(valor, (list, tuple)):
            return str(valor[1]) if len(valor) > 1 else ""
        if isinstance(valor, bool) or valor in (None, ""):
            return ""
        return str(valor)

    def _coincide(self, dominio):
        for cond in dominio or []:
            if not isinstance(cond, (list, tuple)) or len(cond) != 3:
                continue
            campo, op, valor = cond
            if campo == "id" and op == "in":
                if self.picking.get("id") in valor:
                    return True
                continue
            if op == "in":
                if self._texto(self.picking, campo) in {str(v) for v in valor}:
                    return True
                continue
            if op in ("ilike", "like", "=") and isinstance(valor, str):
                texto = self._texto(self.picking, campo)
                if not texto:
                    continue
                if op == "=" and texto == valor:
                    return True
                if op != "=" and valor.casefold() in texto.casefold():
                    return True
        return False

    def _ejecutar(self, model, method, args=None, kwargs=None):
        if method in ("search", "search_read"):
            dominio = args[0] if args else None
            self.ultimo_dominio = dominio
            self.dominios.append(dominio)

        if model == "stock.picking" and method == "fields_get":
            return self.campos_picking
        if model == "stock.picking" and method == "search":
            return [self.picking["id"]] if self._coincide(args[0] if args else []) else []
        if model == "stock.picking" and method == "search_read":
            self._validar(model, kwargs)
            return [self.picking]
        if model in ("stock.move.line", "stock.move") and method == "fields_get":
            return self._campos(model)
        if model in ("stock.move.line", "stock.move") and method == "search_read":
            self._validar(model, kwargs)
            return self.lineas if model == "stock.move.line" else self.lineas_move
        if model == "product.product" and method == "read":
            return self.productos
        if (model, method) in self.datos:
            return self.datos[(model, method)]
        if method == "fields_get":
            return {}
        if method in ("search", "search_read", "read"):
            return []
        raise AssertionError(f"Llamada inesperada: {model}.{method}")


def test_listar_recepciones_mapea_campos():
    recepciones = FakeOdoo().listar_recepciones()

    assert len(recepciones) == 1
    recepcion = recepciones[0]
    assert recepcion.nombre == "WH/IN/00007"
    assert recepcion.origen == "PO0007"
    assert recepcion.proveedor == "Proveedor SA"
    assert recepcion.ubicacion == "WH/Stock"
    assert recepcion.estado_legible == "Lista"
    assert recepcion.pendiente is True
    assert "WH/IN/00007" in recepcion.texto_combo()


def test_listar_recepciones_no_pide_campos_inexistentes():
    campos = {
        "name": {},
        "state": {},
        "partner_id": {},
        "location_dest_id": {},
    }
    cliente = FakeOdoo(campos_picking=campos)

    recepciones = cliente.listar_recepciones()

    assert len(recepciones) == 1
    assert recepciones[0].nombre == "WH/IN/00007"


def test_busqueda_por_factura_usa_campo_personalizado():
    campos = dict(FakeOdoo.CAMPOS_PICKING)
    campos["x_factura_proveedor"] = {"type": "char"}
    picking = dict(FakeOdoo.PICKING_POR_DEFECTO)
    picking["x_factura_proveedor"] = "FAC-2026-0042"
    cliente = FakeOdoo(campos_picking=campos, picking=picking)

    recepciones = cliente.listar_recepciones(busqueda="FAC-2026-0042")

    assert len(recepciones) == 1
    assert recepciones[0].factura == "FAC-2026-0042"
    assert "Factura FAC-2026-0042" in recepciones[0].texto_combo()
    condiciones = [
        cond
        for dominio in cliente.dominios
        if dominio
        for cond in dominio
        if isinstance(cond, (list, tuple))
    ]
    assert ("x_factura_proveedor", "ilike", "FAC-2026-0042") in condiciones
    assert ("origin", "ilike", "FAC-2026-0042") in condiciones


def test_busqueda_vacia_no_agrega_condiciones_or():
    cliente = FakeOdoo()

    cliente.listar_recepciones(busqueda="   ")

    assert "|" not in cliente.ultimo_dominio


def test_busqueda_por_factura_many2one_usa_ruta_name():
    campos = dict(FakeOdoo.CAMPOS_PICKING)
    campos["invoice_id"] = {"type": "many2one"}
    picking = dict(FakeOdoo.PICKING_POR_DEFECTO)
    picking["invoice_id"] = [44, "INV/2026/0042"]
    cliente = FakeOdoo(campos_picking=campos, picking=picking)

    recepciones = cliente.listar_recepciones(busqueda="INV/2026/0042")

    assert recepciones[0].factura == "INV/2026/0042"
    condiciones = [
        cond
        for dominio in cliente.dominios
        if dominio
        for cond in dominio
        if isinstance(cond, (list, tuple))
    ]
    assert ("invoice_id.name", "ilike", "INV/2026/0042") in condiciones


def test_busqueda_por_numero_de_factura_de_proveedor_encuentra_recepcion():
    """El número vive en ``account.move.ref`` y se enlaza vía compra."""
    datos = {
        ("account.move", "fields_get"): {
            "ref": {"type": "char"},
            "name": {"type": "char"},
            "move_type": {"type": "selection"},
            "invoice_origin": {"type": "char"},
            "invoice_line_ids": {"type": "one2many"},
        },
        ("account.move", "search_read"): [
            {
                "id": 90,
                "ref": "00312977",
                "name": "BILL/2026/0031",
                "invoice_origin": "PO0007",
                "invoice_line_ids": [501],
            }
        ],
        ("account.move.line", "fields_get"): {
            "purchase_line_id": {"type": "many2one"}
        },
        ("account.move.line", "read"): [
            {"id": 501, "purchase_line_id": [301, "Tornillo"]}
        ],
        ("purchase.order.line", "fields_get"): {"order_id": {"type": "many2one"}},
        ("purchase.order.line", "read"): [
            {"id": 301, "order_id": [42, "PO0007"]}
        ],
        ("purchase.order", "fields_get"): {
            "name": {"type": "char"},
            "partner_ref": {"type": "char"},
            "picking_ids": {"type": "one2many"},
        },
        ("purchase.order", "read"): [
            {"id": 42, "name": "PO0007", "picking_ids": [7]}
        ],
    }
    cliente = FakeOdoo(datos=datos)

    recepciones = cliente.listar_recepciones(busqueda="00312977")

    assert len(recepciones) == 1
    assert recepciones[0].id == 7
    assert recepciones[0].factura == "00312977"
    assert "Factura 00312977" in recepciones[0].texto_combo()


def test_busqueda_por_referencia_de_proveedor_del_pedido_en_la_recepcion():
    """La recepción se enlaza al pedido, y la factura vive en el pedido."""
    campos = dict(FakeOdoo.CAMPOS_PICKING)
    campos["purchase_id"] = {"type": "many2one"}
    picking = dict(FakeOdoo.PICKING_POR_DEFECTO)
    picking["purchase_id"] = [42, "PO0007"]
    cliente = FakeOdoo(campos_picking=campos, picking=picking)

    recepciones = cliente.listar_recepciones(busqueda="PO0007")

    assert len(recepciones) == 1
    condiciones = [
        cond
        for dominio in cliente.dominios
        if dominio
        for cond in dominio
        if isinstance(cond, (list, tuple))
    ]
    assert ("purchase_id.partner_ref", "ilike", "PO0007") in condiciones
    assert ("purchase_id.name", "ilike", "PO0007") in condiciones


def test_busqueda_por_factura_enlazada_al_pedido_por_invoice_ids():
    datos = {
        ("account.move", "fields_get"): {
            "ref": {"type": "char"},
            "name": {"type": "char"},
            "move_type": {"type": "selection"},
            "invoice_line_ids": {"type": "one2many"},
        },
        ("account.move", "search_read"): [
            {
                "id": 90,
                "ref": "00312977",
                "name": "BILL/2026/0031",
                "invoice_line_ids": [],
            }
        ],
        ("purchase.order", "fields_get"): {
            "name": {"type": "char"},
            "partner_ref": {"type": "char"},
            "invoice_ids": {"type": "many2many"},
            "picking_ids": {"type": "one2many"},
        },
        ("purchase.order", "search"): [42],
        ("purchase.order", "read"): [
            {"id": 42, "name": "PO0007", "picking_ids": [7]}
        ],
    }
    cliente = FakeOdoo(datos=datos)

    recepciones = cliente.listar_recepciones(busqueda="00312977")

    assert len(recepciones) == 1
    assert recepciones[0].id == 7
    assert recepciones[0].factura == "00312977"
    condiciones = [
        cond
        for dominio in cliente.dominios
        if dominio
        for cond in dominio
        if isinstance(cond, (list, tuple))
    ]
    assert ("invoice_ids.ref", "ilike", "00312977") in condiciones
    assert any(
        ("invoice_ids", "in", [90]) in (dominio or [])
        for dominio in cliente.dominios
    )


def test_busqueda_por_referencia_de_proveedor_en_pedido_de_compra():
    """Muchos servidores guardan la factura en ``partner_ref`` del pedido."""
    datos = {
        ("purchase.order", "fields_get"): {
            "name": {"type": "char"},
            "partner_ref": {"type": "char"},
            "picking_ids": {"type": "one2many"},
        },
        ("purchase.order", "search"): [42],
        ("purchase.order", "read"): [
            {"id": 42, "name": "PO0007", "picking_ids": [7]}
        ],
    }
    cliente = FakeOdoo(datos=datos)

    recepciones = cliente.listar_recepciones(busqueda="37058")

    assert len(recepciones) == 1
    assert recepciones[0].factura == "37058"
    assert "Factura 37058" in recepciones[0].texto_combo()


def test_busqueda_de_varios_numeros_separados_por_coma():
    datos = {
        ("purchase.order", "fields_get"): {
            "name": {"type": "char"},
            "partner_ref": {"type": "char"},
            "picking_ids": {"type": "one2many"},
        },
        ("purchase.order", "search"): [42],
        ("purchase.order", "read"): [
            {"id": 42, "name": "PO0007", "picking_ids": [7]}
        ],
    }
    cliente = FakeOdoo(datos=datos)

    recepciones = cliente.listar_recepciones(busqueda="00312977, 37058")

    assert len(recepciones) == 1
    assert "00312977" in recepciones[0].factura
    assert "37058" in recepciones[0].factura


def test_lineas_se_agrupan_por_producto_ubicacion_y_lote():
    lineas = [
        {
            "product_id": [11, "Tornillo"],
            "location_dest_id": [8, "WH/Stock/A1"],
            "quantity": 2,
            "product_uom_qty": 2,
            "lot_id": False,
        },
        {
            "product_id": [11, "Tornillo"],
            "location_dest_id": [8, "WH/Stock/A1"],
            "quantity": 3,
            "product_uom_qty": 3,
            "lot_id": False,
        },
        {
            "product_id": [11, "Tornillo"],
            "location_dest_id": [9, "WH/Stock/A2"],
            "quantity": 1,
            "product_uom_qty": 1,
            "lot_id": False,
        },
    ]
    productos = [
        {"id": 11, "barcode": "750123", "default_code": "TOR-1", "display_name": "Tornillo"}
    ]
    cliente = FakeOdoo(lineas=lineas, productos=productos)

    resultado = cliente.obtener_lineas_recepcion(7)

    assert len(resultado) == 2
    assert resultado[0].ubicacion == "WH/Stock/A1"
    assert resultado[0].codigo == "750123"
    assert resultado[0].cantidad_recibida == 5
    assert resultado[0].etiquetas == 5
    assert resultado[1].cantidad_recibida == 1


def test_si_no_hay_move_lines_usa_stock_move():
    lineas = [
        {
            "product_id": [11, "Tornillo"],
            "location_dest_id": [8, "WH/Stock"],
            "quantity": 4,
            "product_uom_qty": 4,
        }
    ]
    cliente = FakeOdoo(lineas=[], lineas_move=lineas, productos=[])
    cliente.campos_linea = {}

    resultado = cliente.obtener_lineas_recepcion(7)

    assert len(resultado) == 1
    assert resultado[0].cantidad_recibida == 4
    assert resultado[0].codigo == "11"


def test_cantidad_cero_genera_cero_etiquetas_por_defecto():
    lineas = [
        {
            "product_id": [11, "Tornillo"],
            "location_dest_id": [8, "WH/Stock"],
            "quantity": 0,
            "product_uom_qty": 8,
            "lot_id": False,
        }
    ]
    cliente = FakeOdoo(lineas=lineas, productos=[])

    resultado = cliente.obtener_lineas_recepcion(7)

    assert resultado[0].cantidad_recibida == 0
    assert resultado[0].etiquetas == 0


def test_no_pide_campos_inexistentes_en_stock_move():
    """Regresión: 'Invalid field product_uom_qty on model stock.move'."""
    lineas_move = [
        {
            "product_id": [11, "Tornillo"],
            "location_dest_id": [8, "WH/Stock"],
            "product_qty": 6,
        }
    ]
    campos_move = {
        "product_id": {},
        "location_dest_id": {},
        "product_qty": {},
        "lot_id": {},
    }
    cliente = FakeOdoo(
        lineas=[],
        lineas_move=lineas_move,
        campos_linea={},
        campos_move=campos_move,
        productos=[],
    )

    resultado = cliente.obtener_lineas_recepcion(7)

    assert len(resultado) == 1
    assert resultado[0].cantidad_recibida == 6
    assert resultado[0].etiquetas == 6


def test_usa_product_uom_qty_como_demanda_si_no_hay_cantidad():
    lineas_move = [
        {
            "product_id": [11, "Tornillo"],
            "location_dest_id": [8, "WH/Stock"],
            "product_uom_qty": 4,
        }
    ]
    cliente = FakeOdoo(
        lineas=[],
        lineas_move=lineas_move,
        campos_linea={},
        campos_move={
            "product_id": {},
            "location_dest_id": {},
            "product_uom_qty": {},
        },
        productos=[],
    )

    resultado = cliente.obtener_lineas_recepcion(7)

    assert resultado[0].cantidad_recibida == 4


def test_linea_a_etiqueta_conserva_ubicacion():
    linea = LineaRecepcion("Tornillo", "750123", "WH/Stock/A1", 3, 3)

    etiqueta = linea.a_etiqueta()

    assert etiqueta.descripcion == "Tornillo"
    assert etiqueta.codigo == "750123"
    assert etiqueta.ubicacion == "WH/Stock/A1"
    assert etiqueta.cantidad == 3


def test_estado_completado_no_es_pendiente():
    recepcion = Recepcion(1, "WH/IN/1", "", "done", "", "", "")

    assert recepcion.pendiente is False
    assert recepcion.estado_legible == "Completada"

def test_buscar_productos_mapea_campos_y_ubicacion():
    class Fake(OdooClient):
        def __init__(self):
            super().__init__(OdooConfig("https://x", "db", "u", "p"))

        def _campos_modelo(self, modelo):
            if modelo == "product.product":
                return {"display_name": {}, "barcode": {}, "default_code": {}, "active": {}, "name": {}}
            if modelo == "stock.quant":
                return {"product_id": {}, "location_id": {}, "quantity": {}}
            return {}

        def _ejecutar(self, modelo, metodo, args=None, kwargs=None):
            if modelo == "product.product" and metodo == "search_read":
                assert kwargs["limit"] == 80
                # dominio debe incluir activo y búsqueda
                dominio = args[0]
                assert ("active", "=", True) in dominio
                return [
                    {"id": 1, "display_name": "Tornillo", "barcode": "7501", "default_code": "TOR-1"},
                    {"id": 2, "display_name": "Tuerca", "barcode": "", "default_code": "TUE-2"},
                ]
            if modelo == "stock.quant" and metodo == "search_read":
                return [
                    {"product_id": [1, "Tornillo"], "location_id": [5, "WH/Stock/A1"], "quantity": 10},
                    {"product_id": [2, "Tuerca"], "location_id": [6, "WH/Stock/B2"], "quantity": 3},
                ]
            return []

    cliente = Fake()
    res = cliente.buscar_productos("Tor")

    assert len(res) == 2
    assert res[0].nombre == "Tornillo"
    assert res[0].codigo == "7501"
    assert res[0].ubicacion == "WH/Stock/A1"
    assert res[0].etiquetas == 1
    assert res[0].seleccionado is False
    assert res[1].codigo == "TUE-2"
    assert res[1].ubicacion == "WH/Stock/B2"


def test_buscar_productos_vacio_no_consulta():
    class Fake(OdooClient):
        def __init__(self):
            super().__init__(OdooConfig("https://x", "db", "u", "p"))
        def _ejecutar(self, *a, **k):
            raise AssertionError("no debe consultar")

    assert Fake().buscar_productos("   ") == []
