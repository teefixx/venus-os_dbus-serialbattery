#!/bin/bash
# TFX Daly only. Normal restarts leave shared serial discovery alone.
set -e
cd /data/apps/dbus-serialbattery-tfx
exec python3 -B - "$@" <<'TFX_RESTART'
import configparser
import fcntl
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import dbus

app = Path.cwd()
services = Path("/service")
starter = services / "serial-starter"
template = Path("/opt/victronenergy/service-templates/dbus-serialbattery/run")
rule = Path("/data/conf/serial-starter.d/dbus-serialbattery.conf")
discover = sys.argv[1:] == ["--discover"]
prepare = sys.argv[1:] == ["--prepare"]
if sys.argv[1:] and not (discover or prepare):
    raise SystemExit("Usage: restart.sh [--discover]")
lock = os.open(app, os.O_RDONLY)
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    raise SystemExit("TFX update or restart already in progress.")
config = configparser.ConfigParser(interpolation=None)
with open("config.ini") as f:
    config.read_file(f)
settings = config["DEFAULT"]
if not settings.getboolean("SERIAL_STARTER_ENABLED", True):
    raise SystemExit("Serial discovery disabled in config.ini.")
addresses = [a.strip() for a in settings.get("BATTERY_ADDRESSES", "").split(",") if a.strip()]
launcher = (app / "service/run").read_bytes()
if not launcher or not template.is_file() or template.read_bytes() != launcher:
    raise SystemExit("Missing or conflicting TFX service template.")
bus = dbus.SystemBus()


def ports():
    return {s.name.split(".")[-1]: s for s in sorted(services.glob("dbus-serialbattery.tty*"))
            if re.fullmatch(r"dbus-serialbattery[.]tty(?:USB|ACM|AMA|S)[0-9]+", s.name)}


def check_launcher(service):
    run = service / "run"
    if not run.is_file() or run.is_symlink() or run.read_bytes() != launcher:
        raise SystemExit("Refusing foreign launcher: " + str(run))


expected_serials = {}


def read(port):
    owner = bus.get_name_owner("com.victronenergy.battery." + port)
    data = dbus.Interface(bus.get_object(owner, "/"), "com.victronenergy.BusItem").GetItems(timeout=3)
    v = {str(k): item["Value"] for k, item in data.items()}
    if v.get("/ProductId") != 0xBA77 or v.get("/Manufacturer") != "Daly":
        raise ValueError("Unexpected battery")
    serial = v.get("/Serial")
    if not isinstance(serial, str) or not serial.strip() or serial.upper().startswith("NONE_"):
        raise ValueError("Incomplete Daly identity")
    if expected_serials.setdefault(port, serial) != serial:
        raise ValueError("Daly identity changed")
    instance = int(v["/DeviceInstance"])
    ok = (v["/Connected"] == 1 and v["/Alarms/BmsCable"] == 0
          and 0 <= v["/Soc"] <= 100 and v["/Dc/0/Voltage"] > 0
          and v["/Diagnostics/SuccessfulPolls"] >= 3 and v["/Diagnostics/ConsecutiveFailures"] == 0)
    return owner, instance, ok


def sample(port):
    try:
        if not addresses:
            return read(port)
        replies = [read(port + "__" + address) for address in addresses]
        owners, instances, healthy = zip(*replies)
        return owners, instances, all(healthy)
    except (dbus.DBusException, KeyError, ValueError, TypeError):
        return None, None, False


def terminate(service):
    subprocess.run(["svc", "-t", str(service)], check=True, timeout=10)


def starter_pid():
    status = subprocess.check_output(["svstat", str(starter)], timeout=4, text=True)
    match = re.search(r"up [(]pid ([0-9]+)[)]", status)
    return match.group(1) if match and "want down" not in status else None


devices = Path("/dev")
proc = Path("/proc")
logs = Path("/var/log")
excluded = {p.strip() for p in settings.get("EXCLUDED_DEVICES", "").split(",")}


def status(service):
    line = subprocess.check_output(["svstat", str(service)], timeout=4, text=True).strip()
    state = line.split(": ", 1)[-1]
    match = re.match(r"up [(]pid ([0-9]+)[)]", state)
    if match and "want down" not in state:
        return match.group(1)
    if state.startswith("down ") and "want up" not in state:
        return None
    raise SystemExit("Ambiguous supervisor state: " + line)


def attached(pid, current):
    if not pid or not current.is_file():
        return False
    for fd in (proc / pid / "fd").glob("*"):
        try:
            if fd.samefile(current):
                return True
        except FileNotFoundError:
            continue
    return False


def ensure_logger(service):
    log = service / "log"
    script = log / "run"
    current = logs / service.name / "current"
    if (log.is_symlink() or script.is_symlink() or not script.is_file()
            or script.read_bytes() != (app / "service/log/run").read_bytes()
            or current.parent.is_symlink() or current.is_symlink()):
        raise SystemExit("Unsafe TFX logger: " + str(log))
    pid = status(log)
    if attached(pid, current):
        return
    print("Reopening log for", service.name, flush=True)
    subprocess.run(["svc", "-t" if pid else "-u", str(log)], check=True, timeout=5)
    for _ in range(15):
        time.sleep(1)
        if attached(status(log), current):
            return
    raise SystemExit("Logger has no open current file: " + str(current))


def idle(port, service):
    dev = devices / port
    if not dev.is_char_device() or dev.is_symlink() or port in excluded or str(dev) in excluded:
        return False
    for other in services.glob("*." + port):
        if other != service and status(other):
            return False
    for fd in proc.glob("[0-9]*/fd/*"):
        try:
            if os.readlink(fd) == str(dev):
                return False
        except (FileNotFoundError, ProcessLookupError):
            continue
    return not status(service)


def prepare_services(targets):
    for service in targets.values():
        check_launcher(service)
        if service.is_symlink() and service.resolve() != Path("/var/volatile/services").resolve() / service.name:
            raise SystemExit("Unexpected service link: " + str(service))
    started = set()
    for port, service in targets.items():
        check_launcher(service)
        ensure_logger(service)
        if status(service) or not idle(port, service):
            continue
        check_launcher(service)
        if discover:
            # First-install recovery of a pre-existing, verified idle service.
            print("Starting stopped TFX service", port, flush=True)
            subprocess.run(["svc", "-u", str(service)], check=True, timeout=5)
        else:
            print("Waiting for serial-starter to recover", port, flush=True)
        started.add(port)
    return started


def wait_started(started):
    for _ in range(60):
        if not started:
            return
        time.sleep(2)
        started = {port for port in started if not sample(port)[2]}
    if started:
        raise SystemExit("No live Daly after start: " + ", ".join(sorted(started)))


def require_discovery():
    if not rule.is_file() or not any(line.split()[:3] == ["service", "sbattery", "dbus-serialbattery"] for line in rule.read_text().splitlines()):
        raise SystemExit("Missing TFX discovery rule. Leaving Daly services untouched.")
    if not starter_pid():
        raise SystemExit("serial-starter is not running. Leaving Daly services untouched.")


def start_discovery():
    existing = ports()
    if not rule.is_file() or "dbus-serialbattery" not in rule.read_text():
        raise SystemExit("TFX discovery rule missing.")
    old = starter_pid()
    if not old:
        raise SystemExit("serial-starter is stopped. Check its status before discovery.")
    print("Restarting shared serial-starter to load the new rule...", flush=True)
    terminate(starter)
    for _ in range(15):
        time.sleep(1)
        pid = starter_pid()
        if pid and pid != old:
            break
    else:
        raise SystemExit("serial-starter did not restart. Check /var/log/serial-starter/current.")
    print("Serial discovery running. Checking Daly readings for up to 120 seconds...", flush=True)
    # Only recover known service entries, never take over a new serial probe.
    started = prepare_services(existing)
    online = {}
    stable = 0
    for _ in range(60):
        time.sleep(2)
        found = ports()
        current = {}
        for port, service in found.items():
            if not (service / "run").is_file():
                continue
            check_launcher(service)
            owner, instance, ok = sample(port)
            if ok:
                current[port] = (owner, instance)
        stable = stable + 1 if online == current else 0
        online = current
        if online and len(online) == len(found) and stable >= 5:
            break
    for port, (_, instance) in online.items():
        print("Online:", port, "instance", instance)
    if started - set(online):
        raise SystemExit("No live Daly after start: " + ", ".join(sorted(started - set(online))))
    if not online:
        print("WARNING: No live Daly confirmed. Discovery remains enabled. Check wiring and service logs.", file=sys.stderr)
        sys.exit(3)
    if set(found) - set(online):
        raise SystemExit("Unconfirmed serial ports: " + ", ".join(sorted(set(found) - set(online))))


def restart():
    targets = ports()
    if not targets:
        raise SystemExit("No TFX service. Use restart.sh --discover to reload shared serial discovery.")
    require_discovery()
    started = prepare_services(targets)
    wait_started(started)
    before = {}
    for port, service in targets.items():
        check_launcher(service)
        owner, instance, ok = sample(port)
        if not owner:
            raise SystemExit("Cannot identify Daly on " + port + ". Check serial discovery and service logs.")
        before[port] = (owner, instance)
    for port, service in targets.items():
        if port in started:
            print("Online:", port, "instance", before[port][1], flush=True)
            continue
        for other, (_, expected) in before.items():
            if other != port and sample(other)[1:] != (expected, True):
                raise SystemExit("Other Daly unavailable: " + other)
        check_launcher(service)
        if sample(port)[:2] != before[port]:
            raise SystemExit("Daly identity changed: " + port)
        require_discovery()
        print("Restarting", port, "via serial-starter", flush=True)
        # serial-starter schedules the next probe. A forced up races the other protocols.
        subprocess.run(["svc", "-d", str(service)], check=True, timeout=5)
        for _ in range(60):
            time.sleep(2)
            owner, instance, ok = sample(port)
            if ok and instance == before[port][1] and (not set(owner).intersection(before[port][0]) if addresses else owner != before[port][0]):
                print("Online:", port, "instance", instance, flush=True)
                break
        else:
            raise SystemExit("No healthy replacement on " + port + ". Check /var/log/" + service.name + "/current.")
    for port, (_, expected) in before.items():
        if sample(port)[1:] != (expected, True):
            raise SystemExit("Final check failed on " + port)


try:
    if prepare:
        require_discovery()
        wait_started(prepare_services(ports()))
    elif discover:
        start_discovery()
    else:
        restart()
except (OSError, subprocess.SubprocessError) as exc:
    raise SystemExit("TFX service control failed: " + str(exc))
TFX_RESTART
