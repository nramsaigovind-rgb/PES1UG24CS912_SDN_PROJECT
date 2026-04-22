"""
Custom Mininet topology for SDN delay and latency analysis.

Topology:
  h1 -- s1 -- s2 -- s3 -- h2   (Path A)
             \          /
              ---- s4 ----      (Path B)
"""

from mininet.topo import Topo


class DelayAnalysisTopo(Topo):
    """Creates a 4-switch topology with two host-to-host paths."""

    def build(self):
        # Hosts
        h1 = self.addHost("h1", ip="10.0.0.1/24")
        h2 = self.addHost("h2", ip="10.0.0.2/24")

        # OpenFlow switches (OVS in OF1.3 mode from launch command)
        s1 = self.addSwitch("s1")
        s2 = self.addSwitch("s2")
        s3 = self.addSwitch("s3")
        s4 = self.addSwitch("s4")  # Alternate-path switch

        # Host edges
        self.addLink(h1, s1, bw=100, delay="5ms")
        self.addLink(h2, s3, bw=100, delay="5ms")

        # Primary path: s1 -> s2 -> s3
        self.addLink(s1, s2, bw=100, delay="5ms")
        self.addLink(s2, s3, bw=100, delay="5ms")

        # Alternate path: s1 -> s4 -> s3 (higher delay to compare RTT)
        self.addLink(s1, s4, bw=100, delay="20ms")
        self.addLink(s4, s3, bw=100, delay="20ms")


topos = {"mytopo": DelayAnalysisTopo}
