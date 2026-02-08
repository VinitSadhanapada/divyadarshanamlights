#!/usr/bin/env python3
"""
Recovery Actions Module
=======================
Automated recovery actions for common failure modes.

Predicted Failure Modes and Recovery Actions:
============================================

1. USB-DMX Adapter Issues (cheap eBay adapters):
   - Symptom: Device disappears from /dev/ttyUSB*
   - Recovery: Reset USB bus, unbind/rebind USB driver
   
2. I2C Bus Lockup:
   - Symptom: RTC not responding, i2cdetect hangs
   - Recovery: Unload/reload I2C kernel modules
   
3. OLA Daemon Crash/Freeze:
   - Symptom: olad not responding or not running
   - Recovery: Restart olad service
   
4. RTC Time Drift:
   - Symptom: RTC > 5 seconds from system time
   - Recovery: Sync RTC to system time
   
5. Memory Leak:
   - Symptom: Process using > 100MB RAM
   - Recovery: Restart scheduler service
   
6. Disk Full:
   - Symptom: < 500MB free
   - Recovery: Clean old logs, compress files

7. USB Permission Issues:
   - Symptom: Device exists but permission denied
   - Recovery: Add user to dialout group, chmod device

8. Log File Bloat:
   - Symptom: Log files > 10MB
   - Recovery: Rotate/compress logs
"""

import os
import sys
import time
import subprocess
from pathlib import Path
from datetime import datetime
from typing import Callable, Dict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.logger import get_logger


class RecoveryActions:
    """Collection of recovery actions for various failure modes."""
    
    def __init__(self):
        self.logger = get_logger()
        
        # Map action names to methods
        self.actions: Dict[str, Callable[[], bool]] = {
            "reset_usb": self.reset_usb_bus,
            "reset_i2c": self.reset_i2c_bus,
            "restart_ola": self.restart_ola_daemon,
            "sync_rtc": self.sync_rtc_to_system,
            "restart_scheduler": self.restart_scheduler_service,
            "cleanup_logs": self.cleanup_old_logs,
            "fix_usb_permissions": self.fix_usb_permissions,
            "rotate_logs": self.rotate_large_logs,
            "full_system_restart": self.schedule_system_reboot,
        }
    
    def execute(self, action_name: str) -> bool:
        """
        Execute a recovery action by name.
        
        Args:
            action_name: Name of the recovery action.
            
        Returns:
            True if recovery succeeded, False otherwise.
        """
        if action_name not in self.actions:
            self.logger.error(f"Unknown recovery action: {action_name}")
            return False
        
        self.logger.info(f"Executing recovery action: {action_name}")
        
        try:
            success = self.actions[action_name]()
            
            if success:
                self.logger.info(f"Recovery action '{action_name}' succeeded")
            else:
                self.logger.error(f"Recovery action '{action_name}' failed")
                
            return success
            
        except Exception as e:
            self.logger.error(f"Recovery action '{action_name}' error: {e}")
            return False
    
    # =========================================================================
    # USB Recovery Actions
    # =========================================================================
    
    def reset_usb_bus(self) -> bool:
        """
        Reset USB bus to recover disconnected/frozen USB-DMX adapter.
        
        Cheap USB-DMX adapters often need a bus reset to recover from
        communication errors or hangs.
        """
        self.logger.info("Attempting USB bus reset...")
        
        try:
            # Method 1: Unbind and rebind USB drivers
            # Find USB-serial devices
            usb_serial_path = Path("/sys/bus/usb-serial/drivers/generic")
            
            if usb_serial_path.exists():
                for device in usb_serial_path.iterdir():
                    if device.name.startswith("ttyUSB"):
                        self.logger.info(f"Resetting {device.name}")
                        
                        # Unbind
                        unbind_path = usb_serial_path / "unbind"
                        with open(unbind_path, 'w') as f:
                            f.write(device.name)
                        
                        time.sleep(1)
                        
                        # Rebind
                        bind_path = usb_serial_path / "bind"
                        with open(bind_path, 'w') as f:
                            f.write(device.name)
                        
                        time.sleep(1)
            
            # Method 2: Reset USB hub (if method 1 doesn't find devices)
            # Use usbreset tool if available
            result = subprocess.run(
                ["which", "usbreset"],
                capture_output=True,
                timeout=5
            )
            
            if result.returncode == 0:
                # Find USB-serial adapter
                lsusb = subprocess.run(
                    ["lsusb"],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                
                # Look for common USB-DMX/serial adapter vendor IDs
                # FTDI: 0403, Prolific: 067b, CH340: 1a86
                for line in lsusb.stdout.split('\n'):
                    if any(vid in line.lower() for vid in ['0403', '067b', '1a86']):
                        # Extract bus and device number
                        parts = line.split()
                        if len(parts) >= 4:
                            bus = parts[1]
                            dev = parts[3].rstrip(':')
                            device_path = f"/dev/bus/usb/{bus}/{dev}"
                            
                            self.logger.info(f"Resetting USB device: {device_path}")
                            subprocess.run(
                                ["usbreset", device_path],
                                timeout=10
                            )
            
            # Wait for device to re-enumerate
            time.sleep(3)
            
            # Verify device is back
            for dev in ["/dev/ttyUSB0", "/dev/ttyUSB1", "/dev/ttyACM0"]:
                if os.path.exists(dev):
                    self.logger.info(f"USB device recovered: {dev}")
                    return True
            
            self.logger.warning("USB device not found after reset")
            return False
            
        except PermissionError:
            self.logger.error("USB reset requires root privileges")
            return False
        except Exception as e:
            self.logger.error(f"USB reset failed: {e}")
            return False
    
    def fix_usb_permissions(self) -> bool:
        """Fix USB device permissions."""
        self.logger.info("Fixing USB device permissions...")
        
        try:
            for dev in ["/dev/ttyUSB0", "/dev/ttyUSB1", "/dev/ttyACM0"]:
                if os.path.exists(dev):
                    # This requires root
                    subprocess.run(
                        ["sudo", "chmod", "666", dev],
                        timeout=5
                    )
                    self.logger.info(f"Fixed permissions for {dev}")
            
            return True
            
        except Exception as e:
            self.logger.error(f"Permission fix failed: {e}")
            return False
    
    # =========================================================================
    # I2C Recovery Actions
    # =========================================================================
    
    def reset_i2c_bus(self) -> bool:
        """
        Reset I2C bus to recover from bus lockup.
        
        I2C bus can lock up if a device holds SDA low. This resets
        the I2C kernel module to recover.
        """
        self.logger.info("Attempting I2C bus reset...")
        
        try:
            # Method 1: Reload I2C kernel modules
            subprocess.run(
                ["sudo", "modprobe", "-r", "i2c_bcm2835"],
                capture_output=True,
                timeout=10
            )
            
            time.sleep(1)
            
            subprocess.run(
                ["sudo", "modprobe", "i2c_bcm2835"],
                capture_output=True,
                timeout=10
            )
            
            time.sleep(1)
            
            # Verify I2C is working
            result = subprocess.run(
                ["i2cdetect", "-y", "1"],
                capture_output=True,
                text=True,
                timeout=10
            )
            
            if "68" in result.stdout:  # DS3231 address
                self.logger.info("I2C bus recovered, RTC detected")
                return True
            else:
                self.logger.warning("I2C bus reset, but RTC not detected")
                return False
                
        except Exception as e:
            self.logger.error(f"I2C reset failed: {e}")
            return False
    
    # =========================================================================
    # OLA Recovery Actions
    # =========================================================================
    
    def restart_ola_daemon(self) -> bool:
        """Restart OLA daemon service."""
        self.logger.info("Restarting OLA daemon...")
        
        try:
            # Stop olad
            subprocess.run(
                ["sudo", "systemctl", "stop", "olad"],
                capture_output=True,
                timeout=30
            )
            
            time.sleep(2)
            
            # Kill any remaining olad processes
            subprocess.run(
                ["sudo", "pkill", "-9", "olad"],
                capture_output=True,
                timeout=5
            )
            
            time.sleep(1)
            
            # Start olad
            result = subprocess.run(
                ["sudo", "systemctl", "start", "olad"],
                capture_output=True,
                timeout=30
            )
            
            time.sleep(3)
            
            # Verify it's running
            result = subprocess.run(
                ["systemctl", "is-active", "olad"],
                capture_output=True,
                text=True,
                timeout=5
            )
            
            if result.stdout.strip() == "active":
                self.logger.info("OLA daemon restarted successfully")
                return True
            else:
                self.logger.error("OLA daemon failed to start")
                return False
                
        except Exception as e:
            self.logger.error(f"OLA restart failed: {e}")
            return False
    
    # =========================================================================
    # RTC Recovery Actions
    # =========================================================================
    
    def sync_rtc_to_system(self) -> bool:
        """Sync RTC time to current system time."""
        self.logger.info("Syncing RTC to system time...")
        
        try:
            from src.rtc import get_rtc
            
            rtc = get_rtc()
            current_time = datetime.now()
            
            success = rtc.set_time(current_time)
            
            if success:
                self.logger.info(f"RTC synced to {current_time}")
                return True
            else:
                self.logger.error("Failed to set RTC time")
                return False
                
        except Exception as e:
            self.logger.error(f"RTC sync failed: {e}")
            return False
    
    # =========================================================================
    # Scheduler Recovery Actions
    # =========================================================================
    
    def restart_scheduler_service(self) -> bool:
        """Restart the main scheduler service."""
        self.logger.info("Restarting scheduler service...")
        
        try:
            result = subprocess.run(
                ["sudo", "systemctl", "restart", "dmx-scheduler"],
                capture_output=True,
                timeout=30
            )
            
            time.sleep(2)
            
            # Verify it's running
            result = subprocess.run(
                ["systemctl", "is-active", "dmx-scheduler"],
                capture_output=True,
                text=True,
                timeout=5
            )
            
            if result.stdout.strip() == "active":
                self.logger.info("Scheduler service restarted")
                return True
            else:
                self.logger.warning("Scheduler service not active after restart")
                return False
                
        except Exception as e:
            self.logger.error(f"Scheduler restart failed: {e}")
            return False
    
    # =========================================================================
    # Disk/Log Recovery Actions
    # =========================================================================
    
    def cleanup_old_logs(self) -> bool:
        """Clean up old log files to free disk space."""
        self.logger.info("Cleaning up old logs...")
        
        try:
            log_dir = Path(__file__).parent / "logs"
            deleted_count = 0
            freed_bytes = 0
            
            if log_dir.exists():
                # Delete log files older than 7 days
                cutoff = datetime.now().timestamp() - (7 * 24 * 60 * 60)
                
                for log_file in log_dir.rglob("*"):
                    if log_file.is_file():
                        mtime = log_file.stat().st_mtime
                        if mtime < cutoff:
                            size = log_file.stat().st_size
                            log_file.unlink()
                            deleted_count += 1
                            freed_bytes += size
            
            freed_mb = freed_bytes / (1024 * 1024)
            self.logger.info(f"Deleted {deleted_count} files, freed {freed_mb:.1f}MB")
            
            return True
            
        except Exception as e:
            self.logger.error(f"Log cleanup failed: {e}")
            return False
    
    def rotate_large_logs(self) -> bool:
        """Compress large log files."""
        self.logger.info("Rotating large log files...")
        
        try:
            import gzip
            import shutil
            
            log_dir = Path(__file__).parent / "logs"
            rotated_count = 0
            
            if log_dir.exists():
                for log_file in log_dir.rglob("*.log"):
                    size_mb = log_file.stat().st_size / (1024 * 1024)
                    
                    if size_mb > 5:  # Rotate files > 5MB
                        # Compress the file
                        gz_path = log_file.with_suffix(".log.gz")
                        
                        with open(log_file, 'rb') as f_in:
                            with gzip.open(gz_path, 'wb') as f_out:
                                shutil.copyfileobj(f_in, f_out)
                        
                        # Truncate original
                        with open(log_file, 'w') as f:
                            f.write(f"# Log rotated at {datetime.now()}\n")
                        
                        rotated_count += 1
            
            self.logger.info(f"Rotated {rotated_count} log files")
            return True
            
        except Exception as e:
            self.logger.error(f"Log rotation failed: {e}")
            return False
    
    # =========================================================================
    # System-Level Recovery
    # =========================================================================
    
    def schedule_system_reboot(self) -> bool:
        """
        Schedule a system reboot as last resort recovery.
        
        This schedules a reboot in 1 minute to allow logging.
        """
        self.logger.warning("Scheduling system reboot in 1 minute...")
        
        try:
            subprocess.run(
                ["sudo", "shutdown", "-r", "+1", "DMX health check recovery reboot"],
                capture_output=True,
                timeout=5
            )
            
            self.logger.warning("System will reboot in 1 minute")
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to schedule reboot: {e}")
            return False


# For standalone testing
if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Recovery Actions")
    parser.add_argument("action", nargs="?", help="Action to execute")
    parser.add_argument("--list", action="store_true", help="List available actions")
    args = parser.parse_args()
    
    recovery = RecoveryActions()
    
    if args.list:
        print("Available recovery actions:")
        for action in recovery.actions:
            print(f"  - {action}")
    elif args.action:
        success = recovery.execute(args.action)
        sys.exit(0 if success else 1)
    else:
        parser.print_help()
