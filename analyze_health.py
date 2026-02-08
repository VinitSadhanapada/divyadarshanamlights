#!/usr/bin/env python3
"""
Health Log Analyzer
===================
Analyze health check logs and generate reports.

Usage:
    python3 analyze_health.py              # Show today's summary
    python3 analyze_health.py --days 7     # Show last 7 days
    python3 analyze_health.py --csv        # Export to CSV
    python3 analyze_health.py --drift      # Show RTC drift trend
"""

import os
import sys
import json
import argparse
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional
from collections import defaultdict

LOG_DIR = Path(__file__).parent / "logs" / "health"


def load_health_logs(days: int = 1) -> List[Dict]:
    """Load health check logs from the last N days."""
    entries = []
    
    for i in range(days):
        date = datetime.now() - timedelta(days=i)
        date_str = date.strftime("%Y-%m-%d")
        log_file = LOG_DIR / f"health_{date_str}.json"
        
        if log_file.exists():
            try:
                with open(log_file, 'r') as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        entries.extend(data)
            except json.JSONDecodeError as e:
                print(f"Warning: Could not parse {log_file}: {e}")
    
    # Sort by timestamp
    entries.sort(key=lambda x: x.get("timestamp", ""))
    
    return entries


def print_summary(entries: List[Dict]) -> None:
    """Print a summary of health check results."""
    if not entries:
        print("No health check entries found.")
        return
    
    total = len(entries)
    passed = sum(1 for e in entries if e.get("overall_status") == "PASS")
    failed = total - passed
    
    print("=" * 60)
    print("HEALTH CHECK SUMMARY")
    print("=" * 60)
    print(f"Total checks: {total}")
    print(f"Passed: {passed} ({100*passed/total:.1f}%)")
    print(f"Failed: {failed} ({100*failed/total:.1f}%)")
    print()
    
    # Check-level statistics
    check_stats: Dict[str, Dict] = defaultdict(lambda: {"pass": 0, "fail": 0, "warn": 0})
    
    for entry in entries:
        checks = entry.get("checks", {})
        for check_name, result in checks.items():
            status = result.get("status", "UNKNOWN")
            if status == "PASS":
                check_stats[check_name]["pass"] += 1
            elif status == "FAIL":
                check_stats[check_name]["fail"] += 1
            elif status == "WARN":
                check_stats[check_name]["warn"] += 1
    
    print("Per-Check Statistics:")
    print("-" * 60)
    print(f"{'Check':<25} {'Pass':>8} {'Warn':>8} {'Fail':>8}")
    print("-" * 60)
    
    for check_name, stats in sorted(check_stats.items()):
        print(f"{check_name:<25} {stats['pass']:>8} {stats['warn']:>8} {stats['fail']:>8}")
    
    print()
    
    # Recent failures
    recent_failures = []
    for entry in entries[-24:]:  # Last 24 entries
        if entry.get("overall_status") == "FAIL":
            timestamp = entry.get("timestamp", "Unknown")
            failed_checks = [
                name for name, result in entry.get("checks", {}).items()
                if result.get("status") == "FAIL"
            ]
            recent_failures.append((timestamp, failed_checks))
    
    if recent_failures:
        print("Recent Failures (last 24 checks):")
        print("-" * 60)
        for timestamp, checks in recent_failures[-10:]:
            print(f"  {timestamp}: {', '.join(checks)}")
    else:
        print("No recent failures!")
    
    print()


def print_rtc_drift_trend(entries: List[Dict]) -> None:
    """Show RTC drift trend over time."""
    print("=" * 60)
    print("RTC DRIFT TREND")
    print("=" * 60)
    
    drift_data = []
    
    for entry in entries:
        timestamp = entry.get("timestamp", "")
        rtc_check = entry.get("checks", {}).get("rtc_sync", {})
        drift = rtc_check.get("drift_seconds")
        
        if drift is not None:
            drift_data.append((timestamp, drift))
    
    if not drift_data:
        print("No RTC drift data available.")
        return
    
    print(f"{'Timestamp':<25} {'Drift (s)':>12} {'Status':>10}")
    print("-" * 60)
    
    for timestamp, drift in drift_data[-48:]:  # Last 48 entries
        # Truncate timestamp
        ts_short = timestamp[:19] if len(timestamp) > 19 else timestamp
        status = "OK" if abs(drift) < 5 else "HIGH"
        bar = "█" * min(int(abs(drift) * 2), 20)
        print(f"{ts_short:<25} {drift:>+12.3f} {status:>10} {bar}")
    
    # Calculate drift rate
    if len(drift_data) >= 2:
        first_ts, first_drift = drift_data[0]
        last_ts, last_drift = drift_data[-1]
        
        try:
            t1 = datetime.fromisoformat(first_ts)
            t2 = datetime.fromisoformat(last_ts)
            elapsed_hours = (t2 - t1).total_seconds() / 3600
            
            if elapsed_hours > 0:
                drift_rate = (last_drift - first_drift) / elapsed_hours
                print()
                print(f"Drift rate: {drift_rate:+.4f} seconds/hour")
                print(f"Projected daily drift: {drift_rate * 24:+.3f} seconds/day")
        except ValueError:
            pass
    
    print()


def print_recovery_stats(entries: List[Dict]) -> None:
    """Show recovery action statistics."""
    print("=" * 60)
    print("RECOVERY ACTION STATISTICS")
    print("=" * 60)
    
    recovery_stats: Dict[str, Dict] = defaultdict(lambda: {"attempted": 0, "success": 0})
    
    for entry in entries:
        for check_name, result in entry.get("checks", {}).items():
            if result.get("recovery_attempted"):
                action = result.get("recovery_action", "unknown")
                recovery_stats[action]["attempted"] += 1
                if result.get("recovery_success"):
                    recovery_stats[action]["success"] += 1
    
    if not recovery_stats:
        print("No recovery actions have been attempted.")
        return
    
    print(f"{'Action':<25} {'Attempted':>12} {'Success':>10} {'Rate':>10}")
    print("-" * 60)
    
    for action, stats in sorted(recovery_stats.items()):
        rate = 100 * stats["success"] / stats["attempted"] if stats["attempted"] > 0 else 0
        print(f"{action:<25} {stats['attempted']:>12} {stats['success']:>10} {rate:>9.1f}%")
    
    print()


def export_to_csv(entries: List[Dict], output_file: str) -> None:
    """Export health data to CSV format."""
    import csv
    
    if not entries:
        print("No data to export.")
        return
    
    # Collect all check names
    all_checks = set()
    for entry in entries:
        all_checks.update(entry.get("checks", {}).keys())
    
    all_checks = sorted(all_checks)
    
    with open(output_file, 'w', newline='') as f:
        writer = csv.writer(f)
        
        # Header
        header = ["timestamp", "overall_status"] + [f"{c}_status" for c in all_checks]
        writer.writerow(header)
        
        # Data rows
        for entry in entries:
            row = [
                entry.get("timestamp", ""),
                entry.get("overall_status", "")
            ]
            
            for check in all_checks:
                check_result = entry.get("checks", {}).get(check, {})
                row.append(check_result.get("status", "N/A"))
            
            writer.writerow(row)
    
    print(f"Exported {len(entries)} entries to {output_file}")


def main():
    parser = argparse.ArgumentParser(description="Analyze health check logs")
    parser.add_argument("--days", type=int, default=1, help="Number of days to analyze")
    parser.add_argument("--csv", type=str, metavar="FILE", help="Export to CSV file")
    parser.add_argument("--drift", action="store_true", help="Show RTC drift trend")
    parser.add_argument("--recovery", action="store_true", help="Show recovery statistics")
    args = parser.parse_args()
    
    entries = load_health_logs(args.days)
    
    if args.csv:
        export_to_csv(entries, args.csv)
    elif args.drift:
        print_rtc_drift_trend(entries)
    elif args.recovery:
        print_recovery_stats(entries)
    else:
        print_summary(entries)
        if entries:
            print_rtc_drift_trend(entries)


if __name__ == "__main__":
    main()
