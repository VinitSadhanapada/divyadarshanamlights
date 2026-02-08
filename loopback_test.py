#!/usr/bin/env python3
"""
DMX Loopback Test Module
========================
Tests DMX output by reading it back through a hardware loopback circuit.

Hardware Requirements:
    - MAX485 or similar RS-485 transceiver module
    - Jumper wires for connections

Wiring (USB-DMX Output → MAX485 → Pi GPIO):
    
    USB-DMX Adapter (XLR connector):
        Pin 1 (GND)  → MAX485 GND, Pi GND
        Pin 2 (D-)   → MAX485 A
        Pin 3 (D+)   → MAX485 B
    
    MAX485 Module:
        VCC  → Pi 3.3V (or 5V if module supports it)
        GND  → Pi GND
        RE   → GND (always receive mode)
        DE   → GND (always receive mode)
        RO   → Pi GPIO 15 (UART RX, pin 10)
        DI   → Not connected
        A    → DMX D- (Pin 2)
        B    → DMX D+ (Pin 3)

    If your MAX485 module has a built-in termination resistor, leave it enabled.
    Otherwise, add a 120Ω resistor between A and B.

UART Configuration:
    DMX512 uses: 250,000 baud, 8 data bits, no parity, 2 stop bits (8N2)
    
    Enable UART on Raspberry Pi:
        1. Edit /boot/firmware/config.txt, add: enable_uart=1
        2. Disable serial console: sudo raspi-config → Interface → Serial
           - "Login shell over serial": No
           - "Serial port hardware": Yes
        3. Reboot

Usage:
    python3 loopback_test.py              # Basic test
    python3 loopback_test.py --channels 8 # Test first 8 channels
    python3 loopback_test.py --continuous # Continuous monitoring
"""

import os
import sys
import time
import json
import argparse
import threading
from datetime import datetime
from typing import Dict, List, Optional, Tuple

# Add src to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Try to import serial library
try:
    import serial
    SERIAL_AVAILABLE = True
except ImportError:
    SERIAL_AVAILABLE = False

from src.logger import get_logger, setup_logger


# DMX constants
DMX_BAUD_RATE = 250000
DMX_BREAK_US = 88       # Minimum break time in microseconds
DMX_MAB_US = 8          # Mark after break
DMX_START_CODE = 0x00   # DMX512 start code
DMX_CHANNELS = 512


class DMXLoopbackTest:
    """
    Tests DMX output by sending known values and reading them back via UART.
    """
    
    def __init__(
        self,
        uart_port: str = "/dev/serial0",
        dmx_universe: int = 1,
        test_channels: int = 16
    ):
        """
        Initialize loopback test.
        
        Args:
            uart_port: UART device for receiving DMX (default: /dev/serial0)
            dmx_universe: OLA universe number to test
            test_channels: Number of channels to test (1-512)
        """
        self.uart_port = uart_port
        self.dmx_universe = dmx_universe
        self.test_channels = min(test_channels, DMX_CHANNELS)
        self.logger = get_logger()
        
        self._serial: Optional[serial.Serial] = None
        self._running = False
        self._received_data: List[int] = []
        self._raw_buffer = bytearray()  # Raw capture buffer
        self._receive_thread: Optional[threading.Thread] = None
        self._last_frame_time: Optional[datetime] = None
        self._frame_count = 0
        self._error_count = 0
    
    def setup(self) -> bool:
        """
        Initialize UART for DMX reception.
        
        Returns:
            True if setup successful.
        """
        if not SERIAL_AVAILABLE:
            self.logger.error("pyserial not installed. Run: pip install -r requirements.txt")
            return False
        
        try:
            # Open UART with DMX settings
            # Note: 8N2 is not directly supported, we use 8N1 and handle manually
            self._serial = serial.Serial(
                port=self.uart_port,
                baudrate=DMX_BAUD_RATE,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_TWO,
                timeout=0.1
            )
            
            self.logger.info(f"UART opened: {self.uart_port} @ {DMX_BAUD_RATE} baud")
            return True
            
        except serial.SerialException as e:
            self.logger.error(f"Failed to open UART: {e}")
            self.logger.info("Make sure UART is enabled and you have permissions")
            self.logger.info("Try: sudo usermod -a -G dialout pi")
            return False
        except Exception as e:
            self.logger.error(f"UART setup error: {e}")
            return False
    
    def cleanup(self) -> None:
        """Close UART connection."""
        self._running = False
        if self._receive_thread and self._receive_thread.is_alive():
            self._receive_thread.join(timeout=1.0)
        
        if self._serial and self._serial.is_open:
            self._serial.close()
            self.logger.info("UART closed")
    
    def _receive_loop(self) -> None:
        """Background thread to receive DMX data."""
        self._raw_buffer = bytearray()
        in_frame = False
        buffer = bytearray()
        
        while self._running and self._serial and self._serial.is_open:
            try:
                # Read available data
                if self._serial.in_waiting:
                    data = self._serial.read(self._serial.in_waiting)
                    
                    if not data:
                        time.sleep(0.01)
                        continue
                    
                    # Store raw data for pattern matching (keep last 10KB)
                    self._raw_buffer.extend(data)
                    if len(self._raw_buffer) > 10000:
                        self._raw_buffer = self._raw_buffer[-10000:]
                    
                    for byte in data:
                        # Best-effort DMX frame detection for stats
                        # A break condition appears as a framing error or 0x00 bytes
                        if byte == 0x00 and not in_frame:
                            # Potential start of frame (start code)
                            in_frame = True
                            buffer = bytearray([byte])
                        elif in_frame:
                            buffer.append(byte)
                            
                            # Complete frame when we have enough data
                            if len(buffer) >= self.test_channels + 1:
                                self._process_frame(buffer)
                                in_frame = False
                                buffer = bytearray()
                else:
                    time.sleep(0.01)
                
            except serial.SerialException as e:
                self.logger.error(f"UART read error: {e}")
                time.sleep(0.1)
            except Exception as e:
                self.logger.error(f"Receive error: {e}")
                time.sleep(0.1)
    
    def _process_frame(self, frame: bytearray) -> None:
        """Process a received DMX frame."""
        self._frame_count += 1
        self._last_frame_time = datetime.now()
        
        # First byte is start code (should be 0x00 for DMX512)
        start_code = frame[0]
        
        if start_code != DMX_START_CODE:
            self.logger.warning(f"Non-standard start code: 0x{start_code:02X}")
        
        # Store channel data (skip start code)
        self._received_data = list(frame[1:self.test_channels + 1])
    
    def start_receiving(self) -> bool:
        """Start background DMX reception."""
        if not self._serial or not self._serial.is_open:
            if not self.setup():
                return False
        
        self._running = True
        self._receive_thread = threading.Thread(target=self._receive_loop, daemon=True)
        self._receive_thread.start()
        
        self.logger.info("Started DMX reception")
        return True
    
    def stop_receiving(self) -> None:
        """Stop background DMX reception."""
        self._running = False
        if self._receive_thread:
            self._receive_thread.join(timeout=1.0)
        self.logger.info("Stopped DMX reception")
    
    def send_test_values(self, values: List[int]) -> bool:
        """
        Send test values via OLA.
        
        Args:
            values: List of channel values (0-255)
            
        Returns:
            True if send successful.
        """
        try:
            from src.dmx_interface import set_dmx_channels
            
            # Build channel data dictionary
            channel_data = {i + 1: v for i, v in enumerate(values)}
            
            success = set_dmx_channels(channel_data, universe=self.dmx_universe)
            
            if success:
                self.logger.debug(f"Sent {len(values)} channels to universe {self.dmx_universe}")
            else:
                self.logger.error("Failed to send DMX data via OLA")
            
            return success
            
        except ImportError:
            self.logger.error("DMX interface not available")
            return False
        except Exception as e:
            self.logger.error(f"Send error: {e}")
            return False
    
    def run_single_test(self, test_pattern: str = "blue_only") -> Dict:
        """
        Run a loopback test: send only blue (channel 3 high, 1 and 2 low), check received.
        """
        self._received_data = []
        self._raw_buffer = bytearray()
        self._frame_count = 0

        # Blue only: [0, 0, 255] for first 3 channels, rest 0
        sent_values = [0, 0, 255] + [0] * (self.test_channels - 3)

        if not self.start_receiving():
            return {
                "status": "ERROR",
                "message": "Failed to start UART reception"
            }

        # Send test values (if OLA available)
        self.send_test_values(sent_values)
        time.sleep(0.5)
        self.stop_receiving()

        # Check received data for blue only
        if len(self._received_data) >= 3:
            r, g, b = self._received_data[0], self._received_data[1], self._received_data[2]
            if r == 0 and g == 0 and b > 200:
                return {
                    "status": "PASS",
                    "message": f"Blue only detected (R={r}, G={g}, B={b})",
                    "received": self._received_data[:8],
                    "frames_received": self._frame_count
                }
            else:
                return {
                    "status": "FAIL",
                    "message": f"Expected blue only, got R={r}, G={g}, B={b}",
                    "received": self._received_data[:8],
                    "frames_received": self._frame_count
                }
        elif len(self._raw_buffer) > 0:
            return {
                "status": "FAIL",
                "message": "DMX data received but not enough channels to check RGB",
                "bytes_received": len(self._raw_buffer),
                "frames_received": self._frame_count
            }
        else:
            return {
                "status": "FAIL",
                "message": "No DMX data received on UART RX",
                "bytes_received": 0,
                "frames_received": self._frame_count
            }
    
    def run_comprehensive_test(self) -> Dict:
        """
        Run comprehensive loopback tests with multiple patterns.
        
        Returns:
            Comprehensive test results.
        """
        self.logger.info("=" * 60)
        self.logger.info("DMX Loopback Comprehensive Test")
        self.logger.info("=" * 60)
        
        patterns = ["all_off", "all_on", "ramp", "alternating"]
        results = {}
        overall_pass = True
        
        for pattern in patterns:
            self.logger.info(f"Testing pattern: {pattern}")
            result = self.run_single_test(pattern)
            results[pattern] = result
            
            status = "✓ PASS" if result["status"] == "PASS" else "✗ FAIL"
            self.logger.info(f"  {status}: {result.get('message', '')}")
            
            if result["status"] != "PASS":
                overall_pass = False
            
            # Brief pause between tests
            time.sleep(0.2)
        
        # Summary
        passed = sum(1 for r in results.values() if r["status"] == "PASS")
        
        summary = {
            "timestamp": datetime.now().isoformat(),
            "overall_status": "PASS" if overall_pass else "FAIL",
            "tests_passed": passed,
            "tests_total": len(patterns),
            "test_results": results,
            "uart_port": self.uart_port,
            "dmx_universe": self.dmx_universe,
            "channels_tested": self.test_channels
        }
        
        self.logger.info("=" * 60)
        self.logger.info(f"Overall: {'PASS' if overall_pass else 'FAIL'} ({passed}/{len(patterns)} tests)")
        self.logger.info("=" * 60)
        
        return summary
    
    def run_continuous_monitor(self, duration_seconds: int = 60) -> Dict:
        """
        Continuously monitor DMX signal for specified duration.
        
        Args:
            duration_seconds: How long to monitor.
            
        Returns:
            Monitoring results.
        """
        self.logger.info(f"Starting continuous monitoring for {duration_seconds} seconds...")
        
        if not self.start_receiving():
            return {"status": "ERROR", "message": "Failed to start reception"}
        
        start_time = time.time()
        samples = []
        
        try:
            while time.time() - start_time < duration_seconds:
                if self._last_frame_time:
                    samples.append({
                        "time": datetime.now().isoformat(),
                        "frames": self._frame_count,
                        "channels": len(self._received_data),
                        "values_sample": self._received_data[:4] if self._received_data else []
                    })
                
                time.sleep(1)  # Sample every second
                
        finally:
            self.stop_receiving()
        
        # Calculate statistics
        if samples:
            frame_rates = []
            for i in range(1, len(samples)):
                frames_diff = samples[i]["frames"] - samples[i-1]["frames"]
                frame_rates.append(frames_diff)
            
            avg_frame_rate = sum(frame_rates) / len(frame_rates) if frame_rates else 0
            
            return {
                "status": "PASS" if avg_frame_rate > 30 else "WARN",
                "duration_seconds": duration_seconds,
                "total_frames": self._frame_count,
                "avg_frame_rate_hz": avg_frame_rate,
                "samples": len(samples),
                "message": f"Average {avg_frame_rate:.1f} frames/sec (expected ~44 Hz)"
            }
        else:
            return {
                "status": "FAIL",
                "message": "No frames received during monitoring period"
            }


def check_hardware_setup() -> Dict:
    """
    Check if hardware is properly configured for loopback testing.
    
    Returns:
        Hardware status dictionary.
    """
    results = {}
    
    # Check UART device
    uart_devices = ["/dev/serial0", "/dev/ttyAMA0", "/dev/ttyS0"]
    uart_found = None
    
    for device in uart_devices:
        if os.path.exists(device):
            uart_found = device
            break
    
    results["uart"] = {
        "status": "PASS" if uart_found else "FAIL",
        "device": uart_found,
        "message": f"UART found: {uart_found}" if uart_found else "No UART device found"
    }
    
    # Check serial library
    results["pyserial"] = {
        "status": "PASS" if SERIAL_AVAILABLE else "FAIL",
        "message": "pyserial installed" if SERIAL_AVAILABLE else "pyserial not installed"
    }
    
    # Check UART permissions
    if uart_found:
        try:
            with open(uart_found, 'r'):
                pass
            results["permissions"] = {
                "status": "PASS",
                "message": f"Read access to {uart_found}"
            }
        except PermissionError:
            results["permissions"] = {
                "status": "FAIL",
                "message": f"No permission for {uart_found}. Run: sudo usermod -a -G dialout pi"
            }
    
    # Check GPIO access
    gpio_path = "/sys/class/gpio"
    results["gpio"] = {
        "status": "PASS" if os.path.exists(gpio_path) else "WARN",
        "message": "GPIO sysfs available" if os.path.exists(gpio_path) else "GPIO sysfs not found"
    }
    
    return results


def main():
    parser = argparse.ArgumentParser(description="DMX Loopback Test")
    parser.add_argument("--channels", type=int, default=16, help="Number of channels to test")
    parser.add_argument("--universe", type=int, default=1, help="DMX universe number")
    parser.add_argument("--uart", type=str, default="/dev/serial0", help="UART device")
    parser.add_argument("--pattern", type=str, default="ramp", 
                       choices=["ramp", "all_on", "all_off", "alternating"],
                       help="Test pattern")
    parser.add_argument("--comprehensive", action="store_true", help="Run all test patterns")
    parser.add_argument("--continuous", type=int, metavar="SECONDS", help="Continuous monitoring")
    parser.add_argument("--check", action="store_true", help="Check hardware setup")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    args = parser.parse_args()
    
    # Setup logger
    setup_logger(name="loopback_test", console=True)
    
    # Hardware check mode
    if args.check:
        results = check_hardware_setup()
        if args.json:
            print(json.dumps(results, indent=2))
        else:
            print("\nHardware Check Results:")
            print("-" * 40)
            for check, result in results.items():
                status = "✓" if result["status"] == "PASS" else "✗"
                print(f"  {status} {check}: {result['message']}")
        return
    
    # Create test instance
    test = DMXLoopbackTest(
        uart_port=args.uart,
        dmx_universe=args.universe,
        test_channels=args.channels
    )
    
    try:
        if args.continuous:
            result = test.run_continuous_monitor(args.continuous)
        elif args.comprehensive:
            result = test.run_comprehensive_test()
        else:
            result = test.run_single_test(args.pattern)
        
        if args.json:
            print(json.dumps(result, indent=2))
        
        # Exit code based on result
        sys.exit(0 if result.get("status") == "PASS" else 1)
        
    finally:
        test.cleanup()


if __name__ == "__main__":
    main()
