"""Run menu 7 against a temporary Venus layout, without network or system services."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

import pytest

DRIVER = Path(__file__).resolve().parents[1] / "dbus-serialbattery"
RESOURCE = "qml/plugin/v3.80_21.json"
PLUGIN = "data/apps/enabled/dbus-serialbattery/gui-v2/dbus-serialbattery.json"
APP = "data/apps/dbus-serialbattery"
pytestmark = pytest.mark.skipif(not shutil.which("bash") or os.name != "posix", reason="Requires POSIX shell tools")


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


@pytest.fixture
def install(tmp_path):
    root = tmp_path
    opt = root / "opt/victronenergy"
    templates = opt / "service-templates"
    templates.mkdir(parents=True)
    write(opt / "serial-starter/run-service.sh", "# mock")
    write(root / "mounts", f"test {templates} overlay rw 0 0\n")
    write(root / "data/apps/overlay-fs/overlay-fs.conf", "# mock")
    write(root / "data/apps/overlay-fs/add-app-and-directory.sh", "exit 0\n")
    write(root / "data/node-red/flows.json", "[]")
    write(root / "data/apps/enabled/other/gui-v2/other.json", "other")
    package = root / "venus-os_dbus-serialbattery-tfx-custom/dbus-serialbattery"
    for name in (
        "install.sh",
        "tfx-legacy.sha256",
        "restart.sh",
        "disable.sh",
        "uninstall.sh",
        "config.default.ini",
        "service/run",
        "service/log/run",
        "start-serialbattery.sh",
        RESOURCE,
    ):
        write(package / name, (DRIVER / name).read_text())
    for name in ("battery.py", "dbushelper.py", "utils.py", "bms/daly.py"):
        write(package / name, "# fixture\n")
    write(package / "dbus-serialbattery.py", "BMS_TYPE=['Daly']\ndef validate_config_values(): return True\n")
    for name in ("enable.sh", "custom-gui-install.sh", "custom-gui-uninstall.sh"):
        write(package / name, 'touch "$ROOT/unexpected"; exit 1\n')

    def redirect(text):
        return (
            text.replace("/data/", str(root / "data") + "/")
            .replace("/opt/victronenergy", str(opt))
            .replace("/proc/mounts", str(root / "mounts"))
            .replace(" /service/", " " + str(root / "service") + "/")
            .replace('Path("/service")', f'Path("{root}/service")')
        )

    write(package / "functions.sh", redirect((DRIVER / "functions.sh").read_text()))
    menu = (DRIVER / "install.sh").read_text().split('[[ -n "$version" ]] || exit 1')[0]
    write(root / "menu", redirect(menu) + "\nexit 99\n")

    def shim(name, body):
        path = root / "bin" / name
        write(path, "#!/bin/bash\n" + body + "\n")
        path.chmod(0o755)

    shim("df", 'echo header; echo "disk 999 1 998"')
    shim("curl", 'if [[ "$1" == -s ]]; then echo dummy; else cp "$ROOT/archive.tgz" "${!#}"; fi')
    shim("svc", '[[ "$1" == -t && "$2" == "$ROOT/service/dbus-serialbattery.ttyUSB0" ]] || exit 1; touch "$ROOT/restarted"')
    write(
        root / "bin/dbus.py",
        """
import os
from pathlib import Path
class SystemBus:
    def get_name_owner(self, name):
        return str((Path(os.environ['ROOT'])/'restarted').exists())
    def get_object(self, owner, path):
        return owner
class Interface:
    def __init__(self, *args): pass
    def GetItems(self, timeout):
        values = {'/DeviceInstance':1, '/Connected':1, '/Alarms/BmsCable':0, '/ProductName':'Daly',
                  '/Soc':50, '/Dc/0/Voltage':53, '/System/NrOfCellsPerBattery':16,
                  '/Diagnostics/SuccessfulPolls':4, '/Diagnostics/ConsecutiveFailures':0}
        values.update({'/Voltages/Cell%d'%i:3.2 for i in range(1,17)})
        return {k:{'Value':v} for k,v in values.items()}
""",
    )

    def run(version="v3.90~19", fail=False, cli=False):
        write(opt / "version", version + "\n")
        with tarfile.open(root / "archive.tgz", "w:gz") as archive:
            archive.add(package, arcname=package.parent.name + "/" + package.name)
        env = dict(os.environ, ROOT=str(root), PATH=str(root / "bin") + os.pathsep + os.environ["PATH"], PYTHONPATH=str(root / "bin"))
        result = subprocess.run(["bash", "menu"] + (["--tfx"] if cli else []), cwd=root, env=env, text=True, input="7\ny\n", capture_output=True, timeout=25)
        assert (result.returncode != 0) == fail, result.stdout + result.stderr
        assert not (root / "unexpected").exists()
        assert (root / "data/node-red/flows.json").read_text() == "[]"
        assert (root / "data/apps/enabled/other/gui-v2/other.json").read_text() == "other"
        return result

    return run, package, shim


@pytest.mark.parametrize("version", ["v3.80~21", "v3.80", "v3.90~19"])
def test_first_install(tmp_path, install, version):
    run, _, _ = install
    run(version, cli=version == "v3.80")
    plugin = tmp_path / PLUGIN
    assert plugin.read_bytes() == (DRIVER / RESOURCE).read_bytes()
    assert plugin.stat().st_mode & 0o777 == 0o644
    assert "GUI_INSTALL_CUSTOMIZATIONS = True" in (tmp_path / APP / "config.ini").read_text()


def test_older_firmware_reports_missing_api(tmp_path, install):
    run, _, _ = install
    assert "serial support only" in run("v3.80~20").stderr
    assert not (tmp_path / PLUGIN).exists()


@pytest.mark.parametrize("fault", ["page", "resource", "conflict", "late"])
def test_failed_setup(tmp_path, install, fault):
    run, package, shim = install
    plugin = tmp_path / PLUGIN
    if fault == "conflict":
        write(plugin, "custom")
    elif fault == "late":
        shim("ln", "exit 1")
    else:
        data = json.loads((package / RESOURCE).read_text())
        if fault == "page":
            data["integrations"][0]["productId"] = "0x1234"
        else:
            data["resource"] = "invalid"
        write(package / RESOURCE, json.dumps(data))
    run(fail=True)
    assert not (tmp_path / APP).exists()
    if fault == "conflict":
        assert plugin.read_text() == "custom"
    else:
        assert not plugin.exists()


@pytest.mark.parametrize("custom", [True, False])
def test_update_never_installs_or_replaces_gui(tmp_path, install, custom):
    run, package, _ = install
    run()
    app = tmp_path / APP
    plugin = tmp_path / PLUGIN
    if custom:
        write(plugin, "local customization")
    else:
        plugin.unlink()
        write(app / "config.ini", "[DEFAULT]\nGUI_INSTALL_CUSTOMIZATIONS = False\n")
    write(app / "gui-v2/custom.qml", "local")
    write(app / "utils.py", "# old\n")
    write(package / RESOURCE, "invalid plugin must be ignored on updates")
    (tmp_path / "service/dbus-serialbattery.ttyUSB0").mkdir(parents=True)

    def snapshot():
        return [
            (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns) if p.exists() else None
            for p in (plugin, app / RESOURCE, app / "config.ini", app / "gui-v2/custom.qml")
        ]

    before = snapshot()
    run()
    assert (tmp_path / "restarted").exists()
    assert (app / "utils.py").read_bytes() == (package / "utils.py").read_bytes()
    assert snapshot() == before


@pytest.mark.parametrize("failure", [True, False])
def test_matching_preexisting_plugin_survives(tmp_path, install, failure):
    run, _, shim = install
    plugin = tmp_path / PLUGIN
    write(plugin, (DRIVER / RESOURCE).read_text())
    before = plugin.stat()
    if failure:
        shim("ln", "exit 1")
    run(fail=failure)
    assert plugin.read_bytes() == (DRIVER / RESOURCE).read_bytes()
    assert plugin.stat().st_ino == before.st_ino
    assert plugin.stat().st_mtime_ns == before.st_mtime_ns


def test_serial_daly_package():
    assert sorted(p.name for p in (DRIVER / "bms").glob("*.py")) == ["daly.py"]
    assert not list(DRIVER.glob("standalone*"))
    assert not list(DRIVER.rglob("*.zip"))
    assert (DRIVER / RESOURCE).is_file()
    assert not (DRIVER / "ext/can").exists()


@pytest.mark.parametrize("restart_fails", [False, True])
def test_cleanup_after_health_checks(tmp_path, install, restart_fails):
    import hashlib

    run, package, shim = install
    run()
    app = tmp_path / APP
    assert not (app / "tfx-legacy.sha256").exists()
    (tmp_path / "service/dbus-serialbattery.ttyUSB0").mkdir(parents=True)
    old = "previous package"
    digest = hashlib.sha256(old.encode()).hexdigest()
    manifest = package / "tfx-legacy.sha256"
    files = ("standalone_serialbattery.py", "standalone_serialbattery_test.py", "bms/jkbms_pb.py", "ext/unused/test.zip", "utils_can.py", "ext/link/custom.py")
    rows = [row for row in manifest.read_text().splitlines() if row[66:] not in files]
    write(manifest, "\n".join(rows + [digest + "  " + name for name in files]) + "\n")
    for name in files[:4]:
        write(app / name, old)
    write(app / "utils_can.py", "user modified")
    write(tmp_path / "external/custom.py", old)
    (app / "ext/link").symlink_to(tmp_path / "external", target_is_directory=True)
    write(app / "bms/local.py", old)
    write(app / "utils.py", "# old\n")
    if restart_fails:
        shim("svc", "exit 1")
    run(fail=restart_fails)
    backup = next((tmp_path / "data").glob("tfx-backup-*/dbus-serialbattery"))
    for name in files[:4]:
        assert (backup / name).read_text() == old
        assert (app / name).exists() == restart_fails
    assert (app / "utils_can.py").read_text() == "user modified"
    assert (app / "bms/local.py").read_text() == old
    assert (tmp_path / "external/custom.py").read_text() == old
    assert (app / "utils.py").read_text() == ("# old\n" if restart_fails else "# fixture\n")
