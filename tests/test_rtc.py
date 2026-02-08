"""
RTC Module Tests
================
Tests for DS3231 RTC time management functionality.

Run with: pytest tests/test_rtc.py -v
"""

import sys
import os
from datetime import datetime
from unittest.mock import Mock, patch, MagicMock

import pytest

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestDS3231:
    """Tests for DS3231 RTC class."""
    
    def test_rtc_time_format(self):
        """Test that RTC returns proper datetime format."""
        from src.rtc import get_rtc_time
        
        time = get_rtc_time()
        
        # Should return a datetime object
        assert isinstance(time, datetime)
        
        # Should have all components
        assert hasattr(time, 'year')
        assert hasattr(time, 'month')
        assert hasattr(time, 'day')
        assert hasattr(time, 'hour')
        assert hasattr(time, 'minute')
        assert hasattr(time, 'second')
    
    def test_rtc_time_reasonable(self):
        """Test that RTC time is reasonable (not far from system time)."""
        from src.rtc import get_rtc_time
        
        rtc_time = get_rtc_time()
        system_time = datetime.now()
        
        # RTC time should be within a few seconds of system time
        # (allows for minor drift or initialization overhead)
        # Note: For daily scheduling, a few seconds drift is acceptable
        diff = abs((rtc_time - system_time).total_seconds())
        assert diff < 5.0, f"RTC time differs from system by {diff}s"
    
    def test_fallback_to_system(self):
        """Test fallback to system time when RTC unavailable."""
        from src.rtc import DS3231
        
        # Create RTC with fallback enabled but mock SMBus to fail
        with patch.dict('sys.modules', {'smbus2': MagicMock()}):
            rtc = DS3231(fallback_to_system=True)
            rtc._available = False
            
            time = rtc.get_time()
            
            # Should still return a valid datetime
            assert isinstance(time, datetime)
    
    def test_is_available(self):
        """Test RTC availability check."""
        from src.rtc import DS3231
        
        # When not available, should return False
        rtc = DS3231(fallback_to_system=True)
        
        # On Windows or non-Pi systems, RTC won't be available
        # Just make sure the check doesn't crash
        result = rtc.is_available()
        assert isinstance(result, bool)
    
    def test_bcd_conversion(self):
        """Test BCD to integer conversion."""
        from src.rtc import DS3231
        
        rtc = DS3231()
        
        # Test BCD to int
        assert rtc._bcd_to_int(0x00) == 0
        assert rtc._bcd_to_int(0x09) == 9
        assert rtc._bcd_to_int(0x10) == 10
        assert rtc._bcd_to_int(0x59) == 59
        assert rtc._bcd_to_int(0x23) == 23
        
        # Test int to BCD
        assert rtc._int_to_bcd(0) == 0x00
        assert rtc._int_to_bcd(9) == 0x09
        assert rtc._int_to_bcd(10) == 0x10
        assert rtc._int_to_bcd(59) == 0x59
        assert rtc._int_to_bcd(23) == 0x23


class TestRTCMocked:
    """Tests with mocked I2C bus."""
    
    @patch('src.rtc.SMBUS_AVAILABLE', True)
    def test_read_time_sequence(self):
        """Test reading time sequence from mock RTC."""
        from src.rtc import DS3231
        
        # Mock SMBus
        mock_bus = MagicMock()
        
        # Mock reading 07:30:45 on 2026-01-15
        mock_bus.read_i2c_block_data.return_value = [
            0x45,  # Seconds: 45
            0x30,  # Minutes: 30
            0x07,  # Hours: 07 (24-hour format)
            0x04,  # Day of week
            0x15,  # Date: 15
            0x01,  # Month: 01
            0x26,  # Year: 26 (2026)
        ]
        
        with patch('smbus2.SMBus', return_value=mock_bus):
            rtc = DS3231()
            rtc._available = True
            rtc._bus = mock_bus
            
            time = rtc.get_time()
            
            assert time.year == 2026
            assert time.month == 1
            assert time.day == 15
            assert time.hour == 7
            assert time.minute == 30
            assert time.second == 45


class TestRTCValidation:
    """Validation tests for RTC accuracy."""
    
    def test_time_consistency(self):
        """Test that consecutive reads are consistent."""
        from src.rtc import get_rtc_time
        import time
        
        readings = []
        for _ in range(5):
            readings.append(get_rtc_time())
            time.sleep(0.1)
        
        # Times should be monotonically increasing
        for i in range(1, len(readings)):
            assert readings[i] >= readings[i-1], "Time went backwards!"
    
    def test_rtc_vs_system_drift(self):
        """Test drift between RTC and system time."""
        from src.rtc import get_rtc_time
        import time
        
        # Take initial readings
        rtc_start = get_rtc_time()
        sys_start = datetime.now()
        
        # Wait a bit
        time.sleep(1.0)
        
        # Take final readings
        rtc_end = get_rtc_time()
        sys_end = datetime.now()
        
        # Calculate elapsed times
        rtc_elapsed = (rtc_end - rtc_start).total_seconds()
        sys_elapsed = (sys_end - sys_start).total_seconds()
        
        # Drift should be minimal (within 100ms per second)
        drift = abs(rtc_elapsed - sys_elapsed)
        assert drift < 0.2, f"Excessive drift: {drift}s over 1 second"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
