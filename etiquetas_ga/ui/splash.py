"""Pantalla de carga: logo centrado y anillo circular animado."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
    QRegion,
)
from PyQt6.QtWidgets import QApplication, QWidget

from ..config import resolver_ruta

TARJETA_W = 380
TARJETA_H = 400
MARGEN = 12
CENTRO_Y = 164
RADIO_ANILLO = 130
GROSOR_ANILLO = 5
LOGO_MAX_W = 220
LOGO_MAX_H = 110
ICONO = 96

NARANJA = QColor("#F08800")
PISTA = QColor("#EDEFF3")
TEXTO = QColor("#1F2933")
GRIS = QColor("#7A808A")
BORDE = QColor("#E5E8EE")
VELO = QColor(15, 23, 42, 90)

_logo_cache: QPixmap | None = None


def _logo_carga() -> QPixmap:
    """Carga ``carga.png`` y recorta su margen transparente (una sola vez)."""
    global _logo_cache
    if _logo_cache is None:
        pixmap = QPixmap(resolver_ruta("carga.png"))
        if not pixmap.isNull():
            recorte = QRegion(pixmap.mask()).boundingRect()
            if not recorte.isEmpty():
                pixmap = pixmap.copy(recorte)
        _logo_cache = pixmap
    return _logo_cache


class SplashScreen(QWidget):
    """Logo en el centro con una carga circular girando a su alrededor.

    Sin ``parent`` es una ventana independiente (arranque de la aplicación).
    Con ``parent`` es una capa sobre la ventana (búsqueda de facturas).
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        titulo: str = "Iniciando aplicación…",
        detalle: str = "",
    ):
        super().__init__(parent)
        self._titulo = titulo
        self._detalle = detalle
        self._angulo = 0
        self._logo = _logo_carga()
        if not self._logo.isNull():
            self._logo = self._logo.scaled(
                LOGO_MAX_W,
                LOGO_MAX_H,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        self._icono = QPixmap()
        if self._logo.isNull():
            self._icono = QIcon(resolver_ruta("icono.ico")).pixmap(
                QSize(ICONO, ICONO)
            )

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._avanzar)

        if parent is None:
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.Tool
                | Qt.WindowType.WindowStaysOnTopHint
            )
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setFixedSize(
                TARJETA_W + MARGEN * 2, TARJETA_H + MARGEN * 2
            )
        else:
            self.setGeometry(parent.rect())
            parent.installEventFilter(self)
            self.hide()

    # ── API ───────────────────────────────────────────────────────────────────
    def set_mensaje(self, titulo: str, detalle: str = "") -> None:
        """Actualiza los textos mientras la pantalla está visible."""
        self._titulo = titulo
        self._detalle = detalle
        self.update()

    def mostrar(self) -> None:
        """Muestra la pantalla y arranca la animación."""
        padre = self.parentWidget()
        if padre is not None:
            self.setGeometry(padre.rect())
        else:
            self._centrar_en_pantalla()
        self.show()
        self.raise_()
        self._timer.start()

    def finish(self, _ventana: QWidget | None = None) -> None:
        """Detiene la animación y cierra la pantalla."""
        self._timer.stop()
        self.hide()
        self.close()

    # ── Animación y dibujo ────────────────────────────────────────────────────
    def _avanzar(self) -> None:
        self._angulo = (self._angulo + 9) % 360
        self.update()

    def _centrar_en_pantalla(self) -> None:
        pantalla = QApplication.primaryScreen()
        if pantalla is None:
            return
        area = pantalla.availableGeometry()
        self.move(
            area.center().x() - self.width() // 2,
            area.center().y() - self.height() // 2,
        )

    def eventFilter(self, obj, evento) -> bool:  # noqa: N802 (API de Qt)
        if (
            obj is self.parentWidget()
            and evento.type() == QEvent.Type.Resize
            and self.isVisible()
        ):
            self.setGeometry(self.parentWidget().rect())
        return super().eventFilter(obj, evento)

    def paintEvent(self, _evento) -> None:  # noqa: N802 (API de Qt)
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        if self.parentWidget() is not None:
            pintor.fillRect(self.rect(), VELO)
            tarjeta = QRectF(
                (self.width() - TARJETA_W) / 2,
                (self.height() - TARJETA_H) / 2,
                TARJETA_W,
                TARJETA_H,
            )
        else:
            tarjeta = QRectF(
                MARGEN, MARGEN, TARJETA_W, TARJETA_H
            )

        # Tarjeta blanca con borde suave.
        pintor.setPen(QPen(BORDE, 1))
        pintor.setBrush(QColor("#FFFFFF"))
        pintor.drawRoundedRect(tarjeta, 18, 18)

        # Centro del logo y anillo.
        centro = tarjeta.center()
        centro.setY(tarjeta.top() + CENTRO_Y)
        anillo = QRectF(
            centro.x() - RADIO_ANILLO,
            centro.y() - RADIO_ANILLO,
            RADIO_ANILLO * 2,
            RADIO_ANILLO * 2,
        )

        # Pista del anillo (gris claro).
        pintor.setPen(QPen(PISTA, GROSOR_ANILLO))
        pintor.setBrush(Qt.BrushStyle.NoBrush)
        pintor.drawEllipse(anillo)

        # Arco naranja que gira alrededor del logo.
        pintor.setPen(
            QPen(
                NARANJA,
                GROSOR_ANILLO,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
        )
        pintor.drawArc(anillo, -self._angulo * 16, 100 * 16)

        # Logo de la empresa (o icono de respaldo).
        if not self._logo.isNull():
            ancho_logo = self._logo.width()
            alto_logo = self._logo.height()
            pintor.drawPixmap(
                int(centro.x() - ancho_logo / 2),
                int(centro.y() - alto_logo / 2),
                self._logo,
            )
        elif not self._icono.isNull():
            lado = ICONO
            pintor.drawPixmap(
                int(centro.x() - lado / 2),
                int(centro.y() - lado / 2),
                lado,
                lado,
                self._icono,
            )
        else:
            lado = 78
            caja = QRectF(
                centro.x() - lado / 2,
                centro.y() - lado / 2,
                lado,
                lado,
            )
            pintor.setPen(Qt.PenStyle.NoPen)
            pintor.setBrush(NARANJA)
            pintor.drawRoundedRect(caja, 16, 16)
            pintor.setPen(QColor("#FFFFFF"))
            pintor.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
            pintor.drawText(caja, Qt.AlignmentFlag.AlignCenter, "GA")

        # Título y detalle bajo el anillo.
        pintor.setPen(TEXTO)
        pintor.setFont(QFont("Segoe UI", 14, QFont.Weight.DemiBold))
        pintor.drawText(
            QRectF(
                tarjeta.left(),
                centro.y() + RADIO_ANILLO + 24,
                tarjeta.width(),
                26,
            ),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
            self._titulo,
        )

        if self._detalle:
            pintor.setPen(GRIS)
            pintor.setFont(QFont("Segoe UI", 10))
            pintor.drawText(
                QRectF(
                    tarjeta.left() + 18,
                    centro.y() + RADIO_ANILLO + 52,
                    tarjeta.width() - 36,
                    44,
                ),
                Qt.AlignmentFlag.AlignHCenter
                | Qt.AlignmentFlag.AlignTop
                | Qt.TextFlag.TextWordWrap,
                self._detalle,
            )

        pintor.end()
