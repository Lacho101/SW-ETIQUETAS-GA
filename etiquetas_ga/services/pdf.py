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
# Código de barras legible en impresoras térmicas de 203 dpi: módulo mínimo
# de ~2 píxeles y zonas de silencio de 10 módulos (mínimo de la norma Code128).
BAR_MIN_PT = 0.72
QUIET_MODULOS = 10
QUIET_MODULOS_REDUCIDOS = 6
# Margen extra para el precio: el borde derecho de la etiqueta suele caer en el
# área no imprimible. Solo afecta a la posición horizontal del precio.
MARGEN_IMPRESION_PRECIO = 2.5 * mm


def _code128(cod: str, h_bc: float, bar_w: float, quiet_mod: int) -> code128.Code128:
    lq = rq = bar_w * quiet_mod
    return code128.Code128(
        cod,
        barHeight=h_bc,
        barWidth=bar_w,
        lquiet=lq,
        rquiet=rq,
        quiet=quiet_mod > 0,
    )


def _ancho_code128_modulos(cod: str, h_bc: float) -> float:
    """Devuelve el ancho del símbolo en módulos (sin zonas de silencio)."""
    return _code128(cod, h_bc, 1.0, 0).width


def calcular_x_precio(
    canvas,
    texto: str,
    fuente: str,
    tam: int,
    zona_ini: float,
) -> float:
    """Centra el precio en la zona derecha sin invadir el margen de impresión."""
    ancho_texto = canvas.stringWidth(texto, fuente, tam)
    limite_der = LABEL_W - MARGEN_IMPRESION_PRECIO
    centro_zona = (zona_ini + limite_der) / 2
    x = min(centro_zona, limite_der - ancho_texto / 2)
    return max(x, MARGEN_IMPRESION_PRECIO + ancho_texto / 2)


def _dibujar(
    canvas,
    etiqueta: Etiqueta,
    bold: str,
    normal: str,
    tam1: int,
    tam2: int,
    flags: Flags,
) -> None:
    """Dibuja una etiqueta priorizando legibilidad del codigo de barras."""
    desc = str(etiqueta.descripcion).strip()
    cod = str(etiqueta.codigo).strip()
    precio = str(etiqueta.precio).strip()
    ubicacion = str(etiqueta.ubicacion).strip()

    has_desc = flags.get("desc", True) and bool(desc)
    has_cod = flags.get("cod", True) and bool(cod)
    has_precio = flags.get("precio", True) and bool(precio)
    has_ubicacion = flags.get("ubicacion", True) and bool(ubicacion)

    cx = LABEL_W / 2
    GAP = 0.5 * mm
    all_on = has_desc and has_cod and has_precio and has_ubicacion
    # Cuando todas las opciones están activas, dar más ancho al código de barras.
    margen_h = 0.4 * mm if all_on else 0.8 * mm
    max_w = LABEL_W - 2 * margen_h

    # Precio: un poco más grande, sin reducir espacio del código de barras.
    tam_precio = max(10, int(round(tam2 * 1.30)))
    tam_precio_layout = max(10, int(round(tam2 * 1.20)))  # reserva estable
    tam_ubic = max(5, min(tam1, 8))

    # Fila inferior fija: ubicacion izquierda / precio derecha.
    h_bottom = 0.0
    if has_precio:
        # Reserva estable para no quitar altura al código de barras.
        h_bottom = max(h_bottom, tam_precio_layout * mm * 0.45)
    if has_ubicacion:
        h_bottom = max(h_bottom, tam_ubic * mm * 0.50)
    bottom_y = 0.6 * mm
    top_limit = LABEL_H - 0.6 * mm
    bottom_limit = bottom_y + (h_bottom + (0.2 * mm if h_bottom else 0))

    # Descripcion (max 2 lineas).
    line_h_desc = (tam1 * mm * 0.50)
    desc_lineas = _partir_lineas(canvas, desc, bold, tam1, max_w, max_lineas=2) if has_desc else []
    h_desc = (line_h_desc * len(desc_lineas)) if desc_lineas else 0
    h_cod_txt = (max(5, tam1 - 1) * mm * 0.34) if has_cod else 0

    # Codigo de barras: grande para escaneo, respetando 2 lineas de producto.
    if has_cod:
        disponible = top_limit - bottom_limit - h_desc - (GAP if has_desc and desc_lineas else 0) - h_cod_txt
        # Dar espacio al nombre (2 lineas) y luego maximizar barras.
        max_bc = 15.5 * mm if len(desc_lineas) >= 2 else 17.5 * mm
        min_bc = 11.5 * mm if len(desc_lineas) >= 2 else 12.5 * mm
        h_bc = min(max_bc, disponible)
        if disponible >= min_bc:
            h_bc = max(min_bc, h_bc)
        else:
            h_bc = max(7.5 * mm, disponible)
    else:
        h_bc = 0.0

    bloques = []
    if has_desc and desc_lineas:
        bloques.append(h_desc)
    if has_cod:
        bloques.append(h_bc + h_cod_txt)
    total_h = sum(bloques) + GAP * (len(bloques) - 1) if bloques else 0

    disponible_centro = max(0.0, top_limit - bottom_limit)
    if total_h <= disponible_centro:
        y_top = bottom_limit + (disponible_centro + total_h) / 2
    else:
        overflow = total_h - disponible_centro
        if has_cod:
            h_bc = max(6.5 * mm, h_bc - overflow)
            bloques = []
            if has_desc and desc_lineas:
                bloques.append(h_desc)
            bloques.append(h_bc + h_cod_txt)
            total_h = sum(bloques) + GAP * (len(bloques) - 1) if bloques else 0
        y_top = bottom_limit + max(0.0, (disponible_centro + total_h) / 2)
    cursor = y_top

    if has_desc and desc_lineas:
        canvas.setFont(bold, tam1)
        canvas.setFillColor(colors.HexColor("#111111"))
        for i, linea in enumerate(desc_lineas):
            y = cursor - (i * line_h_desc) - (line_h_desc * 0.8)
            canvas.drawCentredString(cx, y, linea)
        cursor -= h_desc + GAP

    if has_cod:
        try:
            avail_w = LABEL_W - 2 * margen_h
            modulos = max(1.0, _ancho_code128_modulos(cod, h_bc))
            quiet_mod = QUIET_MODULOS
            bar_w = avail_w / (modulos + 2 * quiet_mod)
            if bar_w < BAR_MIN_PT:
                # Antes de reducir el módulo, aprovechar el espacio de silencio.
                quiet_mod = QUIET_MODULOS_REDUCIDOS
                bar_w = max(BAR_MIN_PT, avail_w / (modulos + 2 * quiet_mod))
            bar_w = min(1.8, bar_w)
            bc = _code128(cod, h_bc, bar_w, quiet_mod)
            if bc.width > avail_w and bc.width > 0:
                bar_w *= avail_w / bc.width
                bc = _code128(cod, h_bc, bar_w, quiet_mod)
            bc.drawOn(canvas, cx - bc.width / 2.0, cursor - h_bc)
            canvas.setFont(normal, max(5, tam1 - 1))
            canvas.setFillColor(colors.HexColor("#333333"))
            canvas.drawCentredString(cx, cursor - h_bc - h_cod_txt * 0.9, cod)
        except Exception:
            canvas.setFont(normal, max(5, tam1 - 1))
            canvas.setFillColor(colors.black)
            canvas.drawCentredString(cx, cursor - h_bc, f"ERR: {cod}")
        cursor -= h_bc + h_cod_txt + GAP

    # Fila inferior: ubicacion izquierda / precio derecha.
    if has_ubicacion:
        canvas.setFont(normal, tam_ubic)
        canvas.setFillColor(colors.HexColor("#444444"))
        texto_ubicacion = ubicacion
        max_ubic_w = (LABEL_W * 0.58) - margen_h
        if canvas.stringWidth(texto_ubicacion, normal, tam_ubic) > max_ubic_w:
            while texto_ubicacion and canvas.stringWidth(texto_ubicacion + "..", normal, tam_ubic) > max_ubic_w:
                texto_ubicacion = texto_ubicacion[:-1].rstrip()
            texto_ubicacion = (texto_ubicacion + "..") if texto_ubicacion else ".."
        canvas.drawString(margen_h, bottom_y, texto_ubicacion)

    if has_precio:
        ptxt = f"${precio}" if not precio.startswith("$") else precio
        canvas.setFont(bold, tam_precio)
        canvas.setFillColor(colors.black)
        # La ubicación ocupa el 58% izquierdo; el precio se centra en el sector
        # derecho con margen extra para no caer en el área no imprimible.
        zona_ini = (LABEL_W * 0.58 + GAP) if has_ubicacion else (LABEL_W * 0.45)
        x_precio = calcular_x_precio(canvas, ptxt, bold, tam_precio, zona_ini)
        canvas.drawCentredString(x_precio, bottom_y, ptxt)
