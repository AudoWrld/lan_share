import argparse
import importlib
import io
import json
import os
import re
import secrets
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

APP_NAME = "LANShare"
TITLE = "LAN Share"
DEFAULT_PORT = 8765
LOCK_PORT = 47653


def bundle_root():
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def data_dir():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def redirect_output(data):
    log = open(data / "lanshare.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = log
    sys.stderr = log


def settings_module(root):
    explicit = os.environ.get("DJANGO_SETTINGS_MODULE")
    if explicit:
        return explicit
    config = root / "app_config.json"
    if config.exists():
        try:
            return json.loads(config.read_text(encoding="utf-8"))["settings"]
        except (ValueError, KeyError):
            pass
    manage = root / "manage.py"
    if manage.exists():
        match = re.search(
            r"DJANGO_SETTINGS_MODULE['\"]\s*,\s*['\"]([\w.]+)['\"]",
            manage.read_text(encoding="utf-8"),
        )
        if match:
            return match.group(1)
    raise SystemExit("Could not determine the Django settings module")


def secret_key(data):
    path = data / "secret.key"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(50), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def port_is_free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("0.0.0.0", port))
        except OSError:
            return False
    return True


def pick_port(preferred):
    for port in range(preferred, preferred + 50):
        if port_is_free(port):
            return port
    raise SystemExit("No free port found")


def acquire_lock():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", LOCK_PORT))
        sock.listen(1)
    except OSError:
        sock.close()
        return None
    return sock


def run_cleanup():
    from django.core.management import call_command

    try:
        call_command("cleanup_files", stdout=io.StringIO())
    except Exception:
        pass


def start_cleanup_loop():
    def loop():
        while True:
            time.sleep(3600)
            run_cleanup()

    threading.Thread(target=loop, daemon=True).start()


def load_application(module):
    import django
    from django.conf import settings
    from django.core.management import call_command

    django.setup()
    call_command("migrate", interactive=False, verbosity=0)
    run_cleanup()
    target = (
        getattr(settings, "ASGI_APPLICATION", None)
        or f"{module.split('.')[0]}.asgi.application"
    )
    path, attr = target.rsplit(".", 1)
    application = getattr(importlib.import_module(path), attr)
    if "django.contrib.staticfiles" in settings.INSTALLED_APPS:
        from django.contrib.staticfiles.handlers import ASGIStaticFilesHandler

        application = ASGIStaticFilesHandler(application)
    return application


class Backend:
    def __init__(self, application, port):
        import uvicorn

        config = uvicorn.Config(
            application,
            host="0.0.0.0",
            port=port,
            log_level="warning",
            lifespan="off",
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def start(self, timeout=20):
        self.thread.start()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.server.started:
                return
            if not self.thread.is_alive():
                break
            time.sleep(0.05)
        raise SystemExit("The sharing service failed to start")

    def stop(self):
        self.server.should_exit = True
        self.thread.join(timeout=5)


def icon_file():
    for base in (bundle_root(), Path(__file__).resolve().parent):
        path = base / "icon.ico"
        if path.exists():
            return path
    return None


def place_window(window, icon):
    if sys.platform != "win32":
        return
    try:
        for _ in range(50):
            if getattr(window, "native", None) is not None:
                break
            time.sleep(0.1)
        import clr
        from System import Action
        from System.Drawing import Icon, Point, Size
        from System.Windows.Forms import FormStartPosition, FormWindowState, Screen

        form = window.native

        def apply():
            if icon is not None:
                form.Icon = Icon(str(icon))
            form.MaximizeBox = False
            form.WindowState = FormWindowState.Normal
            area = Screen.PrimaryScreen.WorkingArea
            width = min(form.Width, area.Width)
            height = min(form.Height, area.Height)
            form.Size = Size(width, height)
            form.StartPosition = FormStartPosition.Manual
            form.Location = Point(
                area.X + (area.Width - width) // 2,
                area.Y + (area.Height - height) // 2,
            )

        form.Invoke(Action(apply))
    except Exception:
        pass


def open_window(url, data):
    try:
        import webview
    except ImportError:
        return False
    try:
        webview.settings["ALLOW_DOWNLOADS"] = True
    except Exception:
        pass
    icon = icon_file()
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "LANShare.Desktop"
            )
        except Exception:
            pass
    options = {"private_mode": False, "storage_path": str(data / "webview")}
    if icon is not None:
        options["icon"] = str(icon)
    try:
        window = webview.create_window(
            TITLE,
            url,
            width=1180,
            height=760,
            min_size=(420, 560),
            background_color="#0b0f17",
        )
        webview.start(place_window, (window, icon), **options)
    except Exception:
        return False
    return True


def wait_forever():
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        return


def attach_existing(data, browser):
    port_file = data / "port"
    if not port_file.exists():
        return
    url = f"http://127.0.0.1:{port_file.read_text(encoding='utf-8').strip()}"
    if browser or not open_window(url, data):
        webbrowser.open(url)


def parse_args():
    parser = argparse.ArgumentParser(prog=APP_NAME)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--local-data", action="store_true")
    return parser.parse_args()


def main():
    args = parse_args()
    root = bundle_root()
    sys.path.insert(0, str(root))
    data = data_dir()
    if getattr(sys, "frozen", False):
        redirect_output(data)
    lock = acquire_lock()
    if lock is None:
        attach_existing(data, args.browser)
        return
    module = settings_module(root)
    os.environ["DJANGO_SETTINGS_MODULE"] = module
    if not args.local_data:
        os.environ["LANSHARE_DATA"] = str(data)
        os.environ["LANSHARE_SECRET"] = secret_key(data)
    application = load_application(module)
    port = pick_port(args.port)
    (data / "port").write_text(str(port), encoding="utf-8")
    backend = Backend(application, port)
    backend.start()
    start_cleanup_loop()
    url = f"http://127.0.0.1:{port}"
    try:
        if args.browser or not open_window(url, data):
            webbrowser.open(url)
            wait_forever()
    finally:
        backend.stop()
        lock.close()


if __name__ == "__main__":
    main()