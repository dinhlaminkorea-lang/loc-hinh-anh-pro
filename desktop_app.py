#!/usr/bin/env python3
"""Native Desktop launcher for Lọc Hình Ảnh Pro v4.2 (Edge WebView2 / pywebview).

Embeds the FastAPI backend inside a local loopback daemon thread and opens the UI
in a native OS desktop window with Explorer folder picking, reveal-in-Explorer,
native Save As export dialogs, OS Keyring storage, and frozen-safe logging/SSL.
"""

from __future__ import annotations

import argparse
import ctypes
import importlib
import inspect
import json
import multiprocessing
import os
import platform
import secrets
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, Optional

from backend.app_paths import (
    configure_frozen_ssl_certs,
    configure_utf8_stdio,
    get_app_icon_path,
    get_assets_dir,
    get_frontend_dir,
    get_persistent_data_dir,
    is_frozen,
)

APP_VERSION = "4.3.0"
APP_TITLE = "Lọc Hình Ảnh Pro v4.3"
MAX_LOG_BYTES = 1_048_576  # 1 MB


def _get_instance_file() -> Path:
    data_dir = get_persistent_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "desktop_instance.json"


def _resolve_cli_folder(raw: str) -> str:
    clean = (raw or "").strip().strip('"')
    if not clean:
        return ""
    try:
        p = Path(clean).expanduser().resolve()
        if p.exists() and p.is_file():
            p = p.parent
        if p.exists() and p.is_dir():
            return str(p)
    except Exception:
        pass
    return ""


def _try_activate_existing_instance(open_path: str = "") -> bool:
    inst_file = _get_instance_file()
    if not inst_file.exists():
        return False
    try:
        info = json.loads(inst_file.read_text(encoding="utf-8"))
        port = int(info.get("port") or 0)
        token = str(info.get("token") or "")
        if not (1 <= port <= 65535) or not token:
            return False
        body = json.dumps({"token": token, "open_path": open_path}).encode("utf-8")
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/desktop/activate",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        opener = _make_direct_opener()
        with opener.open(req, timeout=1.5) as resp:
            if resp.status == 200:
                return True
    except Exception:
        return False
    return False


def _get_log_path() -> Path:
    data_dir = get_persistent_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "desktop.log"


def _setup_desktop_logging() -> Path:
    """Prevent uvicorn/python crashes under PyInstaller console=False where stdout/stderr are None."""
    log_path = _get_log_path()
    try:
        if log_path.exists() and log_path.stat().st_size > MAX_LOG_BYTES:
            log_path.write_text("", encoding="utf-8")
    except OSError:
        pass

    need_stdout = sys.stdout is None
    need_stderr = sys.stderr is None
    if need_stdout or need_stderr:
        try:
            log_fh = open(log_path, "a", encoding="utf-8", buffering=1, errors="replace")
            if need_stdout:
                sys.stdout = log_fh
            if need_stderr:
                sys.stderr = log_fh
        except OSError:
            devnull = open(os.devnull, "w", encoding="utf-8")
            if need_stdout:
                sys.stdout = devnull
            if need_stderr:
                sys.stderr = devnull
    else:
        configure_utf8_stdio()
    return log_path


def _log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n"
    try:
        log_path = _get_log_path()
        with open(log_path, "a", encoding="utf-8", errors="replace") as fh:
            fh.write(line)
    except OSError:
        pass
    try:
        if sys.stdout is not None:
            sys.stdout.write(line)
            sys.stdout.flush()
    except Exception:
        pass


def _show_fatal_dialog(title: str, message: str) -> None:
    _log(f"FATAL: {title} — {message}")
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)  # MB_ICONERROR
            return
        except Exception:
            pass
    try:
        if sys.stderr is not None:
            sys.stderr.write(f"\n[{title}] {message}\n")
    except Exception:
        pass


def _make_direct_opener() -> urllib.request.OpenerDirector:
    """Bypass OS/corporate HTTP proxies so 127.0.0.1 loopback requests never get hijacked."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _pick_port(preferred_start: int = 18765, preferred_end: int = 18775, allow_preferred: bool = True) -> int:
    if allow_preferred:
        for port in range(preferred_start, preferred_end + 1):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
            finally:
                sock.close()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


class _EmbeddedServer:
    """Runs FastAPI/uvicorn inside a background daemon thread bound strictly to 127.0.0.1."""

    def __init__(self, port: int) -> None:
        self.port = port
        self._server: Any = None
        self._thread: Optional[threading.Thread] = None
        self._error: Optional[BaseException] = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self, timeout_s: float = 20.0) -> None:
        import uvicorn
        from app import app as fastapi_app

        config = uvicorn.Config(
            fastapi_app,
            host="127.0.0.1",
            port=self.port,
            log_config=None,
            access_log=False,
        )
        server = uvicorn.Server(config)
        # Disabling signal handlers is required when uvicorn runs outside the main thread.
        server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
        self._server = server

        def _runner() -> None:
            try:
                server.run()
            except BaseException as exc:  # pragma: no cover
                self._error = exc
                _log(f"Uvicorn server error:\n{traceback.format_exc()}")

        self._thread = threading.Thread(target=_runner, name="lhap-uvicorn", daemon=True)
        self._thread.start()

        opener = _make_direct_opener()
        deadline = time.monotonic() + timeout_s
        health_url = f"{self.base_url}/api/health"
        while time.monotonic() < deadline:
            if self._error is not None:
                raise RuntimeError(f"Máy chủ nội bộ gặp lỗi khi khởi động: {self._error}")
            try:
                with opener.open(health_url, timeout=1.5) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                time.sleep(0.12)
        raise TimeoutError(f"Không thể kết nối máy chủ nội bộ tại {health_url} sau {timeout_s:.0f}s.")

    def stop(self, timeout_s: float = 4.0) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout_s)


def _open_folder_native(path_str: str) -> dict[str, Any]:
    from backend.scanner import is_safe_workspace_path

    raw = (path_str or "").strip()
    if not raw:
        return {"ok": False, "error": "Thiếu đường dẫn cần mở."}
    target = Path(raw).expanduser().resolve()
    if not target.exists():
        return {"ok": False, "error": "Đường dẫn không tồn tại."}
    if not is_safe_workspace_path(target):
        return {"ok": False, "error": "Thư mục hệ thống được bảo vệ."}
    folder = target.parent if target.is_file() else target
    if os.environ.get("LOC_HINH_ANH_NO_OPEN") == "1":
        return {"ok": True, "path": str(folder), "simulated": True}
    try:
        sys_name = platform.system()
        if sys_name == "Windows":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        elif sys_name == "Darwin":
            subprocess.Popen(["open", str(folder)])
        else:
            subprocess.Popen(["xdg-open", str(folder)])
        return {"ok": True, "path": str(folder)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


class DesktopBridge:
    """JS <-> Python bridge exposed as window.pywebview.api.

    All internal attributes start with '_' so pywebview does not attempt to serialize them.
    """

    def __init__(self, port: int, webview_mod: Any) -> None:
        self._port = port
        self._webview = webview_mod
        self._window: Any = None

    def _attach_window(self, window: Any) -> None:
        self._window = window

    def get_env_info(self) -> dict[str, Any]:
        return {
            "desktop": True,
            "platform": platform.system(),
            "frozen": is_frozen(),
            "data_dir": str(get_persistent_data_dir()),
            "log_file": str(_get_log_path()),
        }

    def pick_folder(self, initial_dir: str = "") -> dict[str, Any]:
        if self._window is None:
            return {"path": "", "cancelled": True, "error": "Cửa sổ chưa sẵn sàng."}
        valid_dir = str(Path.home())
        if initial_dir:
            try:
                cand = Path(initial_dir).expanduser().resolve()
                if cand.exists() and cand.is_dir():
                    valid_dir = str(cand)
            except Exception:
                pass
        file_dialog_enum = getattr(self._webview, "FileDialog", None)
        dialog_type = getattr(file_dialog_enum, "FOLDER", None) if file_dialog_enum else None
        if dialog_type is None:
            dialog_type = getattr(self._webview, "FOLDER_DIALOG")
        try:
            result = self._window.create_file_dialog(dialog_type, directory=valid_dir)
        except Exception as exc:
            _log(f"pick_folder error: {exc}")
            return {"path": "", "cancelled": True, "error": str(exc)}
        chosen = ""
        if result:
            chosen = str(result[0]) if isinstance(result, (list, tuple)) else str(result)
        return {"path": chosen, "cancelled": not bool(chosen)}

    def open_in_explorer(self, path: str) -> dict[str, Any]:
        return _open_folder_native(path)

    def open_external_url(self, url: str) -> dict[str, Any]:
        clean = (url or "").strip()
        if not (clean.startswith("https://") or clean.startswith("http://")):
            return {"ok": False, "error": "Chỉ hỗ trợ mở liên kết http/https."}
        try:
            webbrowser.open(clean)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def save_export(self, api_path: str, default_filename: str = "bao-cao.csv") -> dict[str, Any]:
        clean_path = (api_path or "").strip()
        if not clean_path.startswith("/api/export/"):
            return {"ok": False, "error": "Đường dẫn xuất báo cáo không hợp lệ."}
        if self._window is None:
            return {"ok": False, "cancelled": True, "error": "Cửa sổ chưa sẵn sàng."}

        file_dialog_enum = getattr(self._webview, "FileDialog", None)
        dialog_type = getattr(file_dialog_enum, "SAVE", None) if file_dialog_enum else None
        if dialog_type is None:
            dialog_type = getattr(self._webview, "SAVE_DIALOG")

        safe_name = os.path.basename(default_filename or "bao-cao.csv") or "bao-cao.csv"
        try:
            result = self._window.create_file_dialog(
                dialog_type,
                directory=str(Path.home()),
                save_filename=safe_name,
            )
        except Exception as exc:
            _log(f"save_export dialog error: {exc}")
            return {"ok": False, "error": str(exc)}

        if not result:
            return {"ok": False, "cancelled": True}
        chosen = str(result[0]) if isinstance(result, (list, tuple)) else str(result)
        if not chosen:
            return {"ok": False, "cancelled": True}

        url = f"http://127.0.0.1:{self._port}{clean_path}"
        try:
            opener = _make_direct_opener()
            with opener.open(url, timeout=30) as resp:
                if resp.status != 200:
                    return {"ok": False, "error": f"Máy chủ trả về mã {resp.status}."}
                data = resp.read()
            dst = Path(chosen)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
            return {"ok": True, "saved_path": str(dst)}
        except Exception as exc:
            _log(f"save_export write error: {exc}")
            return {"ok": False, "error": str(exc)}


def _run_smoke_test(require_webview: bool, out_path: Optional[str]) -> int:
    report: dict[str, Any] = {
        "ok": False,
        "version": APP_VERSION,
        "frozen": is_frozen(),
        "platform": platform.system(),
        "python": sys.version,
        "checks": {},
        "imports": {},
        "errors": [],
    }
    must_require_desktop = bool(require_webview or is_frozen())

    # 1. Asset checks
    index_html = get_frontend_dir() / "index.html"
    icon_ico = get_assets_dir() / "app_icon.ico"
    report["checks"]["frontend_index_exists"] = index_html.is_file()
    report["checks"]["app_icon_exists"] = icon_ico.is_file()
    if not index_html.is_file():
        report["errors"].append(f"Missing frontend index: {index_html}")
    if not icon_ico.is_file():
        report["errors"].append(f"Missing app icon: {icon_ico}")

    # 2. Import checks
    always_required = ["google.genai", "pillow_heif", "av", "PIL"]
    desktop_optional = ["certifi", "keyring", "webview"]
    for mod_name in always_required + desktop_optional:
        try:
            importlib.import_module(mod_name)
            report["imports"][mod_name] = True
        except Exception as exc:
            report["imports"][mod_name] = f"ERROR: {exc}"
            if mod_name in always_required or (must_require_desktop and mod_name in {"keyring", "webview"}):
                report["errors"].append(f"Import failed for {mod_name}: {exc}")

    # 3. Embedded server HTTP checks
    port = _pick_port(allow_preferred=False)
    server = _EmbeddedServer(port)
    opener = _make_direct_opener()
    try:
        server.start(timeout_s=20.0)
        report["checks"]["server_started"] = True
        report["port"] = port

        with opener.open(f"{server.base_url}/api/health", timeout=5) as r:
            health_body = json.loads(r.read().decode("utf-8"))
            health_ok = (
                r.status == 200
                and health_body.get("version") == APP_VERSION
                and health_body.get("desktop_mode") is True
            )
            report["checks"]["api_health"] = health_ok
            report["health"] = health_body
            if not health_ok:
                report["errors"].append(f"Unexpected /api/health payload: {health_body}")

        with opener.open(f"{server.base_url}/", timeout=5) as r:
            html_txt = r.read().decode("utf-8", errors="replace")
            idx_ok = r.status == 200 and "Lọc Hình Ảnh Pro" in html_txt
            report["checks"]["index_html_served"] = idx_ok
            if not idx_ok:
                report["errors"].append("GET / did not return expected Lọc Hình Ảnh Pro HTML.")

        for ep in ("/api/vision/status", "/api/fs/drives"):
            key = ep.strip("/").replace("/", "_")
            with opener.open(f"{server.base_url}{ep}", timeout=10) as r:
                ep_ok = r.status == 200
                report["checks"][key] = ep_ok
                if not ep_ok:
                    report["errors"].append(f"GET {ep} returned HTTP {r.status}")
    except Exception as exc:
        report["checks"]["server_started"] = False
        report["errors"].append(f"Smoke server error: {exc}\n{traceback.format_exc()}")
    finally:
        server.stop()

    report["ok"] = len(report["errors"]) == 0
    payload_json = json.dumps(report, ensure_ascii=False, indent=2)
    if out_path:
        try:
            out_file = Path(out_path)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(payload_json, encoding="utf-8")
        except Exception as exc:
            _log(f"Failed to write smoke test output {out_path}: {exc}")
    _log(f"Smoke test finished ok={report['ok']}")
    try:
        if sys.stdout is not None:
            print(payload_json)
    except Exception:
        pass
    return 0 if report["ok"] else 1


def _run_desktop_gui(initial_path: str = "") -> int:
    if _try_activate_existing_instance(initial_path):
        _log(f"Activated existing desktop instance (open_path={initial_path!r}).")
        return 0

    try:
        import webview
    except Exception as exc:
        _show_fatal_dialog(
            APP_TITLE,
            f"Thiếu thư viện pywebview để mở cửa sổ Desktop.\n"
            f"Vui lòng chạy: pip install -r requirements-desktop.txt\n\nChi tiết: {exc}",
        )
        return 1

    import app as app_mod

    port = _pick_port()
    token = secrets.token_hex(16)
    app_mod.DESKTOP_INSTANCE_TOKEN = token
    app_mod.INITIAL_OPEN_PATH = initial_path
    inst_file = _get_instance_file()

    server = _EmbeddedServer(port)
    try:
        _log(f"Starting {APP_TITLE} (frozen={is_frozen()}, port={port}, initial_path={initial_path!r})")
        server.start(timeout_s=20.0)
        try:
            inst_file.write_text(json.dumps({"port": port, "token": token, "pid": os.getpid()}), encoding="utf-8")
        except OSError:
            pass
    except Exception as exc:
        _show_fatal_dialog(
            APP_TITLE,
            f"Không thể khởi động máy chủ nội bộ của ứng dụng.\n\n"
            f"Chi tiết: {exc}\nNhật ký: {_get_log_path()}",
        )
        return 1

    try:
        if hasattr(webview, "settings"):
            webview.settings["ALLOW_DOWNLOADS"] = True
            webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True

        bridge = DesktopBridge(port=port, webview_mod=webview)
        window = webview.create_window(
            APP_TITLE,
            server.base_url,
            js_api=bridge,
            width=1320,
            height=780,
            min_size=(1120, 680),
            text_select=True,
            background_color="#f6f4ef",
        )
        bridge._attach_window(window)

        def _activate_window(open_path: str) -> None:
            try:
                if hasattr(window, "restore"):
                    window.restore()
                if hasattr(window, "show"):
                    window.show()
                if sys.platform == "win32":
                    try:
                        hwnd = ctypes.windll.user32.FindWindowW(None, APP_TITLE)
                        if hwnd:
                            ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                            ctypes.windll.user32.SetForegroundWindow(hwnd)
                    except Exception:
                        pass
                if open_path and hasattr(window, "evaluate_js"):
                    js = f"window.__lhapOpenExternalFolder && window.__lhapOpenExternalFolder({json.dumps(open_path)});"
                    window.evaluate_js(js)
            except Exception as exc:
                _log(f"activate_window error: {exc}")

        app_mod.DESKTOP_ACTIVATION_HOOK = _activate_window

        start_kwargs: dict[str, Any] = {}
        try:
            sig = inspect.signature(webview.start)
            params = sig.parameters
        except (TypeError, ValueError):
            params = {}

        if "private_mode" in params:
            start_kwargs["private_mode"] = False
        if "storage_path" in params:
            storage_dir = get_persistent_data_dir() / "webview_profile"
            storage_dir.mkdir(parents=True, exist_ok=True)
            start_kwargs["storage_path"] = str(storage_dir)
        icon_path = get_app_icon_path()
        if "icon" in params and icon_path.exists() and sys.platform != "win32":
            start_kwargs["icon"] = str(icon_path)

        if sys.platform == "win32":
            try:
                webview.start(gui="edgechromium", **start_kwargs)
            except Exception as exc:
                _log(f"edgechromium start failed ({exc}); retrying default webview backend.")
                webview.start(**start_kwargs)
        else:
            webview.start(**start_kwargs)
        return 0
    except Exception as exc:
        _show_fatal_dialog(
            APP_TITLE,
            f"Không thể mở cửa sổ Desktop (Edge WebView2).\n"
            f"Hãy đảm bảo máy Windows đã cài Microsoft Edge WebView2 Runtime.\n\n"
            f"Chi tiết: {exc}\nNhật ký: {_get_log_path()}",
        )
        return 1
    finally:
        app_mod.DESKTOP_ACTIVATION_HOOK = None
        server.stop()
        try:
            if inst_file.exists():
                cur = json.loads(inst_file.read_text(encoding="utf-8"))
                if cur.get("token") == token:
                    inst_file.unlink()
        except Exception:
            pass
        _log("Desktop session closed cleanly.")


def main() -> int:
    _setup_desktop_logging()
    ca = configure_frozen_ssl_certs()
    if ca:
        _log(f"SSL cert bundle configured: {ca}")
    os.environ["LOC_HINH_ANH_DESKTOP"] = "1"

    parser = argparse.ArgumentParser(description=APP_TITLE)
    parser.add_argument("folder", nargs="?", default="", help="Thư mục ảnh/video mở sẵn khi khởi động")
    parser.add_argument("--smoke-test", action="store_true", help="Run headless self-check and exit")
    parser.add_argument(
        "--require-webview",
        action="store_true",
        help="Fail smoke test if pywebview or keyring cannot be imported",
    )
    parser.add_argument("--smoke-test-out", help="Write smoke test JSON report to this file path")
    args = parser.parse_args()

    if args.smoke_test:
        return _run_smoke_test(require_webview=args.require_webview, out_path=args.smoke_test_out)
    initial_path = _resolve_cli_folder(args.folder)
    return _run_desktop_gui(initial_path=initial_path)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
