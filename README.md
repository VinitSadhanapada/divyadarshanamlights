# DMX Light Scheduler

A Raspberry Pi system that turns on DMX lights at a scheduled time using a USB-DMX adapter, with automatic health monitoring and recovery.

## Quick Config Reference

| What you want to change        | File                          | Look for                  |
|-------------------------------|-------------------------------|---------------------------|
| **Turn-on time**              | `dmx_scheduler.py`           | `TRIGGER_TIME = "19:00:00"` |
| **DMX channels**              | `dmx_scheduler.py`           | `DMX_CHANNELS = [1, 2]`    |
| **Brightness level**          | `dmx_scheduler.py`           | `DMX_INTENSITY = 255`      |
| **OLA universe**              | `dmx_scheduler.py`           | `DMX_UNIVERSE = 1`         |
| **Log file path**             | `dmx_scheduler.py`           | `LOG_FILE = "/var/log/..."` |
| **Health check frequency**    | `deploy/dmx-health.timer`    | `OnCalendar=hourly`        |
| **Max RTC drift allowed**     | `scripts/health_check.py`    | `MAX_RTC_DRIFT_SECONDS`    |
| **Max CPU temp threshold**    | `scripts/health_check.py`    | `MAX_CPU_TEMP_C`           |

> All user-editable config is in the first 15 lines of `dmx_scheduler.py`. Open it, change the values, restart the service.

---

## How It Works

1. `dmx_scheduler.py` starts and reads time from the **DS3231 RTC** (real-time clock) via I2C
2. It polls the RTC every 50ms, waiting for `TRIGGER_TIME`
3. When the time matches, it sends a **DMX ON** signal through **OLA** (Open Lighting Architecture) to the USB-DMX adapter
4. A separate **health check** runs hourly to monitor the system and auto-recover from failures

---

## Hardware

- Raspberry Pi (any model with I2C and USB)
- DS3231 RTC module (connected to I2C bus 1, address 0x68)
- USB-DMX adapter (FTDI-based, e.g. Enttec Open DMX)
- *(Optional)* MAX485 module for loopback testing — see `docs/LOOPBACK_WIRING.md`

---

## File Structure

```
dmx_scheduler.py              ← Main script (edit config here)

scripts/
  health_check.py              ← 12-point system health monitor
  recovery.py                  ← Auto-recovery actions
  loopback_test.py             ← DMX hardware loopback test
  analyze_health.py            ← Health log analysis

deploy/
  dmx-scheduler.service        ← systemd service for the scheduler
  dmx-health.service           ← systemd service for health checks
  dmx-health.timer             ← runs health checks hourly
  dmx-health-continuous.service ← continuous health monitoring
  setup.sh                     ← one-time deployment setup
  run_health_continuous.sh     ← 8-day continuous health check script

tests/                         ← Automated tests (pytest)
tests/manual/                  ← Manual hardware test scripts
docs/                          ← Wiring guides
logs/                          ← Runtime logs (auto-created)
```

---

## Setup on Raspberry Pi

```bash
# 1. Clone/copy files to Pi
scp -r . pi@<PI_IP>:~/dmx/

# 2. Run setup (installs venv + systemd services)
ssh pi@<PI_IP>
cd ~/dmx
sudo bash deploy/setup.sh

# 3. Edit config
nano dmx_scheduler.py    # Change TRIGGER_TIME, DMX_CHANNELS, etc.

# 4. Restart service
sudo systemctl restart dmx-scheduler
```

---

## Common Operations

```bash
# Check scheduler status
sudo systemctl status dmx-scheduler

# View live logs
journalctl -u dmx-scheduler -f

# Run a manual health check
~/dmx/venv/bin/python3 scripts/health_check.py

# Run health check with auto-recovery
~/dmx/venv/bin/python3 scripts/health_check.py --recover

# View health history
~/dmx/venv/bin/python3 scripts/analyze_health.py --days 7

# Test DMX loopback (requires MAX485 wiring)
~/dmx/venv/bin/python3 scripts/loopback_test.py

# Run automated tests
~/dmx/venv/bin/python3 -m pytest tests/ -v
```

---

## Troubleshooting

| Problem | Check | Fix |
|---------|-------|-----|
| Lights don't turn on | `systemctl status dmx-scheduler` | `sudo systemctl restart dmx-scheduler` |
| OLA not running | `pgrep olad` | `sudo systemctl restart olad` |
| RTC time wrong | `python3 scripts/health_check.py` | `python3 scripts/recovery.py sync_rtc` |
| USB adapter missing | `lsusb \| grep FTDI` | Unplug/replug adapter, `python3 scripts/recovery.py reset_usb` |
| High CPU temp | Check ventilation | Add heatsink, improve airflow |
