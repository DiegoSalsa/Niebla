#!/usr/bin/python3
# SPDX-License-Identifier: MIT
"""Sample CPU time, proportional memory, and DRM rendering counters."""
import argparse
import csv
import os
from pathlib import Path
import re
import sys
import time

from collections import defaultdict

KEEP = {"plasmashell", "kwin_wayland", "krunner", "swiftify", "soloist", "cava"}
SUITE = {"niebla-sistema.py", "niebla-media.py", "niebla_link.py", "spotlight.py", "application.py"}

def sample():
    output = {}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            identity = (proc / "comm").read_text().strip()
            if identity.startswith("python"):
                arguments = (proc / "cmdline").read_bytes().split(b"\0")
                programs = [Path(os.fsdecode(arg)).name for arg in arguments]
                identity = next((entry for entry in programs if entry in SUITE), "")
                if identity == "application.py":
                    identity = "Portapapeles" if "--clipboard" in programs else "Settings"
            elif identity not in KEEP:
                continue
            if not identity:
                continue
            stat = (proc / "stat").read_text().rsplit(")", 1)[1].split()
            cpu = (int(stat[11]) + int(stat[12])) / os.sysconf("SC_CLK_TCK")
        except (FileNotFoundError, PermissionError, IndexError, ProcessLookupError):
            continue
        try:
            memory = (proc / "smaps_rollup").read_text()
            pss = int(re.search(r"(?m)^Pss:\s+(\d+)", memory)[1]) / 1024
        except (OSError, TypeError):
            pss = None
        clients = {}
        try:
            for fd in (proc / "fdinfo").iterdir():
                try:
                    info = fd.read_text()
                except OSError:
                    continue
                code = re.search(r"(?m)^drm-client-id:\s+(\d+)", info)
                counter = re.search(r"(?m)^drm-engine-(?:render|rcs0):\s+(\d+)", info)
                if code and counter:
                    clients[code[1]] = int(counter[1])
        except OSError:
            pass
        output[(proc.name, identity)] = (cpu, pss, clients)
    return output

def run(seconds, state):
    first = sample()
    start = time.monotonic()
    time.sleep(seconds)
    last = sample()
    elapsed = time.monotonic() - start
    rows = defaultdict(lambda: [0.0, [], []])
    for key, (cpu, pss, clients) in last.items():
        if key not in first:
            continue
        old_cpu, _, old_clients = first[key]
        row = rows[key[1]]
        row[0] += (cpu-old_cpu) / elapsed * 100
        if pss is not None:
            row[1].append(pss)
        for device in clients.keys() & old_clients.keys():
            row[2].append(max(0, clients[device]-old_clients[device]))
    writer = csv.writer(sys.stdout)
    writer.writerow(["estado", "segundos", "proceso", "cpu_un_nucleo_pct", "pss_mib", "render_gpu_pct"])
    for name, (cpu, pss, gpu) in sorted(rows.items()):
        writer.writerow([state, f"{elapsed:.2f}", name, f"{cpu:.2f}", f"{sum(pss):.2f}" if pss else "",
                         f"{sum(gpu) / elapsed / 10000000:.2f}" if gpu else ""])

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("seconds", type=float)
    parser.add_argument("state")
    args = parser.parse_args()
    run(args.seconds, args.state)
