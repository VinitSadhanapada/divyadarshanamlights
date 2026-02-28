# Exclude manual/ directory from automatic pytest collection.
# Manual tests require Pi hardware (OLA, DS3231 RTC) and are run by hand.
collect_ignore_glob = ["manual/*"]
