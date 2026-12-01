"""Pantalla de carga: icono centrado y anillo circular animado."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QWidget

from ..config import resolver_ruta

TARJETA_W = 320
TARJETA_H = 300
MARGEN = 12
ICONO = 96
RADIO_ANILLO = 68
GROSOR_ANILLO = 4.5

NARANJA = QColor("#F08800")
PISTA = QColor("#EDEFF3")
TEXTO = QColor("#1F2933")
GRIS = QColor("#7A808A")
BORDE = QColor("#E5E8EE")
VELO = QColor(15, 23, 42, 90)


class SplashScreen(QWidget):
    """Icono en el centro con una carga circular girando a su alrededor.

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
        self._icono: QPixmap = QIcon(resolver_ruta("icono.ico")).pixmap(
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

        # Centro del icono y anillo.
        centro = tarjeta.center()
        centro.setY(tarjeta.top() + 120)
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

        # Arco naranja que gira alrededor del icono.
        pintor.setPen(
            QPen(
                NARANJA,
                GROSOR_ANILLO,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
        )
        pintor.drawArc(anillo, -self._angulo * 16, 100 * 16)

        # Icono de la aplicación (o respaldo con las iniciales).
        if self._icono.isNull():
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
        else:
            lado = ICONO
            pintor.drawPixmap(
                int(centro.x() - lado / 2),
                int(centro.y() - lado / 2),
                lado,
                lado,
                self._icono,
            )

        # Título y detalle bajo el anillo.
        pintor.setPen(TEXTO)
        pintor.setFont(QFont("Segoe UI", 14, QFont.Weight.DemiBold))
        pintor.drawText(
            QRectF(
                tarjeta.left(),
                centro.y() + RADIO_ANILLO + 26,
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
                    centro.y() + RADIO_ANILLO + 54,
                    tarjeta.width() - 36,
                    42,
                ),
                Qt.AlignmentFlag.AlignHCenter
                | Qt.AlignmentFlag.AlignTop
                | Qt.TextFlag.TextWordWrap,
                self._detalle,
            )

        pintor.end()
