"""Permite ejecutar la aplicación con ``python -m etiquetas_ga``."""

import sys

from .app import run

if __name__ == "__main__":
    sys.exit(run())
