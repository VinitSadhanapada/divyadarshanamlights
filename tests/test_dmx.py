#!/usr/bin/env python3
"""
Tests for DMX interface — on/off and channel operations.

Run with: pytest tests/test_dmx.py -v
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


class TestDMXSend:
    """Test DMX send functionality."""

    def test_dmx_send_on_simulated(self):
        """When OLA is unavailable, dmx_send_on should succeed in simulation mode."""
        from dmx_scheduler import dmx_send_on
        # On non-Pi systems, OLA won't be available — should simulate
        result = dmx_send_on()
        assert result == True

    def test_config_values_valid(self):
        """Config constants should have valid values."""
        from dmx_scheduler import DMX_UNIVERSE, DMX_CHANNELS, DMX_INTENSITY, TRIGGER_TIME

        assert isinstance(DMX_UNIVERSE, int) and DMX_UNIVERSE >= 1
        assert isinstance(DMX_CHANNELS, list) and len(DMX_CHANNELS) > 0
        assert 0 <= DMX_INTENSITY <= 255
        assert len(TRIGGER_TIME.split(":")) == 3


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
