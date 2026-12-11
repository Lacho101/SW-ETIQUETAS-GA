"""Integración con Odoo 18 para leer recepciones y sus ubicaciones.

Usa XML-RPC (compatible con Odoo 18, incluidas API keys) y, si el servidor lo
tiene deshabilitado, intenta JSON-RPC de sesión como respaldo.
"""

from __future__ import annotations

import http.cookiejar
import json
import re
import urllib.request
import xmlrpc.client
from dataclasses import dataclass
from typing import Any

from ..core.models import Etiqueta

ESTADOS_LEGIBLES = {
    "draft": "Borrador",
    "waiting": "Esperando",
    "confirmed": "Confirmada",
    "assigned": "Lista",
    "done": "Completada",
    "cancel": "Cancelada",
}

ESTADOS_PENDIENTES = {"draft", "waiting", "confirmed", "assigned"}


class OdooError(RuntimeError):
    """Error genérico de la integración con Odoo."""


class OdooAuthError(OdooError):
    """Credenciales incorrectas o sesión no autorizada."""


class OdooConnectionError(OdooError):
    """No se pudo alcanzar el servidor de Odoo."""


@dataclass(slots=True)
class OdooConfig:
    url: str
    db: str
    usuario: str
    password: str

    def __post_init__(self) -> None:
        self.url = str(self.url).strip().rstrip("/")
        self.db = str(self.db).strip()
        self.usuario = str(self.usuario).strip()
        self.password = str(self.password)


@dataclass(slots=True)
class Recepcion:
    id: int
    nombre: str
    origen: str
    estado: str
    proveedor: str
    fecha: str
    ubicacion: str
    factura: str = ""

    @property
    def estado_legible(self) -> str:
        return ESTADOS_LEGIBLES.get(self.estado, self.estado or "—")

    @property
    def pendiente(self) -> bool:
        return self.estado in ESTADOS_PENDIENTES

    def texto_combo(self) -> str:
        partes = [self.nombre]
        if self.origen:
            partes.append(self.origen)
        if self.factura and self.factura != self.origen:
            partes.append(f"Factura {self.factura}")
        partes.append(self.estado_legible)
        return " · ".join(partes)

    @classmethod
    def desde_odoo(cls, datos: dict) -> "Recepcion":
        return cls(
            id=int(datos.get("id") or 0),
            nombre=str(datos.get("name") or "Sin nombre"),
            origen=str(datos.get("origin") or ""),
            estado=str(datos.get("state") or ""),
            proveedor=_many2one(datos.get("partner_id")),
            fecha=str(datos.get("scheduled_date") or datos.get("date_done") or ""),
            ubicacion=_many2one(datos.get("location_dest_id")),
            factura=_valor_factura(datos),
        )


@dataclass(slots=True)
class LineaRecepcion:
    producto: str
    codigo: str
    ubicacion: str
    cantidad_recibida: float = 0.0
    etiquetas: int = 0

    @property
    def cantidad_texto(self) -> str:
        return _formatear_cantidad(self.cantidad_recibida)

    def a_etiqueta(self) -> Etiqueta:
        return Etiqueta(
            descripcion=self.producto,
            codigo=self.codigo,
            precio="",
            cantidad=max(1, self.etiquetas),
            ubicacion=self.ubicacion,
        )


def _formatear_precio(valor: Any) -> str:
    numero = _numero(valor)
    if numero <= 0:
        return ""
    if float(numero).is_integer():
        return f"{int(numero)}"
    return f"{numero:.2f}".rstrip("0").rstrip(".")


def _precio_con_impuestos(precio: float, impuestos: list[dict] | None) -> float:
    """Calcula precio con impuestos (soporta impuestos porcentuales comunes)."""
    base = _numero(precio)
    if base <= 0:
        return 0.0
    total = base
    porcentajes = 0.0
    for impuesto in impuestos or []:
        if not isinstance(impuesto, dict):
            continue
        tipo = str(impuesto.get("amount_type") or "").lower()
        monto = _numero(impuesto.get("amount"))
        # En Odoo el caso común es amount_type='percent' (IVA).
        if tipo == "percent" or (not tipo and "amount" in impuesto):
            porcentajes += monto
        elif tipo in ("division", "fixed"):
            # Casos no porcentuales: no se aplican como % sobre base.
            # fixed se ignora aquí para evitar inflar por unidad sin contexto.
            continue
    if porcentajes:
        total = base * (1 + (porcentajes / 100.0))
    return total


@dataclass(slots=True)
class ProductoOdoo:
    """Producto consultado directamente desde Odoo."""

    id: int
    nombre: str
    codigo: str
    ubicacion: str = ""
    precio: str = ""
    etiquetas: int = 1
    seleccionado: bool = False

    def a_etiqueta(self) -> Etiqueta:
        return Etiqueta(
            descripcion=self.nombre,
            codigo=self.codigo,
            precio=self.precio,
            cantidad=max(1, self.etiquetas),
            ubicacion=self.ubicacion,
        )


def _many2one(valor: Any) -> str:
    if isinstance(valor, (list, tuple)) and len(valor) > 1:
        return str(valor[1] or "")
    return ""


PISTAS_FACTURA = (
    "invoice",
    "factura",
    "fact",
    "bill",
    "boleta",
    "comprobante",
)


def _valor_factura(datos: dict) -> str:
    """Extrae el número de factura del proveedor de un registro de Odoo.

    Busca en cualquier campo cuyo nombre contenga ``invoice``, ``factura``,
    ``fact``, ``bill``, ``boleta`` o ``comprobante`` (por ejemplo campos
    personalizados tipo ``x_factura_proveedor``).
    """
    for clave, valor in datos.items():
        if not isinstance(clave, str):
            continue
        bajo = clave.lower()
        if not any(pista in bajo for pista in PISTAS_FACTURA):
            continue
        if isinstance(valor, (list, tuple)):
            texto = _many2one(valor)
        elif isinstance(valor, bool) or valor in (None, ""):
            texto = ""
        else:
            texto = str(valor).strip()
        if texto:
            return texto
    return ""


def _campos_factura(campos_modelo: dict) -> list[tuple[str, str]]:
    """Devuelve ``(campo, tipo)`` de los campos que pueden guardar la factura."""
    resultado: list[tuple[str, str]] = []
    for nombre, meta in campos_modelo.items():
        if not isinstance(nombre, str) or not isinstance(meta, dict):
            continue
        tipo = str(meta.get("type") or "")
        bajo = nombre.lower()
        if not any(pista in bajo for pista in PISTAS_FACTURA):
            continue
        if tipo in ("char", "text", "many2one"):
            resultado.append((nombre, tipo))
    return resultado


def _separar_terminos(busqueda: str) -> list[str]:
    """Separa varios números escritos juntos: ``"37058, 00312977"``."""
    texto = str(busqueda or "").strip()
    if not texto:
        return []
    terminos: list[str] = []
    for parte in re.split(r"[,;\n]+", texto):
        parte = parte.strip()
        if not parte:
            continue
        tokens = parte.split()
        # "00312977 37058" -> dos números; "Proveedor SA" -> un solo texto.
        candidatos = (
            tokens
            if len(tokens) > 1
            and all(any(caracter.isdigit() for caracter in t) for t in tokens)
            else [parte]
        )
        for candidato in candidatos:
            if candidato and candidato not in terminos:
                terminos.append(candidato)
    return terminos


def _separar_origenes(valor: Any) -> list[str]:
    """Parte ``invoice_origin``/``origin`` en documentos individuales."""
    if not valor:
        return []
    return [
        parte.strip()
        for parte in re.split(r"[,;\n]+", str(valor))
        if parte.strip()
    ]


def _dominio_or(condiciones: list[tuple[str, str, Any]]) -> list:
    """Construye el prefijo OR de Odoo para una lista de condiciones."""
    condiciones = list(condiciones)
    if not condiciones:
        return []
    return ["|"] * (len(condiciones) - 1) + condiciones


def _ids(valores: Any) -> list[int]:
    """Convierte una lista de referencias de Odoo en enteros válidos."""
    resultado: list[int] = []
    for valor in valores or []:
        try:
            resultado.append(int(valor))
        except (TypeError, ValueError):
            continue
    return resultado


def _numero(valor: Any) -> float:
    if valor in (None, False, ""):
        return 0.0
    try:
        return float(valor)
    except (TypeError, ValueError):
        return 0.0


def _formatear_cantidad(cantidad: float) -> str:
    if float(cantidad).is_integer():
        return str(int(cantidad))
    return f"{cantidad:g}"


def _etiquetas_sugeridas(cantidad: float) -> int:
    """Cantidad de etiquetas por defecto: unidades llegadas (sin redondear)."""
    if cantidad <= 0:
        return 0
    return max(0, int(cantidad))


def _agrupar_lineas(
    lineas: list[dict],
    productos: dict[int, dict],
    campo_cantidad: str | None,
    campo_demanda: str | None = None,
) -> list[LineaRecepcion]:
    """Une líneas del mismo producto, ubicación y lote."""
    grupos: dict[tuple[int, int, int], dict[str, Any]] = {}

    for linea in lineas:
        producto_ref = linea.get("product_id")
        producto_id = (
            int(producto_ref[0])
            if isinstance(producto_ref, (list, tuple)) and producto_ref
            else 0
        )
        producto_nombre = (
            str(producto_ref[1])
            if isinstance(producto_ref, (list, tuple)) and len(producto_ref) > 1
            else "Producto"
        )
        info = productos.get(producto_id, {})
        nombre = str(info.get("display_name") or producto_nombre or "Producto")
        codigo = str(
            info.get("barcode") or info.get("default_code") or producto_id or ""
        )

        ubicacion_ref = linea.get("location_dest_id")
        ubicacion_id = (
            int(ubicacion_ref[0])
            if isinstance(ubicacion_ref, (list, tuple)) and ubicacion_ref
            else 0
        )
        ubicacion = _many2one(ubicacion_ref)

        lote_ref = linea.get("lot_id")
        lote_id = (
            int(lote_ref[0])
            if isinstance(lote_ref, (list, tuple)) and lote_ref
            else 0
        )
        lote = _many2one(lote_ref)
        if lote:
            nombre = f"{nombre} · Lote {lote}"

        llave = (producto_id, ubicacion_id, lote_id)
        grupo = grupos.setdefault(
            llave,
            {
                "producto": nombre,
                "codigo": codigo,
                "ubicacion": ubicacion,
                "cantidad": 0.0,
            },
        )
        cantidad = _numero(linea.get(campo_cantidad)) if campo_cantidad else 0.0
        if campo_cantidad is None and campo_demanda:
            cantidad = _numero(linea.get(campo_demanda))
        grupo["cantidad"] += cantidad

    resultado = [
        LineaRecepcion(
            producto=datos["producto"],
            codigo=datos["codigo"],
            ubicacion=datos["ubicacion"],
            cantidad_recibida=datos["cantidad"],
            etiquetas=_etiquetas_sugeridas(datos["cantidad"]),
        )
        for datos in grupos.values()
    ]
    resultado.sort(key=lambda l: (l.producto.casefold(), l.ubicacion.casefold()))
    return resultado


class _TransporteConTimeout(xmlrpc.client.Transport):
    def __init__(self, timeout: int = 20):
        super().__init__()
        self._timeout = timeout

    def make_connection(self, host):
        conexion = super().make_connection(host)
        conexion.timeout = self._timeout
        return conexion


class _TransporteSeguroConTimeout(xmlrpc.client.SafeTransport):
    def __init__(self, timeout: int = 20):
        super().__init__()
        self._timeout = timeout

    def make_connection(self, host):
        conexion = super().make_connection(host)
        conexion.timeout = self._timeout
        return conexion


class OdooClient:
    """Cliente mínimo de Odoo para recepciones."""

    def __init__(self, config: OdooConfig, timeout: int = 20):
        self.config = config
        self.timeout = timeout
        self._uid: int | None = None
        self._protocolo: str | None = None
        self._modelos: xmlrpc.client.ServerProxy | None = None
        self._cookies = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self._cookies)
        )
        self._cache_campos: dict[str, dict] = {}

    # ── Autenticación ─────────────────────────────────────────────────────────
    def autenticar(self) -> int:
        if self._uid:
            return self._uid

        errores: list[str] = []
        try:
            self._autenticar_xmlrpc()
            return int(self._uid or 0)
        except Exception as ex:
            errores.append(f"XML-RPC: {ex}")

        try:
            self._autenticar_jsonrpc()
            return int(self._uid or 0)
        except Exception as ex:
            errores.append(f"JSON-RPC: {ex}")

        raise OdooAuthError(
            "No se pudo iniciar sesión en Odoo. Verifica URL, base de datos, "
            "usuario y contraseña/API key.\n" + "\n".join(errores)
        )

    def _autenticar_xmlrpc(self) -> None:
        transporte = (
            _TransporteSeguroConTimeout(self.timeout)
            if self.config.url.startswith("https://")
            else _TransporteConTimeout(self.timeout)
        )
        common = xmlrpc.client.ServerProxy(
            f"{self.config.url}/xmlrpc/2/common",
            allow_none=True,
            transport=transporte,
        )
        try:
            uid = common.authenticate(
                self.config.db,
                self.config.usuario,
                self.config.password,
                {},
            )
        except xmlrpc.client.Fault as ex:
            raise OdooAuthError(_mensaje_fault(ex)) from ex
        except OSError as ex:
            raise OdooConnectionError(str(ex)) from ex

        if not uid:
            raise OdooAuthError("Credenciales rechazadas por el servidor.")

        transporte_modelos = (
            _TransporteSeguroConTimeout(self.timeout)
            if self.config.url.startswith("https://")
            else _TransporteConTimeout(self.timeout)
        )
        self._modelos = xmlrpc.client.ServerProxy(
            f"{self.config.url}/xmlrpc/2/object",
            allow_none=True,
            transport=transporte_modelos,
        )
        self._uid = int(uid)
        self._protocolo = "xmlrpc"

    def _autenticar_jsonrpc(self) -> None:
        resultado = self._jsonrpc_post(
            "/web/session/authenticate",
            {
                "db": self.config.db,
                "login": self.config.usuario,
                "password": self.config.password,
            },
        )
        if not isinstance(resultado, dict) or not resultado.get("uid"):
            raise OdooAuthError("Credenciales rechazadas por el servidor.")
        self._uid = int(resultado["uid"])
        self._protocolo = "jsonrpc"

    # ── Transporte ────────────────────────────────────────────────────────────
    def _jsonrpc_post(self, ruta: str, params: dict) -> Any:
        cuerpo = json.dumps(
            {"jsonrpc": "2.0", "method": "call", "params": params}
        ).encode("utf-8")
        peticion = urllib.request.Request(
            f"{self.config.url}{ruta}",
            data=cuerpo,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "SW-ETIQUETAS-GA",
            },
            method="POST",
        )
        try:
            with self._opener.open(peticion, timeout=self.timeout) as respuesta:
                datos = json.loads(respuesta.read().decode("utf-8"))
        except OSError as ex:
            raise OdooConnectionError(str(ex)) from ex

        if "error" in datos:
            error = datos.get("error") or {}
            detalle = error.get("data") or {}
            mensaje = detalle.get("message") or error.get("message")
            raise OdooError(mensaje or "Error devuelto por Odoo (JSON-RPC).")
        return datos.get("result")

    def _ejecutar(
        self,
        modelo: str,
        metodo: str,
        args: list | None = None,
        kwargs: dict | None = None,
    ) -> Any:
        self.autenticar()
        args = args or []
        kwargs = kwargs or {}
        if self._protocolo == "xmlrpc" and self._modelos is not None:
            try:
                return self._modelos.execute_kw(
                    self.config.db,
                    self._uid,
                    self.config.password,
                    modelo,
                    metodo,
                    args,
                    kwargs,
                )
            except xmlrpc.client.Fault as ex:
                raise OdooError(_mensaje_fault(ex)) from ex
            except OSError as ex:
                raise OdooConnectionError(str(ex)) from ex
        return self._jsonrpc_post(
            "/web/dataset/call_kw",
            {"model": modelo, "method": metodo, "args": args, "kwargs": kwargs},
        )

    # ── Operaciones ───────────────────────────────────────────────────────────
    def probar_conexion(self) -> str:
        self.autenticar()
        try:
            usuarios = self._ejecutar("res.users", "read", [[self._uid], ["name"]])
            if usuarios:
                return str(usuarios[0].get("name") or self.config.usuario)
        except OdooError:
            pass
        return self.config.usuario

    def listar_recepciones(
        self, limite: int = 500, busqueda: str = ""
    ) -> list[Recepcion]:
        campos_modelo = self._campos_modelo("stock.picking")
        campos = [
            campo
            for campo in (
                "name",
                "origin",
                "state",
                "partner_id",
                "scheduled_date",
                "date_done",
                "location_dest_id",
            )
            if campo in campos_modelo
        ]

        campos_factura = _campos_factura(campos_modelo)
        for campo, _tipo in campos_factura:
            if campo not in campos:
                campos.append(campo)

        terminos = _separar_terminos(busqueda)
        dominio: list = [
            ("picking_type_id.code", "=", "incoming"),
            ("state", "!=", "cancel"),
        ]
        facturas_por_picking: dict[int, str] = {}

        if terminos:
            ids = self._ids_recepciones_directas(terminos, campos_modelo, limite)
            for termino in terminos:
                for picking_id, numero in self._pickings_por_factura(
                    termino, limite
                ).items():
                    ids.add(picking_id)
                    previo = facturas_por_picking.get(picking_id, "")
                    partes = [
                        parte.strip()
                        for parte in previo.split(", ")
                        if parte.strip()
                    ]
                    if numero and numero not in partes:
                        partes.append(numero)
                    if partes:
                        facturas_por_picking[picking_id] = ", ".join(partes)
            if not ids:
                return []
            dominio.append(("id", "in", sorted(ids)))

        orden = (
            "scheduled_date desc, id desc"
            if "scheduled_date" in campos_modelo
            else "id desc"
        )
        datos = self._ejecutar(
            "stock.picking",
            "search_read",
            [dominio],
            {
                "fields": campos,
                "limit": limite,
                "order": orden,
            },
        )
        resultado: list[Recepcion] = []
        for fila in datos or []:
            recepcion = Recepcion.desde_odoo(fila)
            if not recepcion.factura:
                recepcion.factura = facturas_por_picking.get(recepcion.id, "")
            resultado.append(recepcion)
        return resultado

    def _ids_recepciones_directas(
        self, terminos: list[str], campos_modelo: dict, limite: int
    ) -> set[int]:
        """Recepciones cuyo propio texto coincide con algún término."""
        ids: set[int] = set()
        campos_factura = _campos_factura(campos_modelo)
        for termino in terminos:
            condiciones: list[tuple[str, str, Any]] = []
            if "name" in campos_modelo:
                condiciones.append(("name", "ilike", termino))
            if "origin" in campos_modelo:
                condiciones.append(("origin", "ilike", termino))
            if "partner_id" in campos_modelo:
                condiciones.append(("partner_id.name", "ilike", termino))
            if "purchase_id" in campos_modelo:
                # La recepción está enlazada al pedido de compra; la factura
                # del proveedor suele estar en ``purchase.order.partner_ref``.
                condiciones.append(("purchase_id.partner_ref", "ilike", termino))
                condiciones.append(("purchase_id.name", "ilike", termino))
            for campo, tipo in campos_factura:
                ruta = f"{campo}.name" if tipo == "many2one" else campo
                condiciones.append((ruta, "ilike", termino))
            if not condiciones:
                continue
            encontrados = self._ejecutar_opcional(
                "stock.picking",
                "search",
                [_dominio_or(condiciones)],
                {"limit": limite},
                [],
            )
            ids.update(_ids(encontrados))
        return ids

    def _pickings_por_factura(
        self, termino: str, limite: int
    ) -> dict[int, str]:
        """Recepciones enlazadas a una factura de proveedor o pedido de compra.

        En Odoo el número de factura del proveedor no suele estar en la
        recepción. Se recorre: ``account.move`` (factura) -> líneas ->
        ``purchase.order.line`` -> ``purchase.order`` -> ``stock.picking``.
        También se consulta ``purchase.order.partner_ref``, que es donde
        muchos servidores guardan ese número.
        """
        pickings: set[int] = set()
        origenes: set[str] = set()
        lineas_factura: set[int] = set()
        lineas_compra: set[int] = set()
        ordenes: set[int] = set()
        facturas_ids: set[int] = set()
        numeros: list[str] = []

        # 1) Facturas de proveedor: el número suele estar en ``ref``.
        campos_factura = self._campos_modelo_opcional("account.move")
        if campos_factura:
            condiciones = [
                (campo, "ilike", termino)
                for campo in ("ref", "name", "payment_reference", "invoice_origin")
                if campo in campos_factura
            ]
            if condiciones:
                dominio: list = []
                if "move_type" in campos_factura:
                    dominio.append(
                        (
                            "move_type",
                            "in",
                            ["in_invoice", "in_refund", "in_receipt"],
                        )
                    )
                dominio += _dominio_or(condiciones)
                campos_lectura = [
                    campo
                    for campo in (
                        "ref",
                        "name",
                        "invoice_origin",
                        "invoice_line_ids",
                    )
                    if campo in campos_factura
                ]
                facturas = self._ejecutar_opcional(
                    "account.move",
                    "search_read",
                    [dominio],
                    {"fields": campos_lectura, "limit": 100},
                    [],
                )
                for factura in facturas or []:
                    facturas_ids.update(_ids([factura.get("id")]))
                    numero = str(factura.get("ref") or factura.get("name") or "")
                    numero = numero.strip()
                    if numero and numero not in numeros:
                        numeros.append(numero)
                    for linea in factura.get("invoice_line_ids") or []:
                        try:
                            lineas_factura.add(int(linea))
                        except (TypeError, ValueError):
                            continue
                    origenes.update(_separar_origenes(factura.get("invoice_origin")))

        # 2) Líneas de factura -> líneas de pedido de compra.
        if lineas_factura and "purchase_line_id" in self._campos_modelo_opcional(
            "account.move.line"
        ):
            detalle = self._ejecutar_opcional(
                "account.move.line",
                "read",
                [sorted(lineas_factura), ["purchase_line_id"]],
                {},
                [],
            )
            for linea in detalle or []:
                referencia = linea.get("purchase_line_id")
                if isinstance(referencia, (list, tuple)) and referencia:
                    lineas_compra.update(_ids([referencia[0]]))

        # 3) Líneas de pedido -> pedido de compra.
        if lineas_compra and "order_id" in self._campos_modelo_opcional(
            "purchase.order.line"
        ):
            detalle = self._ejecutar_opcional(
                "purchase.order.line",
                "read",
                [sorted(lineas_compra), ["order_id"]],
                {},
                [],
            )
            for linea in detalle or []:
                referencia = linea.get("order_id")
                if isinstance(referencia, (list, tuple)) and referencia:
                    ordenes.update(_ids([referencia[0]]))

        # 4) Pedidos de compra: ``partner_ref`` suele guardar la factura y
        # ``invoice_ids`` son las facturas enlazadas al pedido.
        campos_pedido = self._campos_modelo_opcional("purchase.order")
        if campos_pedido:
            condiciones = [
                (campo, "ilike", termino)
                for campo in ("partner_ref", "name", "origin")
                if campo in campos_pedido
            ]
            if "invoice_ids" in campos_pedido:
                condiciones.append(("invoice_ids.ref", "ilike", termino))
                condiciones.append(("invoice_ids.name", "ilike", termino))
            if condiciones:
                encontrados = self._ejecutar_opcional(
                    "purchase.order",
                    "search",
                    [_dominio_or(condiciones)],
                    {"limit": 200},
                    [],
                )
                ordenes.update(_ids(encontrados))
            if facturas_ids and "invoice_ids" in campos_pedido:
                encontrados = self._ejecutar_opcional(
                    "purchase.order",
                    "search",
                    [[("invoice_ids", "in", sorted(facturas_ids))]],
                    {"limit": 200},
                    [],
                )
                ordenes.update(_ids(encontrados))

        # 5) Pedidos -> recepciones y orígenes.
        if ordenes:
            campos_lectura = [
                campo
                for campo in ("name", "picking_ids")
                if campo in campos_pedido
            ]
            if campos_lectura:
                pedidos = self._ejecutar_opcional(
                    "purchase.order",
                    "read",
                    [sorted(ordenes), campos_lectura],
                    {},
                    [],
                )
                for pedido in pedidos or []:
                    nombre = str(pedido.get("name") or "").strip()
                    if nombre:
                        origenes.add(nombre)
                    for picking_id in _ids(pedido.get("picking_ids")):
                        pickings.add(picking_id)

        # 6) Movimientos de compra -> recepción (respaldo).
        if lineas_compra:
            campos_movimiento = self._campos_modelo_opcional("stock.move")
            if (
                "purchase_line_id" in campos_movimiento
                and "picking_id" in campos_movimiento
            ):
                movimientos = self._ejecutar_opcional(
                    "stock.move",
                    "search_read",
                    [[("purchase_line_id", "in", sorted(lineas_compra))]],
                    {"fields": ["picking_id"], "limit": limite},
                    [],
                )
                for movimiento in movimientos or []:
                    referencia = movimiento.get("picking_id")
                    if isinstance(referencia, (list, tuple)) and referencia:
                        pickings.update(_ids([referencia[0]]))

        # 7) Orígenes (PO / factura / recepción) -> recepciones.
        for origen in sorted(origenes):
            encontrados = self._ejecutar_opcional(
                "stock.picking",
                "search",
                [_dominio_or([
                    ("origin", "ilike", origen),
                    ("name", "ilike", origen),
                ])],
                {"limit": limite},
                [],
            )
            pickings.update(_ids(encontrados))

        if not pickings:
            return {}
        etiqueta_factura = ", ".join(numeros) if numeros else termino
        return {picking_id: etiqueta_factura for picking_id in pickings}

    def _ejecutar_opcional(
        self,
        modelo: str,
        metodo: str,
        args: list | None = None,
        kwargs: dict | None = None,
        defecto: Any = None,
    ) -> Any:
        """Ejecuta una consulta opcional sin romper la búsqueda principal.

        ``purchase`` o ``account`` pueden no estar instalados o el usuario no
        tener permisos; en ese caso se continúa con el resto de la búsqueda.
        """
        try:
            return self._ejecutar(modelo, metodo, args, kwargs)
        except OdooError:
            return defecto

    def _campos_modelo_opcional(self, modelo: str) -> dict:
        try:
            return self._campos_modelo(modelo)
        except OdooError:
            return {}

    def _campos_modelo(self, modelo: str) -> dict:
        if modelo not in self._cache_campos:
            datos = self._ejecutar(
                modelo, "fields_get", [], {"attributes": ["type"]}
            )
            self._cache_campos[modelo] = datos if isinstance(datos, dict) else {}
        return self._cache_campos[modelo]

    def _campo_cantidad(self, campos: dict) -> str | None:
        for candidato in ("quantity", "qty_done"):
            if candidato in campos:
                return candidato
        return None

    def _campo_demanda(self, campos: dict) -> str | None:
        for candidato in ("product_uom_qty", "product_qty"):
            if candidato in campos:
                return candidato
        return None

    def _leer_lineas(
        self, modelo: str, picking_id: int
    ) -> tuple[list[dict], str | None, str | None]:
        campos_modelo = self._campos_modelo(modelo)
        campo_cantidad = self._campo_cantidad(campos_modelo)
        campo_demanda = self._campo_demanda(campos_modelo)

        # Solo pedimos campos que existen en este modelo/servidor; así funciona
        # con distintas versiones y personalizaciones de Odoo. Enviar un campo
        # inexistente provoca "Invalid field ... on model ...".
        campos: list[str] = []
        for obligatorio in ("product_id", "location_dest_id"):
            if obligatorio in campos_modelo:
                campos.append(obligatorio)
        if campo_cantidad:
            campos.append(campo_cantidad)
        if campo_demanda and campo_demanda not in campos:
            campos.append(campo_demanda)
        for opcional in ("lot_id", "state"):
            if opcional in campos_modelo and opcional not in campos:
                campos.append(opcional)

        dominio = [("picking_id", "=", picking_id)]
        datos = self._ejecutar(
            modelo,
            "search_read",
            [dominio],
            {"fields": campos},
        )
        return list(datos or []), campo_cantidad, campo_demanda

    def obtener_lineas_recepcion(self, picking_id: int) -> list[LineaRecepcion]:
        lineas, campo_cantidad, campo_demanda = self._leer_lineas(
            "stock.move.line", picking_id
        )
        if not lineas:
            lineas, campo_cantidad, campo_demanda = self._leer_lineas(
                "stock.move", picking_id
            )

        ids_productos = sorted(
            {
                int(linea["product_id"][0])
                for linea in lineas
                if isinstance(linea.get("product_id"), (list, tuple))
                and linea["product_id"]
            }
        )
        productos: dict[int, dict] = {}
        if ids_productos:
            datos = self._ejecutar(
                "product.product",
                "read",
                [ids_productos, ["barcode", "default_code", "display_name"]],
            )
            productos = {int(p["id"]): p for p in datos or [] if "id" in p}

        return _agrupar_lineas(lineas, productos, campo_cantidad, campo_demanda)

    def buscar_productos(self, busqueda: str, limite: int = 80) -> list[ProductoOdoo]:
        """Busca productos por nombre, código interno o código de barras."""
        termino = str(busqueda or "").strip()
        if not termino:
            return []

        campos = self._campos_modelo("product.product")
        campos_lectura = [
            campo
            for campo in ("display_name", "name", "barcode", "default_code", "list_price", "lst_price", "taxes_id")
            if campo in campos
        ]
        if "display_name" not in campos_lectura and "name" in campos_lectura:
            pass
        if not campos_lectura:
            campos_lectura = ["id"]

        # Evitar campos computados/no almacenados en dominios (display_name suele no ser
        # "store=True" en product.product y Odoo lanza error al convertirlo a SQL).
        condiciones: list[tuple[str, str, Any]] = []
        for campo in ("default_code", "barcode", "name"):
            if campo in campos:
                condiciones.append((campo, "ilike", termino))
        if not condiciones:
            # Último recurso: intentar por display_name solo si no hay alternativas.
            if "display_name" in campos:
                condiciones.append(("display_name", "ilike", termino))
            else:
                condiciones = [("id", ">", 0)]

        dominio: list[Any] = [("active", "=", True)] if "active" in campos else []
        dominio += _dominio_or(condiciones)

        kwargs: dict[str, Any] = {"fields": campos_lectura, "limit": limite}
        # Evitar ORDER BY sobre campos computados/no almacenados.
        if "default_code" in campos:
            kwargs["order"] = "default_code asc, id desc"
        elif "id" in campos or True:
            kwargs["order"] = "id desc"
        try:
            datos = self._ejecutar(
                "product.product",
                "search_read",
                [dominio],
                kwargs,
            )
        except OdooError:
            # Respaldo: algunos servidores personalizan campos no buscables/ordenables.
            kwargs.pop("order", None)
            try:
                datos = self._ejecutar(
                    "product.product",
                    "search_read",
                    [dominio],
                    kwargs,
                )
            except OdooError:
                # Reintento mínimo: solo por default_code/barcode/name según exista.
                condiciones_min: list[tuple[str, str, Any]] = []
                for campo in ("default_code", "barcode", "name"):
                    if campo in campos:
                        condiciones_min.append((campo, "ilike", termino))
                dominio_min: list[Any] = [("active", "=", True)] if "active" in campos else []
                dominio_min += _dominio_or(condiciones_min) if condiciones_min else [("id", ">", 0)]
                datos = self._ejecutar(
                    "product.product",
                    "search_read",
                    [dominio_min],
                    kwargs,
                )

        productos: list[ProductoOdoo] = []
        ids: list[int] = []
        filas = list(datos or [])
        precios = self._precios_venta_con_impuesto(filas, campos)
        for fila in filas:
            try:
                producto_id = int(fila.get("id") or 0)
            except (TypeError, ValueError):
                continue
            if producto_id <= 0:
                continue
            ids.append(producto_id)
            nombre = str(fila.get("display_name") or fila.get("name") or "Producto")
            codigo = str(fila.get("barcode") or fila.get("default_code") or producto_id)
            productos.append(
                ProductoOdoo(
                    id=producto_id,
                    nombre=nombre,
                    codigo=codigo,
                    ubicacion="",
                    precio=precios.get(producto_id, ""),
                    etiquetas=1,
                    seleccionado=False,
                )
            )

        ubicaciones = self._ubicaciones_para_productos(ids)
        for producto in productos:
            producto.ubicacion = ubicaciones.get(producto.id, "")

        return productos

    def _precios_venta_con_impuesto(self, filas: list[dict], campos_producto: dict) -> dict[int, str]:
        """Calcula precio de venta + impuesto por producto (cuando hay datos)."""
        if not filas:
            return {}

        # Recolectar IDs de impuestos para leer porcentajes en lote.
        ids_impuestos: list[int] = []
        for fila in filas:
            for tax_id in _ids(fila.get("taxes_id")):
                if tax_id not in ids_impuestos:
                    ids_impuestos.append(tax_id)

        impuestos_por_id: dict[int, dict] = {}
        if ids_impuestos:
            campos_tax = self._campos_modelo_opcional("account.tax")
            campos_lectura = [c for c in ("amount", "amount_type", "price_include", "active") if c in campos_tax] or ["id"]
            if "id" not in campos_lectura:
                campos_lectura.insert(0, "id")
            try:
                impuestos = self._ejecutar(
                    "account.tax",
                    "read",
                    [ids_impuestos, campos_lectura],
                )
            except OdooError:
                impuestos = []
            for imp in impuestos or []:
                if isinstance(imp, dict) and imp.get("id"):
                    try:
                        impuestos_por_id[int(imp["id"])] = imp
                    except (TypeError, ValueError):
                        continue

        precios: dict[int, str] = {}
        for fila in filas:
            try:
                producto_id = int(fila.get("id") or 0)
            except (TypeError, ValueError):
                continue
            if producto_id <= 0:
                continue

            base = None
            for campo_precio in ("list_price", "lst_price"):
                if campo_precio in campos_producto and fila.get(campo_precio) not in (None, False, ""):
                    base = _numero(fila.get(campo_precio))
                    break
            if base is None:
                # Si no vino en la lectura, no forzamos otra consulta por producto.
                continue

            impuestos = [impuestos_por_id[i] for i in _ids(fila.get("taxes_id")) if i in impuestos_por_id]
            # Si el impuesto ya está incluido en precio, no lo sumamos otra vez.
            if any(bool(imp.get("price_include")) for imp in impuestos):
                total = base
            else:
                total = _precio_con_impuestos(base, impuestos)
            precios[producto_id] = _formatear_precio(total)

        return precios

    def _ubicaciones_para_productos(self, ids_productos: list[int]) -> dict[int, str]:
        """Obtiene ubicación por producto: regla de almacenamiento > disponibilidad > sin ubicación."""
        if not ids_productos:
            return {}
        ids: list[int] = []
        for valor in ids_productos:
            try:
                pid = int(valor)
            except (TypeError, ValueError):
                continue
            if pid > 0 and pid not in ids:
                ids.append(pid)
        if not ids:
            return {}

        resultado: dict[int, str] = {}

        # 1) Regla de almacenamiento del producto (putaway rule).
        for pid, ubicacion in self._ubicaciones_por_putaway(ids).items():
            if ubicacion:
                resultado[pid] = ubicacion

        # 2) Donde hay disponibilidad (stock interno con cantidad disponible).
        faltantes = [pid for pid in ids if not resultado.get(pid)]
        if faltantes:
            for pid, ubicacion in self._ubicaciones_por_disponibilidad(faltantes).items():
                if pid not in resultado and ubicacion:
                    resultado[pid] = ubicacion

        # 3) Sin ubicación registrada.
        for pid in ids:
            if not resultado.get(pid):
                resultado[pid] = "Sin ubicación registrada"
        return resultado

    def _ubicaciones_por_putaway(self, ids_productos: list[int]) -> dict[int, str]:
        campos = self._campos_modelo_opcional("stock.putaway.rule")
        if not campos or "product_id" not in campos:
            return {}

        # Odoo 18: location_in_id = "When arrives in", location_out_id = "Store to/sub-location".
        # Priorizamos destino de almacenamiento (out/dest) y luego entrada.
        candidatos_dest = [c for c in ("location_out_id", "location_in_id", "location_dest_id", "location_id") if c in campos]
        if not candidatos_dest:
            return {}

        dominio: list[Any] = [("product_id", "in", ids_productos)]
        campos_lectura = ["product_id"] + [c for c in candidatos_dest if c != "product_id"]
        if "sequence" in campos:
            campos_lectura.append("sequence")
        kwargs: dict[str, Any] = {"fields": campos_lectura, "limit": max(200, len(ids_productos) * 10)}
        if "sequence" in campos:
            kwargs["order"] = "sequence asc, id asc"
        try:
            reglas = self._ejecutar("stock.putaway.rule", "search_read", [dominio], kwargs)
        except OdooError:
            return {}

        resultado: dict[int, str] = {}
        for regla in reglas or []:
            if not isinstance(regla, dict):
                continue
            ref_producto = regla.get("product_id")
            if not (isinstance(ref_producto, (list, tuple)) and ref_producto):
                continue
            try:
                pid = int(ref_producto[0])
            except (TypeError, ValueError):
                continue
            if pid <= 0 or pid in resultado:
                continue

            ubicacion = ""
            # Preferir destino explícito (Store to), luego la ubicación de entrada.
            for campo_dest in ("location_out_id", "location_dest_id", "location_in_id", "location_id"):
                if campo_dest not in campos:
                    continue
                nombre = _many2one(regla.get(campo_dest))
                if nombre and not self._es_ubicacion_excluida(nombre):
                    ubicacion = nombre
                    if campo_dest in ("location_out_id", "location_dest_id"):
                        break
            if ubicacion:
                resultado[pid] = ubicacion
        return resultado

    def _ubicaciones_por_disponibilidad(self, ids_productos: list[int]) -> dict[int, str]:
        campos_quant = self._campos_modelo_opcional("stock.quant")
        if not campos_quant or "product_id" not in campos_quant or "location_id" not in campos_quant:
            return {}

        # Priorizar disponibilidad real (available_quantity), luego quantity.
        campo_cantidad = None
        for candidato in ("available_quantity", "quantity", "qty"):
            if candidato in campos_quant:
                campo_cantidad = candidato
                break

        dominio_base: list[Any] = [("product_id", "in", ids_productos)]
        if campo_cantidad:
            dominio_base.append((campo_cantidad, ">", 0))

        campos_lectura = ["product_id", "location_id"]
        if campo_cantidad:
            campos_lectura.append(campo_cantidad)
        if "location_id.usage" in campos_quant:
            campos_lectura.append("location_id.usage")

        kwargs: dict[str, Any] = {"fields": campos_lectura, "limit": max(200, len(ids_productos) * 10)}
        if campo_cantidad:
            kwargs["order"] = f"{campo_cantidad} desc, id desc"

        quants = None
        dominio_interno = list(dominio_base) + [("location_id.usage", "=", "internal")]
        try:
            quants = self._ejecutar("stock.quant", "search_read", [dominio_interno], kwargs)
        except OdooError:
            # Fallback: sin filtro por usage en dominio (algunos servidores no aceptan dotted domain)
            try:
                quants = self._ejecutar("stock.quant", "search_read", [dominio_base], kwargs)
            except OdooError:
                return {}

        ids_ubicaciones: list[int] = []
        for quant in quants or []:
            if not isinstance(quant, dict):
                continue
            ref_ubicacion = quant.get("location_id")
            if isinstance(ref_ubicacion, (list, tuple)) and ref_ubicacion:
                try:
                    loc_id = int(ref_ubicacion[0])
                except (TypeError, ValueError):
                    continue
                if loc_id > 0 and loc_id not in ids_ubicaciones:
                    ids_ubicaciones.append(loc_id)
        ubicaciones_info = self._ubicaciones_info(ids_ubicaciones)

        resultado: dict[int, str] = {}
        for quant in quants or []:
            if not isinstance(quant, dict):
                continue
            ref_producto = quant.get("product_id")
            if not (isinstance(ref_producto, (list, tuple)) and ref_producto):
                continue
            try:
                producto_id = int(ref_producto[0])
            except (TypeError, ValueError):
                continue
            if producto_id <= 0 or producto_id in resultado:
                continue

            ref_ubicacion = quant.get("location_id")
            loc_id = 0
            if isinstance(ref_ubicacion, (list, tuple)) and ref_ubicacion:
                try:
                    loc_id = int(ref_ubicacion[0])
                except (TypeError, ValueError):
                    loc_id = 0
            info = ubicaciones_info.get(loc_id, {})
            usage = str(info.get("usage") or "").strip().lower()
            nombre = str(
                info.get("complete_name")
                or info.get("display_name")
                or info.get("name")
                or _many2one(ref_ubicacion)
                or ""
            ).strip()
            if not nombre:
                continue
            if usage and usage != "internal":
                continue
            if self._es_ubicacion_excluida(nombre):
                continue
            resultado[producto_id] = nombre
        return resultado

    def _ubicaciones_info(self, ids_ubicaciones: list[int]) -> dict[int, dict]:
        ids: list[int] = []
        for valor in ids_ubicaciones or []:
            try:
                loc_id = int(valor)
            except (TypeError, ValueError):
                continue
            if loc_id > 0 and loc_id not in ids:
                ids.append(loc_id)
        if not ids:
            return {}
        campos = self._campos_modelo_opcional("stock.location")
        if not campos:
            return {}
        campos_lectura = [c for c in ("complete_name", "display_name", "name", "usage") if c in campos]
        if not campos_lectura:
            campos_lectura = ["id"]
        try:
            datos = self._ejecutar("stock.location", "read", [ids, campos_lectura])
        except OdooError:
            return {}
        info: dict[int, dict] = {}
        for fila in datos or []:
            if not isinstance(fila, dict) or not fila.get("id"):
                continue
            try:
                info[int(fila["id"])] = fila
            except (TypeError, ValueError):
                continue
        return info

    def _es_ubicacion_excluida(self, nombre: str) -> bool:
        texto = str(nombre or "").strip().casefold()
        if not texto:
            return True
        patrones = (
            "partner",
            "partners",
            "customer",
            "customers",
            "cliente",
            "clientes",
            "vendor",
            "vendors",
            "supplier",
            "suppliers",
            "proveedor",
            "proveedores",
            "inventory adjustment",
            "ajuste de inventario",
            "virtual",
            "my company",
        )
        return any(p in texto for p in patrones)



def _mensaje_fault(fault: xmlrpc.client.Fault) -> str:
    texto = str(fault.faultString or "").strip()
    lineas = [linea.strip() for linea in texto.splitlines() if linea.strip()]
    return lineas[-1] if lineas else (texto or "Error XML-RPC")
