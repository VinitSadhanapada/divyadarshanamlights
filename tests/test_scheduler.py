#!/usr/bin/env python3
"""
Tests for DMX scheduler — covers scheduling, RTC, and DMX on/off.

Run with: pytest tests/test_scheduler.py -v
"""

import sys
import os
import time
import threading
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


class TestTimeScheduling:
    """Test time parsing and trigger detection."""

    def test_valid_time_parsing(self):
        from dmx_scheduler import _parse_trigger_time

        assert _parse_trigger_time("07:00:00") == (7, 0, 0)
        assert _parse_trigger_time("19:30:45") == (19, 30, 45)
        assert _parse_trigger_time("00:00:00") == (0, 0, 0)
        assert _parse_trigger_time("23:59:59") == (23, 59, 59)

    def test_invalid_time_parsing(self):
        from dmx_scheduler import _parse_trigger_time

        with pytest.raises(ValueError):
            _parse_trigger_time("invalid")
        with pytest.raises(ValueError):
            _parse_trigger_time("25:00:00")
        with pytest.raises(ValueError):
            _parse_trigger_time("12:60:00")

    def test_rtc_returns_datetime(self):
        from dmx_scheduler import get_rtc_time

        result = get_rtc_time()
        assert isinstance(result, datetime)

    def test_rtc_time_reasonable(self):
        from dmx_scheduler import get_rtc_time

        rtc = get_rtc_time()
        diff = abs((rtc - datetime.now()).total_seconds())
        assert diff < 5.0, f"RTC differs from system by {diff}s"

    def test_consecutive_reads_monotonic(self):
        from dmx_scheduler import get_rtc_time

        readings = []
        for _ in range(5):
            readings.append(get_rtc_time())
            time.sleep(0.05)

        for i in range(1, len(readings)):
            assert readings[i] >= readings[i-1], "Time went backwards!"


class TestSchedulerLoop:
    """Test the scheduler behavior."""

    def test_scheduler_runs_and_stops(self):
        from dmx_scheduler import _shutdown, run_scheduler

        # Set shutdown immediately so run_scheduler exits after one loop
        _shutdown.set()
        # Should not hang — just exits
        run_scheduler()
        _shutdown.clear()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
