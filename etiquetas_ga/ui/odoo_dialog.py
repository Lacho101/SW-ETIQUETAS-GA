"""Diálogo de configuración de la conexión con Odoo."""

from __future__ import annotations

from urllib.parse import urlparse

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from ..services.odoo import OdooClient, OdooConfig


class OdooConfigDialog(QDialog):
    """Edita URL, base de datos, usuario y contraseña/API key."""

    def __init__(self, cfg: dict, password: str = "", parent=None):
        super().__init__(parent)
        self._datos: dict | None = None
        self.setWindowTitle("Configuración de Odoo")
        self.setMinimumWidth(520)

        self.ed_url = QLineEdit(str(cfg.get("url", "")))
        self.ed_url.setPlaceholderText("https://miempresa.odoo.com")
        self.ed_db = QLineEdit(str(cfg.get("db", "")))
        self.ed_db.setPlaceholderText("nombre_de_la_base_de_datos")
        self.ed_usuario = QLineEdit(str(cfg.get("usuario", "")))
        self.ed_usuario.setPlaceholderText("usuario@empresa.com")
        self.ed_password = QLineEdit(password)
        self.ed_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_password.setPlaceholderText("Contraseña o API key")

        formulario = QFormLayout()
        formulario.setSpacing(8)
        formulario.addRow("URL del servidor:", self.ed_url)
        formulario.addRow("Base de datos:", self.ed_db)
        formulario.addRow("Usuario:", self.ed_usuario)
        formulario.addRow("Contraseña / API key:", self.ed_password)

        self.chk_guardar = QCheckBox("Guardar contraseña cifrada en este equipo")
        self.chk_guardar.setChecked(bool(cfg.get("guardar_password", True)))

        info = QLabel(
            "La contraseña se cifra con Windows DPAPI y se guarda en config.json. "
            "Solo el usuario de Windows actual podrá descifrarla."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color:#777; font-size:11px;")

        self.btn_probar = QPushButton("Probar conexión")
        self.btn_probar.setObjectName("secondary")
        self.btn_probar.clicked.connect(self._probar)

        btn_cancelar = QPushButton("Cancelar")
        btn_cancelar.setObjectName("secondary")
        btn_cancelar.clicked.connect(self.reject)

        btn_guardar = QPushButton("Guardar")
        btn_guardar.setObjectName("primary")
        btn_guardar.setDefault(True)
        btn_guardar.clicked.connect(self._guardar)

        botones = QHBoxLayout()
        botones.addWidget(self.btn_probar)
        botones.addStretch()
        botones.addWidget(btn_cancelar)
        botones.addWidget(btn_guardar)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addLayout(formulario)
        layout.addWidget(self.chk_guardar)
        layout.addWidget(info)
        layout.addLayout(botones)

    def datos(self) -> dict:
        """Devuelve los datos normalizados listos para guardar."""
        url = self.ed_url.text().strip().rstrip("/")
        if url and not url.startswith(("http://", "https://")):
            url = "https://" + url
        return {
            "url": url,
            "db": self.ed_db.text().strip(),
            "usuario": self.ed_usuario.text().strip(),
            "password": self.ed_password.text(),
            "guardar_password": self.chk_guardar.isChecked(),
        }

    def _validar(self) -> bool:
        datos = self.datos()
        if not datos["url"]:
            QMessageBox.warning(self, "Odoo", "Indica la URL del servidor.")
            return False
        partes = urlparse(datos["url"])
        if not partes.scheme or not partes.netloc:
            QMessageBox.warning(
                self, "Odoo", "La URL no es válida. Ejemplo: https://miempresa.odoo.com"
            )
            return False
        if not datos["db"]:
            QMessageBox.warning(self, "Odoo", "Indica la base de datos.")
            return False
        if not datos["usuario"]:
            QMessageBox.warning(self, "Odoo", "Indica el usuario.")
            return False
        if not datos["password"]:
            QMessageBox.warning(
                self, "Odoo", "Indica la contraseña o API key del usuario."
            )
            return False
        return True

    def _probar(self) -> None:
        if not self._validar():
            return
        datos = self.datos()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.btn_probar.setEnabled(False)
        try:
            cliente = OdooClient(
                OdooConfig(
                    url=datos["url"],
                    db=datos["db"],
                    usuario=datos["usuario"],
                    password=datos["password"],
                )
            )
            nombre = cliente.probar_conexion()
        except Exception as ex:
            QMessageBox.critical(
                self, "Conexión con Odoo", f"No se pudo conectar:\n{ex}"
            )
        else:
            QMessageBox.information(
                self,
                "Conexión con Odoo",
                f"Conexión correcta.\nUsuario: {nombre}",
            )
        finally:
            self.btn_probar.setEnabled(True)
            QApplication.restoreOverrideCursor()

    def _guardar(self) -> None:
        if not self._validar():
            return
        self._datos = self.datos()
        self.accept()
