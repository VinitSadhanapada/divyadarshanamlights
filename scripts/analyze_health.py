#!/usr/bin/env python3
"""
Health Log Analyzer — summarize health check results.

Usage:
    python3 scripts/analyze_health.py              # Today's summary
    python3 scripts/analyze_health.py --days 7     # Last 7 days
    python3 scripts/analyze_health.py --drift      # RTC drift trend
"""

import json
import argparse
from datetime import datetime, timedelta
from pathlib import Path
from collections import defaultdict

LOG_DIR = Path(__file__).resolve().parent.parent / "logs" / "health"


def load_logs(days=1):
    entries = []
    for i in range(days):
        f = LOG_DIR / f"health_{(datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')}.json"
        if f.exists():
            try:
                data = json.load(open(f))
                if isinstance(data, list):
                    entries.extend(data)
            except json.JSONDecodeError:
                pass
    entries.sort(key=lambda x: x.get("timestamp", ""))
    return entries


def print_summary(entries):
    if not entries:
        print("No health check entries found.")
        return
    total = len(entries)
    passed = sum(1 for e in entries if e.get("overall_status") == "PASS")
    print(f"\n{'='*50}")
    print(f"HEALTH CHECK SUMMARY — {total} checks, {passed} passed ({100*passed/total:.0f}%)")
    print(f"{'='*50}")

    stats = defaultdict(lambda: {"pass": 0, "fail": 0, "warn": 0})
    for entry in entries:
        for name, result in entry.get("checks", {}).items():
            s = result.get("status", "").lower()
            if s in stats[name]:
                stats[name][s] += 1

    print(f"\n{'Check':<25} {'Pass':>6} {'Warn':>6} {'Fail':>6}")
    print("-" * 50)
    for name, s in sorted(stats.items()):
        print(f"{name:<25} {s['pass']:>6} {s['warn']:>6} {s['fail']:>6}")

    # Recent failures
    failures = [(e["timestamp"], [n for n, r in e.get("checks", {}).items() if r.get("status") == "FAIL"])
                for e in entries[-24:] if e.get("overall_status") == "FAIL"]
    if failures:
        print(f"\nRecent failures:")
        for ts, checks in failures[-10:]:
            print(f"  {ts[:19]}: {', '.join(checks)}")
    print()


def print_drift_trend(entries):
    drifts = [(e.get("timestamp", ""), e.get("checks", {}).get("rtc_sync", {}).get("drift_seconds"))
              for e in entries]
    drifts = [(ts, d) for ts, d in drifts if d is not None]
    if not drifts:
        print("No RTC drift data.")
        return

    print(f"\n{'='*50}")
    print("RTC DRIFT TREND")
    print(f"{'='*50}")
    print(f"{'Timestamp':<22} {'Drift (s)':>10}")
    print("-" * 35)
    for ts, drift in drifts[-48:]:
        print(f"{ts[:19]:<22} {drift:>+10.3f}")

    if len(drifts) >= 2:
        try:
            t1 = datetime.fromisoformat(drifts[0][0])
            t2 = datetime.fromisoformat(drifts[-1][0])
            hours = (t2 - t1).total_seconds() / 3600
            if hours > 0:
                rate = (drifts[-1][1] - drifts[0][1]) / hours
                print(f"\nDrift rate: {rate:+.4f} s/hour ({rate*24:+.3f} s/day)")
        except Exception:
            pass
    print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Health Log Analyzer")
    parser.add_argument("--days", type=int, default=1, help="Days to analyze")
    parser.add_argument("--drift", action="store_true", help="Show RTC drift trend")
    args = parser.parse_args()

    entries = load_logs(args.days)
    if args.drift:
        print_drift_trend(entries)
    else:
        print_summary(entries)
        if entries:
            print_drift_trend(entries)
