import sys
import time
import array
from ola.ClientWrapper import ClientWrapper

wrapper = None
loop_count = 0

def DmxSent(status):
  if status.Succeeded():
    # print('DMX sent successfully!')
    pass
  else:
    print('Error sending DMX: %s' % status.message)

def SendFade():
  global loop_count
  client = wrapper.Client()
  # Fade in and out over 5 seconds (250 steps at 20ms per step)
  steps = 250
  period = 20  # ms
  # Calculate fade value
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
    wrapper.AddEvent(20, SendFade)
    wrapper.Run()

if __name__ == '__main__':
  try:
      RunTest()
  except KeyboardInterrupt:
      print("\nTest stopped.")
