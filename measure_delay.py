"""
Ping-based latency measurement helper script.

This script executes ping between h1 and h2 from Mininet CLI context
and parses RTT stats for scenario comparison.
"""

import argparse
import json
import subprocess
import sys
import time

from utils import compute_rtt_stats, now_iso, parse_packet_loss, parse_ping_times, write_results_csv


def run_ping(dst_ip, count):
    """
    Run ping from a Mininet host using `mnexec`.

    Example command:
      mnexec -a <pid> ping -c 5 10.0.0.2

    For simplicity in common lab setup, this function can run a direct ping command
    if user runs it inside host namespace manually.
    """
    cmd = ["ping", "-c", str(count), dst_ip]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return proc.returncode, proc.stdout + proc.stderr


def set_controller_mode(control_file, path_mode, block_traffic):
    """Write controller runtime mode file read by Ryu app."""
    payload = {"path_mode": path_mode, "block_traffic": block_traffic}
    with open(control_file, "w", encoding="utf-8") as out:
        json.dump(payload, out)
    print(f"Updated {control_file}: {payload}")
    # Give controller poller and switches time to refresh flows.
    time.sleep(2)


def dump_flows(switches):
    """Best-effort dump of OpenFlow 1.3 table entries."""
    for sw in switches:
        cmd = ["sudo", "ovs-ofctl", "-O", "OpenFlow13", "dump-flows", sw]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        print("\n" + "=" * 70)
        print(f"FLOW TABLE for {sw}")
        print(proc.stdout if proc.stdout else proc.stderr)


def analyze_scenario(scenario_name, path_mode, blocked, dst_ip, packets):
    rc, output = run_ping(dst_ip, packets)
    rtts = parse_ping_times(output)
    packet_loss = parse_packet_loss(output)
    stats = compute_rtt_stats(rtts)

    result = {
        "timestamp": now_iso(),
        "scenario": scenario_name,
        "path_mode": path_mode,
        "blocked": blocked,
        "packets": packets,
        "min_rtt_ms": stats["min_rtt_ms"],
        "max_rtt_ms": stats["max_rtt_ms"],
        "avg_rtt_ms": stats["avg_rtt_ms"],
        "packet_loss_percent": packet_loss,
    }

    print("=" * 70)
    print(f"Scenario: {scenario_name}")
    print(f"Path mode: {path_mode} | blocked: {blocked}")
    print(f"Return code: {rc}")
    print("Raw ping output:")
    print(output)
    print("Parsed stats:")
    print(result)

    return result, output


def main():
    parser = argparse.ArgumentParser(description="Measure and compare SDN path latency.")
    parser.add_argument("--packets", type=int, default=5, help="Number of ping packets per scenario.")
    parser.add_argument("--dst-ip", default="10.0.0.2", help="Destination host IP.")
    parser.add_argument(
        "--control-file",
        default="controller_mode.json",
        help="Runtime mode file consumed by ryu_controller.py",
    )
    parser.add_argument(
        "--scenario2-mode",
        choices=["alternate", "blocked"],
        default="alternate",
        help="Scenario 2 behavior: compare alternate path or blocked traffic.",
    )
    parser.add_argument(
        "--dump-flows",
        action="store_true",
        help="Dump switch flow tables using ovs-ofctl.",
    )
    parser.add_argument(
        "--output",
        default="delay_results.csv",
        help="CSV file to write parsed RTT analysis.",
    )
    args = parser.parse_args()

    # Scenario 1: normal forwarding baseline
    set_controller_mode(args.control_file, path_mode="primary", block_traffic=False)
    baseline, _ = analyze_scenario(
        scenario_name="normal_forwarding",
        path_mode="primary",
        blocked=False,
        dst_ip=args.dst_ip,
        packets=args.packets,
    )

    # Scenario 2: alternate path or blocked traffic.
    if args.scenario2_mode == "alternate":
        set_controller_mode(args.control_file, path_mode="alternate", block_traffic=False)
        scenario_name = "alternate_path"
        blocked = False
        path_mode = "alternate"
    else:
        set_controller_mode(args.control_file, path_mode="primary", block_traffic=True)
        scenario_name = "blocked_traffic"
        blocked = True
        path_mode = "primary"

    modified, _ = analyze_scenario(
        scenario_name=scenario_name,
        path_mode=path_mode,
        blocked=blocked,
        dst_ip=args.dst_ip,
        packets=args.packets,
    )

    write_results_csv(args.output, [baseline, modified])
    print(f"\nResults saved to {args.output}")
    if args.dump_flows:
        dump_flows(["s1", "s2", "s3", "s4"])


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Interrupted by user.")
        sys.exit(130)
