"""
Configuration Module
====================
Loads and validates configuration from YAML file.
Provides fallback defaults if config is missing or invalid.
"""

import os
import yaml
from typing import Dict, Any, List

# Default configuration values
DEFAULTS: Dict[str, Any] = {
    "dmx": {
        "universe": 1,
        "channels": [1, 2],
        "default_intensity": 255,
    },
    "schedule": {
        "trigger_time": "19:00:00",
        "action": "on",
    },
    "dimming": {
        "steps": 10,
        "delay_ms": 100,
        "start_level": 0,
        "end_level": 255,
    },
    "rtc": {
        "i2c_bus": 1,
        "i2c_address": 0x68,
        "fallback_to_system": True,
    },
    "logging": {
        "level": "INFO",
        "file": "/var/log/dmx-scheduler.log",
        "console": True,
        "max_bytes": 1048576,
        "backup_count": 3,
    },
}


class Config:
    """
    Configuration manager for DMX Light Control System.
    
    Loads configuration from YAML file and provides access to settings
    with fallback to defaults if values are missing.
    """
    
    def __init__(self, config_path: str = None):
        """
        Initialize configuration.
        
        Args:
            config_path: Path to YAML config file. If None, uses default path.
        """
        # Determine config path
        if config_path is None:
            # Look for config.yaml in project root
            self._config_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "config.yaml"
            )
        else:
            self._config_path = config_path
        
        # Load configuration
        self._config = self._load_config()
    
    def _load_config(self) -> Dict[str, Any]:
        """
        Load configuration from YAML file.
        
        Returns:
            Merged configuration dictionary with defaults.
        """
        config = DEFAULTS.copy()
        
        if os.path.exists(self._config_path):
            try:
                with open(self._config_path, 'r') as f:
                    file_config = yaml.safe_load(f)
                
                if file_config:
                    # Deep merge file config with defaults
                    config = self._deep_merge(config, file_config)
                    
            except yaml.YAMLError as e:
                print(f"Warning: Error parsing config file: {e}")
                print("Using default configuration.")
            except IOError as e:
                print(f"Warning: Error reading config file: {e}")
                print("Using default configuration.")
        else:
            print(f"Warning: Config file not found at {self._config_path}")
            print("Using default configuration.")
        
        return config
    
    def _deep_merge(self, base: Dict, override: Dict) -> Dict:
        """
        Deep merge two dictionaries.
        
        Args:
            base: Base dictionary with defaults.
            override: Dictionary with override values.
        
        Returns:
            Merged dictionary.
        """
        result = base.copy()
        
        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._deep_merge(result[key], value)
            else:
                result[key] = value
        
        return result
    
    # -------------------------------------------------------------------------
    # DMX Settings
    # -------------------------------------------------------------------------
    
    @property
    def dmx_universe(self) -> int:
        """Get DMX universe number."""
        return self._config["dmx"]["universe"]
    
    @property
    def dmx_channels(self) -> List[int]:
        """Get list of DMX channels to control."""
        return self._config["dmx"]["channels"]
    
    @property
    def dmx_default_intensity(self) -> int:
        """Get default intensity level (0-255)."""
        return self._config["dmx"]["default_intensity"]
    
    # -------------------------------------------------------------------------
    # Schedule Settings
    # -------------------------------------------------------------------------
    
    @property
    def trigger_time(self) -> str:
        """Get daily trigger time (HH:MM:SS)."""
        return self._config["schedule"]["trigger_time"]
    
    @property
    def trigger_action(self) -> str:
        """Get action at trigger time."""
        return self._config["schedule"]["action"]
    
    # -------------------------------------------------------------------------
    # Dimming Settings
    # -------------------------------------------------------------------------
    
    @property
    def dim_steps(self) -> int:
        """Get number of dimming steps."""
        return self._config["dimming"]["steps"]
    
    @property
    def dim_delay_ms(self) -> int:
        """Get delay between dim steps in milliseconds."""
        return self._config["dimming"]["delay_ms"]
    
    @property
    def dim_start_level(self) -> int:
        """Get start level for dimming ramp."""
        return self._config["dimming"]["start_level"]
    
    @property
    def dim_end_level(self) -> int:
        """Get end level for dimming ramp."""
        return self._config["dimming"]["end_level"]
    
    # -------------------------------------------------------------------------
    # RTC Settings
    # -------------------------------------------------------------------------
    
    @property
    def rtc_i2c_bus(self) -> int:
        """Get I2C bus number for RTC."""
        return self._config["rtc"]["i2c_bus"]
    
    @property
    def rtc_i2c_address(self) -> int:
        """Get I2C address for DS3231 RTC."""
        return self._config["rtc"]["i2c_address"]
    
    @property
    def rtc_fallback_to_system(self) -> bool:
        """Check if should fallback to system time if RTC unavailable."""
        return self._config["rtc"]["fallback_to_system"]
    
    # -------------------------------------------------------------------------
    # Logging Settings
    # -------------------------------------------------------------------------
    
    @property
    def log_level(self) -> str:
        """Get logging level."""
        return self._config["logging"]["level"]
    
    @property
    def log_file(self) -> str:
        """Get log file path."""
        return self._config["logging"]["file"]
    
    @property
    def log_console(self) -> bool:
        """Check if should log to console."""
        return self._config["logging"]["console"]
    
    @property
    def log_max_bytes(self) -> int:
        """Get max log file size in bytes."""
        return self._config["logging"]["max_bytes"]
    
    @property
    def log_backup_count(self) -> int:
        """Get number of backup log files to keep."""
        return self._config["logging"]["backup_count"]
    
    def reload(self) -> None:
        """Reload configuration from file."""
        self._config = self._load_config()
    
    def get_raw(self) -> Dict[str, Any]:
        """Get raw configuration dictionary."""
        return self._config.copy()


# Global config instance (lazy loaded)
_config_instance: Config = None


def get_config(config_path: str = None) -> Config:
    """
    Get the global configuration instance.
    
    Args:
        config_path: Optional path to config file (only used on first call).
    
    Returns:
        Config instance.
    """
    global _config_instance
    
    if _config_instance is None:
        _config_instance = Config(config_path)
    
    return _config_instance
