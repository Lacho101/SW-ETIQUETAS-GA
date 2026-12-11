"""Widget de vista previa de una etiqueta."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from ..constants import LABEL_H_MM, LABEL_W_MM
from ..core.models import Etiqueta


class EtiquetaPreview(QWidget):
    """Dibuja una aproximación de la etiqueta que se generará en el PDF."""

    SCALE = 4.0

    def __init__(self, parent=None):
        super().__init__(parent)
        pw = int(LABEL_W_MM * self.SCALE)
        ph = int(LABEL_H_MM * self.SCALE)
        self.setFixedSize(pw + 20, ph + 20)
        self._data: Etiqueta | None = None
        self._flags = {"desc": True, "cod": True, "precio": True, "ubicacion": True}
        self._fuente = "Arial"
        self._tam1 = 7
        self._tam2 = 12

    def set_data(self, data, flags, fuente, tam1, tam2):
        self._data = data
        self._flags = flags
        self._fuente = fuente
        self._tam1 = tam1
        self._tam2 = tam2
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        pw = int(LABEL_W_MM * self.SCALE)
        ph = int(LABEL_H_MM * self.SCALE)
        ox, oy = 10, 10

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#D0D4DC")))
        painter.drawRoundedRect(ox + 3, oy + 3, pw, ph, 4, 4)

        painter.setBrush(QBrush(QColor("#FFFFFF")))
        painter.setPen(QPen(QColor("#BBCCE8"), 1.5))
        painter.drawRoundedRect(ox, oy, pw, ph, 4, 4)

        if self._data is None:
            painter.end()
            return

        cx = ox + pw / 2

        font_family = (
            self._fuente
            if self._fuente in ("Arial", "Times New Roman", "Courier New")
            else "Arial"
        )
        if self._fuente == "Helvetica":
            font_family = "Arial"
        elif self._fuente == "Times":
            font_family = "Times New Roman"
        elif self._fuente == "Courier":
            font_family = "Courier New"

        desc = str(self._data.descripcion).strip()
        cod = str(self._data.codigo).strip()
        precio = str(self._data.precio).strip()
        ubicacion = str(self._data.ubicacion).strip()

        has_desc = self._flags.get("desc", True) and bool(desc)
        has_cod = self._flags.get("cod", True) and bool(cod)
        has_precio = self._flags.get("precio", True) and bool(precio)
        has_ubicacion = self._flags.get("ubicacion", True) and bool(ubicacion)

        if not (has_desc or has_cod or has_precio or has_ubicacion):
            painter.end()
            return

        GAP = int(ph * 0.06)  # espacio entre bloques

        # ── Fuentes y métricas ────────────────────────────────────────────────
        f_small = QFont(font_family, int(self._tam1 * self.SCALE * 0.35))
        f_bold = QFont(
            font_family, int(self._tam1 * self.SCALE * 0.35), QFont.Weight.Bold
        )
        f_price = QFont(
            font_family, int(self._tam2 * self.SCALE * 0.35), QFont.Weight.Bold
        )
        fm_small = QFontMetrics(f_small)
        fm_bold = QFontMetrics(f_bold)
        fm_price = QFontMetrics(f_price)

        bw = int(pw * 0.75)
        bh = int(ph * 0.32)  # altura de barras por defecto con otros elementos
        if has_cod and not has_desc and not has_precio and not has_ubicacion:
            bh = int(ph * 0.50)  # solo código → barras más altas

        # ── Calcular altura total del bloque de contenido ─────────────────────
        # El precio se dibuja fijo abajo a la derecha para no encimar contenido.
        bloques_h = []
        if has_desc:
            bloques_h.append(fm_small.height())
        if has_cod:
            bloques_h.append(bh + int(GAP * 0.4) + fm_bold.height())
        if has_ubicacion:
            bloques_h.append(fm_small.height())

        total_h = sum(bloques_h) + GAP * (len(bloques_h) - 1) if bloques_h else 0

        # ── Punto de inicio (top del bloque, centrado en etiqueta) ────────────
        y_cursor = int(oy + (ph - total_h) / 2) if bloques_h else int(oy + ph / 2)

        if has_desc:
            painter.setFont(f_small)
            painter.setPen(QColor("#555"))
            tdesc = desc if len(desc) <= 30 else desc[:28] + ".."
            tx = int(cx - fm_small.horizontalAdvance(tdesc) / 2)
            ty = y_cursor + fm_small.ascent()
            painter.drawText(tx, ty, tdesc)
            y_cursor += fm_small.height() + GAP

        if has_cod:
            # Barras
            painter.setBrush(QBrush(QColor("#000")))
            painter.setPen(Qt.PenStyle.NoPen)
            bar_x = int(cx - bw / 2)
            for i in range(0, bw, 6):
                w = 2 if i % 4 == 0 else 4
                painter.drawRect(bar_x + i, y_cursor, w, bh)
            y_cursor += bh + int(GAP * 0.4)
            # Texto del código
            painter.setFont(f_bold)
            painter.setPen(QColor("#111"))
            tx = int(cx - fm_bold.horizontalAdvance(cod) / 2)
            ty = y_cursor + fm_bold.ascent()
            painter.drawText(tx, ty, cod)
            y_cursor += fm_bold.height() + GAP

        if has_ubicacion:
            painter.setFont(f_small)
            painter.setPen(QColor("#555"))
            tubic = ubicacion if len(ubicacion) <= 32 else ubicacion[:30] + ".."
            tx = int(cx - fm_small.horizontalAdvance(tubic) / 2)
            ty = y_cursor + fm_small.ascent()
            painter.drawText(tx, ty, tubic)
            y_cursor += fm_small.height() + GAP

        if has_precio:
            ptxt = f"${precio}" if not precio.startswith("$") else precio
            painter.setFont(f_price)
            painter.setPen(QColor("#111"))
            margen = int(pw * 0.04)
            tx = int(ox + pw - margen - fm_price.horizontalAdvance(ptxt))
            ty = int(oy + ph - margen)
            painter.drawText(tx, ty, ptxt)

        painter.end()
