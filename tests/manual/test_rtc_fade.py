import time
from datetime import datetime
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from dmx_scheduler import get_rtc_time
from ola.ClientWrapper import ClientWrapper
import array



# Mode: 'timer' or 'continuous'
MODE = 'continuous'  # Change to 'timer' for scheduled operation

# Target start and stop times (used only in timer mode)
start_hour = 17
start_minute = 12
start_second = 0
stop_hour = 17
stop_minute = 13
stop_second = 0

if MODE == 'timer':
    print(f"Waiting for {start_hour:02d}:{start_minute:02d}:{start_second:02d}...")
    while True:
        now = get_rtc_time()
        if (now.hour, now.minute, now.second) >= (start_hour, start_minute, start_second):
            print(f"Starting fade at {now.strftime('%H:%M:%S')}")
            break
        print(f"Current RTC time: {now.strftime('%H:%M:%S')}")
        time.sleep(1)

wrapper = None
loop_count = 0

def DmxSent(status):
    if not status.Succeeded():
        print('Error sending DMX: %s' % status.message)

def SendFade():
    global loop_count
    if MODE == 'timer':
        now = get_rtc_time()
        # Stop if current time reaches or passes stop time
        if (now.hour, now.minute, now.second) >= (stop_hour, stop_minute, stop_second):
            print(f"Stopping fade at {now.strftime('%H:%M:%S')}")
            wrapper.Stop()
            return
    client = wrapper.Client()
    steps = 250
    period = 20  # ms
    phase = loop_count % (2 * steps)
    if phase < steps:
        value = int(255 * (phase / steps))  # Fade in
    else:
        value = int(255 * (1 - ((phase - steps) / steps)))  # Fade out
    # Channel 1 (master dimmer) and channel 4 (blue)
    data = array.array('B', [value, 0, 0, value] + [0]*508)
    print(f"Step {loop_count}: Blue={value} Dimmer={value}")
    client.SendDmx(1, data, DmxSent)
    loop_count += 1
    wrapper.AddEvent(period, SendFade)

def RunTest():
    global wrapper
    wrapper = ClientWrapper()
    print("Starting DMX Blue Fade Test (Ctrl+C to stop)...")
    # Ensure DMX output starts at 0 (all channels off)
    client = wrapper.Client()
    data = array.array('B', [0]*512)
    client.SendDmx(1, data, DmxSent)
    time.sleep(0.1)  # Small delay to ensure DMX frame is sent
    wrapper.AddEvent(20, SendFade)
    wrapper.Run()

if __name__ == '__main__':
    try:
        RunTest()
    except KeyboardInterrupt:
        print("Test stopped.")
