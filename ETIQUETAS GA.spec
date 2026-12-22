# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = []
# ReportLab carga los módulos de códigos de barra de forma dinámica.
hiddenimports += collect_submodules('reportlab.graphics.barcode')


# Incluir SumatraPDF.exe si está en la carpeta del proyecto (para imprimir en red).
_datas = [('icono.ico', '.'), ('carga.png', '.')]
if os.path.exists('SumatraPDF.exe'):
    _datas.append(('SumatraPDF.exe', '.'))

a = Analysis(
    ['ETIQUETAS GA.PY'],
    pathex=[],
    binaries=[],
    datas=_datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ETIQUETAS GA',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icono.ico'],
)
