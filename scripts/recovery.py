#!/usr/bin/env python3
"""
Recovery Actions — automated fixes for common DMX system failures.

Each action is a simple function that runs shell commands to fix a problem.

Usage:
    python3 scripts/recovery.py --list             # List available actions
    python3 scripts/recovery.py reset_usb          # Run a specific action
"""

import os
import sys
import time
import subprocess
import argparse
import logging
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
log = logging.getLogger("recovery")


def _run(cmd, timeout=10):
    """Run a command, return True on success."""
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return r.returncode == 0
    except Exception:
        return False


# ---------------------------------------------------------------------------
#  Recovery Actions
# ---------------------------------------------------------------------------

def reset_usb_bus():
    """Reset USB bus to recover disconnected USB-DMX adapter."""
    log.info("Resetting USB bus...")
    usb_path = Path("/sys/bus/usb-serial/drivers/generic")
    if usb_path.exists():
        for dev in usb_path.iterdir():
            if dev.name.startswith("ttyUSB"):
                try:
                    (usb_path / "unbind").write_text(dev.name)
                    time.sleep(1)
                    (usb_path / "bind").write_text(dev.name)
                    time.sleep(1)
                except PermissionError:
                    log.error("USB reset requires root")
                    return False
    time.sleep(3)
    return any(os.path.exists(d) for d in ["/dev/ttyUSB0", "/dev/ttyUSB1", "/dev/ttyACM0"])


def reset_i2c_bus():
    """Reload I2C kernel module to recover from bus lockup."""
    log.info("Resetting I2C bus...")
    _run(["sudo", "modprobe", "-r", "i2c_bcm2835"])
    time.sleep(1)
    _run(["sudo", "modprobe", "i2c_bcm2835"])
    time.sleep(1)
    rc, out, _ = subprocess.run(["i2cdetect", "-y", "1"], capture_output=True, text=True, timeout=10).returncode, "", ""
    try:
        r = subprocess.run(["i2cdetect", "-y", "1"], capture_output=True, text=True, timeout=10)
        return "68" in r.stdout
    except Exception:
        return False


def restart_ola():
    """Restart the OLA daemon."""
    log.info("Restarting OLA...")
    _run(["sudo", "systemctl", "stop", "olad"], timeout=30)
    time.sleep(2)
    _run(["sudo", "pkill", "-9", "olad"])
    time.sleep(1)
    _run(["sudo", "systemctl", "start", "olad"], timeout=30)
    time.sleep(3)
    try:
        r = subprocess.run(["systemctl", "is-active", "olad"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() == "active"
    except Exception:
        return False


def sync_rtc():
    """Sync RTC to current system time."""
    log.info("Syncing RTC to system time...")
    try:
        from dmx_scheduler import _bcd_to_int
        import smbus2
        bus = smbus2.SMBus(1)
        now = datetime.now()
        def _int_to_bcd(v):
            return (v % 10) | ((v // 10) << 4)
        data = [
            _int_to_bcd(now.second), _int_to_bcd(now.minute), _int_to_bcd(now.hour),
            now.weekday() + 1, _int_to_bcd(now.day), _int_to_bcd(now.month),
            _int_to_bcd(now.year % 100)
        ]
        bus.write_i2c_block_data(0x68, 0x00, data)
        log.info(f"RTC set to {now}")
        return True
    except Exception as e:
        log.error(f"RTC sync failed: {e}")
        return False


def restart_scheduler():
    """Restart the dmx-scheduler systemd service."""
    log.info("Restarting scheduler...")
    _run(["sudo", "systemctl", "restart", "dmx-scheduler"], timeout=30)
    time.sleep(2)
    try:
        r = subprocess.run(["systemctl", "is-active", "dmx-scheduler"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() == "active"
    except Exception:
        return False


def cleanup_logs():
    """Delete log files older than 7 days."""
    log.info("Cleaning old logs...")
    log_dir = Path(__file__).resolve().parent.parent / "logs"
    cutoff = datetime.now().timestamp() - (7 * 86400)
    count = 0
    if log_dir.exists():
        for f in log_dir.rglob("*"):
            if f.is_file() and f.stat().st_mtime < cutoff:
                f.unlink()
                count += 1
    log.info(f"Deleted {count} old files")
    return True


def rotate_logs():
    """Compress log files larger than 5MB."""
    log.info("Rotating large logs...")
    import gzip, shutil
    log_dir = Path(__file__).resolve().parent.parent / "logs"
    count = 0
    if log_dir.exists():
        for f in log_dir.rglob("*.log"):
            if f.stat().st_size > 5 * 1024 * 1024:
                with open(f, "rb") as fin, gzip.open(f.with_suffix(".log.gz"), "wb") as fout:
                    shutil.copyfileobj(fin, fout)
                f.write_text(f"# Rotated at {datetime.now()}\n")
                count += 1
    log.info(f"Rotated {count} files")
    return True


def fix_usb_permissions():
    """Fix USB device permissions."""
    for dev in ["/dev/ttyUSB0", "/dev/ttyUSB1", "/dev/ttyACM0"]:
        if os.path.exists(dev):
            _run(["sudo", "chmod", "666", dev])
    return True


# ---------------------------------------------------------------------------
#  Action Registry
# ---------------------------------------------------------------------------

ACTIONS = {
    "reset_usb":          reset_usb_bus,
    "reset_i2c":          reset_i2c_bus,
    "restart_ola":        restart_ola,
    "sync_rtc":           sync_rtc,
    "restart_scheduler":  restart_scheduler,
    "cleanup_logs":       cleanup_logs,
    "rotate_logs":        rotate_logs,
    "fix_usb_permissions": fix_usb_permissions,
}


def execute_recovery(action_name):
    """Execute a recovery action by name. Returns True on success."""
    if action_name not in ACTIONS:
        log.error(f"Unknown action: {action_name}")
        return False
    log.info(f"Executing: {action_name}")
    try:
        return ACTIONS[action_name]()
    except Exception as e:
        log.error(f"Recovery '{action_name}' failed: {e}")
        return False


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s")
    parser = argparse.ArgumentParser(description="Recovery Actions")
    parser.add_argument("action", nargs="?", help="Action to execute")
    parser.add_argument("--list", action="store_true", help="List actions")
    args = parser.parse_args()

    if args.list:
        print("Available actions:")
        for name in ACTIONS:
            print(f"  {name}")
    elif args.action:
        sys.exit(0 if execute_recovery(args.action) else 1)
    else:
        parser.print_help()
