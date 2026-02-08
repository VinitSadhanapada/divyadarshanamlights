"""
DMX Interface Module
====================
Wrapper around OLA (Open Lighting Architecture) for DMX control.
Provides simple functions for on/off, intensity, and dimming.
"""

import time
from typing import List, Optional, Callable
from array import array

from .logger import get_logger, log_error, log_trigger_event

# Try to import OLA client
# This will fail if OLA is not installed
try:
    from ola.ClientWrapper import ClientWrapper
    from ola.OlaClient import OlaClient
    OLA_AVAILABLE = True
except ImportError:
    OLA_AVAILABLE = False
    ClientWrapper = None
    OlaClient = None


class DMXInterface:
    """
    DMX interface using OLA (Open Lighting Architecture).
    
    Provides methods to control DMX lights:
    - Set intensity for specific channels
    - Turn all lights on/off
    - Smooth dimming ramps
    """
    
    # DMX constants
    DMX_MIN = 0
    DMX_MAX = 255
    DMX_CHANNELS = 512
    
    def __init__(
        self,
        universe: int = 1,
        channels: List[int] = None,
        default_intensity: int = 255
    ):
        """
        Initialize DMX interface.
        
        Args:
            universe: OLA universe number (must be patched in OLA).
            channels: List of DMX channels to control (1-512).
            default_intensity: Default intensity level (0-255).
        """
        self._universe = universe
        self._channels = channels or [1, 2]
        self._default_intensity = max(0, min(255, default_intensity))
        self._wrapper: Optional[ClientWrapper] = None
        self._client: Optional[OlaClient] = None
        self._available = False
        self._last_frame: array = array('B', [0] * self.DMX_CHANNELS)
        
        # Validate channels
        for ch in self._channels:
            if not 1 <= ch <= 512:
                raise ValueError(f"Invalid DMX channel: {ch}. Must be 1-512.")
        
        # Initialize OLA connection
        self._init_ola()
    
    def _init_ola(self) -> None:
        """Initialize OLA client connection."""
        logger = get_logger()
        
        if not OLA_AVAILABLE:
            logger.warning("OLA not available - DMX operations will be simulated")
            return
        
        try:
            self._wrapper = ClientWrapper()
            self._client = self._wrapper.Client()
            self._available = True
            logger.info(f"OLA initialized for universe {self._universe}")
            
        except Exception as e:
            log_error("DMX", e, "Failed to initialize OLA client")
            self._wrapper = None
            self._client = None
    
    def is_available(self) -> bool:
        """
        Check if DMX interface is available.
        
        Returns:
            True if OLA is connected and running.
        """
        return self._available and self._client is not None
    
    def _send_frame(self) -> bool:
        """
        Send the current DMX frame to OLA.
        
        Returns:
            True if successful, False otherwise.
        """
        logger = get_logger()
        
        if not self._available:
            # Simulate DMX output when OLA not available
            logger.debug(f"[SIMULATE] DMX frame sent to universe {self._universe}")
            return True
        
        try:
            # OLA uses synchronous send
            self._client.SendDmx(
                self._universe,
                self._last_frame,
                self._dmx_sent_callback
            )
            
            # Run the OLA wrapper briefly to process the send
            self._wrapper.Run()
            
            return True
            
        except Exception as e:
            log_error("DMX", e, "Failed to send DMX frame")
            self._available = False
            return False
    
    def _dmx_sent_callback(self, state) -> None:
        """Callback for DMX send completion."""
        # Stop the wrapper run loop
        if self._wrapper:
            self._wrapper.Stop()
    
    def send_dmx(self, channel_values: List[tuple]) -> bool:
        """
        Send DMX values to specified channels.
        
        Args:
            channel_values: List of (channel, value) tuples.
                           Channel is 1-512, value is 0-255.
        
        Returns:
            True if successful, False otherwise.
        """
        # Update frame with new values
        for channel, value in channel_values:
            if 1 <= channel <= 512:
                self._last_frame[channel - 1] = max(0, min(255, value))
        
        return self._send_frame()
    
    def set_intensity(self, channel: int, level: int) -> bool:
        """
        Set intensity for a single channel.
        
        Args:
            channel: DMX channel (1-512).
            level: Intensity level (0-255).
        
        Returns:
            True if successful, False otherwise.
        """
        logger = get_logger()
        
        if not 1 <= channel <= 512:
            logger.error(f"Invalid channel: {channel}")
            return False
        
        level = max(0, min(255, level))
        self._last_frame[channel - 1] = level
        
        success = self._send_frame()
        
        if success:
            logger.debug(f"Channel {channel} set to {level}")
        
        return success
    
    def set_all_channels(self, level: int) -> bool:
        """
        Set all configured channels to the same intensity.
        
        Args:
            level: Intensity level (0-255).
        
        Returns:
            True if successful, False otherwise.
        """
        logger = get_logger()
        level = max(0, min(255, level))
        
        for channel in self._channels:
            self._last_frame[channel - 1] = level
        
        success = self._send_frame()
        
        if success:
            channels_str = ", ".join(str(ch) for ch in self._channels)
            logger.debug(f"Channels [{channels_str}] set to {level}")
        
        return success
    
    def all_on(self, intensity: int = None) -> bool:
        """
        Turn all configured lights ON.
        
        Args:
            intensity: Optional intensity level. Uses default if None.
        
        Returns:
            True if successful, False otherwise.
        """
        level = intensity if intensity is not None else self._default_intensity
        success = self.set_all_channels(level)
        
        log_trigger_event(
            "DMX_ON",
            f"Channels: {self._channels}, Intensity: {level}",
            success
        )
        
        return success
    
    def all_off(self) -> bool:
        """
        Turn all configured lights OFF.
        
        Returns:
            True if successful, False otherwise.
        """
        success = self.set_all_channels(0)
        
        log_trigger_event(
            "DMX_OFF",
            f"Channels: {self._channels}",
            success
        )
        
        return success
    
    def dim_ramp(
        self,
        start: int = 0,
        end: int = 255,
        steps: int = 10,
        delay_ms: int = 100,
        callback: Callable[[int, int], None] = None
    ) -> bool:
        """
        Perform a smooth dimming ramp on all configured channels.
        
        Args:
            start: Starting intensity (0-255).
            end: Ending intensity (0-255).
            steps: Number of steps in the ramp.
            delay_ms: Delay between steps in milliseconds.
            callback: Optional callback(step, level) called at each step.
        
        Returns:
            True if successful, False otherwise.
        """
        logger = get_logger()
        
        start = max(0, min(255, start))
        end = max(0, min(255, end))
        steps = max(1, steps)
        delay_sec = delay_ms / 1000.0
        
        log_trigger_event(
            "DIM_RAMP_START",
            f"Start: {start}, End: {end}, Steps: {steps}, Delay: {delay_ms}ms",
            True
        )
        
        # Calculate step size
        step_size = (end - start) / steps
        
        success = True
        for i in range(steps + 1):
            level = int(start + (step_size * i))
            level = max(0, min(255, level))
            
            if not self.set_all_channels(level):
                success = False
                break
            
            if callback:
                callback(i, level)
            
            logger.debug(f"Dim step {i}/{steps}: level {level}")
            
            # Don't sleep after last step
            if i < steps:
                time.sleep(delay_sec)
        
        log_trigger_event(
            "DIM_RAMP_END",
            f"Final level: {end}",
            success
        )
        
        return success
    
    def blackout(self) -> bool:
        """
        Blackout all 512 DMX channels.
        
        Returns:
            True if successful, False otherwise.
        """
        self._last_frame = array('B', [0] * self.DMX_CHANNELS)
        success = self._send_frame()
        
        log_trigger_event("DMX_BLACKOUT", "All 512 channels", success)
        
        return success
    
    def get_channel_value(self, channel: int) -> int:
        """
        Get the current value of a channel (from local cache).
        
        Args:
            channel: DMX channel (1-512).
        
        Returns:
            Current intensity value (0-255).
        """
        if 1 <= channel <= 512:
            return self._last_frame[channel - 1]
        return 0
    
    def close(self) -> None:
        """Close DMX interface and cleanup."""
        logger = get_logger()
        
        # Send blackout before closing
        self.blackout()
        
        if self._wrapper:
            self._wrapper = None
            self._client = None
            self._available = False
            
        logger.info("DMX interface closed")


# Global DMX instance
_dmx_instance: Optional[DMXInterface] = None


def get_dmx(
    universe: int = 1,
    channels: List[int] = None,
    default_intensity: int = 255
) -> DMXInterface:
    """
    Get the global DMX interface instance.
    
    Args:
        universe: OLA universe number.
        channels: List of DMX channels to control.
        default_intensity: Default intensity level.
    
    Returns:
        DMXInterface instance.
    """
    global _dmx_instance
    
    if _dmx_instance is None:
        _dmx_instance = DMXInterface(universe, channels, default_intensity)
    
    return _dmx_instance


def set_dmx_channels(channel_values: dict, universe: int = 1) -> bool:
    """
    Convenience function to set multiple DMX channel values.
    
    Args:
        channel_values: Dictionary of {channel: value} pairs.
                       Channel is 1-512, value is 0-255.
        universe: OLA universe number.
    
    Returns:
        True if successful, False otherwise.
    
    Example:
        set_dmx_channels({1: 255, 2: 128, 3: 0})
    """
    dmx = get_dmx(universe=universe)
    
    # Convert dict to list of tuples
    values_list = [(ch, val) for ch, val in channel_values.items()]
    
    return dmx.send_dmx(values_list)
