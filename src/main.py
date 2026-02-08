#!/usr/bin/env python3
"""
DMX Light Control System - Main Entry Point
============================================
Main scheduler script that reads DS3231 RTC time and triggers
DMX events at configured times.

Usage:
    python -m src.main
    python src/main.py

Configuration:
    Edit config.yaml to set trigger times and DMX settings.
"""

import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import get_config
from src.logger import setup_logger, log_startup, log_shutdown, get_logger
from src.rtc import get_rtc, is_rtc_available
from src.dmx_interface import get_dmx
from src.scheduler import get_scheduler


def on_trigger() -> None:
    """
    Callback function executed at scheduled trigger time.
    
    Performs the configured action (on/off/dim) on DMX lights.
    """
    logger = get_logger()
    config = get_config()
    dmx = get_dmx()
    
    action = config.trigger_action.lower()
    
    logger.info(f"Trigger action: {action}")
    
    if action == "on":
        # Turn lights on at default intensity
        dmx.all_on()
        
    elif action == "off":
        # Turn lights off
        dmx.all_off()
        
    elif action == "dim":
        # Perform dim ramp
        dmx.dim_ramp(
            start=config.dim_start_level,
            end=config.dim_end_level,
            steps=config.dim_steps,
            delay_ms=config.dim_delay_ms
        )
    else:
        logger.warning(f"Unknown action: {action}, defaulting to 'on'")
        dmx.all_on()


def main() -> int:
    """
    Main entry point for the DMX scheduler.
    
    Returns:
        Exit code (0 for success, non-zero for error).
    """
    # Load configuration
    config = get_config()
    
    # Setup logging
    logger = setup_logger(
        name="dmx_scheduler",
        level=config.log_level,
        log_file=config.log_file,
        console=config.log_console,
        max_bytes=config.log_max_bytes,
        backup_count=config.log_backup_count
    )
    
    log_startup()
    
    try:
        # Initialize RTC
        rtc = get_rtc(
            i2c_bus=config.rtc_i2c_bus,
            i2c_address=config.rtc_i2c_address,
            fallback_to_system=config.rtc_fallback_to_system
        )
        
        if is_rtc_available():
            current_time = rtc.get_time()
            logger.info(f"RTC time: {current_time.strftime('%Y-%m-%d %H:%M:%S')}")
        else:
            if config.rtc_fallback_to_system:
                logger.warning("RTC not available, using system time as fallback")
            else:
                logger.error("RTC not available and fallback disabled")
                return 1
        
        # Initialize DMX interface
        dmx = get_dmx(
            universe=config.dmx_universe,
            channels=config.dmx_channels,
            default_intensity=config.dmx_default_intensity
        )
        
        if dmx.is_available():
            logger.info(f"DMX ready on universe {config.dmx_universe}")
        else:
            logger.warning("OLA not available, DMX operations will be simulated")
        
        # Initialize scheduler
        scheduler = get_scheduler(poll_interval_ms=50)
        
        # Register the daily trigger
        scheduler.schedule_daily(
            time_str=config.trigger_time,
            callback=on_trigger,
            name="daily_dmx_trigger"
        )
        
        logger.info(f"Scheduled trigger at {config.trigger_time}")
        
        # Run scheduler (blocking)
        logger.info("Starting scheduler loop...")
        scheduler.run()
        
        log_shutdown("Normal shutdown")
        return 0
        
    except KeyboardInterrupt:
        log_shutdown("User interrupt (Ctrl+C)")
        return 0
        
    except Exception as e:
        logger.exception(f"Fatal error: {e}")
        log_shutdown(f"Error: {e}")
        return 1
    
    finally:
        # Cleanup
        try:
            dmx = get_dmx()
            dmx.close()
        except:
            pass


if __name__ == "__main__":
    sys.exit(main())
