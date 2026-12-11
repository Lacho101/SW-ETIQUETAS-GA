"""Generación del PDF de etiquetas con ReportLab."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from reportlab.graphics.barcode import code128
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas

from ..constants import FUENTES_PDF, LABEL_H, LABEL_W
from ..core.models import Etiqueta

Flags = Mapping[str, bool]


def generar_pdf(
    etiquetas: Iterable[Etiqueta],
    ruta: str,
    copies: int = 1,
    fuente: str = "Helvetica",
    tam1: int = 7,
    tam2: int = 12,
    flags: Flags | None = None,
) -> None:
    """Genera un PDF con una página por etiqueta y copia."""
    if flags is None:
        flags = {"desc": True, "cod": True, "precio": True, "ubicacion": True}
    bold, normal = FUENTES_PDF.get(fuente, ("Helvetica-Bold", "Helvetica"))
    canvas = rl_canvas.Canvas(ruta, pagesize=(LABEL_W, LABEL_H))
    for etiqueta in etiquetas:
        for _ in range(copies):
            _dibujar(canvas, etiqueta, bold, normal, tam1, tam2, flags)
            canvas.showPage()
    canvas.save()



def _partir_lineas(canvas, texto: str, fuente: str, tam: int, max_w: float, max_lineas: int = 2) -> list[str]:
    t = " ".join(str(texto or "").split())
    if not t:
        return []
    if canvas.stringWidth(t, fuente, tam) <= max_w:
        return [t]

    palabras = t.split(" ")
    lineas: list[str] = []
    actual = ""
    i = 0
    while i < len(palabras):
        palabra = palabras[i]
        candidato = palabra if not actual else f"{actual} {palabra}"
        if canvas.stringWidth(candidato, fuente, tam) <= max_w:
            actual = candidato
            i += 1
            continue
        if actual:
            lineas.append(actual)
            actual = ""
            if len(lineas) == max_lineas - 1:
                break
            continue
        # Palabra larga sin espacios: cortar por caracteres.
        cortada = palabra
        while cortada and canvas.stringWidth(cortada, fuente, tam) > max_w:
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
            if canvas.stringWidth(resto, fuente, tam) > max_w:
                while resto and canvas.stringWidth(resto + "..", fuente, tam) > max_w:
                    resto = resto[:-1].rstrip()
                resto = (resto + "..") if resto else ".."
            lineas.append(resto)
    elif lineas:
        sobrante = " ".join(p for p in palabras[i:] if p).strip()
        if sobrante or (len(lineas) == max_lineas and canvas.stringWidth(lineas[-1], fuente, tam) > max_w):
            ultimo = lineas[-1]
            while ultimo and canvas.stringWidth(ultimo + "..", fuente, tam) > max_w:
                ultimo = ultimo[:-1].rstrip()
            lineas[-1] = (ultimo + "..") if ultimo else ".."
    return lineas[:max_lineas]
def _dibujar(
    canvas,
    etiqueta: Etiqueta,
    bold: str,
    normal: str,
    tam1: int,
    tam2: int,
    flags: Flags,
) -> None:
    """Dibuja una etiqueta centrando verticalmente todos los elementos activos."""
    desc = str(etiqueta.descripcion).strip()
    cod = str(etiqueta.codigo).strip()
    precio = str(etiqueta.precio).strip()
    ubicacion = str(etiqueta.ubicacion).strip()

    has_desc = flags.get("desc", True) and bool(desc)
    has_cod = flags.get("cod", True) and bool(cod)
    has_precio = flags.get("precio", True) and bool(precio)
    has_ubicacion = flags.get("ubicacion", True) and bool(ubicacion)

    cx = LABEL_W / 2
    GAP = 1.2 * mm
    margen_h = 1.5 * mm
    max_w = LABEL_W - 2 * margen_h

    # -- Alturas de cada bloque ------------------------------------------------
    # drawCentredString usa baseline; necesitamos espacio real = fuente * 1.2
    line_h_desc = (tam1 * mm * 0.5)
    desc_lineas = _partir_lineas(canvas, desc, bold, tam1, max_w, max_lineas=2) if has_desc else []
    h_desc = (line_h_desc * len(desc_lineas)) if desc_lineas else 0
    h_bc = 5.5 * mm if has_cod else 0  # alto de las barras
    h_cod_txt = (tam1 * mm * 0.45) if has_cod else 0  # texto bajo las barras
    h_ubicacion = (tam1 * mm * 0.5) if has_ubicacion else 0

    # El precio se dibuja fijo en la esquina inferior derecha (mismo tamano),
    # fuera del flujo centrado para no encimar/expandir el contenido.
    bloques = []
    if has_desc and desc_lineas:
        bloques.append(h_desc)
    if has_cod:
        bloques.append(h_bc + h_cod_txt)
    if has_ubicacion:
        bloques.append(h_ubicacion)

    total_h = sum(bloques) + GAP * (len(bloques) - 1) if bloques else 0

    # -- Posicion de inicio (top del bloque, centrado) ------------------------
    y_top = (LABEL_H / 2 + total_h / 2) if bloques else (LABEL_H / 2)  # ReportLab: y crece hacia arriba
    cursor = y_top

    if has_desc and desc_lineas:
        canvas.setFont(bold, tam1)
        for i, linea in enumerate(desc_lineas):
            y = cursor - (i * line_h_desc) - (line_h_desc * 0.8)
            canvas.drawCentredString(cx, y, linea)
        cursor -= h_desc + GAP

    if has_cod:
        try:
            # Ancho máximo disponible restando los márgenes horizontales
            margen_h = 1.5 * mm
            avail_w = LABEL_W - 2 * margen_h
            bc = code128.Code128(cod, barHeight=h_bc, barWidth=1.2)
            lq, rq = bc.lquiet, bc.rquiet
            quiet_total = (lq + rq) if bc.quiet else 0
            bars_w = bc.width - quiet_total  # ancho solo de barras
            available = avail_w - quiet_total  # espacio para barras
            # Ajusta el grosor de las barras para que el código nunca se salga
            bar_w = min(1.2, 1.2 * (available / bars_w)) if bars_w > 0 else 1.2
            bc = code128.Code128(cod, barHeight=h_bc, barWidth=bar_w)
            bc.drawOn(canvas, cx - bc.width / 2.0, cursor - h_bc)
            canvas.setFont(normal, tam1)
            canvas.drawCentredString(cx, cursor - h_bc - h_cod_txt * 0.9, cod)
        except Exception:
            canvas.setFont(normal, tam1)
            canvas.drawCentredString(cx, cursor - h_bc, f"ERR: {cod}")
        cursor -= h_bc + h_cod_txt + GAP

    if has_ubicacion:
        canvas.setFont(normal, tam1)
        texto_ubicacion = (
            ubicacion if len(ubicacion) <= 32 else ubicacion[:30] + ".."
        )
        canvas.drawCentredString(
            cx, cursor - h_ubicacion * 0.8, texto_ubicacion
        )
        cursor -= h_ubicacion + GAP

    if has_precio:
        ptxt = f"${precio}" if not precio.startswith("$") else precio
        canvas.setFont(bold, tam2)
        canvas.setFillColor(colors.black)
        # Precio en la parte inferior derecha, mismo tamano.
        margen = 1.5 * mm
        canvas.drawRightString(LABEL_W - margen, 1.2 * mm, ptxt)
