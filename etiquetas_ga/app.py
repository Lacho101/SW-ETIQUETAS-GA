"""Punto de entrada de la aplicación."""

from __future__ import annotations

import sys
import time

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from .config import resolver_ruta
from .constants import APP_NAME, VERSION
from .ui.main_window import MainWindow
from .ui.splash import SplashScreen
from .ui.theme import STYLE

# Tiempo mínimo visible de la pantalla de carga (ms).
_SPLASH_MIN_MS = 700


def run() -> int:
    """Inicia la aplicación y devuelve el código de salida de Qt."""
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    app.setWindowIcon(QIcon(resolver_ruta("icono.ico")))

    splash = SplashScreen(detalle=f"Versión {VERSION}")
    splash.mostrar()
    app.processEvents()

    inicio = time.monotonic()
    ventana = MainWindow()

    transcurrido = int((time.monotonic() - inicio) * 1000)
    restante = max(0, _SPLASH_MIN_MS - transcurrido)

    def mostrar_ventana() -> None:
        ventana.show()
        splash.finish(ventana)

    if restante:
        QTimer.singleShot(restante, mostrar_ventana)
    else:
        mostrar_ventana()

    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
