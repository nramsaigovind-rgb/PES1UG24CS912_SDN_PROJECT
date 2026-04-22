"""Utility helpers for delay measurement parsing and logging."""

import csv
import datetime as dt
import re
from statistics import mean


PING_RTT_RE = re.compile(r"time=([0-9]*\.?[0-9]+)\s*ms")
PING_STATS_RE = re.compile(
    r"(?P<tx>\d+)\s+packets transmitted,\s+(?P<rx>\d+)\s+received(?:,\s+\+\d+\s+errors)?,\s+(?P<loss>[0-9.]+)%\s+packet loss"
)


def parse_ping_times(ping_output):
    """Extract RTT values in ms from ping output."""
    return [float(x) for x in PING_RTT_RE.findall(ping_output)]


def parse_packet_loss(ping_output):
    """Extract packet loss % from ping summary."""
    match = PING_STATS_RE.search(ping_output)
    if not match:
        return None
    return float(match.group("loss"))


def compute_rtt_stats(rtt_values):
    """Return min/max/avg stats dict for RTT values."""
    if not rtt_values:
        return {"min_rtt_ms": None, "max_rtt_ms": None, "avg_rtt_ms": None}
    return {
        "min_rtt_ms": min(rtt_values),
        "max_rtt_ms": max(rtt_values),
        "avg_rtt_ms": mean(rtt_values),
    }


def write_results_csv(file_path, rows):
    """Write measurement rows to CSV with consistent field names."""
    fields = [
        "timestamp",
        "scenario",
        "path_mode",
        "blocked",
        "packets",
        "min_rtt_ms",
        "max_rtt_ms",
        "avg_rtt_ms",
        "packet_loss_percent",
    ]
    with open(file_path, "w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def now_iso():
    """Current timestamp in ISO-like format."""
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
