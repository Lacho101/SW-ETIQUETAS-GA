"""Ventana principal de la aplicación."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

from PyQt6.QtCore import Qt, QThread, QTimer
from PyQt6.QtGui import QAction, QIcon, QKeySequence
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QSplitter,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import cargar_cfg, es_frozen, guardar_cfg, resolver_ruta
from ..constants import VERSION
from ..core.models import Etiqueta
from ..core.series import serie_desde_parametros
from ..core.version import normalizar_version
from ..services import excel as excel_service
from ..services.odoo import LineaRecepcion, ProductoOdoo, Recepcion
from ..services.pdf import generar_pdf
from ..services.printing import (
    abrir_pdf,
    get_default_printer,
    get_printers,
    imprimir_pdf_windows,
)
from ..services.network_printing import (
    DEFAULT_PORT,
    NetworkPrintError,
    NetworkPrintManager,
    decode_remote_printer,
    discover_servers,
    encode_remote_printer,
    fetch_remote_printers,
    format_remote_label,
    is_remote_printer,
    send_remote_print,
)
from ..services.secure_store import desproteger, proteger
from ..services.updates import (
    confirmar_aplicacion,
    debe_avisar,
    descartar,
    entorno_sin_pyinstaller,
    limitar_reintentos,
    limpiar_notas,
    registrar_intento,
    ruta_confirmacion,
)
from .odoo_dialog import OdooConfigDialog
from .preview import EtiquetaPreview
from .splash import SplashScreen
from .workers import (
    CheckUpdateWorker,
    DescargaWorker,
    OdooLineasWorker,
    OdooProductosWorker,
    OdooRecepcionesWorker,
)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = cargar_cfg()
        self.setWindowTitle("Generador Etiquetas GA")
        self.setWindowIcon(QIcon(resolver_ruta("icono.ico")))
        self.setMinimumSize(950, 680)
        self.setObjectName("root")

        self.excel_path = ""
        self.excel_data: list[Etiqueta] = []

        self.odoo_cfg: dict = {}
        self._odoo_pwd_sesion = ""
        self._odoo_recepciones: list[Recepcion] = []
        self._recepcion_actual: Recepcion | None = None
        self._odoo_lineas: list[LineaRecepcion] = []
        self._odoo_productos: list[ProductoOdoo] = []
        self._odoo_modo: str = "ordenes"  # ordenes | productos
        self._odoo_loading = False
        self._odoo_actualizando = False
        self._odoo_thread: QThread | None = None
        self._odoo_worker = None
        self._carga: SplashScreen | None = None

        self._net_manager = NetworkPrintManager()
        self._net_remote_cache: list[dict[str, str | int]] = []

        self._build_ui()
        self._cargar_cfg_ui()
        self._actualizar_preview()
        confirmar_aplicacion()
        limitar_reintentos()
        QTimer.singleShot(2500, self._comprobar_actualizacion)

    # ── Construcción de la interfaz ───────────────────────────────────────────
    def _build_ui(self):
        central = QWidget()
        central.setObjectName("root")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setSpacing(10)
        root.setContentsMargins(14, 12, 14, 10)

        root.addWidget(self._header())

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)
        self.splitter = splitter

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setSpacing(10)
        lv.setContentsMargins(0, 0, 4, 0)

        self.grp_modo = self._modo_group()
        lv.addWidget(self.grp_modo)
        # Paneles de entrada
        self.grp_manual = self._input_manual_group()
        self.grp_serie = self._input_serie_group()
        self.grp_excel = self._input_excel_group()
        self.grp_odoo = self._input_odoo_group()

        lv.addWidget(self.grp_manual, 1)
        lv.addWidget(self.grp_serie, 1)
        lv.addWidget(self.grp_excel, 1)
        lv.addWidget(self.grp_odoo, 1)

        self.grp_opciones = self._opciones_group()
        lv.addWidget(self.grp_opciones)
        lv.addWidget(self._botones_frame())

        self.panel_derecho = QWidget()
        rv = QVBoxLayout(self.panel_derecho)
        rv.setSpacing(10)
        rv.setContentsMargins(4, 0, 0, 0)
        self.grp_preview = self._preview_group()
        rv.addWidget(self.grp_preview)

        splitter.addWidget(left)
        splitter.addWidget(self.panel_derecho)
        splitter.setSizes([600, 320])
        root.addWidget(splitter, 1)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Listo.")

        self._crear_menu_ver()

    def _crear_menu_ver(self) -> None:
        """Menú para ocultar o mostrar las secciones de la ventana."""
        self._splitter_sizes = [600, 320]
        menu = self.menuBar().addMenu("&Ver")

        self.act_preview = QAction("Vista previa", self)
        self.act_preview.setCheckable(True)
        self.act_preview.setChecked(True)
        self.act_preview.setShortcut(QKeySequence("Ctrl+1"))
        self.act_preview.toggled.connect(self._on_ver_cambiado)
        menu.addAction(self.act_preview)

        self.act_opciones = QAction("Opciones de impresión", self)
        self.act_opciones.setCheckable(True)
        self.act_opciones.setChecked(True)
        self.act_opciones.setShortcut(QKeySequence("Ctrl+2"))
        self.act_opciones.toggled.connect(self._on_ver_cambiado)
        menu.addAction(self.act_opciones)

        menu.addSeparator()
        act_todo = QAction("Mostrar todo", self)
        act_todo.setShortcut(QKeySequence("Ctrl+0"))
        act_todo.triggered.connect(self._mostrar_todo)
        menu.addAction(act_todo)

        self.act_configurar = QAction("⚙  Configurar", self)
        self.act_configurar.triggered.connect(self._configurar_odoo)
        self.menuBar().addAction(self.act_configurar)

    def _on_ver_cambiado(self, *_args) -> None:
        self._aplicar_visibilidad()
        self._guardar_cfg()

    def _mostrar_todo(self) -> None:
        for accion in (self.act_preview, self.act_opciones):
            accion.blockSignals(True)
            accion.setChecked(True)
            accion.blockSignals(False)
        self._aplicar_visibilidad()
        self._guardar_cfg()

    def _aplicar_visibilidad(self) -> None:
        self._actualizar_panel_activo()

        mostrar_preview = self.act_preview.isChecked()
        if not mostrar_preview and not self.panel_derecho.isHidden():
            tamanos = self.splitter.sizes()
            if tamanos and tamanos[-1] > 0:
                self._splitter_sizes = tamanos
        self.panel_derecho.setVisible(mostrar_preview)
        if mostrar_preview:
            self.splitter.setSizes(self._splitter_sizes or [600, 320])

        self.grp_opciones.setVisible(self.act_opciones.isChecked())

    def _actualizar_panel_activo(self) -> None:
        """Muestra solo el panel de entrada del modo seleccionado."""
        paneles = {
            "manual": self.grp_manual,
            "serie": self.grp_serie,
            "excel": self.grp_excel,
            "odoo": self.grp_odoo,
        }
        for panel in paneles.values():
            panel.hide()
        if self.rb_serie.isChecked():
            activo = "serie"
        elif self.rb_excel.isChecked():
            activo = "excel"
        elif self.rb_odoo.isChecked():
            activo = "odoo"
        else:
            activo = "manual"
        paneles[activo].show()

    def _header(self):
        frm = QFrame()
        frm.setStyleSheet("background: #F6A23B; border-radius: 7px;")
        hl = QHBoxLayout(frm)
        hl.setContentsMargins(16, 10, 16, 10)
        title = QLabel("GRAN ALMACÉN ETIQUETAS                   by Lacho")
        title.setStyleSheet(
            "color:#fff; font-size:15px; font-weight:700; background:transparent;"
        )
        size_lbl = QLabel(f"51.20 × 25.00 mm  |  EVA58  |  v{VERSION}")
        size_lbl.setStyleSheet(
            "color:#FFFFFF; font-size:11px; background:transparent;"
        )
        self.btn_update_hdr = QPushButton("Actualizar")
        self.btn_update_hdr.setObjectName("secondary")
        self.btn_update_hdr.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#F08800; border:none; border-radius:4px; "
            "font-size:11px; font-weight:700; padding:4px 10px; } "
            "QPushButton:hover { background:#FFF3E0; }"
        )
        self.btn_update_hdr.setVisible(False)
        self.btn_update_hdr.clicked.connect(self._actualizar_desde_header)
        hl.addWidget(title)
        hl.addStretch()
        hl.addWidget(size_lbl)
        hl.addWidget(self.btn_update_hdr)
        return frm

    def _modo_group(self):
        grp = QGroupBox("Modo de entrada")
        hl = QHBoxLayout(grp)
        hl.setSpacing(20)
        self.rb_manual = QRadioButton("Manual")
        self.rb_serie = QRadioButton("Serie")
        self.rb_excel = QRadioButton("Desde Excel")
        self.rb_odoo = QRadioButton("Odoo")
        self.btn_grp = QButtonGroup()
        self.btn_grp.addButton(self.rb_manual, 0)
        self.btn_grp.addButton(self.rb_serie, 1)
        self.btn_grp.addButton(self.rb_excel, 2)
        self.btn_grp.addButton(self.rb_odoo, 3)

        self.rb_manual.setChecked(True)
        self.btn_grp.buttonClicked.connect(self._on_modo)

        hl.addWidget(self.rb_manual)
        hl.addWidget(self.rb_serie)
        hl.addWidget(self.rb_excel)
        hl.addWidget(self.rb_odoo)
        hl.addStretch()
        return grp

    def _input_manual_group(self):
        grp = QGroupBox("Etiquetas Manuales")
        vl = QVBoxLayout(grp)
        self.table_manual = QTableWidget(1, 3)
        self.table_manual.setHorizontalHeaderLabels(
            ["Descripción", "Código", "Precio"]
        )
        self.table_manual.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self.table_manual.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.table_manual.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self.table_manual.itemChanged.connect(self._actualizar_preview)

        btn_hl = QHBoxLayout()
        btn_add = QPushButton("+ Fila")
        btn_add.setObjectName("secondary")
        btn_add.clicked.connect(
            lambda: self.table_manual.insertRow(self.table_manual.rowCount())
        )
        btn_rm = QPushButton("- Fila")
        btn_rm.setObjectName("secondary")
        btn_rm.clicked.connect(
            lambda: self.table_manual.removeRow(self.table_manual.currentRow())
            if self.table_manual.rowCount() > 1
            else None
        )
        btn_hl.addWidget(btn_add)
        btn_hl.addWidget(btn_rm)
        btn_hl.addStretch()

        vl.addWidget(self.table_manual)
        vl.addLayout(btn_hl)
        return grp

    def _input_serie_group(self):
        grp = QGroupBox("Parámetros de serie")
        grid = QGridLayout(grp)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)

        campos = [
            ("Prefijo:", "pref", 0, 0),
            ("N2 inicio:", "n2i", 0, 2),
            ("N2 fin:", "n2f", 0, 4),
            ("N3 inicio:", "n3i", 1, 0),
            ("N3 fin:", "n3f", 1, 2),
            ("N4 inicio:", "n4i", 1, 4),
            ("N4 fin:", "n4f", 1, 6),
        ]
        self._serie_vars = {}
        for lbl_txt, key, row, col in campos:
            grid.addWidget(QLabel(lbl_txt), row, col)
            le = QLineEdit()
            le.setFixedWidth(50)
            le.textChanged.connect(self._actualizar_preview)
            self._serie_vars[key] = le
            grid.addWidget(le, row, col + 1)

        btn_regen = QPushButton("↻ Regenerar")
        btn_regen.setObjectName("secondary")
        btn_regen.clicked.connect(self._actualizar_preview)
        grid.addWidget(btn_regen, 2, 0, 1, 4)
        grp.hide()
        return grp

    def _input_excel_group(self):
        grp = QGroupBox("Carga desde Excel")
        vl = QVBoxLayout(grp)

        hl = QHBoxLayout()
        self.btn_excel = QPushButton("📁 Seleccionar Archivo")
        self.btn_excel.setObjectName("secondary")
        self.btn_excel.clicked.connect(self._cargar_excel)

        self.lbl_excel_path = QLabel("Ningún archivo seleccionado")
        self.lbl_excel_path.setWordWrap(True)

        hl.addWidget(self.btn_excel)
        hl.addWidget(self.lbl_excel_path, 1)
        vl.addLayout(hl)

        # Controles de mapeo de columnas
        self.frm_mapping = QFrame()
        gl = QGridLayout(self.frm_mapping)
        gl.setContentsMargins(0, 5, 0, 0)

        gl.addWidget(QLabel("Col. Descripción:"), 0, 0)
        self.cb_col_desc = QComboBox()
        self.cb_col_desc.currentIndexChanged.connect(self._procesar_datos_excel)
        gl.addWidget(self.cb_col_desc, 0, 1)

        gl.addWidget(QLabel("Col. Código:"), 1, 0)
        self.cb_col_cod = QComboBox()
        self.cb_col_cod.currentIndexChanged.connect(self._procesar_datos_excel)
        gl.addWidget(self.cb_col_cod, 1, 1)

        gl.addWidget(QLabel("Col. Precio:"), 2, 0)
        self.cb_col_precio = QComboBox()
        self.cb_col_precio.currentIndexChanged.connect(self._procesar_datos_excel)
        gl.addWidget(self.cb_col_precio, 2, 1)

        gl.addWidget(QLabel("Col. Cantidad:"), 3, 0)
        self.cb_col_cantidad = QComboBox()
        self.cb_col_cantidad.setToolTip(
            "Nº de etiquetas a imprimir para cada fila (si está vacío o no se selecciona, se imprime 1)."
        )
        self.cb_col_cantidad.currentIndexChanged.connect(
            self._procesar_datos_excel
        )
        gl.addWidget(self.cb_col_cantidad, 3, 1)

        self.frm_mapping.setEnabled(False)
        vl.addWidget(self.frm_mapping)

        vl.addStretch()
        grp.hide()
        return grp

    def _input_odoo_group(self):
        grp = QGroupBox("Odoo")
        vl = QVBoxLayout(grp)

        # ── Estado de la conexión ────────────────────────────────────────────────
        self.lbl_odoo_estado = QLabel("Odoo no configurado")
        self.lbl_odoo_estado.setWordWrap(True)
        self.lbl_odoo_estado.setStyleSheet("color:#666; font-size:11px;")
        vl.addWidget(self.lbl_odoo_estado)

        # ── Switch Órdenes / Productos ──────────────────────────────────────────
        hl_modo = QHBoxLayout()
        hl_modo.addWidget(QLabel("Consultar:"))
        self.rb_odoo_ordenes = QRadioButton("Órdenes")
        self.rb_odoo_productos = QRadioButton("Productos")
        self.rb_odoo_ordenes.setChecked(True)
        self.grp_odoo_modo = QButtonGroup(self)
        self.grp_odoo_modo.addButton(self.rb_odoo_ordenes, 0)
        self.grp_odoo_modo.addButton(self.rb_odoo_productos, 1)
        self.rb_odoo_ordenes.toggled.connect(self._on_odoo_modo)
        self.rb_odoo_productos.toggled.connect(self._on_odoo_modo)
        hl_modo.addWidget(self.rb_odoo_ordenes)
        hl_modo.addWidget(self.rb_odoo_productos)
        hl_modo.addStretch()
        vl.addLayout(hl_modo)



        # ── Panel Órdenes (recepciones) ─────────────────────────────────────────
        self.panel_odoo_ordenes = QWidget()
        vl_ordenes = QVBoxLayout(self.panel_odoo_ordenes)
        vl_ordenes.setContentsMargins(0, 0, 0, 0)

        hl_busqueda = QHBoxLayout()
        self.ed_odoo_busqueda = QLineEdit()
        self.ed_odoo_busqueda.setClearButtonEnabled(True)
        self.ed_odoo_busqueda.setPlaceholderText(
            "Buscar por nº de factura del proveedor (o recepción / origen / proveedor)"
        )
        self.ed_odoo_busqueda.returnPressed.connect(self._cargar_recepciones)

        self.btn_odoo_buscar = QPushButton("🔎  Buscar")
        self.btn_odoo_buscar.setObjectName("secondary")
        self.btn_odoo_buscar.clicked.connect(self._cargar_recepciones)

        hl_busqueda.addWidget(self.ed_odoo_busqueda, 1)
        hl_busqueda.addWidget(self.btn_odoo_buscar)
        vl_ordenes.addLayout(hl_busqueda)

        self.tabla_odoo = QTableWidget(0, 6)
        self.tabla_odoo.setHorizontalHeaderLabels(
            ["", "Producto", "Código", "Ubicación", "Recibido", "Etiquetas"]
        )
        self.tabla_odoo.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla_odoo.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        cabecera = self.tabla_odoo.horizontalHeader()
        cabecera.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        cabecera.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        cabecera.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.tabla_odoo.itemChanged.connect(self._on_item_odoo_cambiado)
        vl_ordenes.addWidget(self.tabla_odoo, 1)

        hl_btn = QHBoxLayout()
        btn_todo = QPushButton("Marcar todas")
        btn_todo.setObjectName("secondary")
        btn_todo.clicked.connect(lambda: self._marcar_todo_odoo(True))
        btn_nada = QPushButton("Desmarcar todas")
        btn_nada.setObjectName("secondary")
        btn_nada.clicked.connect(lambda: self._marcar_todo_odoo(False))

        self.lbl_odoo_resumen = QLabel("")
        self.lbl_odoo_resumen.setStyleSheet("color:#888; font-size:11px;")

        hl_btn.addWidget(btn_todo)
        hl_btn.addWidget(btn_nada)
        hl_btn.addStretch()
        hl_btn.addWidget(self.lbl_odoo_resumen)
        vl_ordenes.addLayout(hl_btn)

        vl.addWidget(self.panel_odoo_ordenes, 1)

        # ── Panel Productos ─────────────────────────────────────────────────────
        self.panel_odoo_productos = QWidget()
        vl_productos = QVBoxLayout(self.panel_odoo_productos)
        vl_productos.setContentsMargins(0, 0, 0, 0)

        hl_busqueda_prod = QHBoxLayout()
        self.ed_odoo_busqueda_producto = QLineEdit()
        self.ed_odoo_busqueda_producto.setClearButtonEnabled(True)
        self.ed_odoo_busqueda_producto.setPlaceholderText(
            "Buscar producto por nombre, código interno o código de barras"
        )
        self.ed_odoo_busqueda_producto.returnPressed.connect(self._cargar_productos_odoo)

        self.btn_odoo_buscar_producto = QPushButton("🔎  Buscar")
        self.btn_odoo_buscar_producto.setObjectName("secondary")
        self.btn_odoo_buscar_producto.clicked.connect(self._cargar_productos_odoo)

        hl_busqueda_prod.addWidget(self.ed_odoo_busqueda_producto, 1)
        hl_busqueda_prod.addWidget(self.btn_odoo_buscar_producto)
        vl_productos.addLayout(hl_busqueda_prod)

        # ── Atributos a imprimir (solo Productos) ───────────────────────────────
        self.panel_odoo_attrs = QWidget()
        hl_attrs = QHBoxLayout(self.panel_odoo_attrs)
        hl_attrs.setContentsMargins(0, 0, 0, 0)
        hl_attrs.addWidget(QLabel("Imprimir en etiqueta:"))
        self.chk_odoo_desc = QCheckBox("Producto")
        self.chk_odoo_cod = QCheckBox("Código")
        self.chk_odoo_ubic = QCheckBox("Ubicación")
        self.chk_odoo_precio = QCheckBox("Precio")
        # Por defecto: Producto y Código marcados; Ubicación/Precio desmarcados pero habilitables
        self.chk_odoo_desc.setChecked(True)
        self.chk_odoo_cod.setChecked(True)
        self.chk_odoo_ubic.setChecked(False)
        self.chk_odoo_precio.setChecked(False)
        self.chk_odoo_desc.setEnabled(True)
        self.chk_odoo_cod.setEnabled(True)
        self.chk_odoo_ubic.setEnabled(True)
        self.chk_odoo_precio.setEnabled(True)
        self._odoo_attr_checks = [
            (self.chk_odoo_desc, "desc"),
            (self.chk_odoo_cod, "cod"),
            (self.chk_odoo_ubic, "ubicacion"),
            (self.chk_odoo_precio, "precio"),
        ]
        for cb, _key in self._odoo_attr_checks:
            cb.stateChanged.connect(self._on_odoo_attr_changed)
            hl_attrs.addWidget(cb)
        hl_attrs.addStretch()
        vl_productos.addWidget(self.panel_odoo_attrs)

        self.tabla_odoo_productos = QTableWidget(0, 4)
        self.tabla_odoo_productos.setHorizontalHeaderLabels(
            ["Producto", "Código", "Ubicación", "Etiquetas"]
        )
        self.tabla_odoo_productos.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.tabla_odoo_productos.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        cab_prod = self.tabla_odoo_productos.horizontalHeader()
        cab_prod.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        cab_prod.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        cab_prod.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        cab_prod.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.tabla_odoo_productos.itemChanged.connect(self._on_item_producto_odoo_cambiado)
        vl_productos.addWidget(self.tabla_odoo_productos, 1)

        hl_btn_prod = QHBoxLayout()
        btn_todo_prod = QPushButton("Marcar todas")
        btn_todo_prod.setObjectName("secondary")
        btn_todo_prod.clicked.connect(lambda: self._marcar_todo_productos_odoo(True))
        btn_nada_prod = QPushButton("Desmarcar todas")
        btn_nada_prod.setObjectName("secondary")
        btn_nada_prod.clicked.connect(lambda: self._marcar_todo_productos_odoo(False))

        self.lbl_odoo_productos_resumen = QLabel("")
        self.lbl_odoo_productos_resumen.setStyleSheet("color:#888; font-size:11px;")

        hl_btn_prod.addWidget(btn_todo_prod)
        hl_btn_prod.addWidget(btn_nada_prod)
        hl_btn_prod.addStretch()
        hl_btn_prod.addWidget(self.lbl_odoo_productos_resumen)
        vl_productos.addLayout(hl_btn_prod)

        self.panel_odoo_productos.hide()
        vl.addWidget(self.panel_odoo_productos, 1)

        grp.hide()
        return grp

    def _opciones_group(self):
        grp = QGroupBox("Opciones e Impresión")
        gl = QGridLayout(grp)
        gl.setHorizontalSpacing(12)
        gl.setVerticalSpacing(6)

        # Opciones de visibilidad
        self.chk_desc = QCheckBox("Imprimir Descripción")
        self.chk_cod = QCheckBox("Imprimir Código")
        self.chk_precio = QCheckBox("Imprimir Precio")
        self.chk_ubicacion = QCheckBox("Imprimir Ubicación")
        self.chk_desc.stateChanged.connect(self._actualizar_preview)
        self.chk_cod.stateChanged.connect(self._actualizar_preview)
        self.chk_precio.stateChanged.connect(self._actualizar_preview)
        self.chk_ubicacion.stateChanged.connect(self._actualizar_preview)

        gl.addWidget(self.chk_desc, 0, 0)
        gl.addWidget(self.chk_cod, 0, 1)
        gl.addWidget(self.chk_precio, 0, 2)
        gl.addWidget(self.chk_ubicacion, 0, 3)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color:#eee")
        gl.addWidget(line, 1, 0, 1, 6)

        # Opciones de fuente
        gl.addWidget(QLabel("Fuente:"), 2, 0)
        self.cb_fuente = QComboBox()
        self.cb_fuente.addItems(["Helvetica", "Arial", "Times", "Courier"])
        self.cb_fuente.currentTextChanged.connect(self._actualizar_preview)
        gl.addWidget(self.cb_fuente, 2, 1)

        gl.addWidget(QLabel("Tam 1:"), 2, 2)
        self.sb_tam1 = QSpinBox()
        self.sb_tam1.setRange(5, 20)
        self.sb_tam1.setValue(9)  # +30% por defecto para línea de producto
        self.sb_tam1.valueChanged.connect(self._actualizar_preview)
        gl.addWidget(self.sb_tam1, 2, 3)

        gl.addWidget(QLabel("Tam 2:"), 2, 4)
        self.sb_tam2 = QSpinBox()
        self.sb_tam2.setRange(6, 36)
        self.sb_tam2.setValue(18)  # +50% por defecto para precio
        self.sb_tam2.valueChanged.connect(self._actualizar_preview)
        gl.addWidget(self.sb_tam2, 2, 5)

        gl.addWidget(QLabel("Copias/etiqueta:"), 3, 0)
        self.sb_copias = QSpinBox()
        self.sb_copias.setRange(1, 99)
        self.sb_copias.setValue(1)
        self.sb_copias.valueChanged.connect(self._actualizar_preview)
        gl.addWidget(self.sb_copias, 3, 1)

        self.chk_abrir = QCheckBox("Abrir PDF")
        self.chk_abrir.setChecked(True)
        gl.addWidget(self.chk_abrir, 3, 2)

        self.chk_update = QCheckBox("Buscar actualizaciones")
        gl.addWidget(self.chk_update, 3, 3)

        btn_upd = QPushButton("Buscar ahora")
        btn_upd.setObjectName("secondary")
        btn_upd.setToolTip("Comprobar si hay una versión más reciente en GitHub")
        btn_upd.clicked.connect(lambda: self._comprobar_actualizacion(forzar=True))
        gl.addWidget(btn_upd, 3, 4)

        # -- Selector de impresora ----------------------------------------
        line2 = QFrame()
        line2.setFrameShape(QFrame.Shape.HLine)
        line2.setStyleSheet("color:#eee")
        gl.addWidget(line2, 4, 0, 1, 6)

        gl.addWidget(QLabel("Impresora:"), 5, 0)
        self.cb_impresora = QComboBox()
        self.cb_impresora.setMinimumWidth(260)
        self.cb_impresora.setToolTip(
            "Selecciona una impresora local o una compartida en la red."
        )
        self._recargar_impresoras()
        gl.addWidget(self.cb_impresora, 5, 1, 1, 3)

        btn_refresh = QPushButton("Actualizar")
        btn_refresh.setObjectName("secondary")
        btn_refresh.setToolTip("Actualizar lista de impresoras (locales y en red)")
        btn_refresh.clicked.connect(self._recargar_impresoras_manual)
        gl.addWidget(btn_refresh, 5, 4)

        btn_add_ip = QPushButton("A?adir IP")
        btn_add_ip.setObjectName("secondary")
        btn_add_ip.setToolTip("Conectar por IP a un PC que comparte impresoras")
        btn_add_ip.clicked.connect(self._agregar_impresora_por_ip)
        gl.addWidget(btn_add_ip, 5, 5)

        # -- Compartir impresoras en red -----------------------------------
        line3 = QFrame()
        line3.setFrameShape(QFrame.Shape.HLine)
        line3.setStyleSheet("color:#eee")
        gl.addWidget(line3, 6, 0, 1, 6)

        self.chk_compartir_red = QCheckBox("Compartir mis impresoras en la red")
        self.chk_compartir_red.setToolTip(
            "Permite que otros PCs env?en PDFs a las impresoras de este equipo."
        )
        self.chk_compartir_red.toggled.connect(self._on_compartir_red_toggled)
        gl.addWidget(self.chk_compartir_red, 7, 0, 1, 3)

        gl.addWidget(QLabel("Clave compartida:"), 7, 3)
        self.ed_clave_red = QLineEdit()
        self.ed_clave_red.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_clave_red.setPlaceholderText("Obligatoria (misma en todos los PCs)")
        self.ed_clave_red.editingFinished.connect(self._on_clave_red_changed)
        gl.addWidget(self.ed_clave_red, 7, 4, 1, 2)

        self.lbl_estado_red = QLabel("Red: no compartiendo")
        self.lbl_estado_red.setStyleSheet("color:#888; font-size:11px;")
        self.lbl_estado_red.setWordWrap(True)
        gl.addWidget(self.lbl_estado_red, 8, 0, 1, 6)

        return grp



    def _recargar_impresoras_manual(self):
        """Actualiza impresoras y muestra resultado cuando se hace manualmente."""
        self._recargar_impresoras()
        remotas = getattr(self, "_net_remote_cache", [])
        err = getattr(self, "_net_last_error", "")
        red = self.cfg.get("red_impresion", {}) or {}
        manual_host = str(red.get("host_manual") or "").strip()
        if remotas:
            self.status_bar.showMessage(
                f"Impresoras actualizadas. Remotas encontradas: {len(remotas)}."
            )
        elif manual_host and err:
            QMessageBox.warning(
                self,
                "Impresión en red",
                f"No se pudieron obtener impresoras de {manual_host}.\n\nDetalle: {err}\n\n"
                "Verifica en el PC remoto: app abierta, 'Compartir mis impresoras en la red' activado, "
                "misma clave compartida y firewall permitiendo el puerto 8765.",
            )
            self.status_bar.showMessage(f"No se encontraron impresoras remotas en {manual_host}.")
        elif manual_host and not self._clave_red():
            QMessageBox.warning(
                self,
                "Impresión en red",
                "Hay una IP configurada pero falta la clave compartida.\n\n"
                "Escribe la misma clave del PC que comparte la impresora y vuelve a pulsar 'Actualizar'.",
            )
        else:
            self.status_bar.showMessage("Lista de impresoras actualizada.")

    def _recargar_impresoras(self):
        """Recarga la lista de impresoras disponibles (locales y en red)."""
        combo = getattr(self, "cb_impresora", None)
        if combo is None:
            return

        # La opción predeterminada se guarda con datos vacíos; local = nombre;
        # remota = URI netprint://.
        seleccion = combo.currentData() if combo.count() else None
        if seleccion is None:
            seleccion = self.cfg.get("impresora", "")

        printers = get_printers()
        default_name = get_default_printer()
        remotas = self._descubrir_impresoras_red()

        combo.blockSignals(True)
        try:
            combo.clear()
            default_label = "(Predeterminada del sistema)"
            if default_name:
                default_label = f"(Predeterminada)  {default_name}"
            combo.addItem(default_label, "")

            nombres: list[str] = []
            for printer in printers:
                if printer and printer not in nombres:
                    nombres.append(printer)
                    combo.addItem(printer, printer)

            # Si la predeterminada no aparece en la enumeración, la añadimos.
            if default_name and default_name not in nombres:
                combo.addItem(default_name, default_name)

            if remotas:
                combo.insertSeparator(combo.count())
                for item in remotas:
                    uri = str(item["uri"])
                    label = str(item["label"])
                    combo.addItem(label, uri)

            # Si la selección guardada era remota y no apareció (PC apagado),
            # mantenerla para no perder la configuración del usuario.
            idx = combo.findData(seleccion or "")
            if idx < 0 and is_remote_printer(str(seleccion or "")):
                try:
                    info = decode_remote_printer(str(seleccion))
                    label = format_remote_label(
                        str(info["printer"]), str(info.get("pc_name") or ""), str(info["host"])
                    ) + " [no detectada]"
                    combo.addItem(label, seleccion)
                    idx = combo.findData(seleccion)
                except Exception:
                    idx = -1
            combo.setCurrentIndex(idx if idx >= 0 else 0)

            if nombres or remotas:
                combo.setToolTip("Selecciona una impresora local o una compartida en la red.")
            else:
                combo.setToolTip("No se encontraron impresoras. Pulsa 'Actualizar' o 'Añadir IP'.")
        finally:
            combo.blockSignals(False)

    def _clave_red(self) -> str:
        red = self.cfg.get("red_impresion", {}) or {}
        if hasattr(self, "ed_clave_red"):
            texto = self.ed_clave_red.text().strip()
            if texto:
                return texto
        cifrada = str(red.get("clave_cifrada") or "")
        return desproteger(cifrada) if cifrada else ""

    def _descubrir_impresoras_red(self) -> list[dict[str, str | int]]:
        """Descubre impresoras remotas por UDP y por hosts manuales."""
        self._net_last_error = ""
        secret = self._clave_red()
        red = self.cfg.get("red_impresion", {}) or {}
        manual_host = str(red.get("host_manual") or "").strip()
        if not secret:
            if manual_host:
                self._net_last_error = "Configura la clave compartida para buscar impresoras en red."
            return []
        servers: dict[tuple[str, int], dict[str, object]] = {}

        # Descubrimiento automático.
        try:
            for srv in discover_servers(timeout=0.8):
                host = str(srv.get("host") or "").strip()
                port = int(srv.get("port") or DEFAULT_PORT)
                if host:
                    servers[(host, port)] = srv
        except Exception:
            pass

        # Host manual (opcional).
        manual_key = None
        if manual_host:
            host = manual_host
            port = DEFAULT_PORT
            if ":" in manual_host:
                h, p = manual_host.rsplit(":", 1)
                if p.isdigit():
                    host, port = h.strip(), int(p)
            manual_key = (host, port)
            servers.setdefault(manual_key, {"host": host, "port": port, "pc_name": host})

        remotas: list[dict[str, str | int]] = []
        for (host, port), srv in servers.items():
            pc_name = str(srv.get("pc_name") or host)
            try:
                printers = fetch_remote_printers(host, port, secret, timeout=2.0)
            except Exception as exc:
                # Si el usuario indicó este host manualmente, mostrar el motivo.
                if manual_key == (host, port):
                    self._net_last_error = str(exc)
                continue
            for printer in printers:
                remotas.append(
                    {
                        "uri": encode_remote_printer(host, port, printer, pc_name),
                        "label": format_remote_label(printer, pc_name, host),
                        "host": host,
                        "port": port,
                        "printer": printer,
                        "pc_name": pc_name,
                    }
                )
        self._net_remote_cache = remotas
        return remotas

    def _agregar_impresora_por_ip(self):
        from PyQt6.QtWidgets import QInputDialog

        red = self.cfg.get("red_impresion", {}) or {}
        actual = str(red.get("host_manual") or "")
        host, ok = QInputDialog.getText(
            self,
            "Añadir impresora por IP",
            "IP o nombre del PC (opcional :puerto):",
            text=actual,
        )
        if not ok:
            return
        host = (host or "").strip()
        # Guardar aunque esté vacío (permite borrar el host manual).
        self.cfg.setdefault("red_impresion", {})
        self.cfg["red_impresion"]["host_manual"] = host
        self._guardar_cfg()
        if host and not self._clave_red():
            QMessageBox.warning(
                self,
                "Impresión en red",
                "Se guardó la IP, pero falta la clave compartida.\n\n"
                "Escribe la misma clave compartida que tiene el PC que comparte la impresora "
                "y luego pulsa 'Actualizar'.",
            )
            self.status_bar.showMessage(f"Host manual guardado: {host} (falta clave compartida)")
            self._recargar_impresoras()
            return
        self._recargar_impresoras()
        if host:
            err = getattr(self, "_net_last_error", "")
            remotas = [r for r in getattr(self, "_net_remote_cache", []) if str(r.get("host") or "") == host.split(":")[0].strip()]
            if remotas:
                self.status_bar.showMessage(f"Host manual {host}: {len(remotas)} impresora(s) encontrada(s).")
            elif err:
                QMessageBox.warning(
                    self,
                    "Impresión en red",
                    f"No se pudieron obtener impresoras de {host}.\n\nDetalle: {err}\n\n"
                    "Verifica que en ese PC la app esté abierta, la opción 'Compartir mis impresoras en la red' "
                    "esté activada, la clave sea la misma y el firewall permita la conexión (puerto 8765).",
                )
                self.status_bar.showMessage(f"Host manual guardado: {host} (sin respuesta)")
            else:
                QMessageBox.information(
                    self,
                    "Impresión en red",
                    f"Se conectó a {host}, pero no reportó impresoras compartidas.",
                )
                self.status_bar.showMessage(f"Host manual guardado: {host} (sin impresoras)")

    def _on_clave_red_changed(self):
        self._guardar_cfg()
        # Si ya está compartiendo, reiniciar con la nueva clave.
        if getattr(self, "chk_compartir_red", None) and self.chk_compartir_red.isChecked():
            self._iniciar_comparticion_red(mostrar_errores=True)

        if hasattr(self, "cb_impresora"):
            self._recargar_impresoras()

    def _on_compartir_red_toggled(self, checked: bool):
        self._guardar_cfg()
        if checked:
            self._iniciar_comparticion_red(mostrar_errores=True)
        else:
            self._detener_comparticion_red()

    def _iniciar_comparticion_red(self, mostrar_errores: bool = False):
        secret = self._clave_red()
        if not secret:
            if mostrar_errores:
                QMessageBox.warning(
                    self,
                    "Impresión en red",
                    "Configura una clave compartida antes de compartir impresoras.",
                )
            if hasattr(self, "chk_compartir_red"):
                self.chk_compartir_red.blockSignals(True)
                self.chk_compartir_red.setChecked(False)
                self.chk_compartir_red.blockSignals(False)
            self._actualizar_estado_red(compartiendo=False)
            self._guardar_cfg()
            return
        red = self.cfg.get("red_impresion", {}) or {}
        port = int(red.get("puerto") or DEFAULT_PORT)
        try:
            pc_name, port = self._net_manager.start(secret=secret, port=port)
            self._actualizar_estado_red(compartiendo=True, pc_name=pc_name, port=port)
        except Exception as exc:
            if mostrar_errores:
                QMessageBox.critical(self, "Impresión en red", str(exc))
            if hasattr(self, "chk_compartir_red"):
                self.chk_compartir_red.blockSignals(True)
                self.chk_compartir_red.setChecked(False)
                self.chk_compartir_red.blockSignals(False)
            self._actualizar_estado_red(compartiendo=False)
            self._guardar_cfg()

    def _detener_comparticion_red(self):
        try:
            self._net_manager.stop()
        except Exception:
            pass
        self._actualizar_estado_red(compartiendo=False)

    def _actualizar_estado_red(self, compartiendo: bool, pc_name: str = "", port: int = DEFAULT_PORT):
        lbl = getattr(self, "lbl_estado_red", None)
        if lbl is None:
            return
        if compartiendo:
            lbl.setText(f"Red: compartiendo como '{pc_name}' (puerto {port}).")
            lbl.setStyleSheet("color:#1E8035; font-size:11px;")
        else:
            lbl.setText("Red: no compartiendo")
            lbl.setStyleSheet("color:#888; font-size:11px;")

    def _botones_frame(self):
        frm = QFrame()
        hl = QHBoxLayout(frm)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(8)

        self.lbl_count = QLabel("")
        self.lbl_count.setStyleSheet("color:#888; font-size:11px;")

        btn_pdf = QPushButton("Guardar PDF")
        btn_pdf.setObjectName("primary")
        btn_pdf.clicked.connect(self._accion_pdf)

        btn_print = QPushButton("Imprimir")
        btn_print.setObjectName("primary")
        btn_print.setStyleSheet(
            "QPushButton { background:#28A745; color:#fff; border:none; "
            "border-radius:6px; font-size:13px; font-weight:700; padding:9px 20px; }"
            "QPushButton:hover { background:#1E8035; }"
        )
        btn_print.clicked.connect(self._accion_imprimir)

        btn_limpiar = QPushButton("Limpiar")
        btn_limpiar.setObjectName("danger")
        btn_limpiar.clicked.connect(self._limpiar)

        hl.addWidget(btn_pdf)
        hl.addWidget(btn_print)
        hl.addWidget(btn_limpiar)
        hl.addStretch()
        hl.addWidget(self.lbl_count)
        return frm

    def _preview_group(self):
        grp = QGroupBox("Vista previa")
        vl = QVBoxLayout(grp)
        vl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        lbl = QLabel("Primera etiqueta de la lista:")
        lbl.setStyleSheet("color:#888; font-size:11px;")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vl.addWidget(lbl)

        self.preview_widget = EtiquetaPreview()
        vl.addWidget(self.preview_widget, 0, Qt.AlignmentFlag.AlignHCenter)

        self.lbl_recepcion_preview = QLabel("")
        self.lbl_recepcion_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_recepcion_preview.setWordWrap(True)
        self.lbl_recepcion_preview.setStyleSheet(
            "color:#0D47A1; font-size:22px; font-weight:800; "
            "background:transparent; margin-top:6px;"
        )
        self.lbl_recepcion_preview.hide()
        vl.addWidget(self.lbl_recepcion_preview)

        self.lbl_preview_txt = QLabel("")
        self.lbl_preview_txt.setWordWrap(True)
        self.lbl_preview_txt.setStyleSheet(
            "background:#F0F4FF; border:1px solid #C8D8F8; border-radius:5px; "
            "padding:6px; font-size:11px; color:#333;"
        )
        self.lbl_preview_txt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vl.addWidget(self.lbl_preview_txt)
        vl.addStretch()
        return grp

    # ── Lógica ────────────────────────────────────────────────────────────────
    def _on_modo(self):
        self._actualizar_panel_activo()

        if self.rb_odoo.isChecked():
            self._actualizar_estado_odoo()

        self._actualizar_preview()

    def _sync_odoo_attr_checks(self):
        """Asegura el estado por defecto de atributos para Odoo > Productos.

        Solo Producto y Código inician marcados; Ubicación y Precio inician
        desmarcados (pero el usuario puede habilitarlos).
        """
        defaults = {"desc": True, "cod": True, "ubicacion": False, "precio": False}
        for cb, key in getattr(self, "_odoo_attr_checks", []):
            if cb is None:
                continue
            cb.blockSignals(True)
            cb.setChecked(bool(defaults.get(key, False)))
            cb.blockSignals(False)

    def _on_odoo_attr_changed(self, _state=None):
        """Actualiza la vista previa cuando cambian atributos de Odoo > Productos."""
        self._actualizar_preview()

    def _get_flags(self) -> dict[str, bool]:
        # En Odoo > Productos los atributos se controlan con sus propios checkboxes.
        if (
            hasattr(self, "rb_odoo")
            and self.rb_odoo.isChecked()
            and getattr(self, "_odoo_modo", "ordenes") == "productos"
            and hasattr(self, "chk_odoo_desc")
        ):
            return {
                "desc": self.chk_odoo_desc.isChecked(),
                "cod": self.chk_odoo_cod.isChecked(),
                "precio": self.chk_odoo_precio.isChecked(),
                "ubicacion": self.chk_odoo_ubic.isChecked(),
            }
        return {
            "desc": self.chk_desc.isChecked(),
            "cod": self.chk_cod.isChecked(),
            "precio": self.chk_precio.isChecked(),
            "ubicacion": self.chk_ubicacion.isChecked(),
        }

    def _get_etiquetas(self) -> list[Etiqueta]:
        if self.rb_manual.isChecked():
            resultado: list[Etiqueta] = []
            for row in range(self.table_manual.rowCount()):
                item_desc = self.table_manual.item(row, 0)
                item_cod = self.table_manual.item(row, 1)
                item_precio = self.table_manual.item(row, 2)
                descripcion = item_desc.text() if item_desc else ""
                codigo = item_cod.text() if item_cod else ""
                precio = item_precio.text() if item_precio else ""
                if descripcion or codigo or precio:
                    resultado.append(
                        Etiqueta(
                            descripcion=descripcion,
                            codigo=codigo,
                            precio=precio,
                        )
                    )
            return resultado
        if self.rb_serie.isChecked():
            return self._calcular_serie()
        if self.rb_odoo.isChecked():
            return self._etiquetas_odoo()

        resultado = []
        for etiqueta in self.excel_data:
            resultado.extend(etiqueta.expandir())
        return resultado

    def _calcular_serie(self) -> list[Etiqueta]:
        return serie_desde_parametros(
            {key: campo.text() for key, campo in self._serie_vars.items()}
        )

    def _cargar_excel(self):
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar archivo Excel", "", "Excel (*.xlsx *.xls)"
        )
        if not ruta:
            return

        try:
            self.status_bar.showMessage("Leyendo cabeceras de Excel...")
            QApplication.processEvents()

            self.excel_wb = excel_service.cargar_libro(ruta)
            self.excel_ws = self.excel_wb.active
            self.excel_headers = excel_service.leer_cabeceras(self.excel_ws)

            combos = (
                self.cb_col_desc,
                self.cb_col_cod,
                self.cb_col_precio,
                self.cb_col_cantidad,
            )
            for combo in combos:
                combo.blockSignals(True)

            for combo in combos:
                combo.clear()
                combo.addItem("-- Ninguna --")
                combo.addItems(self.excel_headers)

            deteccion = excel_service.autodetectar_columnas(self.excel_headers)
            for clave, combo in zip(
                ("descripcion", "codigo", "precio", "cantidad"), combos
            ):
                indice = deteccion.get(clave)
                if indice is not None:
                    combo.setCurrentIndex(indice + 1)

            for combo in combos:
                combo.blockSignals(False)

            self.excel_path = ruta
            self.lbl_excel_path.setText(os.path.basename(ruta))
            self.frm_mapping.setEnabled(True)

            self._procesar_datos_excel()

        except Exception as ex:
            QMessageBox.critical(
                self, "Error Excel", f"No se pudo leer el archivo:\n{str(ex)}"
            )
            self.status_bar.showMessage("Error al leer Excel")

    def _procesar_datos_excel(self):
        if not hasattr(self, "excel_ws") or not self.excel_ws:
            return

        indice_desc = self.cb_col_desc.currentIndex() - 1
        indice_cod = self.cb_col_cod.currentIndex() - 1
        indice_precio = self.cb_col_precio.currentIndex() - 1
        indice_cant = self.cb_col_cantidad.currentIndex() - 1

        self.excel_data = excel_service.extraer_etiquetas(
            self.excel_ws,
            idx_desc=indice_desc,
            idx_cod=indice_cod,
            idx_precio=indice_precio,
            idx_cant=indice_cant,
        )

        total = sum(etiqueta.cantidad for etiqueta in self.excel_data)
        self.status_bar.showMessage(
            f"Excel cargado: {len(self.excel_data)} filas, {total} etiquetas"
        )
        self._actualizar_preview()

    # ── Odoo ──────────────────────────────────────────────────────────────────
    def _odoo_password(self) -> str:
        if self._odoo_pwd_sesion:
            return self._odoo_pwd_sesion
        cifrada = self.odoo_cfg.get("password_cifrada", "")
        return desproteger(cifrada) if cifrada else ""

    def _odoo_config_para_conectar(self):
        """Devuelve un dict para ``OdooConfig`` o ``None`` si falta algo."""
        password = self._odoo_password()
        url = str(self.odoo_cfg.get("url", "")).strip()
        db = str(self.odoo_cfg.get("db", "")).strip()
        usuario = str(self.odoo_cfg.get("usuario", "")).strip()
        if not (url and db and usuario and password):
            return None
        return {"url": url, "db": db, "usuario": usuario, "password": password}

    def _actualizar_estado_odoo(self):
        if not hasattr(self, "lbl_odoo_estado"):
            return
        url = str(self.odoo_cfg.get("url", "")).strip()
        db = str(self.odoo_cfg.get("db", "")).strip()
        usuario = str(self.odoo_cfg.get("usuario", "")).strip()
        tiene_pwd = bool(self._odoo_password())
        if not url:
            self.lbl_odoo_estado.setText(
                "Odoo no configurado. Usa «⚙ Configurar» en la barra superior."
            )
            return
        estado_pwd = "contraseña guardada" if tiene_pwd else "sin contraseña"
        self.lbl_odoo_estado.setText(
            f"{usuario or 'sin usuario'} · {db or 'sin BD'} · {url}  ({estado_pwd})"
        )

    def _on_odoo_modo(self):
        self._odoo_modo = "productos" if getattr(self, "rb_odoo_productos", None) and self.rb_odoo_productos.isChecked() else "ordenes"
        if hasattr(self, "panel_odoo_ordenes"):
            self.panel_odoo_ordenes.setVisible(self._odoo_modo == "ordenes")
        if hasattr(self, "panel_odoo_productos"):
            self.panel_odoo_productos.setVisible(self._odoo_modo == "productos")
        if hasattr(self, "panel_odoo_attrs"):
            self.panel_odoo_attrs.setVisible(self._odoo_modo == "productos")
        self._actualizar_preview()


    def _configurar_odoo(self):
        dialogo = OdooConfigDialog(
            self.odoo_cfg, password=self._odoo_password(), parent=self
        )
        if not dialogo.exec():
            return
        datos = dialogo.datos()
        self._odoo_pwd_sesion = datos.pop("password", "")
        self.odoo_cfg = {
            "url": datos["url"],
            "db": datos["db"],
            "usuario": datos["usuario"],
            "guardar_password": datos["guardar_password"],
            "password_cifrada": self.odoo_cfg.get("password_cifrada", ""),
        }
        self._actualizar_estado_odoo()
        self._guardar_cfg()
        self.status_bar.showMessage("Configuración de Odoo guardada.")

    def _iniciar_worker_odoo(self, worker, al_listo, al_fallo):
        if self._odoo_thread is not None:
            self._odoo_thread.quit()
            self._odoo_thread.wait(2000)

        self._odoo_loading = True
        self._actualizar_botones_odoo()
        self._odoo_thread = QThread(self)
        self._odoo_worker = worker
        worker.moveToThread(self._odoo_thread)
        self._odoo_thread.started.connect(worker.run)
        self._odoo_thread.finished.connect(self._odoo_thread.deleteLater)
        worker.listo.connect(al_listo)
        worker.fallo.connect(al_fallo)
        self._odoo_thread.start()

    def _finalizar_odoo(self):
        self._odoo_loading = False
        if self._odoo_thread is not None:
            self._odoo_thread.quit()
            self._odoo_thread.wait(2000)
            self._odoo_thread = None
            self._odoo_worker = None
        self._actualizar_botones_odoo()

    def _actualizar_botones_odoo(self):
        for nombre in ("btn_odoo_buscar", "btn_odoo_buscar_producto"):
            boton = getattr(self, nombre, None)
            if boton is not None:
                boton.setEnabled(not self._odoo_loading)
        for nombre in ("ed_odoo_busqueda", "ed_odoo_busqueda_producto"):
            widget = getattr(self, nombre, None)
            if widget is not None:
                widget.setEnabled(not self._odoo_loading)

    def _mostrar_carga(self, titulo: str, detalle: str = "") -> None:
        """Muestra el icono con la carga circular sobre la ventana."""
        if self._carga is None:
            self._carga = SplashScreen(self)
        self._carga.set_mensaje(titulo, detalle)
        self._carga.mostrar()

    def _ocultar_carga(self) -> None:
        if self._carga is not None:
            self._carga.finish()

    def _cargar_recepciones(self):
        if self._odoo_loading:
            return
        busqueda = (
            self.ed_odoo_busqueda.text().strip()
            if hasattr(self, "ed_odoo_busqueda")
            else ""
        )
        if not busqueda:
            self._odoo_recepciones = []
            self._seleccionar_recepcion(None)
            self.status_bar.showMessage(
                "Escribe el número de factura del proveedor y pulsa Buscar."
            )
            return
        config = self._odoo_config_para_conectar()
        if config is None:
            QMessageBox.information(
                self,
                "Odoo",
                "Configura primero la URL, la base de datos, el usuario y la contraseña.",
            )
            self._configurar_odoo()
            return
        self.status_bar.showMessage(
            f"Buscando recepciones con «{busqueda}» en Odoo…"
        )
        self._mostrar_carga(
            "Buscando factura…",
            f"Consultando «{busqueda}» en Odoo…",
        )
        self._odoo_loading = True
        self._actualizar_botones_odoo()
        worker = OdooRecepcionesWorker(config, busqueda)
        self._iniciar_worker_odoo(
            worker, self._on_recepciones_ok, self._on_odoo_error
        )

    def _on_recepciones_ok(self, recepciones):
        self._odoo_recepciones = list(recepciones)
        self._finalizar_odoo()
        busqueda = (
            self.ed_odoo_busqueda.text().strip()
            if hasattr(self, "ed_odoo_busqueda")
            else ""
        )
        if not self._odoo_recepciones:
            self._seleccionar_recepcion(None)
            filtro = f" para «{busqueda}»" if busqueda else ""
            self.status_bar.showMessage(
                f"Odoo: sin recepciones{filtro}."
            )
            return
        self._seleccionar_recepcion(self._odoo_recepciones[0])
        filtro = f" para «{busqueda}»" if busqueda else ""
        total = len(self._odoo_recepciones)
        if total > 1:
            self.status_bar.showMessage(
                f"Odoo: {total} recepciones{filtro}; "
                f"mostrando {self._odoo_recepciones[0].nombre}."
            )
        else:
            self.status_bar.showMessage(
                f"Odoo: recepción {self._odoo_recepciones[0].nombre}{filtro}."
            )

    def _seleccionar_recepcion(self, recepcion: Recepcion | None):
        """Carga automáticamente las líneas de la recepción encontrada."""
        self._recepcion_actual = recepcion
        self._odoo_lineas = []
        self.tabla_odoo.setRowCount(0)
        self._actualizar_resumen_odoo()
        self._actualizar_preview()
        if recepcion is None:
            self._ocultar_carga()
            return

        config = self._odoo_config_para_conectar()
        if config is None:
            self._ocultar_carga()
            return
        self.status_bar.showMessage(
            f"Cargando líneas de la recepción {recepcion.nombre}…"
        )
        detalle = recepcion.nombre
        if recepcion.proveedor:
            detalle += f" · {recepcion.proveedor}"
        self._mostrar_carga("Cargando recepción…", detalle)
        self._odoo_loading = True
        self._actualizar_botones_odoo()
        worker = OdooLineasWorker(config, int(recepcion.id))
        self._iniciar_worker_odoo(
            worker, self._on_lineas_ok, self._on_odoo_error
        )

    def _on_lineas_ok(self, picking_id, lineas):
        self._finalizar_odoo()
        if (
            self._recepcion_actual is not None
            and int(picking_id) != self._recepcion_actual.id
        ):
            return
        self._ocultar_carga()
        self._odoo_lineas = list(lineas)
        self._poblar_tabla_odoo()
        nombre = (
            self._recepcion_actual.nombre if self._recepcion_actual else "—"
        )
        self.status_bar.showMessage(
            f"Recepción {nombre}: {len(self._odoo_lineas)} líneas de producto."
        )

    def _on_odoo_error(self, mensaje):
        self._finalizar_odoo()
        self._ocultar_carga()
        self.status_bar.showMessage("Error al conectar con Odoo.")
        QMessageBox.critical(
            self, "Odoo", f"No se pudo obtener la información:\n{mensaje}"
        )

    def _poblar_tabla_odoo(self):
        self._odoo_actualizando = True
        try:
            self.tabla_odoo.setRowCount(0)
            for fila, linea in enumerate(self._odoo_lineas):
                self.tabla_odoo.insertRow(fila)

                check = QTableWidgetItem()
                check.setFlags(
                    Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled
                )
                check.setCheckState(
                    Qt.CheckState.Checked
                    if linea.etiquetas > 0
                    else Qt.CheckState.Unchecked
                )
                self.tabla_odoo.setItem(fila, 0, check)

                self.tabla_odoo.setItem(
                    fila, 1, QTableWidgetItem(linea.producto)
                )
                self.tabla_odoo.setItem(fila, 2, QTableWidgetItem(linea.codigo))
                self.tabla_odoo.setItem(
                    fila, 3, QTableWidgetItem(linea.ubicacion)
                )
                self.tabla_odoo.setItem(
                    fila, 4, QTableWidgetItem(linea.cantidad_texto)
                )

                spin = QSpinBox()
                spin.setRange(0, 9999)
                spin.setValue(max(0, linea.etiquetas))
                spin.valueChanged.connect(
                    lambda valor, i=fila: self._on_etiquetas_odoo(i, valor)
                )
                self.tabla_odoo.setCellWidget(fila, 5, spin)
        finally:
            self._odoo_actualizando = False

        self._actualizar_resumen_odoo()
        self._actualizar_preview()

    def _on_etiquetas_odoo(self, fila, valor):
        if 0 <= fila < len(self._odoo_lineas):
            self._odoo_lineas[fila].etiquetas = int(valor)
            check = self.tabla_odoo.item(fila, 0)
            if check is not None:
                self._odoo_actualizando = True
                try:
                    check.setCheckState(
                        Qt.CheckState.Checked
                        if valor > 0
                        else Qt.CheckState.Unchecked
                    )
                finally:
                    self._odoo_actualizando = False
            self._actualizar_resumen_odoo()
            self._actualizar_preview()

    def _on_item_odoo_cambiado(self, item):
        """Sincroniza la casilla de verificación con el contador de etiquetas."""
        if self._odoo_actualizando or item.column() != 0:
            return
        fila = item.row()
        if not (0 <= fila < len(self._odoo_lineas)):
            return
        marcar = item.checkState() == Qt.CheckState.Checked
        spin = self.tabla_odoo.cellWidget(fila, 5)
        if isinstance(spin, QSpinBox):
            if marcar and spin.value() <= 0:
                spin.setValue(
                    max(0, int(self._odoo_lineas[fila].cantidad_recibida))
                )
            elif not marcar:
                spin.setValue(0)

    def _marcar_todo_odoo(self, marcar: bool):
        self._odoo_actualizando = True
        try:
            for fila, linea in enumerate(self._odoo_lineas):
                valor = max(0, int(linea.cantidad_recibida)) if marcar else 0
                linea.etiquetas = valor
                spin = self.tabla_odoo.cellWidget(fila, 5)
                if isinstance(spin, QSpinBox):
                    spin.blockSignals(True)
                    spin.setValue(valor)
                    spin.blockSignals(False)
                check = self.tabla_odoo.item(fila, 0)
                if check is not None:
                    check.setCheckState(
                        Qt.CheckState.Checked
                        if valor > 0
                        else Qt.CheckState.Unchecked
                    )
        finally:
            self._odoo_actualizando = False
        self._actualizar_resumen_odoo()
        self._actualizar_preview()

    def _actualizar_resumen_odoo(self):
        if not hasattr(self, "lbl_odoo_resumen"):
            return
        total = sum(max(0, int(l.etiquetas)) for l in self._odoo_lineas)
        lineas = sum(1 for l in self._odoo_lineas if l.etiquetas > 0)
        self.lbl_odoo_resumen.setText(
            f"{lineas} línea{'s' if lineas != 1 else ''} · {total} etiqueta{'s' if total != 1 else ''}"
        )

    # ── Odoo: productos ────────────────────────────────────────────────────────
    def _cargar_productos_odoo(self):
        if self._odoo_loading:
            return
        busqueda = (
            self.ed_odoo_busqueda_producto.text().strip()
            if hasattr(self, "ed_odoo_busqueda_producto")
            else ""
        )
        if not busqueda:
            self._odoo_productos = []
            self._poblar_tabla_productos_odoo()
            self.status_bar.showMessage("Escribe el nombre o código del producto y pulsa Buscar.")
            return
        config = self._odoo_config_para_conectar()
        if config is None:
            QMessageBox.information(
                self,
                "Odoo",
                "Configura primero la URL, la base de datos, el usuario y la contraseña.",
            )
            self._configurar_odoo()
            return
        self.status_bar.showMessage(f"Buscando productos con «{busqueda}» en Odoo…")
        self._mostrar_carga("Buscando productos…", f"Consultando «{busqueda}» en Odoo…")
        self._odoo_loading = True
        self._actualizar_botones_odoo()
        worker = OdooProductosWorker(config, busqueda)
        self._iniciar_worker_odoo(worker, self._on_productos_ok, self._on_odoo_error)

    def _on_productos_ok(self, productos):
        self._finalizar_odoo()
        self._ocultar_carga()
        self._odoo_productos = list(productos)
        self._poblar_tabla_productos_odoo()
        busqueda = (
            self.ed_odoo_busqueda_producto.text().strip()
            if hasattr(self, "ed_odoo_busqueda_producto")
            else ""
        )
        if not self._odoo_productos:
            self.status_bar.showMessage(f"Odoo: sin productos para «{busqueda}».")
        else:
            n = len(self._odoo_productos)
            suf = "s" if n != 1 else ""
            self.status_bar.showMessage(f"Odoo: {n} producto{suf} para «{busqueda}».")

    def _poblar_tabla_productos_odoo(self):
        self._odoo_actualizando = True
        try:
            self.tabla_odoo_productos.setRowCount(0)
            for fila, producto in enumerate(self._odoo_productos):
                self.tabla_odoo_productos.insertRow(fila)

                item_nombre = QTableWidgetItem(producto.nombre)
                item_nombre.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                item_nombre.setCheckState(
                    Qt.CheckState.Checked if producto.seleccionado else Qt.CheckState.Unchecked
                )
                self.tabla_odoo_productos.setItem(fila, 0, item_nombre)

                self.tabla_odoo_productos.setItem(fila, 1, QTableWidgetItem(producto.codigo))
                self.tabla_odoo_productos.setItem(fila, 2, QTableWidgetItem(producto.ubicacion))

                spin = QSpinBox()
                spin.setRange(0, 9999)
                spin.setValue(max(0, int(producto.etiquetas)))
                spin.valueChanged.connect(
                    lambda valor, i=fila: self._on_etiquetas_producto_odoo(i, valor)
                )
                self.tabla_odoo_productos.setCellWidget(fila, 3, spin)
        finally:
            self._odoo_actualizando = False
        self._actualizar_resumen_productos_odoo()
        self._actualizar_preview()

    def _on_etiquetas_producto_odoo(self, fila, valor):
        if not (0 <= fila < len(self._odoo_productos)):
            return
        self._odoo_productos[fila].etiquetas = int(valor)
        if int(valor) > 0:
            self._odoo_productos[fila].seleccionado = True
        item = self.tabla_odoo_productos.item(fila, 0)
        if item is not None:
            self._odoo_actualizando = True
            try:
                item.setCheckState(
                    Qt.CheckState.Checked if self._odoo_productos[fila].seleccionado else Qt.CheckState.Unchecked
                )
            finally:
                self._odoo_actualizando = False
        self._actualizar_resumen_productos_odoo()
        self._actualizar_preview()

    def _on_item_producto_odoo_cambiado(self, item):
        if self._odoo_actualizando or item.column() != 0:
            return
        fila = item.row()
        if not (0 <= fila < len(self._odoo_productos)):
            return
        marcar = item.checkState() == Qt.CheckState.Checked
        self._odoo_productos[fila].seleccionado = marcar
        spin = self.tabla_odoo_productos.cellWidget(fila, 3)
        if isinstance(spin, QSpinBox):
            self._odoo_actualizando = True
            try:
                if marcar and spin.value() <= 0:
                    spin.setValue(1)
                    self._odoo_productos[fila].etiquetas = 1
            finally:
                self._odoo_actualizando = False
        self._actualizar_resumen_productos_odoo()
        self._actualizar_preview()

    def _marcar_todo_productos_odoo(self, marcar: bool):
        self._odoo_actualizando = True
        try:
            for fila, producto in enumerate(self._odoo_productos):
                producto.seleccionado = marcar
                if marcar and producto.etiquetas <= 0:
                    producto.etiquetas = 1
                spin = self.tabla_odoo_productos.cellWidget(fila, 3)
                if isinstance(spin, QSpinBox):
                    spin.blockSignals(True)
                    spin.setValue(max(0, int(producto.etiquetas)))
                    spin.blockSignals(False)
                item = self.tabla_odoo_productos.item(fila, 0)
                if item is not None:
                    item.setCheckState(
                        Qt.CheckState.Checked if marcar else Qt.CheckState.Unchecked
                    )
        finally:
            self._odoo_actualizando = False
        self._actualizar_resumen_productos_odoo()
        self._actualizar_preview()

    def _actualizar_resumen_productos_odoo(self):
        if not hasattr(self, "lbl_odoo_productos_resumen"):
            return
        seleccionados = [p for p in self._odoo_productos if p.seleccionado and p.etiquetas > 0]
        total = sum(max(0, int(p.etiquetas)) for p in seleccionados)
        lineas = len(seleccionados)
        self.lbl_odoo_productos_resumen.setText(
            f"{lineas} producto{'s' if lineas != 1 else ''} · {total} etiqueta{'s' if total != 1 else ''}"
        )

    def _etiquetas_odoo(self) -> list[Etiqueta]:
        if self._odoo_modo == "productos":
            return self._etiquetas_productos_odoo()
        resultado: list[Etiqueta] = []
        for linea in self._odoo_lineas:
            if linea.etiquetas <= 0:
                continue
            resultado.extend(linea.a_etiqueta().expandir())
        return resultado

    def _etiquetas_productos_odoo(self) -> list[Etiqueta]:
        resultado: list[Etiqueta] = []
        for producto in self._odoo_productos:
            if not producto.seleccionado or producto.etiquetas <= 0:
                continue
            resultado.extend(producto.a_etiqueta().expandir())
        return resultado

    def _actualizar_preview(self):
        self._actualizar_etiqueta_recepcion()
        etiquetas = self._get_etiquetas()
        n = len(etiquetas)
        copias = self.sb_copias.value() if hasattr(self, "sb_copias") else 1
        fuente = self.cb_fuente.currentText() if hasattr(self, "cb_fuente") else "Arial"
        tam1 = self.sb_tam1.value() if hasattr(self, "sb_tam1") else 9
        tam2 = self.sb_tam2.value() if hasattr(self, "sb_tam2") else 18
        flags = self._get_flags()

        if n == 0:
            self.preview_widget.set_data(None, flags, fuente, tam1, tam2)
            self.lbl_preview_txt.setText("Sin etiquetas")
            self.lbl_count.setText("")
            return

        self.preview_widget.set_data(etiquetas[0], flags, fuente, tam1, tam2)

        if self.rb_odoo.isChecked():
            muestra = " | ".join(
                [
                    f"{e.codigo}" + (f" → {e.ubicacion}" if e.ubicacion else "")
                    for e in etiquetas[:4]
                ]
            )
        else:
            muestra = " | ".join(
                [f"{e.codigo} ({e.precio})" for e in etiquetas[:4]]
            )
        if n > 4:
            muestra += f"  … +{n - 4} más"
        self.lbl_preview_txt.setText(muestra)

        total = n * copias
        self.lbl_count.setText(
            f"{n} etiqueta{'s' if n != 1 else ''}  ×  {copias} copia{'s' if copias != 1 else ''}  =  {total} páginas"
        )

    def _actualizar_etiqueta_recepcion(self):
        """Muestra el número de recepción bajo la vista previa (solo Odoo/órdenes)."""
        if not hasattr(self, "lbl_recepcion_preview"):
            return
        recepcion = self._recepcion_actual
        en_ordenes = getattr(self, "_odoo_modo", "ordenes") == "ordenes"
        if self.rb_odoo.isChecked() and en_ordenes and recepcion is not None:
            self.lbl_recepcion_preview.setText(recepcion.nombre)
            self.lbl_recepcion_preview.show()
        else:
            self.lbl_recepcion_preview.clear()
            self.lbl_recepcion_preview.hide()

    def _limpiar(self):
        self._ocultar_carga()
        if self.rb_manual.isChecked():
            self.table_manual.setRowCount(0)
            self.table_manual.insertRow(0)
        elif self.rb_excel.isChecked():
            self.excel_data = []
            self.excel_path = ""
            self.lbl_excel_path.setText("Ningún archivo seleccionado")
        elif self.rb_odoo.isChecked():
            self._odoo_recepciones = []
            self._recepcion_actual = None
            self._odoo_lineas = []
            self._odoo_productos = []
            self.tabla_odoo.setRowCount(0)
            if hasattr(self, "tabla_odoo_productos"):
                self.tabla_odoo_productos.setRowCount(0)
            self._actualizar_resumen_odoo()
            self._actualizar_resumen_productos_odoo()
        self._actualizar_preview()

    def _datos_validos(self) -> list[Etiqueta] | None:
        etiquetas = self._get_etiquetas()
        if not etiquetas:
            QMessageBox.warning(self, "Sin datos", "No hay etiquetas para generar.")
            return None
        flags = self._get_flags()
        if not any(flags.values()):
            QMessageBox.warning(
                self,
                "Sin contenido",
                "Seleccione al menos un elemento para imprimir "
                "(Descripción, Código, Precio o Ubicación).",
            )
            return None
        return etiquetas

    def _accion_pdf(self):
        etiquetas = self._datos_validos()
        if etiquetas is None:
            return
        ruta, _ = QFileDialog.getSaveFileName(
            self, "Guardar PDF", "etiquetas_ubicacion.pdf", "PDF (*.pdf)"
        )
        if not ruta:
            return
        self._generar_y_guardar(etiquetas, ruta, abrir=self.chk_abrir.isChecked())

    def _accion_imprimir(self):
        etiquetas = self._datos_validos()
        if etiquetas is None:
            return
        fd, tmp = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        ok = self._generar_y_guardar(etiquetas, tmp, abrir=False, silencioso=True)
        if not ok:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass
            return
        try:
            combo = getattr(self, "cb_impresora", None)
            impresora_sel = (combo.currentData() or "") if combo else ""
            impresora_sel = str(impresora_sel).strip()
            total = len(etiquetas) * self.sb_copias.value()

            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                QApplication.processEvents()
                if is_remote_printer(impresora_sel):
                    secret = self._clave_red()
                    if not secret:
                        raise NetworkPrintError(
                            "Configura la clave compartida para imprimir en una impresora de red."
                        )
                    # El PDF ya incluye las copias; enviamos copies=1 para no duplicar.
                    send_remote_print(impresora_sel, secret, tmp, copies=1)
                    info = decode_remote_printer(impresora_sel)
                    nombre_imp = format_remote_label(
                        str(info["printer"]), str(info.get("pc_name") or ""), str(info["host"])
                    )
                    self.status_bar.showMessage(
                        f"Enviado a impresora remota [{nombre_imp}]: {total} páginas"
                    )
                    QMessageBox.information(
                        self,
                        "Impresión enviada",
                        f"Etiqueta enviada correctamente a:\n{nombre_imp}\n\nPáginas: {total}",
                    )
                else:
                    imprimir_pdf_windows(tmp, impresora=impresora_sel)
                    nombre_imp = impresora_sel or get_default_printer() or "predeterminada"
                    self.status_bar.showMessage(
                        f"Enviado a impresora [{nombre_imp}]: {total} páginas"
                    )
                    QMessageBox.information(
                        self,
                        "Impresión enviada",
                        f"Etiqueta enviada correctamente a:\n{nombre_imp}\n\nPáginas: {total}",
                    )
            finally:
                QApplication.restoreOverrideCursor()
        except NetworkPrintError as ex:
            QMessageBox.critical(self, "Error de impresión en red", str(ex))
            self.status_bar.showMessage("Error de impresión en red.")
        except Exception as ex:
            QMessageBox.critical(self, "Error de impresión", str(ex))
            self.status_bar.showMessage("Error de impresión.")
        finally:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass

    def _generar_y_guardar(
        self, etiquetas, ruta, abrir=False, silencioso=False
    ) -> bool:
        copias = self.sb_copias.value()
        fuente = self.cb_fuente.currentText()
        tam1 = self.sb_tam1.value()
        tam2 = self.sb_tam2.value()
        flags = self._get_flags()
        total = len(etiquetas) * copias

        try:
            self.status_bar.showMessage(f"Generando {total} páginas…")
            QApplication.processEvents()
            generar_pdf(
                etiquetas,
                ruta,
                copies=copias,
                fuente=fuente,
                tam1=tam1,
                tam2=tam2,
                flags=flags,
            )
            self._guardar_cfg()
            self.status_bar.showMessage(
                f"✔  PDF guardado: {os.path.basename(ruta)}  ({total} páginas)"
            )
            if not silencioso:
                QMessageBox.information(
                    self,
                    "PDF generado",
                    f"Etiquetas: {len(etiquetas)}\n"
                    f"Copias c/u: {copias}\n"
                    f"Total páginas: {total}\n\n{ruta}",
                )
            if abrir:
                abrir_pdf(ruta)
            return True
        except Exception as ex:
            self.status_bar.showMessage("Error al generar el PDF.")
            QMessageBox.critical(self, "Error", str(ex))
            return False

    # ── Configuración ─────────────────────────────────────────────────────────
    def _cargar_cfg_ui(self):
        cfg = self.cfg
        if cfg.get("modo") == "serie":
            self.rb_serie.setChecked(True)
        elif cfg.get("modo") == "excel":
            self.rb_excel.setChecked(True)
        elif cfg.get("modo") == "odoo":
            self.rb_odoo.setChecked(True)
        else:
            self.rb_manual.setChecked(True)

        self._on_modo()

        idx = self.cb_fuente.findText(cfg.get("fuente", "Helvetica"))
        if idx >= 0:
            self.cb_fuente.setCurrentIndex(idx)

        self.sb_tam1.setValue(cfg.get("tam_linea1", 9))
        self.sb_tam2.setValue(cfg.get("tam_linea2", 18))
        self.sb_copias.setValue(cfg.get("copias", 1))
        self.chk_abrir.setChecked(cfg.get("abrir_pdf", True))
        self.chk_update.setChecked(cfg.get("auto_update", True))

        self.chk_desc.setChecked(cfg.get("mostrar_desc", True))
        self.chk_cod.setChecked(cfg.get("mostrar_cod", True))
        self.chk_precio.setChecked(cfg.get("mostrar_precio", True))
        self.chk_ubicacion.setChecked(cfg.get("mostrar_ubicacion", True))
        self._sync_odoo_attr_checks()

        self.odoo_cfg = dict(cfg.get("odoo", {}))
        self._actualizar_estado_odoo()

        for key, campo in self._serie_vars.items():
            campo.setText(cfg.get("serie", {}).get(key, self.cfg["serie"][key]))

        # Restaurar impresora guardada
        impresora_guardada = cfg.get("impresora", "")
        if impresora_guardada and hasattr(self, "cb_impresora"):
            idx_imp = self.cb_impresora.findData(impresora_guardada)
            if idx_imp >= 0:
                self.cb_impresora.setCurrentIndex(idx_imp)
            elif is_remote_printer(impresora_guardada):
                # Mantener selección remota aunque no se detecte ahora.
                try:
                    info = decode_remote_printer(impresora_guardada)
                    label = format_remote_label(
                        str(info["printer"]), str(info.get("pc_name") or ""), str(info["host"])
                    ) + " [no detectada]"
                    self.cb_impresora.addItem(label, impresora_guardada)
                    self.cb_impresora.setCurrentIndex(self.cb_impresora.count() - 1)
                except Exception:
                    pass

        # Red de impresión
        red = cfg.get("red_impresion", {}) or {}
        if hasattr(self, "ed_clave_red"):
            clave = desproteger(str(red.get("clave_cifrada") or ""))
            self.ed_clave_red.setText(clave)
        if hasattr(self, "chk_compartir_red"):
            self.chk_compartir_red.blockSignals(True)
            self.chk_compartir_red.setChecked(bool(red.get("compartir", False)))
            self.chk_compartir_red.blockSignals(False)
        if bool(red.get("compartir", False)):
            self._iniciar_comparticion_red(mostrar_errores=False)
        else:
            self._actualizar_estado_red(compartiendo=False)

        # Restaurar secciones visibles sin disparar los manejadores.
        for accion, clave in (
            (self.act_preview, "mostrar_vista_previa"),
            (self.act_opciones, "mostrar_opciones"),
        ):
            accion.blockSignals(True)
            accion.setChecked(bool(cfg.get(clave, True)))
            accion.blockSignals(False)
        self._aplicar_visibilidad()

    def _guardar_cfg(self):
        modo = "manual"
        if self.rb_serie.isChecked():
            modo = "serie"
        elif self.rb_excel.isChecked():
            modo = "excel"
        elif self.rb_odoo.isChecked():
            modo = "odoo"

        # Guardar impresora seleccionada (vacío si es predeterminada del sistema)
        combo = getattr(self, "cb_impresora", None)
        impresora_sel = (combo.currentData() or "") if combo else ""
        impresora_sel = str(impresora_sel).strip()

        odoo_guardar = dict(self.odoo_cfg)
        password = self._odoo_pwd_sesion
        if odoo_guardar.get("guardar_password") and password:
            odoo_guardar["password_cifrada"] = proteger(password)
        elif not odoo_guardar.get("guardar_password"):
            odoo_guardar.pop("password_cifrada", None)

        red_prev = dict(self.cfg.get("red_impresion", {}) or {})
        clave_red = self.ed_clave_red.text().strip() if hasattr(self, "ed_clave_red") else ""
        red_guardar = {
            "compartir": bool(self.chk_compartir_red.isChecked()) if hasattr(self, "chk_compartir_red") else False,
            "puerto": int(red_prev.get("puerto") or DEFAULT_PORT),
            "clave_cifrada": proteger(clave_red) if clave_red else "",
            "host_manual": str(red_prev.get("host_manual") or "").strip(),
        }

        cfg = {
            "fuente": self.cb_fuente.currentText(),
            "tam_linea1": self.sb_tam1.value(),
            "tam_linea2": self.sb_tam2.value(),
            "copias": self.sb_copias.value(),
            "abrir_pdf": self.chk_abrir.isChecked(),
            "auto_update": self.chk_update.isChecked(),
            "modo": modo,
            "mostrar_desc": self.chk_desc.isChecked(),
            "mostrar_cod": self.chk_cod.isChecked(),
            "mostrar_precio": self.chk_precio.isChecked(),
            "mostrar_ubicacion": self.chk_ubicacion.isChecked(),
            "mostrar_vista_previa": self.act_preview.isChecked(),
            "mostrar_opciones": self.act_opciones.isChecked(),
            "impresora": impresora_sel,
            "serie": {k: v.text() for k, v in self._serie_vars.items()},
            "odoo": odoo_guardar,
            "red_impresion": red_guardar,
        }
        guardar_cfg(cfg)
        self.cfg = cfg

    # ── Actualizaciones ───────────────────────────────────────────────────────
    def _comprobar_actualizacion(self, forzar=False):
        if not forzar and not (
            getattr(self, "chk_update", None) and self.chk_update.isChecked()
        ):
            return
        if getattr(self, "_update_checking", False):
            return
        self._update_checking = True
        self._update_manual = bool(forzar)
        try:
            self.status_bar.showMessage("Comprobando actualizaciones…")
            self.thread_check = QThread(self)
            self.worker_check = CheckUpdateWorker()
            self.worker_check.moveToThread(self.thread_check)
            self.thread_check.started.connect(self.worker_check.run)
            self.thread_check.finished.connect(self.thread_check.deleteLater)
            self.worker_check.listo.connect(self._on_check_ok)
            self.worker_check.fallo.connect(self._on_check_fail)
            self.thread_check.start()
        except Exception:
            self._update_checking = False

    def _on_check_ok(self, data):
        self._update_checking = False
        try:
            self.thread_check.quit()
        except Exception:
            pass
        nueva = normalizar_version(data.get("version", ""))
        actual = normalizar_version(VERSION)
        if not debe_avisar(
            actual, data, manual=getattr(self, "_update_manual", False)
        ):
            if hasattr(self, "btn_update_hdr"):
                self.btn_update_hdr.setVisible(False)
            if self.status_bar:
                self.status_bar.showMessage("Sin actualizaciones pendientes.")
            return
        self._update_info = data
        if hasattr(self, "btn_update_hdr"):
            self.btn_update_hdr.setText(f"Actualizar a v{nueva}")
            self.btn_update_hdr.setVisible(True)
        url = data.get("download_url")
        if not url:
            if self.status_bar:
                self.status_bar.showMessage(
                    "No se encontró el instalador en la última versión."
                )
            return
        notas = limpiar_notas(data.get("notas") or "")
        mensaje = (
            f"Nueva versión {nueva} disponible. (Tu versión: {actual})\n\n"
            + (f"{notas}\n\n" if notas else "")
            + "¿Quieres descargarla e instalarla ahora?"
        )
        respuesta = self._preguntar_actualizacion(mensaje)
        if respuesta == "si":
            self._descargar_actualizacion(
                url,
                data.get("asset_name") or "actualizacion.exe",
                esperado=int(data.get("asset_size") or 0),
            )
        elif respuesta == "omitir":
            descartar(data)
            if hasattr(self, "btn_update_hdr"):
                self.btn_update_hdr.setVisible(False)

    def _preguntar_actualizacion(self, mensaje: str) -> str:
        """Muestra el aviso con botones en español (sin depender de Qt)."""
        caja = QMessageBox(self)
        caja.setWindowTitle("Actualización disponible")
        caja.setIcon(QMessageBox.Icon.Question)
        caja.setText(mensaje)
        btn_si = caja.addButton("Sí", QMessageBox.ButtonRole.AcceptRole)
        btn_omitir = caja.addButton(
            "Omitir esta versión", QMessageBox.ButtonRole.DestructiveRole
        )
        btn_no = caja.addButton("No", QMessageBox.ButtonRole.RejectRole)
        caja.setDefaultButton(btn_si)
        caja.exec()
        elegido = caja.clickedButton()
        if elegido is btn_si:
            return "si"
        if elegido is btn_omitir:
            return "omitir"
        return "no"

    def _actualizar_desde_header(self):
        data = getattr(self, "_update_info", None)
        if not data:
            self._comprobar_actualizacion(forzar=True)
            return
        url = data.get("download_url")
        if url:
            self._descargar_actualizacion(
                url,
                data.get("asset_name") or "actualizacion.exe",
                esperado=int(data.get("asset_size") or 0),
            )
        else:
            self._comprobar_actualizacion(forzar=True)

    def _on_check_fail(self, mensaje):
        self._update_checking = False
        try:
            self.thread_check.quit()
        except Exception:
            pass
        if self.status_bar:
            self.status_bar.showMessage("No se pudo comprobar actualizaciones.")

    def _descargar_actualizacion(self, url, nombre, esperado=0):
        tmpdir = tempfile.mkdtemp(prefix="ga_update_")
        destino = os.path.join(tmpdir, nombre)
        self._dl_progress = QProgressDialog(
            "Descargando actualización…", None, 0, 100, self
        )
        self._dl_progress.setWindowTitle("Actualización")
        self._dl_progress.setWindowModality(Qt.WindowModality.WindowModal)
        self._dl_progress.setValue(0)
        self._dl_progress.setAutoClose(False)
        self._dl_progress.setAutoReset(False)

        self.thread_dl = QThread(self)
        self.worker_dl = DescargaWorker(url, destino, esperado=esperado)
        self.worker_dl.moveToThread(self.thread_dl)
        self.thread_dl.started.connect(self.worker_dl.run)
        self.thread_dl.finished.connect(self.thread_dl.deleteLater)
        self.worker_dl.progreso.connect(self._on_dl_progreso)
        self.worker_dl.listo.connect(self._on_dl_ok)
        self.worker_dl.fallo.connect(self._on_dl_fail)
        self.thread_dl.start()

    def _on_dl_progreso(self, done, total):
        if total and done is not None:
            self._dl_progress.setValue(min(int(done * 100 / total), 100))

    def _on_dl_ok(self, ruta):
        try:
            self._dl_progress.setValue(100)
            self._dl_progress.close()
        except Exception:
            pass
        if not es_frozen():
            QMessageBox.information(
                self,
                "Actualización descargada",
                f"El archivo se descargó en:\n{ruta}\n\n"
                "Como la app se está ejecutando desde Python, instálala "
                "manualmente (sustituye el .exe o ejecuta el instalador).",
            )
            return
        self._aplicar_actualizacion(ruta)

    def _on_dl_fail(self, mensaje):
        try:
            self._dl_progress.close()
        except Exception:
            pass
        QMessageBox.critical(
            self,
            "Error de descarga",
            f"No se pudo descargar la actualización:\n{mensaje}",
        )
        if self.status_bar:
            self.status_bar.showMessage("Error al descargar la actualización.")

    def _aplicar_actualizacion(self, ruta):
        try:
            # Se registra antes de tocar el ejecutable: si el reemplazo falla,
            # el estado «pendiente» evita volver a preguntar en cada arranque.
            registrar_intento(getattr(self, "_update_info", None) or {})
            marcador = ruta_confirmacion()
            try:
                marcador.unlink(missing_ok=True)
            except OSError:
                pass

            exe = os.path.realpath(sys.executable)
            directorio = os.path.dirname(exe)
            nombre = os.path.basename(exe)
            nuevo = os.path.join(directorio, "_nueva_" + nombre)
            respaldo = os.path.join(directorio, nombre + ".bak")
            shutil.move(ruta, nuevo)

            bat = os.path.join(directorio, "_actualizar.bat")
            pid = os.getpid()
            contenido = (
                "@echo off\r\n"
                f'cd /d "{directorio}"\r\n'
                "set LOG=_actualizar.log\r\n"
                "echo [%date% %time%] Iniciando actualizacion > %LOG%\r\n"
                ":espera\r\n"
                f'tasklist /fi "PID eq {pid}" 2>nul | find /i "{pid}" >nul\r\n'
                "if not errorlevel 1 (\r\n"
                "    timeout /t 1 /nobreak >nul\r\n"
                "    goto espera\r\n"
                ")\r\n"
                f'if exist "{exe}" copy /y "{exe}" "{respaldo}" >nul 2>&1\r\n'
                "set intentos=0\r\n"
                ":mover\r\n"
                f'move /y "{nuevo}" "{exe}" >nul 2>&1\r\n'
                "if not errorlevel 1 goto exito\r\n"
                "set /a intentos+=1\r\n"
                "if %intentos% geq 15 goto fallo\r\n"
                "timeout /t 1 /nobreak >nul\r\n"
                "goto mover\r\n"
                ":exito\r\n"
                f'echo aplicada> "{marcador}"\r\n'
                "echo [%date% %time%] Reemplazo correcto >> %LOG%\r\n"
                "goto lanzar\r\n"
                ":fallo\r\n"
                f'if exist "{respaldo}" move /y "{respaldo}" "{exe}" >nul 2>&1\r\n'
                "echo [%date% %time%] No se pudo reemplazar >> %LOG%\r\n"
                ":lanzar\r\n"
                f'if exist "{nuevo}" del /q "{nuevo}" >nul 2>&1\r\n'
                "echo [%date% %time%] Lanzando aplicacion >> %LOG%\r\n"
                f'start "" "{exe}"\r\n'
                'del "%~f0"\r\n'
            )
            try:
                with open(bat, "w", encoding="mbcs") as archivo:
                    archivo.write(contenido)
            except UnicodeEncodeError:
                with open(bat, "w", encoding="utf-8") as archivo:
                    archivo.write(contenido)

            # El nuevo .exe también es un onefile de PyInstaller: se lanza con
            # un entorno limpio para que extraiga su propia carpeta _MEI.
            entorno = entorno_sin_pyinstaller()

            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(
                ["cmd", "/c", bat],
                shell=False,
                creationflags=flags,
                env=entorno,
            )
            QMessageBox.information(
                self,
                "Actualización",
                "La actualización se instalará automáticamente al salir.\n"
                "La aplicación se cerrará y se abrirá la nueva versión.",
            )
            self.close()
        except Exception as ex:
            QMessageBox.critical(
                self,
                "Error",
                f"No se pudo preparar la actualización:\n{ex}",
            )


    def closeEvent(self, event):
        try:
            self._guardar_cfg()
        finally:
            try:
                self._detener_comparticion_red()
            except Exception:
                pass
            super().closeEvent(event)
