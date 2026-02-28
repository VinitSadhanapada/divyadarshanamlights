#!/usr/bin/env python3
"""
DMX Loopback Test — verify DMX output via hardware UART loopback.

Requires: MAX485 module wired between USB-DMX output and Pi UART RX.
See docs/LOOPBACK_WIRING.md for wiring guide.

Usage:
    python3 scripts/loopback_test.py                # Basic test
    python3 scripts/loopback_test.py --channels 8   # Test 8 channels
    python3 scripts/loopback_test.py --continuous 60 # Monitor for 60s
    python3 scripts/loopback_test.py --check         # Check hardware
"""

import os
import sys
import time
import json
import argparse
import threading
import logging
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import serial
    SERIAL_AVAILABLE = True
except ImportError:
    SERIAL_AVAILABLE = False

log = logging.getLogger("loopback")

DMX_BAUD_RATE = 250000


class DMXLoopbackTest:
    """Send DMX values via OLA and read them back through UART."""

    def __init__(self, uart_port="/dev/serial0", dmx_universe=1, test_channels=16):
        self.uart_port = uart_port
        self.dmx_universe = dmx_universe
        self.test_channels = min(test_channels, 512)
        self._serial = None
        self._running = False
        self._received_data = []
        self._raw_buffer = bytearray()
        self._frame_count = 0
        self._thread = None

    def setup(self):
        if not SERIAL_AVAILABLE:
            log.error("pyserial not installed. Run: pip install pyserial")
            return False
        try:
            self._serial = serial.Serial(
                port=self.uart_port, baudrate=DMX_BAUD_RATE,
                bytesize=serial.EIGHTBITS, parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_TWO, timeout=0.1
            )
            log.info(f"UART opened: {self.uart_port} @ {DMX_BAUD_RATE} baud")
            return True
        except Exception as e:
            log.error(f"UART setup failed: {e}")
            return False

    def cleanup(self):
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self._serial and self._serial.is_open:
            self._serial.close()

    def _receive_loop(self):
        self._raw_buffer = bytearray()
        in_frame = False
        buffer = bytearray()
        while self._running and self._serial and self._serial.is_open:
            try:
                if self._serial.in_waiting:
                    data = self._serial.read(self._serial.in_waiting)
                    self._raw_buffer.extend(data)
                    if len(self._raw_buffer) > 10000:
                        self._raw_buffer = self._raw_buffer[-10000:]
                    for byte in data:
                        if byte == 0x00 and not in_frame:
                            in_frame = True
                            buffer = bytearray([byte])
                        elif in_frame:
                            buffer.append(byte)
                            if len(buffer) >= self.test_channels + 1:
                                self._frame_count += 1
                                self._received_data = list(buffer[1:self.test_channels + 1])
                                in_frame = False
                                buffer = bytearray()
                else:
                    time.sleep(0.01)
            except Exception:
                time.sleep(0.1)

    def _start_receiving(self):
        if not self._serial or not self._serial.is_open:
            if not self.setup():
                return False
        self._running = True
        self._thread = threading.Thread(target=self._receive_loop, daemon=True)
        self._thread.start()
        return True

    def _stop_receiving(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)

    def _send_test(self, values):
        try:
            from dmx_scheduler import dmx_send_on  # noqa
            from ola.ClientWrapper import ClientWrapper
            from array import array
            wrapper = ClientWrapper()
            client = wrapper.Client()
            frame = array('B', [0] * 512)
            for i, v in enumerate(values):
                if i < 512:
                    frame[i] = v
            client.SendDmx(self.dmx_universe, frame, lambda s: wrapper.Stop())
            wrapper.Run()
            return True
        except Exception as e:
            log.error(f"Send error: {e}")
            return False

    def run_single_test(self):
        """Send blue-only pattern and verify reception."""
        self._received_data = []
        self._raw_buffer = bytearray()
        self._frame_count = 0
        sent = [0, 0, 255] + [0] * (self.test_channels - 3)

        if not self._start_receiving():
            return {"status": "ERROR", "message": "Failed to start UART reception"}
        self._send_test(sent)
        time.sleep(0.5)
        self._stop_receiving()

        if len(self._received_data) >= 3:
            r, g, b = self._received_data[0], self._received_data[1], self._received_data[2]
            if r == 0 and g == 0 and b > 200:
                return {"status": "PASS", "message": f"Blue detected (R={r}, G={g}, B={b})", "frames_received": self._frame_count}
            return {"status": "FAIL", "message": f"Expected blue, got R={r} G={g} B={b}", "frames_received": self._frame_count}
        if self._raw_buffer:
            return {"status": "FAIL", "message": f"Data received but incomplete ({len(self._raw_buffer)} bytes)", "frames_received": self._frame_count}
        return {"status": "FAIL", "message": "No DMX data received", "frames_received": 0}

    def run_continuous_monitor(self, duration_seconds=60):
        """Monitor DMX signal for a duration."""
        if not self._start_receiving():
            return {"status": "ERROR", "message": "Failed to start reception"}
        start = time.time()
        samples = []
        try:
            while time.time() - start < duration_seconds:
                samples.append({"time": datetime.now().isoformat(), "frames": self._frame_count})
                time.sleep(1)
        finally:
            self._stop_receiving()

        if len(samples) > 1:
            rates = [samples[i]["frames"] - samples[i-1]["frames"] for i in range(1, len(samples))]
            avg = sum(rates) / len(rates)
            return {"status": "PASS" if avg > 30 else "WARN", "message": f"Avg {avg:.1f} frames/sec", "total_frames": self._frame_count}
        return {"status": "FAIL", "message": "No frames received"}


def check_hardware():
    """Check if hardware is configured for loopback testing."""
    results = {}
    uart = next((d for d in ["/dev/serial0", "/dev/ttyAMA0", "/dev/ttyS0"] if os.path.exists(d)), None)
    results["uart"] = {"status": "PASS" if uart else "FAIL", "message": f"UART: {uart}" if uart else "No UART found"}
    results["pyserial"] = {"status": "PASS" if SERIAL_AVAILABLE else "FAIL", "message": "pyserial installed" if SERIAL_AVAILABLE else "pyserial missing"}
    return results


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s")
    parser = argparse.ArgumentParser(description="DMX Loopback Test")
    parser.add_argument("--channels", type=int, default=16, help="Channels to test")
    parser.add_argument("--uart", default="/dev/serial0", help="UART device")
    parser.add_argument("--continuous", type=int, metavar="SEC", help="Continuous monitoring")
    parser.add_argument("--check", action="store_true", help="Check hardware")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args()

    if args.check:
        results = check_hardware()
        print(json.dumps(results, indent=2) if args.json else "\n".join(
            f"  {'✓' if r['status']=='PASS' else '✗'} {k}: {r['message']}" for k, r in results.items()))
        sys.exit(0)

    test = DMXLoopbackTest(uart_port=args.uart, test_channels=args.channels)
    try:
        result = test.run_continuous_monitor(args.continuous) if args.continuous else test.run_single_test()
        if args.json:
            print(json.dumps(result, indent=2))
        sys.exit(0 if result.get("status") == "PASS" else 1)
    finally:
        test.cleanup()
