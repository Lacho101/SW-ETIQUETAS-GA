#!/usr/bin/env python3
"""Lanzador compatible con el nombre histórico del ejecutable.

Se conserva este archivo (y su nombre) para que PyInstaller y los accesos
directos existentes sigan funcionando. Toda la lógica vive en ``etiquetas_ga``.
"""

import sys

from etiquetas_ga.app import run

if __name__ == "__main__":
    sys.exit(run())
