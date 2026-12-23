"""Constantes globales de la aplicaciÃ³n."""

from reportlab.lib.units import mm

APP_NAME = "Generador Etiquetas GA"

# â”€â”€ Dimensiones de la etiqueta â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
LABEL_W_MM = 51.20
LABEL_H_MM = 25.00
LABEL_W = LABEL_W_MM * mm
LABEL_H = LABEL_H_MM * mm

# â”€â”€ VersiÃ³n y actualizaciones â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
VERSION = "4.1.2"
GITHUB_REPO = "Lacho101/SW-ETIQUETAS-GA"
UPDATE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"

# â”€â”€ Fuentes disponibles para el PDF â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
FUENTES_PDF = {
    "Helvetica": ("Helvetica-Bold", "Helvetica"),
    "Arial": ("Helvetica-Bold", "Helvetica"),
    "Times": ("Times-Bold", "Times-Roman"),
    "Courier": ("Courier-Bold", "Courier"),
}
