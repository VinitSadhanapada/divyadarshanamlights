"""
Scheduler Module
================
Time-based event scheduler using RTC for precise triggering.
Supports daily scheduled events with ±100ms accuracy.
"""

import time
import signal
import threading
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional, Tuple

from .rtc import get_rtc_time, is_rtc_available
from .logger import get_logger, log_schedule_event, log_error


class ScheduledEvent:
    """
    Represents a scheduled daily event.
    """
    
    def __init__(
        self,
        time_str: str,
        callback: Callable[[], None],
        name: str = "event"
    ):
        """
        Create a scheduled event.
        
        Args:
            time_str: Time in HH:MM:SS format.
            callback: Function to call when triggered.
            name: Event name for logging.
        """
        self.time_str = time_str
        self.callback = callback
        self.name = name
        self._last_triggered: Optional[datetime] = None
        
        # Parse and validate time
        self.hour, self.minute, self.second = self._parse_time(time_str)
    
    def _parse_time(self, time_str: str) -> Tuple[int, int, int]:
        """
        Parse time string to components.
        
        Args:
            time_str: Time in HH:MM:SS format.
        
        Returns:
            Tuple of (hour, minute, second).
        """
        parts = time_str.strip().split(":")
        
        if len(parts) != 3:
            raise ValueError(f"Invalid time format: {time_str}. Use HH:MM:SS")
        
        try:
            hour = int(parts[0])
            minute = int(parts[1])
            second = int(parts[2])
        except ValueError:
            raise ValueError(f"Invalid time format: {time_str}. Use HH:MM:SS")
        
        if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
            raise ValueError(f"Invalid time values: {time_str}")
        
        return hour, minute, second
    
    def get_next_trigger_time(self, current: datetime) -> datetime:
        """
        Calculate the next trigger time from current time.
        
        Args:
            current: Current datetime.
        
        Returns:
            Next trigger datetime.
        """
        # Create today's trigger time
        trigger = current.replace(
            hour=self.hour,
            minute=self.minute,
            second=self.second,
            microsecond=0
        )
        
        # If we've already passed the trigger time today, use tomorrow
        if trigger <= current:
            trigger += timedelta(days=1)
        
        return trigger
    
    def should_trigger(self, current: datetime) -> bool:
        """
        Check if event should trigger at current time.
        
        Args:
            current: Current datetime.
        
        Returns:
            True if event should trigger.
        """
        # Check if time matches
        if (current.hour != self.hour or 
            current.minute != self.minute or 
            current.second != self.second):
            return False
        
        # Check if already triggered this second
        if self._last_triggered:
            time_diff = (current - self._last_triggered).total_seconds()
            if time_diff < 1.0:
                return False
        
        return True
    
    def trigger(self, actual_time: datetime) -> None:
        """
        Execute the event callback.
        
        Args:
            actual_time: Actual trigger time for logging.
        """
        logger = get_logger()
        
        # Calculate drift
        scheduled = actual_time.replace(
            hour=self.hour,
            minute=self.minute,
            second=self.second,
            microsecond=0
        )
        drift_ms = (actual_time - scheduled).total_seconds() * 1000
        
        # Log the schedule event
        log_schedule_event(self.time_str, actual_time, drift_ms)
        
        # Update last triggered
        self._last_triggered = actual_time
        
        # Execute callback
        try:
            logger.info(f"Executing event '{self.name}'")
            self.callback()
        except Exception as e:
            log_error("Scheduler", e, f"Error executing event '{self.name}'")


class Scheduler:
    """
    Poll-based scheduler for time-triggered events.
    
    Uses RTC for accurate timing and supports multiple daily events.
    """
    
    def __init__(self, poll_interval_ms: int = 50):
        """
        Initialize scheduler.
        
        Args:
            poll_interval_ms: Polling interval in milliseconds.
                             Lower = more accurate, higher CPU usage.
        """
        self._events: List[ScheduledEvent] = []
        self._poll_interval = poll_interval_ms / 1000.0
        self._running = False
        self._shutdown_event = threading.Event()
        
        # Setup signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
    
    def _signal_handler(self, signum, frame) -> None:
        """Handle shutdown signals."""
        logger = get_logger()
        logger.info(f"Received signal {signum}, initiating shutdown...")
        self.stop()
    
    def schedule_daily(
        self,
        time_str: str,
        callback: Callable[[], None],
        name: str = "event"
    ) -> ScheduledEvent:
        """
        Register a daily scheduled event.
        
        Args:
            time_str: Time in HH:MM:SS format.
            callback: Function to call when triggered.
            name: Event name for logging.
        
        Returns:
            The created ScheduledEvent.
        """
        logger = get_logger()
        
        event = ScheduledEvent(time_str, callback, name)
        self._events.append(event)
        
        logger.info(f"Scheduled daily event '{name}' at {time_str}")
        
        return event
    
    def wait_until(self, target: datetime, tolerance_ms: float = 100) -> datetime:
        """
        Block until the target time is reached.
        
        Uses a combination of coarse sleep and fine polling for accuracy.
        
        Args:
            target: Target datetime to wait for.
            tolerance_ms: Acceptable timing tolerance in milliseconds.
        
        Returns:
            Actual time when function returned.
        """
        # Pre-initialize RTC/logger outside the timing loop to avoid
        # initialization overhead affecting timing measurements
        _ = get_rtc_time()
        
        while not self._shutdown_event.is_set():
            current = get_rtc_time()
            remaining = (target - current).total_seconds()
            
            if remaining <= 0:
                # Target reached
                return current
            
            if remaining > 0.5:
                # Coarse sleep for efficiency - sleep most of the remaining time
                # but leave at least 100ms for fine polling
                sleep_time = remaining - 0.1
                time.sleep(min(sleep_time, 0.5))
            else:
                # Fine polling for accuracy
                time.sleep(self._poll_interval)
        
        # Shutdown requested
        return get_rtc_time()
    
    def run(self) -> None:
        """
        Run the scheduler main loop.
        
        This is a blocking call that runs until stop() is called.
        """
        logger = get_logger()
        
        if not self._events:
            logger.warning("No events scheduled, nothing to do")
            return
        
        self._running = True
        self._shutdown_event.clear()
        
        logger.info(f"Scheduler started with {len(self._events)} event(s)")
        logger.info(f"RTC available: {is_rtc_available()}")
        
        while self._running and not self._shutdown_event.is_set():
            current = get_rtc_time()
            
            # Check each event
            for event in self._events:
                if event.should_trigger(current):
                    event.trigger(current)
            
            # Sleep until next poll
            time.sleep(self._poll_interval)
        
        logger.info("Scheduler stopped")
    
    def run_once(self) -> None:
        """
        Wait for the next scheduled event and execute it.
        
        This is useful for systemd timer-based execution where
        the scheduler runs once per trigger rather than continuously.
        """
        logger = get_logger()
        
        if not self._events:
            logger.warning("No events scheduled")
            return
        
        self._running = True
        self._shutdown_event.clear()
        
        current = get_rtc_time()
        
        # Find the next event
        next_event: Optional[ScheduledEvent] = None
        next_time: Optional[datetime] = None
        
        for event in self._events:
            trigger_time = event.get_next_trigger_time(current)
            if next_time is None or trigger_time < next_time:
                next_time = trigger_time
                next_event = event
        
        if next_event is None or next_time is None:
            logger.warning("No upcoming events found")
            return
        
        # Calculate wait time
        wait_seconds = (next_time - current).total_seconds()
        
        logger.info(
            f"Waiting for event '{next_event.name}' at {next_event.time_str} "
            f"({wait_seconds:.1f}s from now)"
        )
        
        # Wait until trigger time
        actual = self.wait_until(next_time)
        
        if not self._shutdown_event.is_set():
            next_event.trigger(actual)
        
        self._running = False
    
    def stop(self) -> None:
        """Stop the scheduler gracefully."""
        self._running = False
        self._shutdown_event.set()
    
    def is_running(self) -> bool:
        """Check if scheduler is running."""
        return self._running
    
    def get_events(self) -> List[ScheduledEvent]:
        """Get list of scheduled events."""
        return self._events.copy()
    
    def clear_events(self) -> None:
        """Remove all scheduled events."""
        self._events.clear()


# Global scheduler instance
_scheduler_instance: Optional[Scheduler] = None


def get_scheduler(poll_interval_ms: int = 50) -> Scheduler:
    """
    Get the global scheduler instance.
    
    Args:
        poll_interval_ms: Polling interval in milliseconds.
    
    Returns:
        Scheduler instance.
    """
    global _scheduler_instance
    
    if _scheduler_instance is None:
        _scheduler_instance = Scheduler(poll_interval_ms)
    
    return _scheduler_instance
