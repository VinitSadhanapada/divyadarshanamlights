"""
Logging Module
==============
Centralized logging with timestamps for DMX Light Control System.
Supports both file and console output with rotation.
"""

import os
import sys
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime
from typing import Optional

# Module-level logger instance
_logger: Optional[logging.Logger] = None


def setup_logger(
    name: str = "dmx_scheduler",
    level: str = "INFO",
    log_file: str = None,
    console: bool = True,
    max_bytes: int = 1048576,
    backup_count: int = 3
) -> logging.Logger:
    """
    Setup and configure the logger.
    
    Args:
        name: Logger name.
        level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        log_file: Path to log file. None disables file logging.
        console: Whether to log to console.
        max_bytes: Max log file size before rotation.
        backup_count: Number of backup files to keep.
    
    Returns:
        Configured logger instance.
    """
    global _logger
    
    # Create logger
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    
    # Clear any existing handlers
    logger.handlers.clear()
    
    # Create formatter with timestamp
    formatter = logging.Formatter(
        fmt="%(asctime)s.%(msecs)03d | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    
    # Add console handler if enabled
    if console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.DEBUG)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
    
    # Add file handler if path provided
    if log_file:
        try:
            # Ensure log directory exists
            log_dir = os.path.dirname(log_file)
            if log_dir and not os.path.exists(log_dir):
                os.makedirs(log_dir, exist_ok=True)
            
            file_handler = RotatingFileHandler(
                log_file,
                maxBytes=max_bytes,
                backupCount=backup_count
            )
            file_handler.setLevel(logging.DEBUG)
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
            
        except (OSError, IOError) as e:
            # Log file creation failed, log to console only
            if console:
                logger.warning(f"Could not create log file: {e}")
    
    _logger = logger
    return logger


def get_logger() -> logging.Logger:
    """
    Get the global logger instance.
    
    Returns:
        Logger instance. Creates default logger if not setup.
    """
    global _logger
    
    if _logger is None:
        # Setup default logger with console only
        _logger = setup_logger(console=True)
    
    return _logger


def log_trigger_event(
    event_type: str,
    details: str = "",
    success: bool = True
) -> None:
    """
    Log a trigger event with precise timestamp.
    
    This is used for logging scheduled events with timestamps
    for verification of timing accuracy.
    
    Args:
        event_type: Type of event (e.g., "DMX_ON", "DMX_OFF", "DIM_RAMP").
        details: Additional event details.
        success: Whether the event was successful.
    """
    logger = get_logger()
    
    # Get precise timestamp
    timestamp = datetime.now()
    
    # Format message
    status = "SUCCESS" if success else "FAILURE"
    message = f"[TRIGGER] {event_type} | {status}"
    
    if details:
        message += f" | {details}"
    
    # Add microseconds for precision
    message += f" | Timestamp: {timestamp.strftime('%H:%M:%S')}.{timestamp.microsecond // 1000:03d}"
    
    if success:
        logger.info(message)
    else:
        logger.error(message)


def log_schedule_event(
    scheduled_time: str,
    actual_time: datetime,
    drift_ms: float
) -> None:
    """
    Log a schedule event with timing accuracy information.
    
    Args:
        scheduled_time: The scheduled trigger time (HH:MM:SS).
        actual_time: The actual time event was triggered.
        drift_ms: Timing drift in milliseconds (positive = late, negative = early).
    """
    logger = get_logger()
    
    drift_str = f"+{drift_ms:.1f}" if drift_ms >= 0 else f"{drift_ms:.1f}"
    
    message = (
        f"[SCHEDULE] Triggered | "
        f"Scheduled: {scheduled_time} | "
        f"Actual: {actual_time.strftime('%H:%M:%S')}.{actual_time.microsecond // 1000:03d} | "
        f"Drift: {drift_str}ms"
    )
    
    # Warn if drift exceeds threshold
    if abs(drift_ms) > 100:
        logger.warning(message + " | DRIFT EXCEEDS ±100ms THRESHOLD")
    else:
        logger.info(message)


def log_error(
    component: str,
    error: Exception,
    context: str = ""
) -> None:
    """
    Log an error with component information.
    
    Args:
        component: Component name (e.g., "RTC", "DMX", "Scheduler").
        error: The exception that occurred.
        context: Additional context about the error.
    """
    logger = get_logger()
    
    message = f"[ERROR] {component} | {type(error).__name__}: {error}"
    
    if context:
        message += f" | Context: {context}"
    
    logger.error(message)


def log_startup(version: str = "1.0.0") -> None:
    """
    Log system startup message.
    
    Args:
        version: Application version.
    """
    logger = get_logger()
    
    logger.info("=" * 60)
    logger.info(f"DMX Light Control System v{version} - Starting")
    logger.info(f"Startup time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 60)


def log_shutdown(reason: str = "Normal shutdown") -> None:
    """
    Log system shutdown message.
    
    Args:
        reason: Reason for shutdown.
    """
    logger = get_logger()
    
    logger.info("=" * 60)
    logger.info(f"DMX Light Control System - Shutting down")
    logger.info(f"Reason: {reason}")
    logger.info(f"Shutdown time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 60)
