#!/usr/bin/env python3
"""
DMX Light Scheduler
===================
Reads time from DS3231 RTC and sends a DMX ON signal at the configured time.
Runs as a systemd service on Raspberry Pi.

Usage:
    python3 dmx_scheduler.py
"""

import os
import sys
import time
import signal
import logging
import threading
from array import array
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler

# ============================================================
#  USER CONFIGURATION — Edit these values
# ============================================================

TRIGGER_TIME    = "19:00:00"    # Daily turn-on time (HH:MM:SS)
DMX_UNIVERSE    = 1             # OLA universe number
DMX_CHANNELS    = [1, 2]        # DMX channels to turn ON
DMX_INTENSITY   = 255           # Brightness level (0-255)

RTC_I2C_BUS     = 1             # I2C bus for DS3231 (usually 1)
RTC_I2C_ADDRESS = 0x68          # DS3231 I2C address
RTC_FALLBACK    = True          # Use system time if RTC unavailable

LOG_FILE        = "/var/log/dmx-scheduler.log"
LOG_LEVEL       = "INFO"

POLL_INTERVAL_S = 0.05          # Scheduler poll interval (seconds)

# ============================================================
#  END OF USER CONFIGURATION
# ============================================================

# ---------------------------------------------------------------------------
#  Logging
# ---------------------------------------------------------------------------

def setup_logging():
    """Configure logging to file + console."""
    logger = logging.getLogger("dmx")
    logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))
    logger.handlers.clear()

    fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | %(message)s",
                            datefmt="%Y-%m-%d %H:%M:%S")

    # Console
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    # File (with rotation)
    try:
        log_dir = os.path.dirname(LOG_FILE)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        fh = RotatingFileHandler(LOG_FILE, maxBytes=1_048_576, backupCount=3)
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    except OSError:
        logger.warning(f"Could not open log file {LOG_FILE}, logging to console only")

    return logger

log = setup_logging()

# ---------------------------------------------------------------------------
#  DS3231 RTC
# ---------------------------------------------------------------------------

try:
    import smbus2
    _i2c_bus = smbus2.SMBus(RTC_I2C_BUS)
    _i2c_bus.read_byte_data(RTC_I2C_ADDRESS, 0x00)  # test read
    _rtc_available = True
    log.info(f"DS3231 RTC found on I2C bus {RTC_I2C_BUS}")
except Exception:
    _i2c_bus = None
    _rtc_available = False
    if RTC_FALLBACK:
        log.warning("RTC not available — using system time as fallback")
    else:
        log.error("RTC not available and fallback disabled, exiting")
        sys.exit(1)


def _bcd_to_int(bcd):
    return (bcd & 0x0F) + ((bcd >> 4) * 10)


def get_rtc_time():
    """Read current time from DS3231 RTC, or fall back to system time."""
    if not _rtc_available or _i2c_bus is None:
        return datetime.now()
    try:
        data = _i2c_bus.read_i2c_block_data(RTC_I2C_ADDRESS, 0x00, 7)
        seconds = _bcd_to_int(data[0] & 0x7F)
        minutes = _bcd_to_int(data[1])
        hours_reg = data[2]
        if hours_reg & 0x40:  # 12-hour mode
            hours = _bcd_to_int(hours_reg & 0x1F)
            if hours_reg & 0x20:
                hours = (hours % 12) + 12
        else:
            hours = _bcd_to_int(hours_reg & 0x3F)
        day = _bcd_to_int(data[4])
        month = _bcd_to_int(data[5] & 0x1F)
        year = _bcd_to_int(data[6]) + 2000
        return datetime(year, month, day, hours, minutes, seconds)
    except OSError:
        log.warning("RTC read failed, falling back to system time")
        return datetime.now()


def is_rtc_available():
    return _rtc_available

# ---------------------------------------------------------------------------
#  DMX (via OLA)
# ---------------------------------------------------------------------------

try:
    from ola.ClientWrapper import ClientWrapper
    _ola_available = True
except ImportError:
    _ola_available = False
    log.warning("OLA not installed — DMX commands will be simulated")


def dmx_send_on():
    """Send the configured intensity to all configured DMX channels."""
    if not _ola_available:
        log.info(f"[SIMULATED] DMX ON: channels {DMX_CHANNELS} = {DMX_INTENSITY}")
        return True

    try:
        wrapper = ClientWrapper()
        client = wrapper.Client()
        frame = array('B', [0] * 512)
        for ch in DMX_CHANNELS:
            frame[ch - 1] = min(255, max(0, DMX_INTENSITY))

        def on_sent(status):
            wrapper.Stop()

        client.SendDmx(DMX_UNIVERSE, frame, on_sent)
        wrapper.Run()
        log.info(f"DMX ON: channels {DMX_CHANNELS} = {DMX_INTENSITY}")
        return True
    except Exception as e:
        log.error(f"DMX send failed: {e}")
        return False

# ---------------------------------------------------------------------------
#  Scheduler
# ---------------------------------------------------------------------------

_shutdown = threading.Event()


def _parse_trigger_time(time_str):
    """Parse HH:MM:SS string into (hour, minute, second)."""
    parts = time_str.strip().split(":")
    if len(parts) != 3:
        raise ValueError(f"Invalid time format: {time_str}. Use HH:MM:SS")
    h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
    if not (0 <= h <= 23 and 0 <= m <= 59 and 0 <= s <= 59):
        raise ValueError(f"Invalid time: {time_str}")
    return h, m, s


def run_scheduler():
    """Main loop: poll RTC and fire DMX ON at TRIGGER_TIME."""
    h, m, s = _parse_trigger_time(TRIGGER_TIME)
    log.info(f"Scheduler started — trigger at {TRIGGER_TIME}")
    log.info(f"RTC available: {is_rtc_available()}")

    last_triggered = None

    while not _shutdown.is_set():
        now = get_rtc_time()

        if now.hour == h and now.minute == m and now.second == s:
            # Don't re-trigger within the same second
            if last_triggered is None or (now - last_triggered).total_seconds() > 1:
                drift_ms = now.microsecond / 1000
                log.info(f"TRIGGER at {now.strftime('%H:%M:%S')}.{drift_ms:.0f}ms")
                dmx_send_on()
                last_triggered = now

        time.sleep(POLL_INTERVAL_S)

    log.info("Scheduler stopped")


def _signal_handler(signum, _frame):
    log.info(f"Received signal {signum}, shutting down...")
    _shutdown.set()


# ---------------------------------------------------------------------------
#  Entry Point
# ---------------------------------------------------------------------------

def main():
    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    log.info("=" * 50)
    log.info("DMX Light Scheduler v2.0 — Starting")
    log.info("=" * 50)

    try:
        run_scheduler()
    except Exception as e:
        log.exception(f"Fatal error: {e}")
        sys.exit(1)

    log.info("Shutdown complete")


if __name__ == "__main__":
    main()
