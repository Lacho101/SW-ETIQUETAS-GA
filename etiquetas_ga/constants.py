"""Constantes globales de la aplicación."""

from reportlab.lib.units import mm

APP_NAME = "Generador Etiquetas GA"

# ── Dimensiones de la etiqueta ────────────────────────────────────────────────
LABEL_W_MM = 51.20
LABEL_H_MM = 25.00
LABEL_W = LABEL_W_MM * mm
LABEL_H = LABEL_H_MM * mm

# ── Versión y actualizaciones ─────────────────────────────────────────────────
VERSION = "2.2.3"
GITHUB_REPO = "Lacho101/SW-ETIQUETAS-GA"
UPDATE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"

# ── Fuentes disponibles para el PDF ───────────────────────────────────────────
FUENTES_PDF = {
    "Helvetica": ("Helvetica-Bold", "Helvetica"),
    "Arial": ("Helvetica-Bold", "Helvetica"),
    "Times": ("Times-Bold", "Times-Roman"),
    "Courier": ("Courier-Bold", "Courier"),
}
