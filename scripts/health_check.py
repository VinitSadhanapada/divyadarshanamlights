#!/usr/bin/env python3
"""
Health Check — 12-point system health monitor for DMX Scheduler.

Usage:
    python3 scripts/health_check.py              # Run checks
    python3 scripts/health_check.py --recover    # Run checks + auto-recover
    python3 scripts/health_check.py --json       # Output as JSON
"""

import os
import sys
import json
import time
import subprocess
import argparse
from datetime import datetime
from pathlib import Path

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ============================================================
#  CONFIGURATION
# ============================================================

LOG_DIR = Path(__file__).resolve().parent.parent / "logs" / "health"
MAX_RTC_DRIFT_SECONDS = 5.0
MAX_MEMORY_MB = 100
MAX_CPU_TEMP_C = 70
MIN_DISK_FREE_MB = 500
MAX_LOG_SIZE_MB = 10

# ============================================================

import logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOG_DIR / "health.log", mode="a") if LOG_DIR.exists() else logging.StreamHandler()
    ]
)
log = logging.getLogger("health")


def _run_cmd(cmd, timeout=5):
    """Run a shell command and return (returncode, stdout, stderr)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except FileNotFoundError:
        return -1, "", "command not found"
    except subprocess.TimeoutExpired:
        return -2, "", "timeout"


# ---------------------------------------------------------------------------
#  Individual Health Checks — each returns {"status", "message", ...}
# ---------------------------------------------------------------------------

def check_rtc_sync():
    try:
        from dmx_scheduler import get_rtc_time, is_rtc_available
        if not is_rtc_available():
            return {"status": "WARN", "message": "RTC not available, using system time"}
        drift = (get_rtc_time() - datetime.now()).total_seconds()
        if abs(drift) < MAX_RTC_DRIFT_SECONDS:
            return {"status": "PASS", "message": f"Drift: {drift:.3f}s", "drift_seconds": drift}
        return {"status": "FAIL", "message": f"Excessive drift: {drift:.3f}s", "recovery_action": "sync_rtc"}
    except Exception as e:
        return {"status": "FAIL", "message": f"RTC error: {e}", "recovery_action": "reset_i2c"}


def check_rtc_reads():
    try:
        from dmx_scheduler import get_rtc_time
        readings = [get_rtc_time() for _ in range(3) if not time.sleep(0.1)]
        for i in range(1, len(readings)):
            if readings[i] < readings[i - 1]:
                return {"status": "FAIL", "message": "Time went backwards!", "recovery_action": "reset_i2c"}
        return {"status": "PASS", "message": "Consecutive reads OK"}
    except Exception as e:
        return {"status": "FAIL", "message": f"Read error: {e}", "recovery_action": "reset_i2c"}


def check_i2c_bus():
    rc, out, _ = _run_cmd(["i2cdetect", "-y", "1"])
    if rc == -1:
        return {"status": "WARN", "message": "i2cdetect not available"}
    if rc == -2:
        return {"status": "FAIL", "message": "I2C bus timeout", "recovery_action": "reset_i2c"}
    if "68" in out:
        return {"status": "PASS", "message": "DS3231 detected at 0x68"}
    return {"status": "FAIL", "message": "DS3231 not found on I2C", "recovery_action": "reset_i2c"}


def check_usb_dmx():
    # Check /dev/ttyUSB* first
    for dev in ["/dev/ttyUSB0", "/dev/ttyUSB1", "/dev/ttyACM0"]:
        if os.path.exists(dev):
            return {"status": "PASS", "message": f"USB device found: {dev}"}

    # Check if OLA manages the device directly (libftdi)
    rc, out, _ = _run_cmd(["ola_dev_info"])
    if rc == 0 and any(k in out.lower() for k in ["ft232", "ftdi", "usb uart"]):
        return {"status": "PASS", "message": "USB-DMX managed by OLA (libftdi)"}

    # Check lsusb for FTDI chip
    rc, out, _ = _run_cmd(["lsusb"])
    if rc == 0 and ("0403:6001" in out or "FTDI" in out):
        return {"status": "WARN", "message": "FTDI device found but not in OLA"}
    return {"status": "FAIL", "message": "No USB-DMX device found", "recovery_action": "reset_usb"}


def check_ola_daemon():
    rc, pid_out, _ = _run_cmd(["pgrep", "-x", "olad"])
    if rc != 0:
        return {"status": "FAIL", "message": "olad not running", "recovery_action": "restart_ola"}
    rc, out, _ = _run_cmd(["ola_dev_info"], timeout=10)
    if rc == 0:
        return {"status": "PASS", "message": f"OLA running (PID {pid_out.strip()})"}
    return {"status": "FAIL", "message": "OLA not responding", "recovery_action": "restart_ola"}


def check_dmx_loopback():
    uart = next((d for d in ["/dev/serial0", "/dev/ttyAMA0", "/dev/ttyS0"] if os.path.exists(d)), None)
    if not uart:
        return {"status": "SKIP", "message": "No UART device — loopback skipped"}
    try:
        from scripts.loopback_test import DMXLoopbackTest
        test = DMXLoopbackTest(uart_port=uart, test_channels=8)
        result = test.run_single_test()
        test.cleanup()
        return result
    except Exception as e:
        return {"status": "WARN", "message": f"Loopback test error: {e}"}


def check_timing_accuracy():
    try:
        from unittest.mock import patch
        from dmx_scheduler import _parse_trigger_time
        target = datetime.now() + __import__("datetime").timedelta(milliseconds=200)
        start = time.time()
        while datetime.now() < target:
            time.sleep(0.01)
        elapsed = (time.time() - start) * 1000
        drift = abs(elapsed - 200)
        if drift < 150:
            return {"status": "PASS", "message": f"Timing OK: {elapsed:.1f}ms (drift: {drift:.1f}ms)"}
        return {"status": "FAIL", "message": f"Timing drift: {drift:.1f}ms"}
    except Exception as e:
        return {"status": "FAIL", "message": f"Timing test error: {e}"}


def check_memory():
    try:
        import resource
        rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        if rss_mb < MAX_MEMORY_MB:
            return {"status": "PASS", "message": f"Memory: {rss_mb:.1f}MB"}
        return {"status": "FAIL", "message": f"High memory: {rss_mb:.1f}MB", "recovery_action": "restart_scheduler"}
    except Exception:
        return {"status": "WARN", "message": "Cannot check memory (non-Linux)"}


def check_cpu_temp():
    temp_file = "/sys/class/thermal/thermal_zone0/temp"
    if not os.path.exists(temp_file):
        return {"status": "WARN", "message": "Temp sensor not found"}
    try:
        temp_c = int(open(temp_file).read().strip()) / 1000.0
        if temp_c < MAX_CPU_TEMP_C:
            return {"status": "PASS", "message": f"CPU: {temp_c:.1f}°C"}
        return {"status": "FAIL", "message": f"High CPU: {temp_c:.1f}°C"}
    except Exception as e:
        return {"status": "WARN", "message": f"Temp read error: {e}"}


def check_disk_space():
    try:
        st = os.statvfs("/home/pi")
        free_mb = (st.f_frsize * st.f_bavail) / (1024 * 1024)
        if free_mb > MIN_DISK_FREE_MB:
            return {"status": "PASS", "message": f"Disk: {free_mb:.0f}MB free"}
        return {"status": "FAIL", "message": f"Low disk: {free_mb:.0f}MB", "recovery_action": "cleanup_logs"}
    except Exception:
        return {"status": "WARN", "message": "Cannot check disk"}


def check_log_rotation():
    log_dir = Path(__file__).resolve().parent.parent / "logs"
    large = [f for f in log_dir.rglob("*.log") if f.stat().st_size > MAX_LOG_SIZE_MB * 1024 * 1024] if log_dir.exists() else []
    if not large:
        return {"status": "PASS", "message": "Logs OK"}
    return {"status": "WARN", "message": f"{len(large)} large log file(s)", "recovery_action": "rotate_logs"}


def check_scheduler_process():
    rc, out, _ = _run_cmd(["pgrep", "-f", "dmx_scheduler"])
    if rc == 0:
        return {"status": "PASS", "message": f"Scheduler running (PID {out.strip()})"}
    rc, out, _ = _run_cmd(["systemctl", "is-active", "dmx-scheduler"])
    if out.strip() == "active":
        return {"status": "PASS", "message": "Scheduler service active"}
    return {"status": "WARN", "message": "Scheduler not running", "recovery_action": "restart_scheduler"}


# ---------------------------------------------------------------------------
#  Run All Checks
# ---------------------------------------------------------------------------

ALL_CHECKS = [
    ("rtc_sync",          check_rtc_sync),
    ("rtc_reads",         check_rtc_reads),
    ("i2c_bus",           check_i2c_bus),
    ("usb_dmx",           check_usb_dmx),
    ("ola_daemon",        check_ola_daemon),
    ("dmx_loopback",      check_dmx_loopback),
    ("timing_accuracy",   check_timing_accuracy),
    ("memory",            check_memory),
    ("cpu_temp",          check_cpu_temp),
    ("disk_space",        check_disk_space),
    ("log_rotation",      check_log_rotation),
    ("scheduler_process", check_scheduler_process),
]


def run_all_checks(enable_recovery=False):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now()
    results = {}
    overall = "PASS"

    log.info("=" * 50)
    log.info(f"Health check at {timestamp}")
    log.info("=" * 50)

    for name, fn in ALL_CHECKS:
        try:
            result = fn()
        except Exception as e:
            result = {"status": "ERROR", "message": str(e)}
        results[name] = result
        icon = "✓" if result["status"] == "PASS" else "✗"
        log.info(f"  {icon} {name}: {result.get('message', '')}")

        if result["status"] == "FAIL":
            overall = "FAIL"
            if enable_recovery and "recovery_action" in result:
                try:
                    from scripts.recovery import execute_recovery
                    success = execute_recovery(result["recovery_action"])
                    result["recovery_success"] = success
                except Exception as e:
                    log.error(f"  Recovery error: {e}")

    report = {
        "timestamp": timestamp.isoformat(),
        "overall_status": overall,
        "checks": results,
    }

    # Save daily JSON
    date_str = timestamp.strftime("%Y-%m-%d")
    log_file = LOG_DIR / f"health_{date_str}.json"
    entries = []
    if log_file.exists():
        try:
            entries = json.load(open(log_file))
        except json.JSONDecodeError:
            entries = []
    entries.append(report)
    json.dump(entries, open(log_file, "w"), indent=2)

    log.info(f"Result: {overall}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DMX Health Check")
    parser.add_argument("--recover", action="store_true", help="Auto-recover on failures")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args()

    report = run_all_checks(enable_recovery=args.recover)
    if args.json:
        print(json.dumps(report, indent=2))
    sys.exit(0 if report["overall_status"] == "PASS" else 1)
