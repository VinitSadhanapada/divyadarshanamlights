# DMX Loopback Test Wiring Guide

## Overview
This guide explains how to set up hardware loopback testing for your DMX system.
The loopback test sends DMX values and reads them back to verify the entire signal chain.

## Parts Needed
| Part | Description | Approx Cost |
|------|-------------|-------------|
| MAX485 module | RS-485 to TTL converter | $1-2 |
| Jumper wires | 5-6 wires | - |
| XLR breakout | Optional, for easy connection | $5 |

## Wiring Diagram

```
                    ┌─────────────────┐
                    │   USB-DMX       │
                    │   Adapter       │
                    │ (XLR Connector) │
                    └───────┬─────────┘
                            │
            ┌───────────────┴───────────────┐
            │                               │
     XLR Pin 2 (D-)                  XLR Pin 3 (D+)
            │                               │
            │                               │
   ┌────────┴───────────────────────────────┴────────┐
   │                   MAX485 Module                 │
   │                                                 │
   │   A ◄───── DMX D- (Pin 2)                      │
   │   B ◄───── DMX D+ (Pin 3)                      │
   │                                                 │
   │   VCC ────► Pi 3.3V or 5V                      │
   │   GND ────► Pi GND                             │
   │   RE  ────► GND (receive mode)                 │
   │   DE  ────► GND (receive mode)                 │
   │   RO  ────► Pi GPIO 15 (UART RX, Pin 10)       │
   │   DI  ────  Not connected                      │
   │                                                 │
   └─────────────────────────────────────────────────┘
                            │
                            ▼
   ┌─────────────────────────────────────────────────┐
   │             Raspberry Pi GPIO                   │
   │                                                 │
   │   Pin 10 (GPIO 15) ◄─── UART RX                │
   │   Pin 6  (GND)     ◄─── Common ground          │
   │   Pin 1  (3.3V)    ◄─── MAX485 VCC (if 3.3V)   │
   │                                                 │
   └─────────────────────────────────────────────────┘
```

## Raspberry Pi Setup

### 1. Enable UART
Edit `/boot/firmware/config.txt` (or `/boot/config.txt` on older OS):
```bash
sudo nano /boot/firmware/config.txt
```

Add this line:
```
enable_uart=1
```

### 2. Disable Serial Console
```bash
sudo raspi-config
```
Navigate to: `Interface Options` → `Serial Port`
- "Login shell over serial?": **No**
- "Serial port hardware enabled?": **Yes**

### 3. Reboot
```bash
sudo reboot
```

### 4. Add User to dialout Group
```bash
sudo usermod -a -G dialout pi
```
Log out and back in for this to take effect.

### 5. Install Dependencies (via venv)
The setup script will automatically create a virtual environment at `~/dmx/venv` that has access to system packages (like OLA) and install `pyserial`.

If you need to install manually:
```bash
# Create venv with access to system OLA packages
python3 -m venv --system-site-packages ~/dmx/venv

# Install pyserial inside venv
~/dmx/venv/bin/pip install pyserial
```

## Testing

Use the python interpreter from the virtual environment:

### Check Hardware Setup
```bash
~/dmx/venv/bin/python3 loopback_test.py --check
```

### Run Basic Test
```bash
~/dmx/venv/bin/python3 loopback_test.py
```

### Run Comprehensive Test
```bash
~/dmx/venv/bin/python3 loopback_test.py --comprehensive
```

### Continuous Monitoring (60 seconds)
```bash
~/dmx/venv/bin/python3 loopback_test.py --continuous 60
```

## Troubleshooting

| Problem | Solution |
|---------|----------|
| "No UART device found" | Check UART is enabled in raspi-config |
| "Permission denied" | Run `sudo usermod -a -G dialout pi` and re-login |
| "No DMX data received" | Check wiring, ensure A/B not swapped |
| "Data mismatches" | Check for loose connections, add 120Ω termination |
| "No module named serial" | Ensure you are using `~/dmx/venv/bin/python3` |
