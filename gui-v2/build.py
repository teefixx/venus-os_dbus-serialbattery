"""Repack TFX pages with the shipped Qt translation catalogs. Requires PySide6."""

import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile

from PySide6.QtCore import QFile, QLibraryInfo, QResource

src = Path(__file__).resolve().parent
target = src.parent / "dbus-serialbattery/qml/plugin/v3.80_21.json"
plugin = json.loads(target.read_text())
plugin.update(version="1.4", requiredGuiPluginsVersion="1.0")
with tempfile.TemporaryDirectory() as work:
    folder = Path(work)
    old = str(folder / "previous.rcc")
    Path(old).write_bytes(base64.b64decode(plugin["resource"]))
    if not QResource.registerResource(old):
        raise ValueError("Cannot open translation archive")
    entries = []
    for url in plugin["translations"] + [item["url"] for item in plugin["integrations"]]:
        name = url.split("/")[-1]
        if name.endswith(".qm"):
            handle = QFile(url[3:])
            if not handle.open(QFile.ReadOnly):
                raise ValueError(url)
            data = bytes(handle.readAll())
            handle.close()
        else:
            data = (src / name).read_bytes()
        (folder / name).write_bytes(data)
        entries.append(f"<file>{name}</file>")
    QResource.unregisterResource(old)
    (folder / "app.qrc").write_text('<RCC><qresource prefix="/dbus_serialbattery">' + "".join(entries) + "</qresource></RCC>")
    rcc = Path(QLibraryInfo.path(QLibraryInfo.LibraryExecutablesPath)) / "rcc"
    subprocess.run(
        [str(rcc), "--binary", "--compress-algo", "zlib", "-o", "app.rcc", "app.qrc"],
        cwd=work,
        check=True,
        env=dict(os.environ, QT_RCC_SOURCE_DATE_OVERRIDE="1", SOURCE_DATE_EPOCH="1"),
    )
    plugin["resource"] = base64.b64encode((folder / "app.rcc").read_bytes()).decode()
target.write_text(json.dumps(plugin, indent=4) + "\n")
