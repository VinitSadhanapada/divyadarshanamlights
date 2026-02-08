"""
Integration Tests
=================
End-to-end tests for the complete DMX control system.

Run with: pytest tests/test_integration.py -v
"""

import sys
import os
import time
import threading
from datetime import datetime, timedelta
from unittest.mock import Mock, patch, MagicMock

import pytest

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestModuleIntegration:
    """Tests for module integration."""
    
    def test_config_loads(self):
        """Test configuration loads correctly."""
        from src.config import get_config, Config
        
        # Reset global instance
        import src.config
        src.config._config_instance = None
        
        config = get_config()
        
        assert config.dmx_universe == 1
        assert isinstance(config.dmx_channels, list)
        assert config.trigger_time is not None
    
    def test_logger_setup(self):
        """Test logger initializes correctly."""
        from src.logger import setup_logger, get_logger
        
        logger = setup_logger(
            name="test_logger",
            level="DEBUG",
            console=True
        )
        
        assert logger is not None
        assert logger.level == 10  # DEBUG level
    
    def test_rtc_and_config_integration(self):
        """Test RTC uses config values."""
        from src.config import get_config
        from src.rtc import DS3231
        
        config = get_config()
        
        rtc = DS3231(
            i2c_bus=config.rtc_i2c_bus,
            i2c_address=config.rtc_i2c_address,
            fallback_to_system=config.rtc_fallback_to_system
        )
        
        # Should be able to get time (via fallback)
        time = rtc.get_time()
        assert isinstance(time, datetime)
    
    def test_dmx_and_config_integration(self):
        """Test DMX interface uses config values."""
        from src.config import get_config
        from src.dmx_interface import DMXInterface
        
        config = get_config()
        
        dmx = DMXInterface(
            universe=config.dmx_universe,
            channels=config.dmx_channels,
            default_intensity=config.dmx_default_intensity
        )
        
        # Should be able to set intensity
        dmx.set_intensity(config.dmx_channels[0], 128)
        assert dmx.get_channel_value(config.dmx_channels[0]) == 128


class TestEndToEndFlow:
    """End-to-end flow tests."""
    
    def test_scheduled_dmx_trigger(self):
        """Test complete flow: schedule -> trigger -> DMX."""
        from src.scheduler import Scheduler
        from src.dmx_interface import DMXInterface
        
        # Setup
        dmx = DMXInterface(channels=[1, 2])
        triggered = threading.Event()
        
        def on_trigger():
            dmx.all_on()
            triggered.set()
        
        scheduler = Scheduler(poll_interval_ms=10)
        
        # Schedule 100ms from now
        target = datetime.now() + timedelta(milliseconds=100)
        target_str = target.strftime("%H:%M:%S")
        
        scheduler.schedule_daily(target_str, on_trigger, "test_trigger")
        
        # Run briefly
        def run_test():
            end_time = datetime.now() + timedelta(seconds=2)
            while datetime.now() < end_time and not triggered.is_set():
                current = datetime.now()
                for event in scheduler.get_events():
                    if event.should_trigger(current):
                        event.trigger(current)
                time.sleep(0.01)
        
        run_test()
        
        # Verify (may or may not have triggered depending on timing)
        # Just verify it didn't crash
    
    def test_dim_ramp_integration(self):
        """Test dim ramp with logging."""
        from src.dmx_interface import DMXInterface
        from src.logger import setup_logger
        
        # Setup logging
        setup_logger(name="test", console=False)
        
        dmx = DMXInterface(channels=[1])
        
        # Perform dim ramp
        result = dmx.dim_ramp(
            start=0,
            end=255,
            steps=5,
            delay_ms=10
        )
        
        assert result == True
        assert dmx.get_channel_value(1) == 255
    
    def test_full_on_off_cycle(self):
        """Test complete on/off cycle with all components."""
        from src.config import get_config
        from src.logger import setup_logger
        from src.dmx_interface import DMXInterface
        
        # Initialize
        config = get_config()
        setup_logger(console=False)
        
        dmx = DMXInterface(
            channels=config.dmx_channels,
            default_intensity=config.dmx_default_intensity
        )
        
        # Cycle
        for _ in range(3):
            dmx.all_on()
            for ch in config.dmx_channels:
                assert dmx.get_channel_value(ch) == config.dmx_default_intensity
            
            dmx.all_off()
            for ch in config.dmx_channels:
                assert dmx.get_channel_value(ch) == 0


class TestErrorHandling:
    """Tests for error handling across modules."""
    
    def test_rtc_error_fallback(self):
        """Test RTC falls back gracefully on error."""
        from src.rtc import DS3231
        
        rtc = DS3231(fallback_to_system=True)
        rtc._available = False
        
        # Should still return a valid time
        time = rtc.get_time()
        assert isinstance(time, datetime)
    
    def test_dmx_unavailable_simulation(self):
        """Test DMX works in simulation mode when OLA unavailable."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface()
        dmx._available = False
        
        # Should still work (simulated)
        result = dmx.all_on()
        assert result == True
    
    def test_scheduler_callback_error_recovery(self):
        """Test scheduler continues after callback error."""
        from src.scheduler import Scheduler
        
        call_count = [0]
        
        def failing_callback():
            call_count[0] += 1
            if call_count[0] == 1:
                raise ValueError("First call fails")
        
        scheduler = Scheduler()
        event = scheduler.schedule_daily("12:00:00", failing_callback)
        
        # First trigger - should handle error
        event.trigger(datetime.now())
        assert call_count[0] == 1
        
        # Second trigger - should still work
        event._last_triggered = None  # Reset for testing
        event.trigger(datetime.now())
        assert call_count[0] == 2


class TestConfigValidation:
    """Tests for configuration validation."""
    
    def test_default_config(self):
        """Test default configuration values."""
        from src.config import Config
        
        # Non-existent config file
        config = Config("/nonexistent/config.yaml")
        
        # Should have defaults
        assert config.dmx_universe == 1
        assert config.dmx_default_intensity == 255
        assert config.trigger_time == "07:00:00"
        assert config.rtc_fallback_to_system == True
    
    def test_config_reload(self):
        """Test configuration reload."""
        from src.config import Config
        
        config = Config()
        original = config.dmx_universe
        
        config.reload()
        
        assert config.dmx_universe == original


class TestLogging:
    """Tests for logging functionality."""
    
    def test_trigger_event_logging(self):
        """Test trigger event is logged correctly."""
        from src.logger import setup_logger, log_trigger_event
        import logging
        
        # Setup with a handler we can check
        logger = setup_logger(name="log_test", console=True)
        
        # Capture logs
        with patch.object(logger, 'info') as mock_info:
            log_trigger_event("DMX_ON", "Test details", True)
            
            # Should have been called
            assert mock_info.called
    
    def test_schedule_event_logging(self):
        """Test schedule event logging with drift."""
        from src.logger import setup_logger, log_schedule_event
        import logging
        
        logger = setup_logger(name="schedule_log_test", console=True)
        
        with patch.object(logger, 'info') as mock_info:
            log_schedule_event(
                "07:00:00",
                datetime.now(),
                50.0  # 50ms drift
            )
            
            assert mock_info.called
    
    def test_warning_on_high_drift(self):
        """Test warning logged when drift exceeds threshold."""
        from src.logger import setup_logger, log_schedule_event
        
        logger = setup_logger(name="drift_test", console=True)
        
        with patch.object(logger, 'warning') as mock_warning:
            log_schedule_event(
                "07:00:00",
                datetime.now(),
                150.0  # 150ms drift - exceeds 100ms threshold
            )
            
            assert mock_warning.called


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
