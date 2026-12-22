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
PLUGIN = "data/apps/enabled/dbus_serialbattery/gui-v2/dbus_serialbattery.json"
PREVIOUS = "data/apps/dbus-serialbattery"
APP = "data/apps/dbus-serialbattery-tfx"
pytestmark = pytest.mark.skipif(not shutil.which("bash") or os.name != "posix", reason="Requires POSIX shell tools")


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def add_service(root, port="ttyUSB0"):
    template = root / "opt/victronenergy/service-templates/dbus-serialbattery/run"
    write(root / "service" / f"dbus-serialbattery.{port}/run", template.read_text())
    write(root / "service" / f"dbus-serialbattery.{port}/log/run", (DRIVER / "service/log/run").read_text())


def mock_log(root, name, pid):
    current = root / "var/log" / name / "current"
    write(current, "logging")
    fd = root / "proc" / pid / "fd" / name
    fd.parent.mkdir(parents=True, exist_ok=True)
    if not fd.is_symlink():
        fd.symlink_to(current)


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
            .replace("/var/volatile/services", str(root / "var/volatile/services"))
            .replace('Path("/proc")', f'Path("{root}/proc")')
            .replace('Path("/dev")', f'Path("{root}/dev")')
            .replace('Path("/var/log")', f'Path("{root}/var/log")')
            .replace("dev.is_char_device()", "dev.is_file()")
            .replace("/proc/mounts", str(root / "mounts"))
            .replace(" /service/", " " + str(root / "service") + "/")
            .replace('Path("/service")', f'Path("{root}/service")')
        )

    write(package / "service/run", redirect((DRIVER / "service/run").read_text()))
    write(
        package / "restart.sh",
        redirect((DRIVER / "restart.sh").read_text()).replace("time.sleep(", "fake_sleep(").replace("import time", "def fake_sleep(seconds): pass"),
    )
    # Advance the update deadline deterministically without a real two-minute outage.
    clock = (
        "import time\nclass Clock:\n    now = 0\n    def monotonic(self): return self.now\n    def sleep(self, seconds): self.now += seconds\ntime = Clock()"
    )
    write(package / "install.sh", redirect((DRIVER / "install.sh").read_text()).replace("import time\nimport dbus", clock + "\nimport dbus"))
    write(package / "functions.sh", redirect((DRIVER / "functions.sh").read_text()))
    menu = (DRIVER / "install.sh").read_text().split('[[ -n "$version" ]] || exit 1')[0]
    write(root / "menu", redirect(menu) + "\nexit 99\n")

    def shim(name, body):
        path = root / "bin" / name
        write(path, "#!/bin/bash\n" + body + "\n")
        path.chmod(0o755)

    shim(
        "svstat",
        'if [[ -e "$1/stopped" ]]; then echo "$1: down 1 seconds"; elif [[ -e "$ROOT/discovered" ]]; then echo "up (pid 2)"; else echo "up (pid 1)"; fi',
    )
    shim("df", 'echo header; echo "disk 999 1 998"')
    shim("curl", 'if [[ "$1" == -s ]]; then echo dummy; else cp "$ROOT/archive.tgz" "${!#}"; fi')
    shim(
        "svc",
        """
if [[ "$1" == -t && "$2" == "$ROOT/service/serial-starter" ]]; then
    test -s "$ROOT/data/conf/serial-starter.d/dbus-serialbattery.conf" || exit 1
    echo discover >> "$ROOT/discovered"
    if [[ -f "$ROOT/connected" ]]; then
        for n in 0 1; do
            dir="$ROOT/service/dbus-serialbattery.ttyUSB$n"
            mkdir -p "$dir/log" "$ROOT/proc/2/fd" "$ROOT/var/log/${dir##*/}"
            cp "$ROOT/opt/victronenergy/service-templates/dbus-serialbattery/log/run" "$dir/log/run"
            touch "$ROOT/var/log/${dir##*/}/current"
            ln -s "$ROOT/var/log/${dir##*/}/current" "$ROOT/proc/2/fd/${dir##*/}"
            cp "$ROOT/opt/victronenergy/service-templates/dbus-serialbattery/run" "$dir/run"
        done
    fi
    exit 0
fi
[[ "$2" == "$ROOT/service/dbus-serialbattery.ttyUSB"[01] ]] || exit 1
# A supervised stop starts a new probe cycle. Explicit up would race GPS/VE.Direct.
[[ "$1" == -d ]] || { touch "$ROOT/unexpected"; exit 1; }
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
class DBusException(Exception): pass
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
        values = {'/Serial': 'PACK'+str(self.instance), '/DeviceInstance':self.instance, '/Connected':1, '/Alarms/BmsCable':0,
                  '/ProductName':'Daly', '/ProductId':0xBA77, '/Manufacturer':'Daly',
                  '/Soc':50, '/Dc/0/Voltage':53, '/System/NrOfCellsPerBattery':16,
                  '/Diagnostics/SuccessfulPolls':4, '/Diagnostics/ConsecutiveFailures':0}
        values.update({'/Voltages/Cell%d'%i:3.2 for i in range(1,17)})
        return {k:{'Value':v} for k,v in values.items()}
""",
    )

    def run(version="v3.90~19", fail=False, cli=False, local=None, answer="y", entry="menu"):
        write(opt / "version", version + "\n")
        for service in (root / "service").glob("dbus-serialbattery.*"):
            if not (root / "mock-logs").exists():
                mock_log(root, service.name, "2")
        with tarfile.open(root / "archive.tgz", "w:gz") as archive:
            archive.add(package, arcname=package.name if local else package.parent.name + "/" + package.name)
        env = dict(os.environ, ROOT=str(root), PATH=str(root / "bin") + os.pathsep + os.environ["PATH"], PYTHONPATH=str(root / "bin"))
        args = [local, str(root / "usb.ini")] if local else (["--tfx"] if cli else [])
        result = subprocess.run(["bash", entry] + args, cwd=root, env=env, text=True, input=f"7\n{answer}\n", capture_output=True, timeout=25)
        assert (result.returncode != 0) == fail, result.stdout + result.stderr
        assert not (root / "unexpected").exists()
        assert (root / "data/node-red/flows.json").read_text() == "[]"
        assert (root / "data/apps/enabled/other/gui-v2/other.json").read_text() == "other"
        return result

    return run, package, shim


@pytest.mark.parametrize("version", ["v3.80~21", "v3.80", "v3.90~19"])
def test_first_install(tmp_path, install, version):
    run, _, _ = install
    loose = tmp_path / "data/apps/config.ini"
    write(loose, "ignored")
    run(version, cli=version == "v3.80")
    assert loose.read_text() == "ignored"
    assert not (tmp_path / PREVIOUS).exists()
    (saved,) = (tmp_path / "data/apps").glob("dbus-serialbattery-tfx.????-??-??")
    assert (saved / "overlay-fs.conf").read_text() == "# mock"
    assert f"/{APP}/start-serialbattery.sh" in (tmp_path / "opt/victronenergy/service-templates/dbus-serialbattery/run").read_text()
    assert f"/{APP}/dbus-serialbattery.py" in (tmp_path / APP / "start-serialbattery.sh").read_text()
    plugin = tmp_path / PLUGIN
    assert plugin.read_bytes() == (DRIVER / RESOURCE).read_bytes()
    assert plugin.stat().st_mode & 0o777 == 0o644
    config = (tmp_path / APP / "config.ini").read_text()
    assert "GUI_INSTALL_CUSTOMIZATIONS = True" in config
    assert "BATTERY_CAPACITY = 280" in config.splitlines()


@pytest.mark.parametrize("fault", ["general", "cell_voltages", "settings", "wrong_title", "duplicate"])
def test_reject_incomplete_gui(tmp_path, install, fault):
    run, package, _ = install
    data = json.loads((package / RESOURCE).read_text())
    entries = data["integrations"]
    if fault == "wrong_title":
        entries[0]["title"] = entries[1]["title"]
    elif fault == "duplicate":
        entries.append(entries[0])
    else:
        entries.remove(next(entry for entry in entries if entry["title"] == f"dbus_serialbattery_{fault}_title"))
    write(package / RESOURCE, json.dumps(data))
    assert "Missing or invalid GUI v2 page registration" in run(fail=True).stderr
    assert not (tmp_path / APP).exists()
    assert not (tmp_path / PLUGIN).exists()
    assert not (tmp_path / "opt/victronenergy/service-templates/dbus-serialbattery/run").exists()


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
        write(app / "config.ini", "[DEFAULT]\nBATTERY_CAPACITY = 301.5\n")
        write(plugin, "local customization")
    else:
        plugin.unlink()
        write(app / "config.ini", "[DEFAULT]\nGUI_INSTALL_CUSTOMIZATIONS = False\n")
    write(app / "gui-v2/custom.qml", "local")
    write(app / "utils.py", "# old\n")
    write(app / "restart.sh", "# old restart")
    write(app / "battery.py", "# previous battery\n")
    write(package / RESOURCE, "invalid plugin must be ignored on updates")
    add_service(tmp_path)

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
        add_service(tmp_path, port)
    previous = tmp_path / "data/tfx-backup-previous/dbus-serialbattery/config.ini"
    write(previous, "prior backup")
    write(app / "utils.py", "# old\n")
    write(app / "restart.sh", "# old restart")
    write(app / "battery.py", "# previous battery\n")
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
    assert (app / "battery.py").read_text() == ("# previous battery\n" if restart_fails else "# fixture\n")
    assert (app / "restart.sh").read_text() == ("# old restart" if restart_fails else (package / "restart.sh").read_text())
    assert (tmp_path / "discovered").read_text().splitlines() == ["discover"]
    assert (app / "utils.py").read_text() == (backup if restart_fails else package / "utils.py").read_text()
    assert (app / "local.txt").read_text() == "local"
    assert (app / "custom-gui-install.sh").read_text() == "# local helper"


@pytest.mark.parametrize("local", [None, "--tfx-local"])
def test_independent_install_and_update(tmp_path, install, local):
    run, _, shim = install
    shim("date", "echo 2026-12-21")
    old = tmp_path / PREVIOUS
    app = tmp_path / APP
    write(old / "config.ini", "[DEFAULT]\nBMS_TYPE = Daly\nBATTERY_CAPACITY = 246\n")
    write(old / "install.sh", "install_tfx() (\nexit 1\n)\n")
    write(old / "bms/private.py", "# local")
    write(old / "utils.py", "# previous")
    write(tmp_path / "usb.ini", "[DEFAULT]\nBMS_TYPE = Daly\n")
    write(tmp_path / "data/rc.local", "# bash /data/apps/dbus-serialbattery/enable.sh --boot\n")
    write(tmp_path / (PREVIOUS + "_config.ini.backup"), "unrelated")

    def snapshot():
        return {
            p: (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in [old, *old.rglob("*"), tmp_path / "data/rc.local", tmp_path / (PREVIOUS + "_config.ini.backup")]
        }

    before = snapshot()
    run(local=local)
    assert snapshot() == before
    assert not (app / "bms/private.py").exists()
    expected = tmp_path / "usb.ini" if local else old / "config.ini"
    assert (app / "config.ini").read_bytes() == expected.read_bytes()
    assert not (tmp_path / "restarted").exists()
    add_service(tmp_path)
    write(app / "utils.py", "# new installation")
    run(cli=True)
    assert snapshot() == before
    backup = tmp_path / (APP + ".2026-12-21.2")
    assert (backup / "utils.py").read_text() == "# new installation"
    assert not (backup / "bms/private.py").exists()
    assert not (backup / ".tfx-paths").exists()


@pytest.mark.parametrize("kind", ["boot", "service", "template", "link", "foreign_update"])
def test_conflicting_registration_never_modified(tmp_path, install, kind):
    run, _, _ = install
    app, old = tmp_path / APP, tmp_path / PREVIOUS
    write(old / "config.ini", "[DEFAULT]\nBMS_TYPE = Daly\n")
    if kind == "link":
        app.symlink_to(old, target_is_directory=True)
        path = old / "config.ini"
    elif kind == "boot":
        path = tmp_path / "data/rc.local"
        write(path, f"bash {old}/enable.sh --boot\n")
    else:
        if kind == "foreign_update":
            run()
        path = tmp_path / ("opt/victronenergy/service-templates/dbus-serialbattery/run" if kind == "template" else "service/dbus-serialbattery.ttyUSB0/run")
        write(path, f"exec bash {old}/start-serialbattery.sh\n")
    before = path.read_bytes(), path.stat().st_ino
    run(fail=True)
    assert before == (path.read_bytes(), path.stat().st_ino)
    assert (old / "config.ini").read_text() == "[DEFAULT]\nBMS_TYPE = Daly\n"
    assert not (tmp_path / "restarted").exists()
    if kind == "link":
        assert app.is_symlink()
    elif kind != "foreign_update":
        assert not app.exists()


def test_local_tfx_archive(tmp_path, install):
    run, _, shim = install
    shim("curl", "exit 1")
    write(tmp_path / "usb.ini", "[DEFAULT]\nBMS_TYPE = Daly\n")
    run(local="--tfx-local")
    assert (tmp_path / PLUGIN).read_bytes() == (DRIVER / RESOURCE).read_bytes()
    active = tmp_path / APP / "config.ini"
    assert active.read_bytes() == (tmp_path / "usb.ini").read_bytes()
    add_service(tmp_path)
    write(tmp_path / "usb.ini", "do not import on update")
    run(local="--local")
    assert active.read_text() == "[DEFAULT]\nBMS_TYPE = Daly\n"
    (backup,) = (tmp_path / "data/apps").glob("dbus-serialbattery-tfx.*/config.ini")
    assert backup.read_bytes() == active.read_bytes()
    assert not (tmp_path / PREVIOUS).exists()


def old_template(path, package):
    launcher = (package / "service/run").read_text().replace(APP + "/", PREVIOUS + "/")
    write(path / "run", launcher)
    write(path / "log/run", (package / "service/log/run").read_text())
    for script in ("run", "log/run"):
        (path / script).chmod(0o755)
    return launcher


@pytest.mark.parametrize("visible", [True, False])
@pytest.mark.parametrize("late_failure", [True, False])
def test_orphan_template_after_uninstall(tmp_path, install, visible, late_failure):
    run, package, shim = install
    template = tmp_path / "opt/victronenergy/service-templates/dbus-serialbattery"
    original = old_template(template if visible else tmp_path / "hidden", package)
    if not visible:
        write(tmp_path / "data/apps/overlay-fs/add-app-and-directory.sh", 'mv "$ROOT/hidden" "$2/dbus-serialbattery"\n')
    if late_failure:
        shim("ln", "exit 1")
    user_config = tmp_path / "data/apps/config.ini"
    write(user_config, "[DEFAULT]\nBATTERY_CAPACITY = 245\n")
    result = run(fail=late_failure)
    assert user_config.read_text() == "[DEFAULT]\nBATTERY_CAPACITY = 245\n"
    assert not (tmp_path / "restarted").exists()
    (saved,) = (tmp_path / "data/apps").glob("dbus-serialbattery-tfx.????-??-??")
    assert (saved / "service-template/run").read_text() == original
    assert (saved / "service-template/log/run").read_bytes() == (template / "log/run").read_bytes()
    assert (template / "run").read_text() == (original if late_failure else (package / "service/run").read_text())
    assert os.access(template / "run", os.X_OK)
    for item in (APP, PLUGIN, "data/conf/serial-starter.d/dbus-serialbattery.conf"):
        assert (tmp_path / item).exists() != late_failure
    if not late_failure:
        assert "TFX installed for serial discovery" in result.stdout


@pytest.mark.parametrize("conflict", ["old_app", "script", "log", "extra", "link", "active", "registration", "late_service"])
def test_preserve_unowned_template(tmp_path, install, conflict):
    run, package, _ = install
    template = tmp_path / "opt/victronenergy/service-templates/dbus-serialbattery"
    old_template(template, package)
    if conflict == "old_app":
        write(tmp_path / PREVIOUS / "config.ini", "[DEFAULT]\nBMS_TYPE = Daly\n")
    elif conflict == "script":
        write(template / "run", "# different")
    elif conflict == "log":
        write(template / "log/run", "# different")
    elif conflict == "extra":
        write(template / ".private", "extra")
    elif conflict == "link":
        (template / "run").rename(tmp_path / "real-run")
        (template / "run").symlink_to(tmp_path / "real-run")
    elif conflict == "active":
        add_service(tmp_path)
    elif conflict == "registration":
        write(tmp_path / "data/conf/serial-starter.d/dbus-serialbattery.conf", "registered")
    else:
        write(tmp_path / "data/apps/overlay-fs/add-app-and-directory.sh", 'mkdir -p "$ROOT/service/dbus-serialbattery.ttyUSB1"\n')

    def snapshot():
        return {p: (p.lstat().st_ino, p.read_bytes()) for p in template.rglob("*") if p.is_file()}

    before = snapshot()
    result = run(fail=True)
    assert "SerialBattery" in result.stderr
    assert snapshot() == before
    assert not any((tmp_path / name).exists() for name in (APP, PLUGIN, "restarted"))


def test_gui_resource_matches_flashmq_and_has_no_balancer():
    import base64
    import zlib

    plugin = json.loads((DRIVER / RESOURCE).read_text())
    import re

    name = plugin["name"]
    assert re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name)
    assert name == "dbus_serialbattery"
    assert PLUGIN == f"data/apps/enabled/{name}/gui-v2/{name}.json"
    blob = base64.b64decode(plugin["resource"], validate=True)
    assert name.encode("utf-16-be") in blob
    for url in plugin["translations"] + [item["url"] for item in plugin["integrations"]]:
        assert url.startswith(f"qrc:/{name}/")
        assert url.split("/")[-1].encode("utf-16-be") in blob
    pos = int.from_bytes(blob[12:16], "big")
    end = int.from_bytes(blob[16:20], "big")
    pages = []
    while pos < end:
        size = int.from_bytes(blob[pos : pos + 4], "big")
        data = blob[pos + 4 : pos + 4 + size]
        pos += size + 4
        if data[4:5] == b"x":
            data = zlib.decompress(data[4:])
        if b"PluginDevicePage {" in data:
            assert b"import Victron.GuiPlugins" in data and b"root.serviceUid" in data
            assert b"DeviceListPluginPage" not in data and b"Victron.VenusOS" not in data
            assert data in [path.read_bytes() for path in (DRIVER.parent / "gui-v2").glob("*.qml")]
            pages.append(data)
    assert len(pages) == len(plugin["integrations"]) == 3
    assert "TimeToSoc".encode("utf-16-be") not in blob
    assert not list((DRIVER.parent / "gui-v2").glob("*TimeToSoc.qml"))
    assert plugin["version"] == "1.4"
    assert sum(b"component Caption:" in page for page in pages) == 2
    import hashlib

    digest = hashlib.sha256((DRIVER / RESOURCE).read_bytes()).hexdigest()
    assert f'current_gui = "{digest}"' in (DRIVER / "install.sh").read_text()
    assert all(b"PluginItemListView" in page for page in pages)
    general, cells, settings = [next(page for page in pages if title in page) for title in (b"general_title", b"cell_voltages_title", b"settings_title")]
    for page in (general, cells):
        assert b"PluginListSetting" in page and b"PluginQuantityLabel" in page
        assert b"overviewLabelWidth" in page and b"Math.floor" in page
    assert b"wideColumns: 6" in general and b"/CurrentAvg" in general and b"/InstalledCapacity" in general
    assert b"wideColumns: 5" in cells and b"wideColumns: 4" in cells and b"cellVoltageMeanDiff" in cells
    assert [int(i) for i in re.findall(rb"CellRow { firstCell: (\d+) }", cells)] == list(range(1, 33, 4))
    assert b"PluginPalette.color_info" in cells and b"PluginPalette.color_critical" in cells
    assert b"PluginSettingsListHeader" in settings and b"/Io/AllowToDischarge" in settings
    assert settings.count(b"applyItem.setValue(1)") == 1 and b"onAccepted:" in settings and b"reset.checkWriteAccessLevel()" in settings
    combined = b"".join(pages)
    for path in (b"/Info/MaxChargeVoltage", b"/Info/MaxChargeCurrent", b"/Info/MaxDischargeCurrent", b"/TimeToSoC/", b"/Heating"):
        assert path not in combined
    for path in (b"/Balances/", b"/Io/AllowToBalance", b"/Settings/TurnBalancingOff"):
        assert path not in combined
    for path in (b"/Alarms/CellImbalance", b"/Voltages/Cell", b"/System/MOSTemperature"):
        assert path in combined


@pytest.mark.parametrize("mode", ["normal", "foreign", "timeout", "no_ports", "starter_error", "same_pid", "same_owner", "wrong_instance", "wrong_serial"])
def test_discovery_and_restart(tmp_path, install, mode):
    run, package, shim = install
    if mode == "starter_error":
        shim("svc", "exit 1")
    if mode == "same_pid":
        shim("svstat", 'echo "up (pid 1)"')
    if mode != "no_ports":
        write(tmp_path / "connected", "")
    failed = mode in {"starter_error", "same_pid"}
    result = run(fail=failed)
    assert (tmp_path / APP / "config.ini").is_file()
    assert (tmp_path / PLUGIN).is_file()
    if failed:
        assert "startup failed" in result.stderr
        return
    if mode == "no_ports":
        assert "No live Daly" in result.stderr
    else:
        assert "Online: ttyUSB0" in result.stdout and "Online: ttyUSB1" in result.stdout
    if mode == "foreign":
        write(tmp_path / "service/dbus-serialbattery.ttyUSB1/run", "# foreign")
    if mode in {"timeout", "same_owner", "wrong_instance", "wrong_serial"}:
        mock = tmp_path / "bin/dbus.py"
        code = mock.read_text()
        if mode == "timeout":
            code = code.replace("return f'{port}_{count}'", "if count: raise DBusException()\n        return f'{port}_{count}'")
        if mode == "same_owner":
            code = code.replace("{port}_{count}", "{port}_0")
        if mode == "wrong_serial":
            code = code.replace("self.instance = int", "self.owner = owner; self.instance = int").replace("'PACK'+str(self.instance)", "self.owner")
        if mode == "wrong_instance":
            code = code.replace("[-1]) + 1", "[-1]) + 1 + int(owner.split('_')[1])")
        write(mock, code)
    env = dict(os.environ, ROOT=str(tmp_path), PATH=str(tmp_path / "bin") + os.pathsep + os.environ["PATH"], PYTHONPATH=str(tmp_path / "bin"))
    result = subprocess.run(["bash", str(tmp_path / APP / "restart.sh")], env=env, text=True, capture_output=True, timeout=8)
    assert (result.returncode == 0) == (mode == "normal"), result.stdout + result.stderr
    assert (tmp_path / "discovered").read_text().splitlines() == ["discover"]
    log = tmp_path / "restarted"
    if mode in {"foreign", "no_ports"}:
        assert not log.exists()
    else:
        assert log.read_text().splitlines() == (["ttyUSB0", "ttyUSB1"] if mode == "normal" else ["ttyUSB0"])


@pytest.mark.parametrize("fault", ["none", "late", "foreign", "link", "unknown", "badlog"])
def test_replace_runtime_services(tmp_path, install, fault):
    run, package, shim = install
    services = tmp_path / "service"
    services.mkdir()
    first = tmp_path / "var/volatile/services/dbus-serialbattery.ttyUSB7"
    second = services / "dbus-serialbattery.ttyUSB8"
    if fault == "link":
        first = tmp_path / "unrelated" / first.name
    (services / first.name).symlink_to(first)
    original = old_template(first, package)
    old_template(second, package)
    current = (package / "service/run").read_text()
    write(second / "run", current)
    write(first / "supervise/status", "private")
    if fault == "foreign":
        write(second / "run", "foreign")
    if fault == "badlog":
        write(second / "log/run", "foreign")
    if fault == "late":
        shim("ln", "exit 1")
    before = [(d / "run").stat().st_ino for d in (first, second)]
    shim(
        "svstat",
        (
            """
case "$1" in
    *USB7) if [[ -e "$ROOT/stopped" ]]; then echo "down 1 seconds"; else echo "$1: up (pid 23) 3 seconds"; fi ;;
    *USB8) echo "$1: down 3 seconds" ;;
    *) if [[ -e "$ROOT/discovered" ]]; then echo "up (pid 2)"; else echo "up (pid 1)"; fi ;;
esac
"""
            if fault != "unknown"
            else "echo unsupervised"
        ),
    )
    shim(
        "svc",
        """
case "$1:$2" in
    -d:*USB7) touch "$ROOT/stopped" ;;
    -u:*USB7) touch "$ROOT/restored" ;;
    -t:*/serial-starter) touch "$ROOT/discovered" ;;
    *) touch "$ROOT/unexpected"; exit 1 ;;
esac
""",
    )
    run(fail=fault != "none")
    assert (services / first.name).is_symlink()
    assert (first / "supervise/status").read_text() == "private"
    if fault not in ("late", "none"):
        assert not (tmp_path / "stopped").exists()
        assert before == [(d / "run").stat().st_ino for d in (first, second)]
        return
    (saved,) = (tmp_path / "data/apps").glob("dbus-serialbattery-tfx.????-??-??")
    assert (saved / "services" / first.name / "run").read_text() == original
    assert (saved / "services" / second.name / "run").read_text() == current
    assert (tmp_path / "stopped").exists()
    assert (tmp_path / "restored").exists() == (fault == "late")
    assert (tmp_path / "discovered").exists() == (fault == "none")
    assert (first / "run").read_text() == (original if fault == "late" else current)
    assert (second / "run").read_text() == current


def test_previous_config_and_active_update(tmp_path, install):
    run, _, _ = install
    saved = tmp_path / PREVIOUS / "config.ini"
    saved.parent.mkdir()
    loose = tmp_path / "data/apps/config.ini"
    write(loose, "ignored")
    saved.write_bytes(b"[DEFAULT]\r\n; personal\r\nINVERT_CURRENT_MEASUREMENT = -1\r\nBATTERY_CAPACITY = 310\r\n")
    original = saved.read_bytes()
    result = run()
    assert str(saved) in result.stdout
    active = tmp_path / APP / "config.ini"
    assert active.read_bytes() == saved.read_bytes() == original
    (backup,) = saved.parent.parent.glob("dbus-serialbattery-tfx.*/imported/config.ini")
    assert backup.read_bytes() == original
    assert (tmp_path / PLUGIN).exists()
    add_service(tmp_path)
    write(active, "[DEFAULT]\nBATTERY_CAPACITY = 315\n")
    before = active.read_bytes(), active.stat().st_ino
    result = run()
    assert str(active) in result.stdout
    assert before == (active.read_bytes(), active.stat().st_ino)
    assert saved.read_bytes() == original
    (updated,) = saved.parent.parent.glob("dbus-serialbattery-tfx.*/config.ini")
    assert updated.read_bytes() == active.read_bytes()


@pytest.mark.parametrize("bad", ["empty", "link", "malformed", "disabled", "directory"])
def test_failed_config_import_never_uses_defaults(tmp_path, install, bad):
    run, _, _ = install
    saved = tmp_path / PREVIOUS / "config.ini"
    saved.parent.mkdir()
    loose = tmp_path / "data/apps/config.ini"
    write(loose, "ignored")
    if bad == "link":
        saved.symlink_to(loose)
    elif bad == "directory":
        saved.mkdir()
    else:
        write(saved, {"empty": "", "malformed": "invalid", "disabled": "[DEFAULT]\nSERIAL_STARTER_ENABLED = false\n"}[bad])
    run(fail=True)
    assert saved.exists()
    assert loose.read_text() == "ignored"
    assert not any((tmp_path / name).exists() for name in (APP, PLUGIN, "discovered"))


@pytest.mark.parametrize("case", ["stale", "rollback", "foreign", "live", "changed"])
def test_gui_legacy_link(tmp_path, install, case):
    run, package, shim = install
    entry = tmp_path / "data/apps/enabled/dbus_serialbattery"
    old = tmp_path / PREVIOUS
    other = tmp_path / "foreign"
    target = other if case == "foreign" else old
    entry.symlink_to(target)
    if case == "live":
        old.mkdir()
    elif case == "rollback":
        shim("ln", "exit 1")
    elif case == "changed":
        write(tmp_path / "data/apps/overlay-fs/add-app-and-directory.sh", f'unlink "{entry}" && ln -s "{other}" "{entry}"\n')
    elif case == "stale":
        for port in ("ttyUSB7", "ttyUSB8"):
            folder = tmp_path / "var/volatile/services" / f"dbus-serialbattery.{port}"
            old_template(folder, package)
            write(folder / "run", (package / "service/run").read_text())
            (tmp_path / "service").mkdir(exist_ok=True)
            (tmp_path / "service" / folder.name).symlink_to(folder)
            write(tmp_path / "dev" / port, "")
        shim(
            "svstat",
            """
if [[ "$1" == *ttyUSB* && ! -e "$1/started" ]]; then echo "$1: down 100 seconds, normally up"
elif [[ -e "$ROOT/discovered" ]]; then echo "up (pid 2)"
else echo "up (pid 1)"; fi
""",
        )
        shim(
            "svc",
            """
case "$1:$2" in
    -t:*/serial-starter) touch "$ROOT/discovered" ;;
    -u:*/log) touch "$2/started" ;;
    -u:*ttyUSB[78]) test -f "$2/log/started" || exit 1; touch "$2/started" ;;
    *) exit 1 ;;
esac
""",
        )
    run(fail=case != "stale")
    if case in ("stale", "rollback"):
        (record,) = (tmp_path / "data/apps").glob("dbus-serialbattery-tfx.*/gui-link-target")
        assert record.read_text().strip() == str(old)
    if case == "stale":
        for port in ("ttyUSB7", "ttyUSB8"):
            assert (tmp_path / "service" / f"dbus-serialbattery.{port}" / "started").exists()
        assert not entry.is_symlink()
        assert (tmp_path / PLUGIN).read_bytes() == (package / RESOURCE).read_bytes()
        assert (tmp_path / "discovered").exists()
    else:
        assert os.readlink(entry) == str(other if case == "changed" else target)
        assert not (tmp_path / APP).exists()
        assert not (tmp_path / "discovered").exists()
    assert old.exists() == (case == "live")
    assert not other.exists()


@pytest.mark.parametrize("case", ["stopped", "busy", "excluded", "other", "broken", "foreign", "no_reply", "update"])
def test_supervised_start_and_logging(tmp_path, install, case):
    run, package, shim = install
    port = "ttyUSB0"
    name = "dbus-serialbattery." + port
    service = tmp_path / "service" / name
    if case == "update":
        run()
        add_service(tmp_path)
    else:
        old_template(service, package)
    write(tmp_path / "mock-logs", "")
    write(tmp_path / "dev" / port, "")
    if case == "busy":
        fd = tmp_path / "proc/90/fd/4"
        fd.parent.mkdir(parents=True)
        fd.symlink_to(tmp_path / "dev" / port)
    if case == "other":
        (tmp_path / "service/gps.ttyUSB0").mkdir()
    if case == "foreign":
        write(service / "log/run", "other")
    if case == "no_reply":
        mock = tmp_path / "bin/dbus.py"
        write(mock, mock.read_text().replace("port = name.split", "raise DBusException()\n        port = name.split"))
    shim(
        "svstat",
        """
case "$1" in
    */log) if [[ -e "$ROOT/reopened" ]]; then echo "up (pid 99)"; else echo "up (pid 98)"; fi ;;
    */serial-starter) if [[ -e "$ROOT/discovered" ]]; then echo "up (pid 2)"; else echo "up (pid 1)"; fi ;;
    */gps.*) echo "up (pid 30)" ;;
    *) if [[ -e "$ROOT/started" ]]; then echo "up (pid 7)"; else echo "down 100 seconds, normally up"; fi ;;
esac
""",
    )
    shim(
        "svc",
        """
case "$1:$2" in
    -t:*/serial-starter) touch "$ROOT/discovered" ;;
    -t:*/log)
        touch "$ROOT/reopened"
        if [[ ! -e "$ROOT/broken" ]]; then
            file="$ROOT/var/log/dbus-serialbattery.ttyUSB0/current"
            mkdir -p "$ROOT/proc/99/fd" "$(dirname "$file")"
            touch "$file"
            ln -s "$file" "$ROOT/proc/99/fd/6"
        fi ;;
    -d:*/dbus-serialbattery.ttyUSB0) echo ttyUSB0 >> "$ROOT/restarted" ;;
    -u:*/dbus-serialbattery.ttyUSB0) test -f "$ROOT/reopened" || exit 1; touch "$ROOT/started" ;;
    *) touch "$ROOT/unexpected"; exit 1 ;;
esac
""",
    )
    if case == "broken":
        write(tmp_path / "broken", "")
    if case == "excluded":
        write(tmp_path / "usb.ini", "[DEFAULT]\nEXCLUDED_DEVICES = ttyUSB0\n")
    if case == "update":
        write(tmp_path / "started", "")
    result = run(local="--tfx-local" if case == "excluded" else None, fail=case in ("broken", "foreign", "no_reply"))
    assert (tmp_path / "reopened").exists() == (case != "foreign")
    assert (tmp_path / "started").exists() == (case in ("stopped", "no_reply", "update"))
    if case == "no_reply":
        assert "No live Daly after start" in result.stderr
    if case == "update":
        assert (tmp_path / "restarted").read_text().splitlines() == [port]


@pytest.mark.parametrize("stuck", [False, True])
def test_uninstall_waits_for_logger(tmp_path, install, stuck):
    _, package, shim = install
    app = tmp_path / APP
    shutil.copytree(package, app)
    write(app / "functions.sh", "removeOverlay() { :; }")
    write(app / "custom-gui-uninstall.sh", "exit 0")
    for name in ("disable.sh", "uninstall.sh"):
        script = app / name
        code = script.read_text().replace("/data/", str(tmp_path / "data") + "/").replace(" /service/", " " + str(tmp_path / "service") + "/")
        write(script, code.replace("/var/log/", str(tmp_path / "var/log") + "/"))
    service = tmp_path / "service/dbus-serialbattery.ttyUSB0"
    shutil.copytree(app / "service", service)
    log = tmp_path / "var/log" / service.name / "current"
    write(log, "log")
    shim("sleep", "exit 0")
    shim("svc", 'test "$1" = -d || exit 1; echo "$2" >> "$ROOT/stops"; touch "$2/stopped"')
    shim("svstat", 'if [[ -f "$1/stopped" && ! -f "$1/stuck" ]]; then echo "$1: down 1 seconds"; else echo "$1: up (pid 2)"; fi')
    if stuck:
        write(service / "log/stuck", "")
    env = dict(os.environ, ROOT=str(tmp_path), PATH=str(tmp_path / "bin") + os.pathsep + os.environ["PATH"])
    result = subprocess.run(["bash", str(app / "uninstall.sh")], cwd=tmp_path, env=env, input="y\nn\n", text=True, capture_output=True, timeout=10)
    assert (result.returncode != 0) == stuck, result.stderr
    assert (tmp_path / "stops").read_text().splitlines() == [str(service), str(service / "log")]
    assert log.exists() == app.exists() == stuck


def previous_gui(root, digest):
    import hashlib

    # Substitute a small test payload for a historical resource in the sandbox only.
    text = "legacy GUI " + digest
    menu = root / "venus-os_dbus-serialbattery-tfx-custom/dbus-serialbattery/install.sh"
    assert digest in menu.read_text()
    menu.write_text(menu.read_text().replace(digest, hashlib.sha256(text.encode()).hexdigest()))
    return text


@pytest.mark.parametrize("case", ["stock", "custom", "rollback"])
@pytest.mark.parametrize(
    "digest",
    [
        "50433bc59d068a86777e0e357325be5a07e476ce514a4b46a8667ff13583bfd3",
        "901c8f0c89af3ee38870b6b29c0473a3edab2981fb99fd24e975a3216d693e10",
        "3820a9b24866918c122076d568673a3d4aa82671e321ecddf17568a05492c008",
    ],
)
def test_gui_api_upgrade(tmp_path, install, case, digest):
    run, package, _ = install
    run()
    add_service(tmp_path)
    original = previous_gui(tmp_path, digest)
    embedded = tmp_path / APP / RESOURCE
    active = tmp_path / PLUGIN
    write(embedded, original)
    write(active, "custom" if case == "custom" else original)
    if case == "rollback":
        add_service(tmp_path, "ttyUSB1")
        write(tmp_path / "fail-once", "")
    run(fail=case == "rollback")
    if case == "stock":
        assert active.read_bytes() == embedded.read_bytes() == (package / RESOURCE).read_bytes()
        (saved,) = (tmp_path / "data/apps").glob("dbus-serialbattery-tfx.*/previous-gui.json")
        assert saved.read_text() == original
    else:
        assert active.read_text() == ("custom" if case == "custom" else original)
        assert embedded.read_text() == original


@pytest.mark.parametrize("case", ["empty_dir", "missing_dir", "conflict", "custom", "link", "rollback"])
def test_invalid_hyphenated_gui_update(tmp_path, install, case):
    run, package, _ = install
    run()
    add_service(tmp_path)
    old = tmp_path / "data/apps/enabled/dbus-serialbattery/gui-v2/dbus-serialbattery.json"
    new = tmp_path / PLUGIN
    embedded = tmp_path / APP / RESOURCE
    original = previous_gui(tmp_path, "ac1d9aac1ae6c4505718f2c430408403dbf51de553758b50715c5e1d2adbb8a2")
    new.unlink()
    if case == "missing_dir":
        new.parent.rmdir()
        new.parent.parent.rmdir()
    write(old, original if case != "custom" else "local")
    write(embedded, original)
    if case == "link":
        new.symlink_to(old)
    if case == "conflict":
        write(new, "unrelated")
    if case == "rollback":
        add_service(tmp_path, "ttyUSB1")
        write(tmp_path / "fail-once", "")
    active = tmp_path / APP / "config.ini"
    previous = active.stat().st_ino, active.read_bytes()
    result = run(fail=case in ("conflict", "link", "rollback"))
    assert previous == (active.stat().st_ino, active.read_bytes())
    if case in ("empty_dir", "missing_dir"):
        assert not old.exists()
        assert new.read_bytes() == embedded.read_bytes() == (package / RESOURCE).read_bytes()
        (saved,) = (tmp_path / "data/apps").glob("dbus-serialbattery-tfx.*/previous-gui.json")
        assert saved.read_text() == original
        assert "Requested GUI v2 plugin rescan" in result.stdout
    else:
        assert old.read_text() == ("local" if case == "custom" else original)
        assert embedded.read_text() == original
        assert new.is_symlink() == (case == "link")
        if case == "conflict":
            assert new.read_text() == "unrelated"


def test_menu_uses_downloaded_installer_once(tmp_path, install):
    run, package, shim = install
    latest = package / "install.sh"
    latest.write_text(latest.read_text().replace("Continue with TFX?", "Latest TFX?").replace("> Selected: tfx", "HANDOFF_OK"))
    shim(
        "curl",
        """if [[ "$1" == -s ]]; then echo dummy; exit 0; fi
[[ "$*" == *https://codeload.github.com/teefixx/venus-os_dbus-serialbattery/tar.gz/refs/heads/tfx-custom* ]] || exit 1
echo download >> "$ROOT/downloads"
cp "$ROOT/archive.tgz" "${!#}" """,
    )
    result = run()
    assert result.stdout.count("HANDOFF_OK") == result.stdout.count("Welcome to") == 1
    assert (tmp_path / "downloads").read_text().splitlines() == ["download"]
    assert (tmp_path / APP / "install.sh").read_bytes() == latest.read_bytes()
    assert not list((tmp_path / "data/apps").glob(".tfx-menu.*"))


@pytest.mark.parametrize("case", ["offline", "corrupt", "missing", "profile", "syntax", "old", "cancel", "child_error"])
def test_menu_handoff_stops_safely(tmp_path, install, case):
    run, package, shim = install
    script = package / "install.sh"
    if case == "offline":
        shim("curl", 'if [[ "$1" == -s ]]; then echo dummy; else exit 22; fi')
    elif case == "corrupt":
        shim("curl", 'if [[ "$1" == -s ]]; then echo dummy; else echo broken > "${!#}"; fi')
    elif case == "missing":
        script.unlink()
    elif case == "profile":
        script.write_text(script.read_text().replace("TFX_PROFILE=daly-rs485", "TFX_PROFILE=other"))
    elif case == "syntax":
        script.write_text(script.read_text() + "\nif then\n")
    elif case == "old":
        script.write_text(script.read_text().replace("# TFX menu handoff v1", ""))
    elif case == "child_error":
        script.write_text(script.read_text().replace('echo "> Selected: tfx"', "exit 37"))
    result = run(answer="n" if case == "cancel" else "y", fail=case != "cancel")
    if case == "child_error":
        assert result.returncode == 37
    assert not (tmp_path / APP).exists()
    assert not (tmp_path / PLUGIN).exists()
    assert not (tmp_path / "discovered").exists()
    assert not list((tmp_path / "data/apps").glob(".tfx-*"))


@pytest.mark.parametrize("case", ["first", "update", "cancel", "failure", "extra", "link", "invalid"])
def test_driver_directory_menu(tmp_path, install, case):
    run, package, shim = install
    app = tmp_path / APP
    script = app / "install.sh"
    original = (tmp_path / "menu").read_text()
    if case == "update":
        run()
        add_service(tmp_path)
        previous = (app / "config.ini").read_bytes()
    if case == "link":
        app.mkdir()
        script.symlink_to(tmp_path / "menu")
    else:
        write(script, original if case != "invalid" else "unrelated")
    if case == "extra":
        write(app / ".private", "keep")
    if case == "failure":
        shim("ln", "exit 1")
    result = run(
        entry="menu" if case in ("link", "invalid") else str(script),
        answer="n" if case == "cancel" else "y",
        fail=case in ("failure", "extra", "link", "invalid"),
    )
    assert not (tmp_path / "data/install.sh").exists()
    assert not list(app.glob(".install.sh.*"))
    assert not list((tmp_path / "data/apps").glob(".tfx-menu.*"))
    if case in ("first", "update"):
        assert script.read_bytes() == (package / "install.sh").read_bytes()
        assert (app / "config.ini").is_file()
        if case == "update":
            assert (app / "config.ini").read_bytes() == previous
            assert "Back up, upgrade" in result.stdout
            assert any(f.read_text() == original for f in app.parent.glob("dbus-serialbattery-tfx.*/install.sh"))
        else:
            assert "New installation" in result.stdout
            assert any(f.read_text() == original for f in app.parent.glob("dbus-serialbattery-tfx.*/menu/install.sh"))
    else:
        assert script.read_text() == (original if case != "invalid" else "unrelated")
        assert script.is_symlink() == (case == "link")
        assert not (app / "config.ini").exists()
        if case == "extra":
            assert (app / ".private").read_text() == "keep"


@pytest.mark.parametrize("case", ["delayed", "wrong_instance", "wrong_serial", "missing_rule", "stopped_starter", "incomplete"])
def test_managed_daly_rediscovery(tmp_path, install, case):
    run, package, shim = install
    run()
    app = tmp_path / APP
    write(app / "battery.py", "# original\n")
    for n in range(2):
        add_service(tmp_path, f"ttyUSB{n}")
    mock = tmp_path / "bin/dbus.py"
    if case == "missing_rule":
        (tmp_path / "data/conf/serial-starter.d/dbus-serialbattery.conf").unlink()
    if case == "stopped_starter":
        shim("svstat", 'case "$1" in */serial-starter) echo "down 3 seconds";; *) echo "up (pid 1)";; esac')
    if case == "incomplete":
        write(mock, mock.read_text().replace("'PACK'+str(self.instance)", "'NONE_99'"))
    if case in ("wrong_instance", "wrong_serial", "delayed"):
        code = mock.read_text().replace("class SystemBus:", "probes = []\nclass SystemBus:")
        code = code.replace(
            "        return f'{port}_{count}'",
            """        if port == 'ttyUSB0' and count == 1:
            probes.append(port)
            if len(probes) <= 10: raise DBusException()
            if len(probes) == 11: (log.parent/'rediscovered').touch()
        return f'{port}_{count}'""",
        )
        code = code.replace("self.instance = int", "self.owner = owner; self.instance = int")
        if case in ("wrong_instance", "wrong_serial"):
            invalid = "values['/DeviceInstance'] = 3" if case == "wrong_instance" else "values['/Serial'] = 'OTHER'"
            code = code.replace("        values.update", "        if self.owner == 'ttyUSB0_1': " + invalid + "\n        values.update")
        write(mock, code)
    result = run(fail=case != "delayed")
    log = tmp_path / "restarted"
    assert (tmp_path / "discovered").read_text().splitlines() == ["discover"]
    if case == "delayed":
        assert (tmp_path / "rediscovered").exists()
        assert log.read_text().splitlines() == ["ttyUSB0", "ttyUSB1"]
        assert (app / "battery.py").read_bytes() == (package / "battery.py").read_bytes()
    else:
        assert (app / "battery.py").read_text() == "# original\n"
        if case in ("wrong_instance", "wrong_serial"):
            assert log.read_text().splitlines() == ["ttyUSB0", "ttyUSB0"]
            assert ("expected instance 1, got 3" if case == "wrong_instance" else "serial identifier changed") in result.stderr
        else:
            assert not log.exists()


def test_stopped_update_waits_for_discovery_without_forcing_port(tmp_path, install):
    run, _, shim = install
    run()
    add_service(tmp_path)
    write(tmp_path / "dev/ttyUSB0", "")
    write(tmp_path / "service/dbus-serialbattery.ttyUSB0/stopped", "")
    shim("svc", 'touch "$ROOT/unexpected"; exit 1')
    mock = tmp_path / "bin/dbus.py"
    write(mock, mock.read_text().replace("port = name.split", "raise DBusException()\n        port = name.split"))
    result = run(fail=True)
    assert "Waiting for serial-starter" in result.stdout
    assert "No live Daly after start" in result.stderr
    assert not (tmp_path / "restarted").exists()
