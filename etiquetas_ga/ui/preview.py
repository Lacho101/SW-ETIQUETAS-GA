"""Widget de vista previa de una etiqueta."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from ..constants import LABEL_H_MM, LABEL_W_MM
from ..core.models import Etiqueta

# Equivale a 2.5 mm en una etiqueta de 51.2 mm: el mismo margen extra que usa
# el PDF para que el precio no caiga en el área no imprimible.
FRACCION_MARGEN_PRECIO = 2.5 / LABEL_W_MM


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

        GAP = max(1, int(ph * 0.02))

        # Fuentes (preview): solo precio un poco más grande (sin tocar layout del código)
        tam_precio = max(10, int(round(self._tam2 * 1.30)))
        tam_precio_layout = max(10, int(round(self._tam2 * 1.20)))  # reserva estable para no achicar barras
        tam_ubic = max(5, min(self._tam1, 8))
        f_small = QFont(font_family, int(self._tam1 * self.SCALE * 0.34))
        f_bold = QFont(font_family, int(self._tam1 * self.SCALE * 0.34), QFont.Weight.Bold)
        f_price = QFont(font_family, int(tam_precio * self.SCALE * 0.33), QFont.Weight.Bold)
        f_price_layout = QFont(font_family, int(tam_precio_layout * self.SCALE * 0.33), QFont.Weight.Bold)
        f_ubic = QFont(font_family, int(tam_ubic * self.SCALE * 0.33))
        fm_small = QFontMetrics(f_small)
        fm_bold = QFontMetrics(f_bold)
        fm_price = QFontMetrics(f_price)
        fm_price_layout = QFontMetrics(f_price_layout)
        fm_ubic = QFontMetrics(f_ubic)

        margen = max(2, int(pw * 0.03))
        max_text_w = int(pw - margen * 2)
        bottom_pad = max(1, int(ph * 0.02))
        top_limit = oy + max(1, int(ph * 0.02))

        bottom_h = 0
        if has_precio:
            # reservar con tamaño base para no reducir el área del código de barras
            bottom_h = max(bottom_h, fm_price_layout.height())
        if has_ubicacion:
            bottom_h = max(bottom_h, fm_ubic.height())
        bottom_reserved = (bottom_h + 2) if bottom_h else 0
        bottom_limit = oy + ph - bottom_pad - bottom_reserved

        def _partir_preview(texto: str, fm: QFontMetrics, max_w: int, max_lineas: int = 2) -> list[str]:
            t = " ".join(str(texto or "").split())
            if not t:
                return []
            if fm.horizontalAdvance(t) <= max_w:
                return [t]
            palabras = t.split(" ")
            lineas: list[str] = []
            actual = ""
            i = 0
            while i < len(palabras):
                palabra = palabras[i]
                candidato = palabra if not actual else f"{actual} {palabra}"
                if fm.horizontalAdvance(candidato) <= max_w:
                    actual = candidato
                    i += 1
                    continue
                if actual:
                    lineas.append(actual)
                    actual = ""
                    if len(lineas) == max_lineas - 1:
                        break
                    continue
                cortada = palabra
                while cortada and fm.horizontalAdvance(cortada) > max_w:
                    cortada = cortada[:-1]
                if not cortada:
                    cortada = palabra[:1]
                lineas.append(cortada)
                restante = palabra[len(cortada):].strip()
                palabras[i] = restante if restante else ""
                if not palabras[i]:
                    i += 1
                if len(lineas) == max_lineas - 1:
                    actual = ""
                    break
            if len(lineas) < max_lineas:
                resto = actual
                if i < len(palabras):
                    sobrante = " ".join(p for p in palabras[i:] if p).strip()
                    resto = (f"{resto} {sobrante}").strip() if resto else sobrante
                if resto:
                    if fm.horizontalAdvance(resto) > max_w:
                        while resto and fm.horizontalAdvance(resto + "..") > max_w:
                            resto = resto[:-1].rstrip()
                        resto = (resto + "..") if resto else ".."
                    lineas.append(resto)
            elif lineas:
                sobrante = " ".join(p for p in palabras[i:] if p).strip()
                if sobrante or fm.horizontalAdvance(lineas[-1]) > max_w:
                    ultimo = lineas[-1]
                    while ultimo and fm.horizontalAdvance(ultimo + "..") > max_w:
                        ultimo = ultimo[:-1].rstrip()
                    lineas[-1] = (ultimo + "..") if ultimo else ".."
            return lineas[:max_lineas]

        desc_lineas = _partir_preview(desc, fm_bold, max_text_w, max_lineas=2) if has_desc else []

        # Layout central (descripcion + barras + codigo). Sin encimar fila inferior.
        all_on = has_desc and has_cod and has_precio and has_ubicacion
        bw = int(pw * (0.97 if all_on else 0.92))
        h_desc = fm_bold.height() * len(desc_lineas) if desc_lineas else 0
        h_cod_txt = fm_small.height() if has_cod else 0
        gap_desc = GAP if (has_desc and desc_lineas and has_cod) else 0
        gap_cod_txt = max(1, int(GAP * 0.15)) if has_cod else 0
        disponible = max(0, (bottom_limit - top_limit) - h_desc - gap_desc - h_cod_txt - gap_cod_txt)

        if has_cod:
            # Barras mas altas (prioridad visual/escaneo)
            bh = min(int(ph * 0.68), disponible)
            bh = max(int(ph * 0.38), bh) if disponible >= int(ph * 0.38) else max(12, disponible)
            if has_cod and not has_desc and not has_precio and not has_ubicacion:
                bh = max(bh, min(int(ph * 0.76), disponible))
        else:
            bh = 0

        def _total_h(bar_h: int) -> int:
            bloques = []
            if has_desc and desc_lineas:
                bloques.append(h_desc)
            if has_cod:
                bloques.append(bar_h + gap_cod_txt + h_cod_txt)
            return sum(bloques) + (gap_desc if len(bloques) == 2 else 0)

        total_h = _total_h(bh)
        area_h = max(0, bottom_limit - top_limit)
        overflow = total_h - area_h
        if has_cod and overflow > 0:
            bh = max(6, bh - overflow)
            total_h = _total_h(bh)
            overflow = total_h - area_h
        if has_cod and overflow > 0:
            # ultima medida: compactar gaps
            gap_desc = 0 if has_desc and desc_lineas else 0
            gap_cod_txt = 0 if has_cod else 0
            disponible = max(0, area_h - h_desc - gap_desc - h_cod_txt - gap_cod_txt)
            bh = max(6, min(bh, disponible))
            total_h = _total_h(bh)

        y_cursor = int(top_limit + max(0, (area_h - total_h) / 2))

        if has_desc and desc_lineas:
            painter.setFont(f_bold)
            painter.setPen(QColor("#111"))
            for linea in desc_lineas:
                tx = int(cx - fm_bold.horizontalAdvance(linea) / 2)
                ty = y_cursor + fm_bold.ascent()
                painter.drawText(tx, ty, linea)
                y_cursor += fm_bold.height()
            y_cursor += gap_desc

        if has_cod:
            # Barras simuladas (vista previa): claras y proporcionadas
            painter.setBrush(QBrush(QColor("#000")))
            painter.setPen(Qt.PenStyle.NoPen)
            bar_x = int(cx - bw / 2)
            i = 0
            while i < bw:
                w = 3 if (i // 7) % 3 == 0 else (2 if (i // 5) % 2 == 0 else 1)
                if bar_x + i + w > bar_x + bw:
                    w = (bar_x + bw) - (bar_x + i)
                if w > 0:
                    painter.drawRect(bar_x + i, y_cursor, w, bh)
                i += 4
            y_cursor += bh + gap_cod_txt
            # Texto del codigo (sin negritas)
            painter.setFont(f_small)
            painter.setPen(QColor("#333"))
            tx = int(cx - fm_small.horizontalAdvance(cod) / 2)
            ty = y_cursor + fm_small.ascent()
            painter.drawText(tx, ty, cod)

        # Fila inferior: ubicacion izquierda / precio derecha (sin invadir contenido)
        base_y = int(oy + ph - bottom_pad - max(
            fm_price.descent() if has_precio else 0,
            fm_ubic.descent() if has_ubicacion else 0,
        ))
        if has_ubicacion:
            painter.setFont(f_ubic)
            painter.setPen(QColor("#555"))
            max_ubic_w = int(pw * 0.58) - margen
            tubic = ubicacion
            if fm_ubic.horizontalAdvance(tubic) > max_ubic_w:
                while tubic and fm_ubic.horizontalAdvance(tubic + "..") > max_ubic_w:
                    tubic = tubic[:-1].rstrip()
                tubic = (tubic + "..") if tubic else ".."
            painter.drawText(int(ox + margen), base_y, tubic)

        if has_precio:
            ptxt = f"${precio}" if not precio.startswith("$") else precio
            painter.setFont(f_price)
            painter.setPen(QColor("#111"))
            ancho_precio = fm_price.horizontalAdvance(ptxt)
            margen_precio = max(margen, int(pw * FRACCION_MARGEN_PRECIO))
            zona_ini = int(ox + pw * (0.58 if has_ubicacion else 0.45)) + max(
                1, int(pw * 0.01)
            )
            limite_der = ox + pw - margen_precio
            x_centro = min(
                (zona_ini + limite_der) / 2,
                limite_der - ancho_precio / 2,
            )
            x_centro = max(x_centro, ox + margen_precio + ancho_precio / 2)
            painter.drawText(int(x_centro - ancho_precio / 2), base_y, ptxt)

        painter.end()
