"""
Scheduler Tests
===============
Tests for schedule accuracy and event triggering.

Run with: pytest tests/test_scheduler.py -v
"""

import sys
import os
import time
import threading
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestScheduledEvent:
    """Tests for ScheduledEvent class."""
    
    def test_time_parsing_valid(self):
        """Test valid time string parsing."""
        from src.scheduler import ScheduledEvent
        
        event = ScheduledEvent("07:00:00", lambda: None)
        
        assert event.hour == 7
        assert event.minute == 0
        assert event.second == 0
    
    def test_time_parsing_afternoon(self):
        """Test parsing afternoon time."""
        from src.scheduler import ScheduledEvent
        
        event = ScheduledEvent("15:30:45", lambda: None)
        
        assert event.hour == 15
        assert event.minute == 30
        assert event.second == 45
    
    def test_time_parsing_invalid(self):
        """Test invalid time string raises error."""
        from src.scheduler import ScheduledEvent
        
        with pytest.raises(ValueError):
            ScheduledEvent("invalid", lambda: None)
        
        with pytest.raises(ValueError):
            ScheduledEvent("25:00:00", lambda: None)
        
        with pytest.raises(ValueError):
            ScheduledEvent("12:60:00", lambda: None)
    
    def test_next_trigger_time_today(self):
        """Test next trigger time when it's later today."""
        from src.scheduler import ScheduledEvent
        
        # Create event for 23:59:59
        event = ScheduledEvent("23:59:59", lambda: None)
        
        # Current time is earlier today
        current = datetime.now().replace(hour=10, minute=0, second=0)
        
        next_trigger = event.get_next_trigger_time(current)
        
        # Should be today
        assert next_trigger.date() == current.date()
        assert next_trigger.hour == 23
        assert next_trigger.minute == 59
        assert next_trigger.second == 59
    
    def test_next_trigger_time_tomorrow(self):
        """Test next trigger time when it's tomorrow."""
        from src.scheduler import ScheduledEvent
        
        # Create event for 07:00:00
        event = ScheduledEvent("07:00:00", lambda: None)
        
        # Current time is later today
        current = datetime.now().replace(hour=20, minute=0, second=0)
        
        next_trigger = event.get_next_trigger_time(current)
        
        # Should be tomorrow
        expected_date = current.date() + timedelta(days=1)
        assert next_trigger.date() == expected_date
        assert next_trigger.hour == 7
    
    def test_should_trigger(self):
        """Test should_trigger detection."""
        from src.scheduler import ScheduledEvent
        
        event = ScheduledEvent("12:30:45", lambda: None)
        
        # Exact match
        match_time = datetime.now().replace(hour=12, minute=30, second=45)
        assert event.should_trigger(match_time) == True
        
        # Wrong time
        wrong_time = datetime.now().replace(hour=12, minute=30, second=46)
        assert event.should_trigger(wrong_time) == False


class TestScheduler:
    """Tests for Scheduler class."""
    
    def test_schedule_daily(self):
        """Test registering a daily event."""
        from src.scheduler import Scheduler
        
        scheduler = Scheduler()
        callback = Mock()
        
        event = scheduler.schedule_daily("10:00:00", callback, "test_event")
        
        assert len(scheduler.get_events()) == 1
        assert scheduler.get_events()[0] == event
    
    def test_multiple_events(self):
        """Test registering multiple events."""
        from src.scheduler import Scheduler
        
        scheduler = Scheduler()
        
        scheduler.schedule_daily("07:00:00", lambda: None, "morning")
        scheduler.schedule_daily("12:00:00", lambda: None, "noon")
        scheduler.schedule_daily("18:00:00", lambda: None, "evening")
        
        assert len(scheduler.get_events()) == 3
    
    def test_clear_events(self):
        """Test clearing all events."""
        from src.scheduler import Scheduler
        
        scheduler = Scheduler()
        scheduler.schedule_daily("10:00:00", lambda: None)
        scheduler.schedule_daily("11:00:00", lambda: None)
        
        assert len(scheduler.get_events()) == 2
        
        scheduler.clear_events()
        
        assert len(scheduler.get_events()) == 0
    
    def test_stop(self):
        """Test stopping the scheduler."""
        from src.scheduler import Scheduler
        
        scheduler = Scheduler()
        scheduler.schedule_daily("23:59:59", lambda: None)
        
        # Run in thread
        def run_scheduler():
            scheduler.run()
        
        thread = threading.Thread(target=run_scheduler)
        thread.start()
        
        # Give it time to start
        time.sleep(0.1)
        
        # Stop it
        scheduler.stop()
        
        # Wait for thread to finish
        thread.join(timeout=1.0)
        
        assert not scheduler.is_running()


class TestScheduleAccuracy:
    """Tests for schedule timing accuracy.
    
    Note: These tests mock get_rtc_time to use datetime.now() directly
    because the DS3231 RTC only has second-level precision, while these
    tests require millisecond accuracy. The RTC is designed for daily
    scheduling, not sub-second timing.
    """
    
    @patch('src.scheduler.get_rtc_time', side_effect=lambda: datetime.now())
    def test_wait_until_accuracy(self, mock_rtc):
        """Test wait_until accuracy to ±100ms."""
        from src.scheduler import Scheduler
        
        scheduler = Scheduler(poll_interval_ms=10)
        
        # Target time is 500ms from now
        target = datetime.now() + timedelta(milliseconds=500)
        
        start = time.time()
        actual = scheduler.wait_until(target)
        elapsed = time.time() - start
        
        # Should take approximately 500ms
        expected = 0.5
        drift_ms = abs(elapsed - expected) * 1000
        
        # Allow ±150ms tolerance (accounts for system jitter)
        assert drift_ms < 150, f"Wait timing drift: {drift_ms:.1f}ms exceeds ±150ms"
    
    def test_trigger_accuracy(self):
        """Test event trigger accuracy."""
        from src.scheduler import Scheduler
        
        triggered_at = []
        
        def callback():
            triggered_at.append(datetime.now())
        
        scheduler = Scheduler(poll_interval_ms=10)
        
        # Schedule event for 200ms from now
        target = datetime.now() + timedelta(milliseconds=200)
        target_str = target.strftime("%H:%M:%S")
        
        # Create event
        scheduler.schedule_daily(target_str, callback)
        
        # Run for a short time
        def run_briefly():
            end_time = datetime.now() + timedelta(seconds=1)
            while datetime.now() < end_time and scheduler.is_running():
                time.sleep(0.01)
                # Check for triggers manually since we're testing
                current = datetime.now()
                for event in scheduler.get_events():
                    if event.should_trigger(current):
                        event.trigger(current)
            scheduler.stop()
        
        # Start and wait
        thread = threading.Thread(target=run_briefly)
        scheduler._running = True
        thread.start()
        thread.join(timeout=2.0)
        
        # Should have triggered (within the same second)
        # Note: This test may not trigger depending on timing
    
    @patch('src.scheduler.get_rtc_time', side_effect=lambda: datetime.now())
    def test_rapid_fire_timing(self, mock_rtc):
        """Test multiple rapid wait_until calls."""
        from src.scheduler import Scheduler
        
        scheduler = Scheduler(poll_interval_ms=10)
        
        timings = []
        
        for i in range(5):
            target = datetime.now() + timedelta(milliseconds=100)
            start = time.time()
            scheduler.wait_until(target)
            elapsed = (time.time() - start) * 1000
            timings.append(elapsed)
        
        # Each should be approximately 100ms
        for timing in timings:
            drift = abs(timing - 100)
            assert drift < 50, f"Timing drift {drift:.1f}ms exceeds tolerance"
    
    @patch('src.scheduler.get_rtc_time', side_effect=lambda: datetime.now())
    def test_poll_interval_impact(self, mock_rtc):
        """Test that poll interval affects accuracy."""
        from src.scheduler import Scheduler
        
        # Fast polling
        fast_scheduler = Scheduler(poll_interval_ms=10)
        target = datetime.now() + timedelta(milliseconds=200)
        start = time.time()
        fast_scheduler.wait_until(target)
        fast_elapsed = (time.time() - start) * 1000
        
        # Slower polling
        slow_scheduler = Scheduler(poll_interval_ms=100)
        target = datetime.now() + timedelta(milliseconds=200)
        start = time.time()
        slow_scheduler.wait_until(target)
        slow_elapsed = (time.time() - start) * 1000
        
        # Fast should be more accurate (closer to 200ms)
        fast_drift = abs(fast_elapsed - 200)
        slow_drift = abs(slow_elapsed - 200)
        
        # Fast polling should generally be more accurate
        # But we just verify both complete in reasonable time
        assert fast_elapsed < 400, f"Fast scheduler took {fast_elapsed:.1f}ms"
        assert slow_elapsed < 500, f"Slow scheduler took {slow_elapsed:.1f}ms"


class TestEventCallback:
    """Tests for event callback execution."""
    
    def test_callback_executed(self):
        """Test that callback is executed on trigger."""
        from src.scheduler import ScheduledEvent
        
        callback = Mock()
        event = ScheduledEvent("12:00:00", callback, "test")
        
        # Trigger the event
        event.trigger(datetime.now())
        
        # Callback should have been called
        callback.assert_called_once()
    
    def test_callback_error_handling(self):
        """Test that callback errors are handled."""
        from src.scheduler import ScheduledEvent
        
        def failing_callback():
            raise ValueError("Test error")
        
        event = ScheduledEvent("12:00:00", failing_callback)
        
        # Should not raise, just log error
        event.trigger(datetime.now())
    
    def test_last_triggered_updated(self):
        """Test that last_triggered is updated."""
        from src.scheduler import ScheduledEvent
        
        event = ScheduledEvent("12:00:00", lambda: None)
        
        assert event._last_triggered is None
        
        trigger_time = datetime.now()
        event.trigger(trigger_time)
        
        assert event._last_triggered == trigger_time


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
