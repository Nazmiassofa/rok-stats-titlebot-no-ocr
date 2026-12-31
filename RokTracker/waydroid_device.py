"""ADB status, readiness and display capture for a local Waydroid session."""

import argparse
import ipaddress
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


GAME = "com.lilithgame.roc.gp"


def run(*args):
    return subprocess.run(args, capture_output=True, timeout=20)


def output(*args):
    result = run(*args)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).decode(errors="replace").strip()
                           or f"{args[0]} exited with {result.returncode}")
    return result.stdout


def adb_path():
    candidate = os.environ.get("ROK_ADB_PATH", "adb")
    path = shutil.which(candidate)
    if not path:
        raise RuntimeError(f"ADB executable unavailable: {candidate}")
    return path


def connect():
    adb = adb_path()
    serial = os.getenv("ROK_DEVICE_SERIAL") or os.getenv("ANDROID_SERIAL")
    if not serial:
        fields = dict(line.split(":", 1) for line in
                      output("waydroid", "status").decode().splitlines() if ":" in line)
        if fields.get("Session", "").strip() != "RUNNING":
            raise RuntimeError("Waydroid session is stopped")
        try:
            ip = ipaddress.IPv4Address(fields.get("IP address", "").strip())
        except ValueError as exc:
            raise RuntimeError("Waydroid has no IPv4 address yet") from exc
        serial = f"{ip}:5555"

    device = (adb, "-s", serial)
    if run(*device, "get-state").stdout.strip() != b"device":
        if ":" in serial:
            output(adb, "connect", serial)
        if output(*device, "get-state").strip() != b"device":
            raise RuntimeError(f"ADB device unavailable: {serial}")
    return device


def game_running(device):
    result = run(*device, "shell", "pidof", GAME)
    if result.returncode == 1 and not result.stdout.strip() and not result.stderr.strip():
        return False
    if result.returncode or not result.stdout.split() or not all(
        part.isdigit() for part in result.stdout.split()
    ):
        raise RuntimeError(f"Cannot read game status: {result.stderr.decode().strip()}")
    return True


def capture(device, path):
    data = output(*device, "exec-out", "screencap -p 2>/dev/null")
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or not data.endswith(b"IEND\xaeB`\x82"):
        raise RuntimeError("ADB did not return a complete PNG")
    path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshot", type=Path, metavar="PNG")
    parser.add_argument("--wait", action="store_true", help="wait for RoK to open, then exit")
    args = parser.parse_args()
    device = connect()
    print(f"Waydroid ADB: {device[-1]}", flush=True)
    print(output(*device, "shell", "wm", "size").decode().strip())
    if args.screenshot:
        capture(device, args.screenshot)
        print(f"Screenshot: {args.screenshot}")
    running = game_running(device)
    print("RoK running" if running else "RoK stopped", flush=True)
    if args.wait and not running:
        print("Waiting for RoK; Ctrl-C to stop", flush=True)
        while not game_running(device):
            time.sleep(2)
        print("RoK running")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        sys.exit(130)
