"""
Ryu controller for SDN delay measurement project.

Features:
- OpenFlow 1.3 learning-switch behavior
- PacketIn logging
- Dynamic flow installation with priority and idle timeout
- Path profile mode: primary / alternate
- Optional traffic blocking for h1 <-> h2
"""

import json
import logging
import os

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import CONFIG_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from ryu.lib import hub
from ryu.lib.packet import ethernet, packet
from ryu.ofproto import ofproto_v1_3


class DelayAwareSwitch(app_manager.RyuApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super(DelayAwareSwitch, self).__init__(*args, **kwargs)
        self.mac_to_port = {}
        self.datapaths = {}

        # Switch behavior modes:
        # - path_mode: "primary" or "alternate"
        # - block_traffic: True drops h1<->h2 traffic
        self.path_mode = "primary"
        self.block_traffic = False
        self.control_file = os.environ.get("RYU_CONTROL_FILE", "controller_mode.json")
        self._mode_monitor = hub.spawn(self._monitor_control_file)

        self.logger.setLevel(logging.INFO)
        self.logger.info("Controller started with path_mode=primary, block_traffic=False")
        self.logger.info("Runtime control file: %s", self.control_file)

    def _monitor_control_file(self):
        """Poll a JSON file to allow runtime path/traffic mode changes."""
        last_seen = None
        while True:
            try:
                if os.path.exists(self.control_file):
                    mtime = os.path.getmtime(self.control_file)
                    if last_seen is None or mtime != last_seen:
                        last_seen = mtime
                        with open(self.control_file, "r", encoding="utf-8") as ctrl:
                            data = json.load(ctrl)
                        new_path = data.get("path_mode", self.path_mode)
                        new_block = data.get("block_traffic", self.block_traffic)

                        if new_path in ("primary", "alternate"):
                            changed = (new_path != self.path_mode) or (bool(new_block) != self.block_traffic)
                            self.path_mode = new_path
                            self.block_traffic = bool(new_block)
                            if changed:
                                self.logger.warning(
                                    "MODE_CHANGED path_mode=%s block_traffic=%s",
                                    self.path_mode,
                                    self.block_traffic,
                                )
                                self._clear_forwarding_flows()
                        else:
                            self.logger.warning(
                                "Invalid path_mode in %s. Use primary or alternate.",
                                self.control_file,
                            )
            except Exception as err:
                self.logger.error("Failed to read control file %s: %s", self.control_file, err)
            hub.sleep(1)

    def _clear_forwarding_flows(self):
        """Delete learned forwarding flows and re-install table-miss."""
        for datapath in self.datapaths.values():
            ofproto = datapath.ofproto
            parser = datapath.ofproto_parser
            mod = parser.OFPFlowMod(
                datapath=datapath,
                table_id=0,
                command=ofproto.OFPFC_DELETE,
                out_port=ofproto.OFPP_ANY,
                out_group=ofproto.OFPG_ANY,
                match=parser.OFPMatch(),
            )
            datapath.send_msg(mod)
            self.logger.info("Cleared forwarding flows on dpid=%s", datapath.id)
            # Ensure PacketIn path remains active after flushing flows.
            self._install_table_miss(datapath)

    def _install_table_miss(self, datapath):
        """Install table-miss flow for PacketIn forwarding."""
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        match = parser.OFPMatch()
        actions = [parser.OFPActionOutput(ofproto.OFPP_CONTROLLER, ofproto.OFPCML_NO_BUFFER)]
        self.add_flow(datapath, priority=0, match=match, actions=actions, idle_timeout=0)
        self.logger.info("TABLE_MISS installed on switch dpid=%s", datapath.id)

    def add_flow(self, datapath, priority, match, actions, idle_timeout=30, hard_timeout=0):
        """Install a flow entry in the switch."""
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        instructions = [parser.OFPInstructionActions(ofproto.OFPIT_APPLY_ACTIONS, actions)]
        mod = parser.OFPFlowMod(
            datapath=datapath,
            priority=priority,
            match=match,
            instructions=instructions,
            idle_timeout=idle_timeout,
            hard_timeout=hard_timeout,
        )
        datapath.send_msg(mod)
        self.logger.info(
            "FLOW_INSTALL dpid=%s priority=%s match=%s actions=%s idle_timeout=%s",
            datapath.id,
            priority,
            match,
            actions,
            idle_timeout,
        )

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        """Install table-miss flow for PacketIn forwarding to controller."""
        datapath = ev.msg.datapath
        self.datapaths[datapath.id] = datapath
        self._install_table_miss(datapath)

    def _is_h1_h2_traffic(self, src, dst):
        """Returns True for traffic between Mininet h1 and h2 MAC addresses."""
        h1_mac = "00:00:00:00:00:01"
        h2_mac = "00:00:00:00:00:02"
        return (src == h1_mac and dst == h2_mac) or (src == h2_mac and dst == h1_mac)

    def _in_ports_by_path_mode(self):
        """
        Port profile per switch for path control.

        Expected links from topology:
          s1: port1-h1, port2-s2, port3-s4
          s2: port1-s1, port2-s3
          s3: port1-h2, port2-s2, port3-s4
          s4: port1-s1, port2-s3
        """
        if self.path_mode == "primary":
            # Use s1-s2-s3
            return {
                1: {"to_host": 1, "to_next": 2, "to_alt": 3},
                2: {"to_prev": 1, "to_next": 2},
                3: {"to_host": 1, "to_prev": 2, "to_alt": 3},
                4: {"to_prev": 1, "to_next": 2},
            }
        # alternate mode uses s1-s4-s3
        return {
            1: {"to_host": 1, "to_next": 3, "to_alt": 2},
            2: {"to_prev": 1, "to_next": 2},
            3: {"to_host": 1, "to_prev": 3, "to_alt": 2},
            4: {"to_prev": 1, "to_next": 2},
        }

    def _forced_output_port(self, dpid, src, dst):
        """
        For h1<->h2 traffic, force output according to selected path mode.
        Falls back to learning-switch forwarding if not h1/h2 pair.
        """
        if not self._is_h1_h2_traffic(src, dst):
            return None

        ports = self._in_ports_by_path_mode()
        if dpid not in ports:
            return None

        # Packet direction based on destination host
        if dst == "00:00:00:00:00:02":
            # toward h2
            if dpid == 1:
                return ports[1]["to_next"]
            if dpid == 2 and self.path_mode == "primary":
                return ports[2]["to_next"]
            if dpid == 4 and self.path_mode == "alternate":
                return ports[4]["to_next"]
            if dpid == 3:
                return ports[3]["to_host"]
        elif dst == "00:00:00:00:00:01":
            # toward h1
            if dpid == 3:
                return ports[3]["to_prev"]
            if dpid == 2 and self.path_mode == "primary":
                return ports[2]["to_prev"]
            if dpid == 4 and self.path_mode == "alternate":
                return ports[4]["to_prev"]
            if dpid == 1:
                return ports[1]["to_host"]

        return None

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def _packet_in_handler(self, ev):
        msg = ev.msg
        datapath = msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        dpid = datapath.id
        self.mac_to_port.setdefault(dpid, {})

        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocol(ethernet.ethernet)
        if eth is None:
            return

        dst = eth.dst
        src = eth.src
        in_port = msg.match["in_port"]

        self.logger.info(
            "PACKET_IN dpid=%s src=%s dst=%s in_port=%s path_mode=%s block=%s",
            dpid,
            src,
            dst,
            in_port,
            self.path_mode,
            self.block_traffic,
        )

        # Learn source MAC location
        self.mac_to_port[dpid][src] = in_port

        # Block mode for test scenario 2 (failure case)
        if self.block_traffic and self._is_h1_h2_traffic(src, dst):
            self.logger.warning("BLOCKED traffic src=%s dst=%s at dpid=%s", src, dst, dpid)
            return

        forced_port = self._forced_output_port(dpid, src, dst)
        if forced_port is not None:
            out_port = forced_port
        elif dst in self.mac_to_port[dpid]:
            out_port = self.mac_to_port[dpid][dst]
        else:
            out_port = ofproto.OFPP_FLOOD

        actions = [parser.OFPActionOutput(out_port)]

        if out_port != ofproto.OFPP_FLOOD:
            # Dynamic match-action flow with elevated priority
            match = parser.OFPMatch(in_port=in_port, eth_src=src, eth_dst=dst)
            self.add_flow(
                datapath,
                priority=10,
                match=match,
                actions=actions,
                idle_timeout=20,
                hard_timeout=0,
            )

        data = None if msg.buffer_id != ofproto.OFP_NO_BUFFER else msg.data
        out = parser.OFPPacketOut(
            datapath=datapath,
            buffer_id=msg.buffer_id,
            in_port=in_port,
            actions=actions,
            data=data,
        )
        datapath.send_msg(out)

