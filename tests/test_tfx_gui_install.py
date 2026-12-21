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
PREVIOUS = "data/apps/dbus-serialbattery"
APP = PREVIOUS + "-tfx"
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
            .replace("/tmp/venus-data.tar.gz", str(root / "archive.tgz"))
            .replace("/proc/mounts", str(root / "mounts"))
            .replace(" /service/", " " + str(root / "service") + "/")
            .replace('Path("/service")', f'Path("{root}/service")')
        )

    write(package / "install.sh", redirect((DRIVER / "install.sh").read_text()))
    write(package / "functions.sh", redirect((DRIVER / "functions.sh").read_text()))
    menu = (DRIVER / "install.sh").read_text().split('[[ -n "$version" ]] || exit 1')[0]
    write(root / "menu", redirect(menu) + "\nexit 99\n")

    def shim(name, body):
        path = root / "bin" / name
        write(path, "#!/bin/bash\n" + body + "\n")
        path.chmod(0o755)

    shim("df", 'echo header; echo "disk 999 1 998"')
    shim("curl", 'if [[ "$1" == -s ]]; then echo dummy; else cp "$ROOT/archive.tgz" "${!#}"; fi')
    shim(
        "svc",
        """
[[ "$1" == -t && "$2" == "$ROOT/service/dbus-serialbattery.ttyUSB"[01] ]] || exit 1
echo "${2##*.}" >> "$ROOT/restarted"
if [[ "$2" == *.ttyUSB1 && -f "$ROOT/fail-once" ]]; then
    mv "$ROOT/fail-once" "$ROOT/failed"
    exit 1
fi
""",
    )
    write(
        root / "bin/dbus.py",
        """
import os
from pathlib import Path
class SystemBus:
    def get_name_owner(self, name):
        port = name.split('.')[-1]
        log = Path(os.environ['ROOT'])/'restarted'
        count = log.read_text().splitlines().count(port) if log.exists() else 0
        return f'{port}_{count}'
    def get_object(self, owner, path):
        return owner
class Interface:
    def __init__(self, owner, interface): self.instance = int(owner.split('_')[0][-1]) + 1
    def GetItems(self, timeout):
        values = {'/DeviceInstance':self.instance, '/Connected':1, '/Alarms/BmsCable':0, '/ProductName':'Daly',
                  '/Soc':50, '/Dc/0/Voltage':53, '/System/NrOfCellsPerBattery':16,
                  '/Diagnostics/SuccessfulPolls':4, '/Diagnostics/ConsecutiveFailures':0}
        values.update({'/Voltages/Cell%d'%i:3.2 for i in range(1,17)})
        return {k:{'Value':v} for k,v in values.items()}
""",
    )

    def run(version="v3.90~19", fail=False, cli=False, local=None):
        write(opt / "version", version + "\n")
        with tarfile.open(root / "archive.tgz", "w:gz") as archive:
            archive.add(package, arcname=package.name if local else package.parent.name + "/" + package.name)
        env = dict(os.environ, ROOT=str(root), PATH=str(root / "bin") + os.pathsep + os.environ["PATH"], PYTHONPATH=str(root / "bin"))
        args = [local, str(root / "usb.ini")] if local else (["--tfx"] if cli else [])
        result = subprocess.run(["bash", "menu"] + args, cwd=root, env=env, text=True, input="7\ny\n", capture_output=True, timeout=25)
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
    assert not (tmp_path / PREVIOUS).exists()
    (saved,) = (tmp_path / "data/apps").glob("dbus-serialbattery-tfx.????-??-??")
    assert (saved / "overlay-fs.conf").read_text() == "# mock"
    assert f"/{APP}/start-serialbattery.sh" in (tmp_path / "opt/victronenergy/service-templates/dbus-serialbattery/run").read_text()
    assert f"/{APP}/dbus-serialbattery.py" in (tmp_path / APP / "start-serialbattery.sh").read_text()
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
def test_two_daly_update_preserves_other_files_and_backups(tmp_path, install, restart_fails):
    run, package, _ = install
    run()
    app = tmp_path / APP
    for port in ("ttyUSB0", "ttyUSB1"):
        (tmp_path / "service" / f"dbus-serialbattery.{port}").mkdir(parents=True)
    previous = tmp_path / "data/tfx-backup-previous/dbus-serialbattery/config.ini"
    write(previous, "prior backup")
    write(app / "utils.py", "# old\n")
    write(app / "local.txt", "local")
    write(app / "custom-gui-install.sh", "# local helper")
    if restart_fails:
        write(tmp_path / "fail-once", "")
    run(fail=restart_fails, cli=True)
    sequence = ["ttyUSB0", "ttyUSB1"]
    assert (tmp_path / "restarted").read_text().splitlines() == sequence + (sequence[::-1] if restart_fails else [])
    assert previous.read_text() == "prior backup"
    (backup,) = (tmp_path / "data/apps").glob("dbus-serialbattery-tfx.????-??-??*/utils.py")
    assert backup.read_text() == "# old\n"
    assert (app / "utils.py").read_text() == (backup if restart_fails else package / "utils.py").read_text()
    assert (app / "local.txt").read_text() == "local"
    assert (app / "custom-gui-install.sh").read_text() == "# local helper"


@pytest.mark.parametrize("fault", ["none", "second", "linked", "conflict", "unknown"])
def test_move_existing_tfx(tmp_path, install, fault):
    run, _, shim = install
    shim("date", "echo 2026-12-21")
    run()
    old, new = tmp_path / PREVIOUS, tmp_path / APP
    new.rename(old)
    backup = tmp_path / (APP + ".2026-12-21.2")
    write(old / "utils.py", "# previous\n")
    write(old / "config.ini", "[DEFAULT]\nBMS_TYPE = Daly\n")
    write(old / "local.txt", "retained")
    for name in [
        "start-serialbattery.sh",
        "service/run",
        "enable.sh",
        "disable.sh",
        "uninstall.sh",
        "functions.sh",
        "custom-gui-install.sh",
        "custom-gui-uninstall.sh",
    ]:
        data = (DRIVER / name).read_text().replace("/" + APP, str(old))
        write(old / name, data)
    conf = old / "config.ini"
    inode = conf.stat().st_ino
    plugin = tmp_path / PLUGIN
    write(plugin, "my plugin")
    boot = tmp_path / "data/rc.local"
    write(boot, f"bash {old}/enable.sh --boot > {old}/startup.log 2>&1\n# {old}.2026-12-19\n")
    template = tmp_path / "opt/victronenergy/service-templates/dbus-serialbattery/run"
    launchers = [template]
    for port in ("ttyUSB0", "ttyUSB1"):
        actual = tmp_path / "var/volatile/services" / f"dbus-serialbattery.{port}"
        actual.mkdir(parents=True)
        link = tmp_path / "service" / actual.name
        link.parent.mkdir(exist_ok=True)
        link.symlink_to(actual, target_is_directory=True)
        launchers.append(link / "run")
    for path in launchers:
        write(path, (old / "service/run").read_text())
        path.chmod(0o755)
    if fault == "second":
        write(tmp_path / "fail-once", "")
    elif fault == "linked":
        launchers[-1].unlink()
        launchers[-1].symlink_to(template)
    elif fault == "conflict":
        write(new / "keep", "preserved")
    elif fault == "unknown":
        write(old / "install.sh", "unrecognized installer")
    run(fail=fault != "none")
    active = new if fault == "none" else old
    assert old.exists() == (active == old)
    assert (active / "config.ini").stat().st_ino == inode
    assert (active / "local.txt").read_text() == "retained"
    assert plugin.read_text() == "my plugin"
    assert boot.read_text() == f"bash {active}/enable.sh --boot > {active}/startup.log 2>&1\n# {old}.2026-12-19\n"
    assert f"{active}/dbus-serialbattery.py" in (active / "start-serialbattery.sh").read_text()
    for path in [*launchers, active / "service/run"]:
        assert f"{active}/start-serialbattery.sh" in path.read_text()
    assert all(path.stat().st_mode & 0o111 for path in launchers)
    if fault in ("none", "second"):
        assert (backup / "utils.py").read_text() == "# previous\n"
        assert (backup / "config.ini").read_bytes() == (active / "config.ini").read_bytes()
        assert str(old) in (backup / ".tfx-paths/rc.local").read_text()
        assert len(list((backup / ".tfx-paths").glob("*.run"))) == 3
    else:
        assert not (tmp_path / "restarted").exists()
    if fault == "none":
        run(cli=True)
        assert (tmp_path / (APP + ".2026-12-21.3/config.ini")).is_file()
        assert (backup / "utils.py").read_text() == "# previous\n"
    elif fault == "conflict":
        assert (new / "keep").read_text() == "preserved"
    else:
        assert not new.exists()
        assert (old / "utils.py").read_text() == "# previous\n"


def test_local_tfx_archive(tmp_path, install):
    run, _, shim = install
    shim("curl", "exit 1")
    write(tmp_path / "usb.ini", "[DEFAULT]\nBMS_TYPE = Daly\n")
    run(local="--tfx-local")
    active = tmp_path / APP / "config.ini"
    assert active.read_bytes() == (tmp_path / "usb.ini").read_bytes()
    (tmp_path / "service/dbus-serialbattery.ttyUSB0").mkdir(parents=True)
    write(tmp_path / "usb.ini", "do not import on update")
    run(local="--local")
    assert active.read_text() == "[DEFAULT]\nBMS_TYPE = Daly\n"
    (backup,) = (tmp_path / "data/apps").glob("dbus-serialbattery-tfx.*/config.ini")
    assert backup.read_bytes() == active.read_bytes()
    assert not (tmp_path / PREVIOUS).exists()
