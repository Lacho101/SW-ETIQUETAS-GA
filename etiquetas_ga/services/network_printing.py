"""Impresión en red local (cliente/servidor) para etiquetas.

Usa solo librería estándar. El servidor expone un endpoint HTTP simple que
acepta un PDF y lo imprime con el mismo motor GDI que la impresión local
(SumatraPDF como respaldo sin auto-rotación). El descubrimiento se hace por
broadcast UDP.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import queue
import secrets
import socket
import subprocess
import tempfile
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import quote, unquote, urlparse

from .printing import _ErrorImpresion, _imprimir_gdi, get_printers

DEFAULT_PORT = 8765
DISCOVERY_PORT = 8766
DISCOVERY_REQUEST = b"GA_ETIQUETAS_DISCOVER_V1"
DISCOVERY_PREFIX = b"GA_ETIQUETAS_OFFER_V1:"
MAX_PDF_BYTES = 20 * 1024 * 1024  # 20 MB
REMOTE_SCHEME = "netprint"

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class NetworkPrintError(RuntimeError):
    """Error de impresión en red con mensaje apto para mostrar al usuario."""


def is_remote_printer(value: str) -> bool:
    return str(value or "").startswith(f"{REMOTE_SCHEME}://")


def encode_remote_printer(host: str, port: int, printer: str, pc_name: str = "") -> str:
    host = (host or "").strip()
    printer = quote((printer or "").strip(), safe="")
    pc = quote((pc_name or "").strip(), safe="")
    return f"{REMOTE_SCHEME}://{host}:{int(port)}/{printer}?pc={pc}"


def decode_remote_printer(value: str) -> dict[str, str | int]:
    raw = str(value or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme != REMOTE_SCHEME or not parsed.hostname or not parsed.port:
        raise NetworkPrintError("La impresora remota seleccionada no es válida.")
    printer = unquote(parsed.path.lstrip("/"))
    if not printer:
        raise NetworkPrintError("La impresora remota no tiene nombre.")
    pc_name = ""
    if parsed.query:
        for part in parsed.query.split("&"):
            if part.startswith("pc="):
                pc_name = unquote(part[3:])
                break
    return {
        "host": parsed.hostname,
        "port": int(parsed.port),
        "printer": printer,
        "pc_name": pc_name,
    }


def format_remote_label(printer: str, pc_name: str, host: str) -> str:
    base = printer.strip() or "(impresora)"
    origin = (pc_name or host or "PC remota").strip()
    return f"{base} ({origin})"


def _token_for(secret: str, nonce: str) -> str:
    key = (secret or "").encode("utf-8")
    msg = (nonce or "").encode("utf-8")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def _safe_eq(a: str, b: str) -> bool:
    return hmac.compare_digest((a or "").encode("utf-8"), (b or "").encode("utf-8"))


def _find_sumatra() -> str | None:
    candidates = [
        os.path.join(os.getcwd(), "SumatraPDF.exe"),
        r"C:\Program Files\SumatraPDF\SumatraPDF.exe",
        r"C:\Program Files (x86)\SumatraPDF\SumatraPDF.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\SumatraPDF\SumatraPDF.exe"),
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return None


def _imprimir_en_servidor(pdf_path: str, printer: str, copies: int = 1) -> None:
    """Imprime en el PC servidor con la misma orientación que en el PC local.

    La impresión local usa GDI directo sobre la configuración de la impresora
    (tamaño y orientación de la etiqueta). SumatraPDF rota por defecto las
    páginas apaisadas 90°, por eso se usa GDI primero y SumatraPDF solo como
    respaldo con ``disable-auto-rotation``.
    """
    copies = max(1, int(copies or 1))
    try:
        for _ in range(copies):
            _imprimir_gdi(pdf_path, printer)
        return
    except _ErrorImpresion as exc:
        if not exc.reintentable:
            # Ya se envió parte del trabajo: reintentar duplicaría etiquetas.
            raise NetworkPrintError(f"No se pudo imprimir: {exc}") from exc
        detalle = str(exc)
    except Exception as exc:
        detalle = str(exc)

    try:
        _run_sumatra_print(pdf_path, printer, copies=copies)
    except NetworkPrintError as exc:
        raise NetworkPrintError(
            f"No se pudo imprimir en «{printer}» ({detalle}). Respaldo SumatraPDF: {exc}"
        ) from exc


def _run_sumatra_print(pdf_path: str, printer: str, copies: int = 1) -> None:
    sumatra = _find_sumatra()
    if not sumatra:
        raise NetworkPrintError(
            "No se encontró SumatraPDF en el PC que comparte la impresora. "
            "Instala SumatraPDF o coloca SumatraPDF.exe junto a la aplicación."
        )
    copies = max(1, int(copies or 1))
    for _ in range(copies):
        cmd = [
            sumatra,
            "-silent",
            "-print-to",
            printer,
            "-print-settings",
            # La etiqueta es apaisada (51,20 x 25,00 mm); sin esto SumatraPDF
            # la gira 90° para ajustarla a una hoja vertical.
            "disable-auto-rotation,shrink",
            "-exit-when-done",
            pdf_path,
        ]
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=120,
            creationflags=_CREATE_NO_WINDOW,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()
            detail = detail[:300] if detail else f"código {completed.returncode}"
            raise NetworkPrintError(f"SumatraPDF no pudo imprimir: {detail}")


class PrintQueue:
    """Cola de impresión: un trabajo a la vez."""

    def __init__(self, worker: Callable[[dict], None]):
        self._worker = worker
        self._queue: queue.Queue[dict] = queue.Queue()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="netprint-queue")

    def start(self) -> None:
        if not self._thread.is_alive():
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._queue.put({"_stop": True})

    def enqueue(self, job: dict) -> dict:
        done = threading.Event()
        result: dict[str, object] = {}

        def _callback(ok: bool, message: str = "") -> None:
            result["ok"] = ok
            result["message"] = message
            done.set()

        job = dict(job)
        job["_callback"] = _callback
        self._queue.put(job)
        if not done.wait(timeout=180):
            raise NetworkPrintError("La impresora remota tardó demasiado en responder.")
        if not result.get("ok"):
            raise NetworkPrintError(str(result.get("message") or "Error de impresión remota."))
        return result

    def _run(self) -> None:
        while not self._stop.is_set():
            job = self._queue.get()
            try:
                if job.get("_stop"):
                    return
                callback = job.get("_callback")
                try:
                    self._worker(job)
                    if callable(callback):
                        callback(True, "OK")
                except Exception as exc:
                    if callable(callback):
                        callback(False, str(exc))
            finally:
                self._queue.task_done()
def _json_bytes(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


class _PrintHandler(BaseHTTPRequestHandler):
    server_version = "GAEtiquetasPrint/1.0"

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        # Silencioso por defecto; el UI puede registrar si se desea.
        return

    def _send_json(self, status: int, payload: dict) -> None:
        body = _json_bytes(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            raise NetworkPrintError("Falta el contenido del PDF.")
        if length > MAX_PDF_BYTES:
            raise NetworkPrintError("El PDF es demasiado grande para la impresión en red.")
        data = self.rfile.read(length)
        if len(data) != length:
            raise NetworkPrintError("No se recibió el PDF completo.")
        return data

    def _check_auth(self) -> None:
        server: NetworkPrintServer = self.server  # type: ignore[assignment]
        secret = server.secret
        if not secret:
            raise NetworkPrintError("El servidor no tiene una clave compartida configurada.")
        nonce = self.headers.get("X-GA-Nonce", "")
        token = self.headers.get("X-GA-Token", "")
        if not nonce or not token:
            raise PermissionError("Falta la clave compartida.")
        expected = _token_for(secret, nonce)
        if not _safe_eq(token, expected):
            raise PermissionError("La clave compartida es incorrecta.")

    def do_GET(self) -> None:  # noqa: N802
        server: NetworkPrintServer = self.server  # type: ignore[assignment]
        if self.path == "/printers":
            try:
                self._check_auth()
            except PermissionError as exc:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": str(exc)})
                return
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            printers = [p for p in get_printers() if isinstance(p, str) and p.strip()]
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "pc_name": server.pc_name,
                    "port": server.server_port,
                    "printers": printers,
                },
            )
            return
        if self.path == "/ping":
            self._send_json(HTTPStatus.OK, {"ok": True, "app": "Generador Etiquetas GA"})
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "No encontrado."})

    def do_POST(self) -> None:  # noqa: N802
        server: NetworkPrintServer = self.server  # type: ignore[assignment]
        if self.path != "/print":
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "No encontrado."})
            return
        try:
            self._check_auth()
            content_type = (self.headers.get("Content-Type") or "").lower()
            if "application/pdf" not in content_type:
                raise NetworkPrintError("Solo se aceptan archivos PDF.")
            printer = unquote(self.headers.get("X-GA-Printer", "")).strip()
            if not printer:
                raise NetworkPrintError("No se indicó la impresora.")
            copies_raw = self.headers.get("X-GA-Copies", "1")
            try:
                copies = max(1, min(99, int(copies_raw)))
            except Exception:
                copies = 1
            allowed = set(get_printers())
            if printer not in allowed:
                raise NetworkPrintError("La impresora solicitada no existe en este PC.")

            pdf_bytes = self._read_body()
            # Validación mínima de PDF.
            if not pdf_bytes.startswith(b"%PDF"):
                raise NetworkPrintError("El archivo recibido no es un PDF válido.")

            job = {"printer": printer, "copies": copies, "pdf_bytes": pdf_bytes}
            server.print_queue.enqueue(job)
            self._send_json(HTTPStatus.OK, {"ok": True, "message": "Impresión enviada."})
        except PermissionError as exc:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": str(exc)})
        except NetworkPrintError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": f"Error interno: {exc}"})


class NetworkPrintServer(ThreadingHTTPServer):
    def __init__(self, host: str, port: int, secret: str, pc_name: str = ""):
        super().__init__((host, port), _PrintHandler)
        self.secret = secret
        self.pc_name = pc_name or socket.gethostname()
        self.print_queue = PrintQueue(self._handle_job)
        self.print_queue.start()

    def _handle_job(self, job: dict) -> None:
        printer = str(job["printer"])
        copies = int(job.get("copies") or 1)
        pdf_bytes = job["pdf_bytes"]
        tmp_path = ""
        try:
            fd, tmp_path = tempfile.mkstemp(prefix="ga_netprint_", suffix=".pdf")
            with os.fdopen(fd, "wb") as fh:
                fh.write(pdf_bytes)
            _imprimir_en_servidor(tmp_path, printer, copies=copies)
        finally:
            if tmp_path:
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
def _get_local_ip() -> str:
    # No hace conexión real; solo sirve para elegir la interfaz de salida.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


class DiscoveryResponder:
    """Responde a broadcasts UDP anunciando este servidor."""

    def __init__(self, port: int, secret: str, pc_name: str, discovery_port: int = DISCOVERY_PORT):
        self.port = port
        self.secret = secret
        self.pc_name = pc_name
        self.discovery_port = discovery_port
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="netprint-discovery")

    def start(self) -> None:
        if not self._thread.is_alive():
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        # Empujar el socket para desbloquear recvfrom en Windows.
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.sendto(b"", ("127.0.0.1", self.discovery_port))
        except Exception:
            pass

    def _run(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", self.discovery_port))
            sock.settimeout(1.0)
            while not self._stop.is_set():
                try:
                    data, addr = sock.recvfrom(1024)
                except socket.timeout:
                    continue
                except Exception:
                    break
                if data != DISCOVERY_REQUEST:
                    continue
                payload = {
                    "port": self.port,
                    "pc_name": self.pc_name,
                    "host": _get_local_ip(),
                }
                message = DISCOVERY_PREFIX + _json_bytes(payload)
                try:
                    sock.sendto(message, addr)
                except Exception:
                    continue
        finally:
            try:
                sock.close()
            except Exception:
                pass


class NetworkPrintManager:
    """Gestiona servidor + descubrimiento en segundo plano."""

    def __init__(self):
        self.server: NetworkPrintServer | None = None
        self._server_thread: threading.Thread | None = None
        self._discovery: DiscoveryResponder | None = None
        self.port: int | None = None

    @property
    def running(self) -> bool:
        return self._server_thread is not None and self._server_thread.is_alive()

    def start(self, secret: str, port: int = DEFAULT_PORT) -> tuple[str, int]:
        if not (secret or "").strip():
            raise NetworkPrintError("Debes configurar una clave compartida para compartir impresoras.")
        if self.running:
            return (self.server.pc_name if self.server else socket.gethostname(), int(self.port or port))

        pc_name = socket.gethostname()
        last_exc: Exception | None = None
        server: NetworkPrintServer | None = None
        for candidate in [int(port)] + ([DEFAULT_PORT] if int(port) != DEFAULT_PORT else []):
            try:
                server = NetworkPrintServer("0.0.0.0", candidate, secret=secret, pc_name=pc_name)
                port = candidate
                break
            except Exception as exc:
                last_exc = exc
                server = None
        if server is None:
            raise NetworkPrintError(f"No se pudo iniciar el servidor de impresión: {last_exc}")

        self.server = server
        self.port = port
        self._server_thread = threading.Thread(target=server.serve_forever, daemon=True, name="netprint-http")
        self._server_thread.start()
        self._discovery = DiscoveryResponder(port=port, secret=secret, pc_name=pc_name)
        self._discovery.start()
        return (pc_name, port)

    def stop(self) -> None:
        if self._discovery is not None:
            self._discovery.stop()
            self._discovery = None
        if self.server is not None:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception:
                pass
            try:
                self.server.print_queue.stop()
            except Exception:
                pass
        self.server = None
        self._server_thread = None
        self.port = None


def _local_broadcast_addresses() -> list[str]:
    addrs = {"255.255.255.255"}
    try:
        host = socket.gethostname()
        _name, _aliases, ips = socket.gethostbyname_ex(host)
        for ip in ips:
            parts = ip.split(".")
            if len(parts) == 4:
                addrs.add(".".join(parts[:3] + ["255"]))
    except Exception:
        pass
    return list(addrs)


def discover_servers(timeout: float = 1.5, discovery_port: int = DISCOVERY_PORT) -> list[dict[str, object]]:
    """Busca servidores por broadcast UDP. Devuelve lista de {host, port, pc_name}."""
    found: dict[tuple[str, int], dict[str, object]] = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(0.3)
        targets = [(addr, discovery_port) for addr in _local_broadcast_addresses()]
        for target in targets:
            try:
                sock.sendto(DISCOVERY_REQUEST, target)
            except Exception:
                continue
        if not targets:
            try:
                sock.sendto(DISCOVERY_REQUEST, ("127.0.0.1", discovery_port))
            except Exception:
                pass
        deadline = time.time() + max(0.2, float(timeout))
        while time.time() < deadline:
            remaining = deadline - time.time()
            sock.settimeout(max(0.1, min(0.3, remaining)))
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except Exception:
                break
            if not data.startswith(DISCOVERY_PREFIX):
                continue
            try:
                payload = json.loads(data[len(DISCOVERY_PREFIX):].decode("utf-8"))
            except Exception:
                continue
            host = str(payload.get("host") or addr[0]).strip()
            try:
                port = int(payload.get("port") or DEFAULT_PORT)
            except Exception:
                port = DEFAULT_PORT
            pc_name = str(payload.get("pc_name") or host).strip()
            found[(host, port)] = {"host": host, "port": port, "pc_name": pc_name}
    finally:
        try:
            sock.close()
        except Exception:
            pass
    return list(found.values())
def _post_print(host: str, port: int, secret: str, printer: str, pdf_path: str, copies: int = 1, timeout: float = 15.0) -> dict:
    import urllib.error
    import urllib.request

    if not os.path.exists(pdf_path):
        raise NetworkPrintError("No se encontró el PDF a enviar.")
    with open(pdf_path, "rb") as fh:
        body = fh.read()
    if not body:
        raise NetworkPrintError("El PDF a enviar está vacío.")
    if len(body) > MAX_PDF_BYTES:
        raise NetworkPrintError("El PDF es demasiado grande para enviarlo por la red.")
    if not body.startswith(b"%PDF"):
        raise NetworkPrintError("El archivo a enviar no parece un PDF válido.")

    nonce = secrets.token_hex(16)
    token = _token_for(secret, nonce)
    url = f"http://{host}:{int(port)}/print"
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/pdf")
    req.add_header("X-GA-Nonce", nonce)
    req.add_header("X-GA-Token", token)
    req.add_header("X-GA-Printer", quote(printer, safe=""))
    req.add_header("X-GA-Copies", str(max(1, min(99, int(copies or 1)))))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read() or b""
        try:
            payload = json.loads(raw.decode("utf-8", errors="replace"))
            msg = str(payload.get("error") or payload.get("message") or exc.reason)
        except Exception:
            msg = exc.reason or f"HTTP {exc.code}"
        if exc.code in (401, 403):
            raise NetworkPrintError("La clave compartida es incorrecta.") from exc
        raise NetworkPrintError(msg) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        raise NetworkPrintError(
            f"No se pudo conectar con el PC remoto ({host}:{port}). "
            f"Verifica que esté encendido, en la misma red y compartiendo impresoras. Detalle: {reason}"
        ) from exc
    except TimeoutError as exc:
        raise NetworkPrintError(
            f"Tiempo de espera agotado al conectar con {host}:{port}."
        ) from exc
    except Exception as exc:
        raise NetworkPrintError(f"No se pudo enviar la impresión: {exc}") from exc

    try:
        payload = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception:
        payload = {"ok": True, "message": "Impresión enviada."}
    if not payload.get("ok", True):
        raise NetworkPrintError(str(payload.get("error") or "Error de impresión remota."))
    return payload


def fetch_remote_printers(host: str, port: int, secret: str, timeout: float = 3.0) -> list[str]:
    import urllib.error
    import urllib.request

    nonce = secrets.token_hex(16)
    token = _token_for(secret, nonce)
    url = f"http://{host}:{int(port)}/printers"
    req = urllib.request.Request(url, method="GET")
    req.add_header("X-GA-Nonce", nonce)
    req.add_header("X-GA-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise NetworkPrintError("La clave compartida es incorrecta.")
        raise NetworkPrintError(f"El PC remoto respondió con error ({exc.code}).")
    except Exception as exc:
        raise NetworkPrintError(f"No se pudo consultar el PC remoto: {exc}")
    try:
        payload = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception:
        raise NetworkPrintError("Respuesta inválida del PC remoto.")
    printers = payload.get("printers") or []
    return [str(p) for p in printers if str(p).strip()]


def send_remote_print(printer_uri: str, secret: str, pdf_path: str, copies: int = 1) -> None:
    info = decode_remote_printer(printer_uri)
    _post_print(
        host=str(info["host"]),
        port=int(info["port"]),
        secret=secret,
        printer=str(info["printer"]),
        pdf_path=pdf_path,
        copies=copies,
    )
