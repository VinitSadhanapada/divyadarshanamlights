#!/bin/bash
# Run health_check.py every 10 minutes for 8 days, logging output with timestamp

LOGDIR="$(dirname "$0")/logs/health"
mkdir -p "$LOGDIR"

END_TIME=$(( $(date +%s) + 8*24*60*60 ))

while [ $(date +%s) -lt $END_TIME ]; do
    TS=$(date '+%Y-%m-%d_%H-%M-%S')
    echo "=== Health check at $TS ===" | tee -a "$LOGDIR/continuous_health.log"
    ~/dmx/venv/bin/python3 ~/dmx/health_check.py --json 2>&1 | tee -a "$LOGDIR/continuous_health.log"
    sleep 600  # 10 minutes
    # Optionally, check for a stop file to break early
    if [ -f "$LOGDIR/STOP" ]; then
        echo "STOP file detected, exiting loop." | tee -a "$LOGDIR/continuous_health.log"
        break
    fi
done
