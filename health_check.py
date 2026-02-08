#!/usr/bin/env python3
"""
Health Check Module
===================
Comprehensive health monitoring for DMX Scheduler system.
Performs hourly checks and logs results for long-term analysis.

Predicted Failure Modes for RPi + USB-DMX setup:
1. USB-DMX adapter disconnect/lockup (cheap eBay adapters)
2. I2C bus lockup (DS3231 RTC)
3. OLA daemon crash or freeze
4. Memory leak over time
5. RTC time drift
6. SD card I/O issues
7. Process crash/zombie

Run manually: python3 health_check.py
Run with recovery: python3 health_check.py --recover
"""

import os
import sys
import json
import time
import subprocess
import argparse
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Add src to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.logger import get_logger, setup_logger

# Constants
LOG_DIR = Path(__file__).parent / "logs" / "health"
MAX_RTC_DRIFT_SECONDS = 5.0
MAX_MEMORY_MB = 100
MAX_CPU_TEMP_C = 70
MIN_DISK_FREE_MB = 500
MAX_LOG_SIZE_MB = 10


class HealthCheck:
    """Performs system health checks with optional recovery."""
    
    def __init__(self, enable_recovery: bool = False):
        self.enable_recovery = enable_recovery
        self.results: Dict[str, dict] = {}
        self.timestamp = datetime.now()
        self.overall_status = "PASS"
        
        # Ensure log directory exists
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        
        # Setup logger
        log_file = LOG_DIR / "health.log"
        setup_logger(
            name="health_check",
            log_file=str(log_file),
            console=True
        )
        self.logger = get_logger()
    
    def run_all_checks(self) -> Dict:
        """Run all health checks and return results."""
        self.logger.info("=" * 60)
        self.logger.info(f"Starting health check at {self.timestamp}")
        self.logger.info("=" * 60)
        
        checks = [
            ("rtc_sync", self.check_rtc_sync),
            ("rtc_read", self.check_rtc_consecutive_reads),
            ("i2c_bus", self.check_i2c_bus),
            ("usb_dmx", self.check_usb_dmx_adapter),
            ("ola_daemon", self.check_ola_daemon),
            ("dmx_loopback", self.check_dmx_loopback),
            ("timing_accuracy", self.check_timing_accuracy),
            ("memory_usage", self.check_memory_usage),
            ("cpu_temperature", self.check_cpu_temperature),
            ("disk_space", self.check_disk_space),
            ("log_rotation", self.check_log_rotation),
            ("scheduler_process", self.check_scheduler_process),
        ]
        
        for name, check_func in checks:
            try:
                result = check_func()
                self.results[name] = result
                
                status = "✓ PASS" if result["status"] == "PASS" else "✗ FAIL"
                self.logger.info(f"  {name}: {status} - {result.get('message', '')}")
                
                if result["status"] == "FAIL":
                    self.overall_status = "FAIL"
                    
                    # Attempt recovery if enabled
                    if self.enable_recovery and "recovery_action" in result:
                        self.attempt_recovery(name, result["recovery_action"])
                        
            except Exception as e:
                self.results[name] = {
                    "status": "ERROR",
                    "message": str(e),
                    "error_type": type(e).__name__
                }
                self.overall_status = "FAIL"
                self.logger.error(f"  {name}: ERROR - {e}")
        
        # Build final report
        report = {
            "timestamp": self.timestamp.isoformat(),
            "overall_status": self.overall_status,
            "checks": self.results,
            "recovery_enabled": self.enable_recovery
        }
        
        # Save to daily log file
        self.save_report(report)
        
        self.logger.info("=" * 60)
        self.logger.info(f"Health check complete: {self.overall_status}")
        self.logger.info("=" * 60)
        
        return report
    
    def attempt_recovery(self, check_name: str, action: str) -> bool:
        """Attempt to recover from a failed check."""
        self.logger.warning(f"  Attempting recovery for {check_name}: {action}")
        
        try:
            from recovery import RecoveryActions
            recovery = RecoveryActions()
            
            success = recovery.execute(action)
            
            if success:
                self.logger.info(f"  Recovery successful for {check_name}")
                self.results[check_name]["recovery_attempted"] = True
                self.results[check_name]["recovery_success"] = True
            else:
                self.logger.error(f"  Recovery failed for {check_name}")
                self.results[check_name]["recovery_attempted"] = True
                self.results[check_name]["recovery_success"] = False
                
            return success
            
        except Exception as e:
            self.logger.error(f"  Recovery error for {check_name}: {e}")
            self.results[check_name]["recovery_error"] = str(e)
            return False
    
    # =========================================================================
    # Individual Health Checks
    # =========================================================================
    
    def check_rtc_sync(self) -> Dict:
        """Check RTC time vs system time drift."""
        try:
            from src.rtc import get_rtc_time, is_rtc_available
            
            if not is_rtc_available():
                return {
                    "status": "WARN",
                    "message": "RTC not available, using system time fallback",
                    "rtc_available": False
                }
            
            rtc_time = get_rtc_time()
            system_time = datetime.now()
            drift = (rtc_time - system_time).total_seconds()
            
            if abs(drift) < MAX_RTC_DRIFT_SECONDS:
                return {
                    "status": "PASS",
                    "message": f"Drift: {drift:.3f}s",
                    "drift_seconds": drift,
                    "rtc_available": True
                }
            else:
                return {
                    "status": "FAIL",
                    "message": f"Excessive drift: {drift:.3f}s (max: ±{MAX_RTC_DRIFT_SECONDS}s)",
                    "drift_seconds": drift,
                    "rtc_available": True,
                    "recovery_action": "sync_rtc"
                }
                
        except Exception as e:
            return {
                "status": "FAIL",
                "message": f"RTC read error: {e}",
                "recovery_action": "reset_i2c"
            }
    
    def check_rtc_consecutive_reads(self) -> Dict:
        """Check that RTC reads are consistent and monotonic."""
        try:
            from src.rtc import get_rtc_time
            
            readings = []
            for _ in range(3):
                readings.append(get_rtc_time())
                time.sleep(0.1)
            
            # Check monotonically increasing
            for i in range(1, len(readings)):
                if readings[i] < readings[i-1]:
                    return {
                        "status": "FAIL",
                        "message": "Time went backwards!",
                        "readings": [r.isoformat() for r in readings],
                        "recovery_action": "reset_i2c"
                    }
            
            return {
                "status": "PASS",
                "message": "Consecutive reads OK",
                "readings": [r.isoformat() for r in readings]
            }
            
        except Exception as e:
            return {
                "status": "FAIL",
                "message": f"Read error: {e}",
                "recovery_action": "reset_i2c"
            }
    
    def check_i2c_bus(self) -> Dict:
        """Check I2C bus health."""
        try:
            result = subprocess.run(
                ["i2cdetect", "-y", "1"],
                capture_output=True,
                text=True,
                timeout=5
            )
            
            # Look for DS3231 at address 0x68
            if "68" in result.stdout:
                return {
                    "status": "PASS",
                    "message": "I2C bus OK, DS3231 detected at 0x68"
                }
            else:
                return {
                    "status": "FAIL",
                    "message": "DS3231 not detected on I2C bus",
                    "i2c_output": result.stdout,
                    "recovery_action": "reset_i2c"
                }
                
        except FileNotFoundError:
            return {
                "status": "WARN",
                "message": "i2cdetect not available"
            }
        except subprocess.TimeoutExpired:
            return {
                "status": "FAIL",
                "message": "I2C bus timeout - possible bus lockup",
                "recovery_action": "reset_i2c"
            }
        except Exception as e:
            return {
                "status": "FAIL",
                "message": f"I2C error: {e}",
                "recovery_action": "reset_i2c"
            }
    
    def check_usb_dmx_adapter(self) -> Dict:
        """Check USB-DMX adapter presence and health."""
        try:
            # Check for common USB-DMX device paths
            usb_devices = [
                "/dev/ttyUSB0",
                "/dev/ttyUSB1",
                "/dev/ttyACM0",
                "/dev/dmx0"
            ]
            
            found_devices = []
            for device in usb_devices:
                if os.path.exists(device):
                    found_devices.append(device)
            
            if found_devices:
                # Check if device is readable
                try:
                    for device in found_devices:
                        # Try to open the device
                        with open(device, 'r') as f:
                            pass
                except PermissionError:
                    return {
                        "status": "WARN",
                        "message": f"Device found but permission denied: {found_devices}",
                        "devices": found_devices,
                        "recovery_action": "fix_usb_permissions"
                    }
                
                return {
                    "status": "PASS",
                    "message": f"USB device(s) found: {found_devices}",
                    "devices": found_devices
                }
            
            # No /dev/ttyUSB* - check if OLA has direct control via libftdi
            # (OLA's FTDI plugin bypasses the kernel driver)
            try:
                result = subprocess.run(
                    ["ola_dev_info"],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                
                # Look for FTDI or USB UART devices in OLA output
                ola_output = result.stdout.lower()
                if "ft232" in ola_output or "ftdi" in ola_output or "usb uart" in ola_output:
                    # Extract device info
                    for line in result.stdout.split('\n'):
                        if "FT232" in line or "FTDI" in line or "USB UART" in line:
                            return {
                                "status": "PASS",
                                "message": f"USB-DMX managed by OLA: {line.strip()[:60]}",
                                "ola_managed": True
                            }
                    return {
                        "status": "PASS",
                        "message": "USB-DMX detected via OLA (libftdi)",
                        "ola_managed": True
                    }
            except Exception:
                pass
            
            # Check lsusb for any USB-serial adapters
            result = subprocess.run(
                ["lsusb"],
                capture_output=True,
                text=True,
                timeout=5
            )
            
            # Check if FTDI chip is present in lsusb
            if "0403:6001" in result.stdout or "FTDI" in result.stdout:
                return {
                    "status": "WARN",
                    "message": "FTDI device found but not configured in OLA",
                    "lsusb": result.stdout
                }
            
            return {
                "status": "FAIL",
                "message": "No USB-DMX device found",
                "lsusb": result.stdout,
                "recovery_action": "reset_usb"
            }
                
        except Exception as e:
            return {
                "status": "FAIL",
                "message": f"USB check error: {e}",
                "recovery_action": "reset_usb"
            }
    
    def check_ola_daemon(self) -> Dict:
        """Check if OLA daemon is running and responsive."""
        try:
            # Check if olad process is running
            result = subprocess.run(
                ["pgrep", "-x", "olad"],
                capture_output=True,
                text=True,
                timeout=5
            )
            
            if result.returncode != 0:
                return {
                    "status": "FAIL",
                    "message": "olad process not running",
                    "recovery_action": "restart_ola"
                }
            
            pid = result.stdout.strip()
            
            # Try to query OLA
            result = subprocess.run(
                ["ola_dev_info"],
                capture_output=True,
                text=True,
                timeout=10
            )
            
            if result.returncode == 0:
                return {
                    "status": "PASS",
                    "message": f"OLA daemon running (PID: {pid})",
                    "pid": pid,
                    "devices": result.stdout[:200]  # First 200 chars
                }
            else:
                return {
                    "status": "FAIL",
                    "message": "OLA daemon not responding",
                    "pid": pid,
                    "error": result.stderr,
                    "recovery_action": "restart_ola"
                }
                
        except FileNotFoundError:
            return {
                "status": "WARN",
                "message": "OLA tools not installed"
            }
        except subprocess.TimeoutExpired:
            return {
                "status": "FAIL",
                "message": "OLA daemon timeout - possible freeze",
                "recovery_action": "restart_ola"
            }
        except Exception as e:
            return {
                "status": "FAIL",
                "message": f"OLA check error: {e}",
                "recovery_action": "restart_ola"
            }
    
    def check_dmx_loopback(self) -> Dict:
        """Test DMX output via hardware loopback (if configured)."""
        try:
            # Check if loopback hardware is available
            uart_devices = ["/dev/serial0", "/dev/ttyAMA0", "/dev/ttyS0"]
            uart_found = None
            
            for device in uart_devices:
                if os.path.exists(device):
                    uart_found = device
                    break
            
            if not uart_found:
                return {
                    "status": "SKIP",
                    "message": "No UART device - loopback test skipped"
                }
            
            # Try to import the loopback test module
            try:
                from loopback_test import DMXLoopbackTest
            except ImportError:
                return {
                    "status": "SKIP",
                    "message": "Loopback test module not available"
                }
            
            # Run a quick loopback test
            test = DMXLoopbackTest(
                uart_port=uart_found,
                test_channels=8  # Test first 8 channels only for speed
            )
            
            result = test.run_single_test("ramp")
            test.cleanup()
            
            if result.get("status") == "PASS":
                return {
                    "status": "PASS",
                    "message": f"Loopback OK: {result.get('channels_matched', 0)}/{result.get('channels_tested', 0)} channels",
                    "match_percentage": result.get("match_percentage", 0),
                    "frames_received": result.get("frames_received", 0)
                }
            elif result.get("status") == "ERROR":
                return {
                    "status": "WARN",
                    "message": f"Loopback error: {result.get('message', 'Unknown')}",
                    "recovery_action": "reset_usb"
                }
            else:
                return {
                    "status": "FAIL",
                    "message": f"Loopback failed: {result.get('message', 'Data mismatch')}",
                    "match_percentage": result.get("match_percentage", 0),
                    "mismatches": result.get("mismatches", [])[:5],
                    "recovery_action": "restart_ola"
                }
                
        except Exception as e:
            return {
                "status": "WARN",
                "message": f"Loopback test error: {e}"
            }
    
    def check_timing_accuracy(self) -> Dict:
        """Test scheduler timing accuracy."""
        try:
            from unittest.mock import patch
            from src.scheduler import Scheduler
            from datetime import timedelta
            
            # Mock get_rtc_time to use datetime.now() for accurate timing tests
            # This avoids I2C overhead from the real DS3231 RTC
            # (The RTC sync check separately verifies RTC accuracy)
            with patch('src.scheduler.get_rtc_time', side_effect=lambda: datetime.now()):
                scheduler = Scheduler(poll_interval_ms=10)
                
                # Test 200ms wait
                target = datetime.now() + timedelta(milliseconds=200)
                start = time.time()
                scheduler.wait_until(target)
                elapsed = (time.time() - start) * 1000
            
            drift = abs(elapsed - 200)
            
            if drift < 150:  # Allow 150ms tolerance
                return {
                    "status": "PASS",
                    "message": f"Timing OK: {elapsed:.1f}ms (drift: {drift:.1f}ms)",
                    "elapsed_ms": elapsed,
                    "drift_ms": drift
                }
            else:
                return {
                    "status": "FAIL",
                    "message": f"Excessive timing drift: {drift:.1f}ms",
                    "elapsed_ms": elapsed,
                    "drift_ms": drift
                }
                
        except Exception as e:
            return {
                "status": "FAIL",
                "message": f"Timing test error: {e}"
            }
    
    def check_memory_usage(self) -> Dict:
        """Check process memory usage."""
        try:
            import resource
            
            # Get memory usage of current process
            usage = resource.getrusage(resource.RUSAGE_SELF)
            rss_mb = usage.ru_maxrss / 1024  # Convert KB to MB (on Linux)
            
            if rss_mb < MAX_MEMORY_MB:
                return {
                    "status": "PASS",
                    "message": f"Memory: {rss_mb:.1f}MB",
                    "memory_mb": rss_mb
                }
            else:
                return {
                    "status": "FAIL",
                    "message": f"High memory: {rss_mb:.1f}MB (max: {MAX_MEMORY_MB}MB)",
                    "memory_mb": rss_mb,
                    "recovery_action": "restart_scheduler"
                }
                
        except Exception as e:
            return {
                "status": "WARN",
                "message": f"Cannot check memory: {e}"
            }
    
    def check_cpu_temperature(self) -> Dict:
        """Check Raspberry Pi CPU temperature."""
        try:
            temp_file = "/sys/class/thermal/thermal_zone0/temp"
            
            if not os.path.exists(temp_file):
                return {
                    "status": "WARN",
                    "message": "Temperature sensor not found"
                }
            
            with open(temp_file, 'r') as f:
                temp_c = int(f.read().strip()) / 1000.0
            
            if temp_c < MAX_CPU_TEMP_C:
                return {
                    "status": "PASS",
                    "message": f"CPU temp: {temp_c:.1f}°C",
                    "temperature_c": temp_c
                }
            else:
                return {
                    "status": "FAIL",
                    "message": f"High CPU temp: {temp_c:.1f}°C (max: {MAX_CPU_TEMP_C}°C)",
                    "temperature_c": temp_c
                }
                
        except Exception as e:
            return {
                "status": "WARN",
                "message": f"Cannot read temperature: {e}"
            }
    
    def check_disk_space(self) -> Dict:
        """Check available disk space."""
        try:
            statvfs = os.statvfs("/home/pi")
            free_mb = (statvfs.f_frsize * statvfs.f_bavail) / (1024 * 1024)
            total_mb = (statvfs.f_frsize * statvfs.f_blocks) / (1024 * 1024)
            
            if free_mb > MIN_DISK_FREE_MB:
                return {
                    "status": "PASS",
                    "message": f"Disk: {free_mb:.0f}MB free / {total_mb:.0f}MB total",
                    "free_mb": free_mb,
                    "total_mb": total_mb
                }
            else:
                return {
                    "status": "FAIL",
                    "message": f"Low disk: {free_mb:.0f}MB free (min: {MIN_DISK_FREE_MB}MB)",
                    "free_mb": free_mb,
                    "total_mb": total_mb,
                    "recovery_action": "cleanup_logs"
                }
                
        except Exception as e:
            return {
                "status": "WARN",
                "message": f"Cannot check disk: {e}"
            }
    
    def check_log_rotation(self) -> Dict:
        """Check that log files aren't too large."""
        try:
            log_dir = Path(__file__).parent / "logs"
            large_files = []
            
            if log_dir.exists():
                for log_file in log_dir.rglob("*.log"):
                    size_mb = log_file.stat().st_size / (1024 * 1024)
                    if size_mb > MAX_LOG_SIZE_MB:
                        large_files.append({
                            "file": str(log_file),
                            "size_mb": size_mb
                        })
            
            if not large_files:
                return {
                    "status": "PASS",
                    "message": "Log files OK"
                }
            else:
                return {
                    "status": "WARN",
                    "message": f"Large log files: {len(large_files)}",
                    "large_files": large_files,
                    "recovery_action": "rotate_logs"
                }
                
        except Exception as e:
            return {
                "status": "WARN",
                "message": f"Cannot check logs: {e}"
            }
    
    def check_scheduler_process(self) -> Dict:
        """Check if main scheduler process is running."""
        try:
            result = subprocess.run(
                ["pgrep", "-f", "dmx.*main.py"],
                capture_output=True,
                text=True,
                timeout=5
            )
            
            if result.returncode == 0:
                pids = result.stdout.strip().split('\n')
                return {
                    "status": "PASS",
                    "message": f"Scheduler running (PIDs: {pids})",
                    "pids": pids
                }
            else:
                # Check for systemd service
                result = subprocess.run(
                    ["systemctl", "is-active", "dmx-scheduler"],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                
                if result.stdout.strip() == "active":
                    return {
                        "status": "PASS",
                        "message": "Scheduler service active"
                    }
                else:
                    return {
                        "status": "WARN",
                        "message": "Scheduler not running (may be intentional)",
                        "recovery_action": "restart_scheduler"
                    }
                    
        except Exception as e:
            return {
                "status": "WARN",
                "message": f"Cannot check scheduler: {e}"
            }
    
    def save_report(self, report: Dict) -> None:
        """Save report to daily JSON log file."""
        date_str = self.timestamp.strftime("%Y-%m-%d")
        log_file = LOG_DIR / f"health_{date_str}.json"
        
        # Load existing entries or create new list
        entries = []
        if log_file.exists():
            try:
                with open(log_file, 'r') as f:
                    entries = json.load(f)
            except json.JSONDecodeError:
                entries = []
        
        entries.append(report)
        
        with open(log_file, 'w') as f:
            json.dump(entries, f, indent=2)
        
        self.logger.info(f"Report saved to {log_file}")


def main():
    parser = argparse.ArgumentParser(description="DMX System Health Check")
    parser.add_argument(
        "--recover",
        action="store_true",
        help="Attempt automatic recovery on failures"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results as JSON"
    )
    args = parser.parse_args()
    
    checker = HealthCheck(enable_recovery=args.recover)
    report = checker.run_all_checks()
    
    if args.json:
        print(json.dumps(report, indent=2))
    
    # Exit with error code if any check failed
    sys.exit(0 if report["overall_status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
