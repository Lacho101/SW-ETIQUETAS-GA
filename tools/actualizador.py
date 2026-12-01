"""Actualizador de un solo clic para ETIQUETAS GA.

Descarga la última release publicada, reemplaza el ejecutable instalado y
abre la nueva versión con un entorno limpio de variables de PyInstaller.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

APP_NAME = "ETIQUETAS GA.exe"
API_URL = "https://api.github.com/repos/Lacho101/SW-ETIQUETAS-GA/releases/latest"
USER_AGENT = "Actualizador-ETIQUETAS-GA"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOG_PATH = Path(tempfile.gettempdir()) / "actualizador_etiquetas_ga.log"


def registrar(mensaje: str) -> None:
    """Guarda un registro sencillo para diagnosticar fallos."""
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as archivo:
            archivo.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {mensaje}\n")
    except OSError:
        pass


def entorno_limpio() -> dict[str, str]:
    """Quita las variables del bootloader para lanzar otro onefile."""
    entorno = os.environ.copy()
    for clave in list(entorno):
        if (
            clave == "_MEIPASS2"
            or clave.startswith("_PYI_")
            or clave == "PYINSTALLER_RESET_ENVIRONMENT"
        ):
            entorno.pop(clave, None)
    entorno.pop("PYTHONHOME", None)
    entorno.pop("PYTHONPATH", None)
    return entorno


def _agregar_si_existe(carpeta: Path, encontrados: dict[str, Path]) -> None:
    if not carpeta.is_dir():
        return
    try:
        for nombre in (APP_NAME, APP_NAME.lower(), APP_NAME.upper()):
            candidato = carpeta / nombre
            if candidato.is_file():
                encontrados[str(candidato.resolve()).lower()] = candidato.resolve()
    except OSError:
        return


def buscar_app() -> list[Path]:
    """Busca ETIQUETAS GA.exe cerca del actualizador y en carpetas típicas."""
    encontrados: dict[str, Path] = {}
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent

    for carpeta in (base, base.parent):
        _agregar_si_existe(carpeta, encontrados)
        try:
            for sub in carpeta.iterdir():
                if sub.is_dir():
                    _agregar_si_existe(sub, encontrados)
        except OSError:
            pass

    home = Path.home()
    for nombre in (
        "Desktop",
        "Escritorio",
        "Downloads",
        "Descargas",
        "Documents",
        "Documentos",
        "OneDrive",
    ):
        carpeta = home / nombre
        _agregar_si_existe(carpeta, encontrados)
        try:
            for sub in carpeta.iterdir():
                if sub.is_dir():
                    _agregar_si_existe(sub, encontrados)
        except OSError:
            pass

    return list(encontrados.values())


def obtener_asset() -> dict:
    """Devuelve el asset .exe de la aplicación en la última release."""
    req = urllib.request.Request(
        API_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=20) as respuesta:
        datos = json.loads(respuesta.read())

    assets = datos.get("assets", []) or []
    preferidos = [
        a
        for a in assets
        if str(a.get("name", "")).lower() in ("etiquetas.ga.exe", "etiquetas ga.exe")
    ]
    if preferidos:
        return preferidos[0]

    for asset in assets:
        nombre = str(asset.get("name", "")).lower()
        if (
            nombre.endswith(".exe")
            and "actualizador" not in nombre
            and "updater" not in nombre
        ):
            return asset
    raise RuntimeError("La última versión no tiene un ejecutable de la aplicación.")


def descargar(url: str, destino: Path, progreso=None) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=600) as respuesta, open(
        destino, "wb"
    ) as archivo:
        total = int(respuesta.headers.get("Content-Length") or 0)
        hecho = 0
        while True:
            bloque = respuesta.read(256 * 1024)
            if not bloque:
                break
            archivo.write(bloque)
            hecho += len(bloque)
            if progreso:
                progreso(hecho, total)


def proceso_activo() -> bool:
    try:
        resultado = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {APP_NAME}"],
            capture_output=True,
            text=True,
            creationflags=CREATE_NO_WINDOW,
        )
        return APP_NAME.lower() in (resultado.stdout or "").lower()
    except OSError:
        return False


def cerrar_app() -> None:
    subprocess.run(
        ["taskkill", "/IM", APP_NAME, "/F"],
        capture_output=True,
        creationflags=CREATE_NO_WINDOW,
    )
    for _ in range(20):
        if not proceso_activo():
            return
        time.sleep(0.5)


def reemplazar(origen: Path, destino: Path) -> None:
    """Respalda el ejecutable actual y coloca el nuevo, reintentando bloqueos."""
    destino = destino.resolve()
    respaldo = destino.with_name(destino.name + ".bak")
    try:
        if respaldo.exists():
            respaldo.unlink()
        os.replace(destino, respaldo)
    except OSError:
        respaldo = None

    ultimo_error = None
    for _ in range(20):
        try:
            shutil.copy2(origen, destino)
            return
        except PermissionError as exc:
            ultimo_error = exc
            time.sleep(0.5)

    if respaldo is not None and not destino.exists():
        shutil.copy2(respaldo, destino)
    raise RuntimeError(
        "No se pudo reemplazar el ejecutable. Cierra la aplicación e inténtalo de nuevo."
    ) from ultimo_error


class Ventana(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Actualizador ETIQUETAS GA")
        self.geometry("580x320")
        self.resizable(False, False)
        self._destino: Path | None = None
        self._cola: queue.Queue[tuple] = queue.Queue()

        marco = ttk.Frame(self, padding=18)
        marco.pack(fill="both", expand=True)

        ttk.Label(
            marco,
            text="Actualizador de ETIQUETAS GA",
            font=("Segoe UI", 14, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            marco,
            text="Busca tu ETIQUETAS GA.exe, descarga la última versión y la instala.",
        ).pack(anchor="w", pady=(4, 12))

        fila = ttk.Frame(marco)
        fila.pack(fill="x")
        self.var_ruta = tk.StringVar(value="Buscando la aplicación…")
        ttk.Entry(fila, textvariable=self.var_ruta, state="readonly").pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(fila, text="Buscar…", command=self.elegir).pack(
            side="left", padx=(8, 0)
        )

        self.barra = ttk.Progressbar(marco, mode="determinate", maximum=100)
        self.barra.pack(fill="x", pady=(18, 6))
        self.var_estado = tk.StringVar(value="Listo.")
        ttk.Label(marco, textvariable=self.var_estado).pack(anchor="w")

        botones = ttk.Frame(marco)
        botones.pack(fill="x", pady=(18, 0))
        self.btn_actualizar = ttk.Button(
            botones, text="Actualizar ahora", command=self.actualizar
        )
        self.btn_actualizar.pack(side="right")
        ttk.Button(botones, text="Salir", command=self.destroy).pack(
            side="right", padx=(0, 8)
        )

        self.after(100, self._buscar_inicial)
        self.after(150, self._procesar_cola)

    def _buscar_inicial(self) -> None:
        candidatos = buscar_app()
        if candidatos:
            self._destino = candidatos[0]
            self.var_ruta.set(str(self._destino))
            if len(candidatos) > 1:
                self.var_estado.set(
                    f"Se encontraron {len(candidatos)} copias; se usará la primera. "
                    "Usa «Buscar…» si no es la correcta."
                )
            else:
                self.var_estado.set("Aplicación encontrada. Pulsa «Actualizar ahora».")
        else:
            self.var_ruta.set("No se encontró ETIQUETAS GA.exe")
            self.var_estado.set("Usa «Buscar…» para seleccionar tu ETIQUETAS GA.exe.")
            self.btn_actualizar.state(["disabled"])

    def elegir(self) -> None:
        ruta = filedialog.askopenfilename(
            title="Selecciona ETIQUETAS GA.exe",
            filetypes=[("Ejecutable", "*.exe"), ("Todos los archivos", "*.*")],
        )
        if not ruta:
            return
        self._destino = Path(ruta).resolve()
        self.var_ruta.set(str(self._destino))
        self.var_estado.set("Aplicación seleccionada. Pulsa «Actualizar ahora».")
        self.btn_actualizar.state(["!disabled"])

    def actualizar(self) -> None:
        if not self._destino:
            messagebox.showwarning(
                "Actualizador", "Primero selecciona ETIQUETAS GA.exe."
            )
            return
        self.btn_actualizar.state(["disabled"])
        self.barra["value"] = 0
        self.var_estado.set("Consultando la última versión…")
        threading.Thread(target=self._trabajo, daemon=True).start()

    def _trabajo(self) -> None:
        try:
            asset = obtener_asset()
            url = asset["browser_download_url"]
            tamano = int(asset.get("size") or 0)
            nombre = asset.get("name", "ETIQUETAS.GA.exe")
            destino_tmp = (
                Path(tempfile.gettempdir()) / f"ga_update_{os.getpid()}_{nombre}"
            )
            registrar(f"Descargando {url}")

            def progreso(hecho: int, total: int) -> None:
                self._cola.put(("progreso", hecho, total))

            descargar(url, destino_tmp, progreso)
            if tamano and destino_tmp.stat().st_size != tamano:
                raise RuntimeError("La descarga quedó incompleta. Inténtalo de nuevo.")

            self._cola.put(("estado", "Cerrando la aplicación…"))
            cerrar_app()
            self._cola.put(("estado", "Reemplazando el ejecutable…"))
            reemplazar(destino_tmp, self._destino)
            try:
                destino_tmp.unlink()
            except OSError:
                pass

            self._cola.put(("estado", "Abriendo la nueva versión…"))
            subprocess.Popen(
                [str(self._destino)],
                cwd=str(self._destino.parent),
                env=entorno_limpio(),
            )
            registrar("Actualización completada")
            self._cola.put(("ok",))
        except Exception as exc:
            registrar(f"ERROR: {exc}")
            self._cola.put(("error", str(exc)))

    def _procesar_cola(self) -> None:
        try:
            while True:
                evento = self._cola.get_nowait()
                tipo = evento[0]
                if tipo == "progreso":
                    _, hecho, total = evento
                    if total:
                        self.barra["value"] = min(hecho * 100 / total, 100)
                    self.var_estado.set("Descargando la actualización…")
                elif tipo == "estado":
                    self.var_estado.set(evento[1])
                elif tipo == "ok":
                    messagebox.showinfo(
                        "Actualizador",
                        "Actualización completada. La aplicación se está abriendo.",
                    )
                    self.destroy()
                    return
                elif tipo == "error":
                    messagebox.showerror("Actualizador", evento[1])
                    self.btn_actualizar.state(["!disabled"])
                    self.var_estado.set(
                        "Error. Revisa el mensaje e inténtalo de nuevo."
                    )
        except queue.Empty:
            pass
        self.after(150, self._procesar_cola)


def main() -> None:
    registrar("Inicio del actualizador")
    Ventana().mainloop()


if __name__ == "__main__":
    main()
