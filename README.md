# SDN-Based Network Delay Measurement and Latency Analysis Tool using Mininet and Ryu

## Problem Statement
This project measures and compares end-to-end host latency in an SDN environment by combining:
- a custom Mininet multi-path topology,
- a Ryu OpenFlow 1.3 controller with dynamic flow installation,
- automated ping parsing for RTT metrics.

The goal is to analyze how path selection or traffic blocking changes network behavior.

## Project Structure
- `mininet_topology.py` - Custom topology (`mytopo`) with two paths between `h1` and `h2`
- `ryu_controller.py` - OpenFlow 1.3 learning switch + path control + block mode
- `measure_delay.py` - Scenario execution and RTT parsing
- `utils.py` - Ping parsing, statistics, CSV writer

## Topology Design
- Hosts: `h1`, `h2`
- Switches: `s1`, `s2`, `s3`, `s4` (OpenFlow switches)
- Paths between hosts:
  - Primary path: `h1 -> s1 -> s2 -> s3 -> h2`
  - Alternate path: `h1 -> s1 -> s4 -> s3 -> h2`
- Link delays intentionally differ for RTT comparison:
  - Primary links: lower delay
  - Alternate links: higher delay

## Setup and Run

### 1) Start Ryu Controller (OpenFlow 1.3)
```bash
ryu-manager ryu_controller.py
```

### 2) Start Mininet with Custom Topology
Use this exact style (as required):
```bash
sudo mn --custom mininet_topology.py --topo mytopo --controller remote --switch ovsk,protocols=OpenFlow13 --link tc
```

### 3) Basic Connectivity Test
From Mininet CLI:
```bash
mininet> pingall
mininet> h1 ping -c 5 h2
```

### 4) Run Delay Measurement Script
In Mininet CLI:
```bash
mininet> h1 python3 measure_delay.py --packets 5 --scenario2-mode alternate --output delay_results.csv --dump-flows
```

To test blocked traffic scenario:
```bash
mininet> h1 python3 measure_delay.py --packets 5 --scenario2-mode blocked --output delay_results_blocked.csv --dump-flows
```

## Controller Runtime Mode Switching
`ryu_controller.py` watches `controller_mode.json` and supports runtime changes:
```json
{"path_mode":"primary","block_traffic":false}
```
or
```json
{"path_mode":"alternate","block_traffic":false}
```
or
```json
{"path_mode":"primary","block_traffic":true}
```

`measure_delay.py` updates this file automatically before each scenario.

## Implemented Test Scenarios

### Scenario 1: Normal Forwarding (Baseline)
- `path_mode=primary`, `block_traffic=false`
- Expected: successful ping, lower RTT

### Scenario 2: Alternate Path OR Blocked Traffic
- Alternate mode: `path_mode=alternate`, `block_traffic=false`
  - Expected: successful ping, generally higher RTT
- Blocked mode: `path_mode=primary`, `block_traffic=true`
  - Expected: ping failure or high packet loss

## RTT and Performance Metrics
`measure_delay.py` parses ping output and computes:
- Minimum RTT
- Maximum RTT
- Average RTT
- Packet loss (%)

Results are saved to CSV:
- `delay_results.csv`
- `delay_results_blocked.csv` (if blocked scenario used)

Flow tables can be logged with:
```bash
sudo ovs-ofctl -O OpenFlow13 dump-flows s1
sudo ovs-ofctl -O OpenFlow13 dump-flows s2
sudo ovs-ofctl -O OpenFlow13 dump-flows s3
sudo ovs-ofctl -O OpenFlow13 dump-flows s4
```

Optional throughput test:
```bash
mininet> h2 iperf -s &
mininet> h1 iperf -c h2 -t 10
```

## Example Ping Parsing
Sample ping output:
```text
64 bytes from 10.0.0.2: icmp_seq=1 ttl=64 time=15.2 ms
64 bytes from 10.0.0.2: icmp_seq=2 ttl=64 time=16.1 ms
64 bytes from 10.0.0.2: icmp_seq=3 ttl=64 time=14.9 ms
5 packets transmitted, 5 received, 0% packet loss, time 4010ms
```

Parsed result example:
```text
min_rtt_ms=14.9
max_rtt_ms=16.1
avg_rtt_ms=15.4
packet_loss_percent=0.0
```

## Sample Logs (Expected)

### Controller Logs
```text
INFO Controller started with path_mode=primary, block_traffic=False
INFO TABLE_MISS installed on switch dpid=1
INFO PACKET_IN dpid=1 src=00:00:00:00:00:01 dst=00:00:00:00:00:02 in_port=1 path_mode=primary block=False
INFO FLOW_INSTALL dpid=1 priority=10 match=... actions=...
WARNING MODE_CHANGED path_mode=alternate block_traffic=False
INFO Cleared forwarding flows on dpid=1
```

### Measurement Script Logs
```text
Scenario: normal_forwarding
Path mode: primary | blocked: False
Parsed stats: {'min_rtt_ms': 15.1, 'max_rtt_ms': 16.0, 'avg_rtt_ms': 15.5, 'packet_loss_percent': 0.0}

Scenario: alternate_path
Path mode: alternate | blocked: False
Parsed stats: {'min_rtt_ms': 44.2, 'max_rtt_ms': 46.8, 'avg_rtt_ms': 45.3, 'packet_loss_percent': 0.0}
```

## Notes
- This project targets Linux/Mininet lab environments.
- Keep `--switch ovsk,protocols=OpenFlow13` to ensure OF1.3 compatibility.
- If connectivity fails after switching modes, wait 2-3 seconds for flow refresh.
