import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import PyInstaller.__main__

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def settings_module():
    explicit = os.environ.get("DJANGO_SETTINGS_MODULE")
    if explicit:
        return explicit
    text = (ROOT / "manage.py").read_text(encoding="utf-8")
    match = re.search(r"DJANGO_SETTINGS_MODULE['\"]\s*,\s*['\"]([\w.]+)['\"]", text)
    if not match:
        raise SystemExit("Could not determine the Django settings module")
    return match.group(1)


def main():
    module = settings_module()
    os.environ["DJANGO_SETTINGS_MODULE"] = module
    sys.path.insert(0, str(ROOT))
    import django
    from django.conf import settings

    django.setup()
    roots = {
        "django",
        "channels",
        "asgiref",
        "uvicorn",
        "websockets",
        "qrcode",
        "webview",
    }
    roots.add(module.split(".")[0])
    roots.update(app.split(".")[0] for app in settings.INSTALLED_APPS)
    roots = sorted(r for r in roots if importlib.util.find_spec(r))

    config = HERE / "app_config.json"
    config.write_text(json.dumps({"settings": module}), encoding="utf-8")

    args = [
        str(HERE / "lanshare_desktop.py"),
        "--name",
        "LANShare",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "build"),
        "--specpath",
        str(ROOT / "build"),
        "--paths",
        str(ROOT),
        "--icon",
        str(HERE / "icon.ico"),
        "--add-data",
        f"{config}{os.pathsep}.",
        "--add-data",
        f"{HERE / 'icon.ico'}{os.pathsep}.",
    ]
    for name in roots:
        args += ["--collect-all", name]
    PyInstaller.__main__.run(args)


if __name__ == "__main__":
    main()
