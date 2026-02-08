"""
DMX Interface Tests
===================
Tests for DMX on/off, intensity control, and dimming.

Run with: pytest tests/test_dmx.py -v
"""

import sys
import os
import time
from unittest.mock import Mock, patch, MagicMock

import pytest

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestDMXInterface:
    """Tests for DMX interface functionality."""
    
    def test_dmx_initialization(self):
        """Test DMX interface can be created."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(universe=1, channels=[1, 2])
        
        assert dmx._universe == 1
        assert dmx._channels == [1, 2]
    
    def test_channel_validation(self):
        """Test invalid channel validation."""
        from src.dmx_interface import DMXInterface
        
        # Channel 0 is invalid
        with pytest.raises(ValueError):
            DMXInterface(channels=[0, 1])
        
        # Channel 513 is invalid
        with pytest.raises(ValueError):
            DMXInterface(channels=[513])
    
    def test_intensity_clamping(self):
        """Test intensity values are clamped to 0-255."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface()
        
        # Set intensity above max
        dmx.set_intensity(1, 300)
        assert dmx.get_channel_value(1) == 255
        
        # Set intensity below min
        dmx.set_intensity(1, -10)
        assert dmx.get_channel_value(1) == 0
    
    def test_set_single_channel(self):
        """Test setting a single channel."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1, 2])
        
        dmx.set_intensity(1, 100)
        assert dmx.get_channel_value(1) == 100
        assert dmx.get_channel_value(2) == 0
        
        dmx.set_intensity(2, 200)
        assert dmx.get_channel_value(1) == 100
        assert dmx.get_channel_value(2) == 200
    
    def test_all_on(self):
        """Test turning all lights on."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1, 2], default_intensity=255)
        
        dmx.all_on()
        
        assert dmx.get_channel_value(1) == 255
        assert dmx.get_channel_value(2) == 255
    
    def test_all_on_custom_intensity(self):
        """Test turning all lights on with custom intensity."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1, 2])
        
        dmx.all_on(intensity=128)
        
        assert dmx.get_channel_value(1) == 128
        assert dmx.get_channel_value(2) == 128
    
    def test_all_off(self):
        """Test turning all lights off."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1, 2])
        
        # First turn on
        dmx.all_on()
        assert dmx.get_channel_value(1) == 255
        
        # Then turn off
        dmx.all_off()
        assert dmx.get_channel_value(1) == 0
        assert dmx.get_channel_value(2) == 0
    
    def test_blackout(self):
        """Test blackout functionality."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1, 2])
        
        # Set some values
        dmx.set_intensity(1, 100)
        dmx.set_intensity(100, 200)  # Another channel
        
        # Blackout
        dmx.blackout()
        
        # All channels should be 0
        for ch in range(1, 513):
            assert dmx.get_channel_value(ch) == 0
    
    def test_channel_isolation(self):
        """Test that channels don't affect each other."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1, 5, 10])
        
        # Set different values
        dmx.set_intensity(1, 50)
        dmx.set_intensity(5, 150)
        dmx.set_intensity(10, 255)
        
        # Verify isolation
        assert dmx.get_channel_value(1) == 50
        assert dmx.get_channel_value(5) == 150
        assert dmx.get_channel_value(10) == 255
        
        # Nearby channels should be 0
        assert dmx.get_channel_value(2) == 0
        assert dmx.get_channel_value(4) == 0
        assert dmx.get_channel_value(6) == 0


class TestDimmingRamp:
    """Tests for dimming ramp functionality."""
    
    def test_dim_ramp_up(self):
        """Test dimming ramp from 0 to 255."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1])
        
        # Track levels at each step
        levels = []
        
        def callback(step, level):
            levels.append(level)
        
        dmx.dim_ramp(
            start=0,
            end=255,
            steps=5,
            delay_ms=10,  # Fast for testing
            callback=callback
        )
        
        # Should have 6 levels (0 to 5 inclusive)
        assert len(levels) == 6
        
        # First should be 0, last should be 255
        assert levels[0] == 0
        assert levels[-1] == 255
        
        # Should be monotonically increasing
        for i in range(1, len(levels)):
            assert levels[i] >= levels[i-1]
    
    def test_dim_ramp_down(self):
        """Test dimming ramp from 255 to 0."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1])
        
        levels = []
        
        def callback(step, level):
            levels.append(level)
        
        dmx.dim_ramp(
            start=255,
            end=0,
            steps=5,
            delay_ms=10,
            callback=callback
        )
        
        # First should be 255, last should be 0
        assert levels[0] == 255
        assert levels[-1] == 0
        
        # Should be monotonically decreasing
        for i in range(1, len(levels)):
            assert levels[i] <= levels[i-1]
    
    def test_dim_ramp_timing(self):
        """Test that dim ramp takes expected time."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1])
        
        steps = 5
        delay_ms = 100
        expected_time = (steps * delay_ms) / 1000.0
        
        start_time = time.time()
        dmx.dim_ramp(start=0, end=255, steps=steps, delay_ms=delay_ms)
        elapsed = time.time() - start_time
        
        # Should take approximately the expected time (with some tolerance)
        assert elapsed >= expected_time * 0.8
        assert elapsed <= expected_time * 1.5
    
    def test_dim_step_values(self):
        """Test that dim steps are evenly distributed."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1])
        
        levels = []
        
        def callback(step, level):
            levels.append(level)
        
        dmx.dim_ramp(
            start=0,
            end=100,
            steps=10,
            delay_ms=10,
            callback=callback
        )
        
        # Check approximate step size
        expected_step = 10  # 100 / 10 steps
        
        for i in range(1, len(levels)):
            actual_step = levels[i] - levels[i-1]
            # Allow some tolerance for rounding
            assert abs(actual_step - expected_step) <= 1


class TestDMXSequences:
    """Tests for DMX on/off sequences."""
    
    def test_on_off_sequence(self):
        """Test repeated on/off sequence."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1])
        
        for _ in range(5):
            dmx.all_on()
            assert dmx.get_channel_value(1) == 255
            
            dmx.all_off()
            assert dmx.get_channel_value(1) == 0
    
    def test_intensity_sequence(self):
        """Test setting various intensity levels."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1])
        
        test_levels = [0, 25, 50, 75, 100, 125, 150, 175, 200, 225, 255]
        
        for level in test_levels:
            dmx.set_intensity(1, level)
            assert dmx.get_channel_value(1) == level
    
    def test_multi_channel_sequence(self):
        """Test multi-channel DMX operations."""
        from src.dmx_interface import DMXInterface
        
        dmx = DMXInterface(channels=[1, 2, 3])
        
        # Set all to different values
        channel_values = [(1, 100), (2, 150), (3, 200)]
        dmx.send_dmx(channel_values)
        
        assert dmx.get_channel_value(1) == 100
        assert dmx.get_channel_value(2) == 150
        assert dmx.get_channel_value(3) == 200


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
