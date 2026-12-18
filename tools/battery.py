#!/usr/bin/python3
# SPDX-License-Identifier: MIT
"""Record read-only battery samples while a laptop is physically discharging."""
import argparse
import csv
from pathlib import Path
import sys
import time


def read(path):
    return path.read_text().strip() if path.is_file() else ""


def sample(battery):
    names = ("capacity", "energy_now", "charge_now", "voltage_now", "current_now", "power_now")
    return [read(battery / name) for name in names]


def record(battery, seconds, interval):
    if read(battery / "type") != "Battery":
        raise ValueError(f"Select a battery directory, such as {battery.parent / 'BAT0'}.")

    writer = csv.writer(sys.stdout)
    writer.writerow(("elapsed_seconds", "percent", "energy_uwh", "charge_uah",
                     "voltage_uv", "current_ua", "power_uw"))
    start = time.monotonic()
    while True:
        if read(battery / "status") != "Discharging":
            raise RuntimeError("Disconnect AC and wait for the battery to start discharging.")
        elapsed = time.monotonic() - start
        writer.writerow((f"{elapsed:.1f}", *sample(battery)))
        sys.stdout.flush()
        remaining = seconds - (time.monotonic() - start)
        if elapsed >= seconds:
            return
        time.sleep(max(0, min(interval, remaining)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("battery", type=Path, help="Battery under /sys/class/power_supply/")
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--interval", type=int, default=5)
    args = parser.parse_args()
    if args.seconds < 1 or args.interval < 1:
        parser.error("Use positive durations and intervals.")
    try:
        record(args.battery, args.seconds, args.interval)
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
