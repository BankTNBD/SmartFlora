"""The simulated nodes against the real gateway code, without a broker: python3 -m unittest test_sim_nodes"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gateway"))

import gateway as gw  # noqa: E402
import sim_nodes  # noqa: E402


class SimNodeTest(unittest.TestCase):
    def setUp(self):
        self.t = 1000.0
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.outbox = gw.Outbox(os.path.join(self.dir.name, "outbox.db"))
        self.addCleanup(self.outbox.db.close)
        self.acks = []
        self.g = gw.Gateway(self.outbox, interval_s=30, publish=lambda topic, p: self.acks.append((topic, json.loads(p))))
        self.nodes = [sim_nodes.SimNode(n, boot=7, clock=lambda: self.t) for n in (1, 2)]

    def deliver(self, node):
        """Send what is due and hand the gateway's ack back; the ack's status, or None when nothing was due."""
        msg = node.due()
        if msg is None:
            return None
        self.g.handle(node.topic("telemetry"), json.dumps(msg).encode())
        topic, ack = self.acks.pop()
        self.assertEqual(topic, node.topic("ack"))
        self.assertTrue(node.ack(ack))
        return ack["status"]

    def test_the_gateway_tells_the_nodes_apart(self):
        for node in self.nodes:
            self.g.handle(node.topic("status"), json.dumps(node.online()).encode())
            node.sample()
            self.assertEqual(self.deliver(node), "accepted")
        latest, offline = self.g.node_readings()
        self.assertEqual(set(latest), {"node-000000000001", "node-000000000002"})
        self.assertEqual(offline, set())
        self.assertNotEqual(latest["node-000000000001"][1], latest["node-000000000002"][1])

    def test_readings_stay_valid(self):
        node = self.nodes[0]
        for _ in range(500):
            node.sample()
            self.assertEqual(self.deliver(node), "accepted")
            self.t += 5

    def test_offline_status_is_accepted(self):
        node = self.nodes[0]
        self.g.handle(node.topic("status"), json.dumps(node.offline()).encode())
        self.assertEqual(self.g.node_readings()[1], {node.node_id})

    def test_unacknowledged_samples_arrive_late_and_in_order(self):
        node = self.nodes[0]
        for _ in range(3):  # the gateway is away
            node.sample()
            node.due()
            self.t += 5
        self.assertEqual([self.deliver(node) for _ in range(3)], ["accepted"] * 3)
        self.assertEqual(len(node.backlog), 0)
        rows = self.outbox.db.execute("SELECT seq, age_s FROM received ORDER BY rowid").fetchall()
        self.assertEqual(rows, [(0, 15), (1, 10), (2, 5)])

    def test_waits_before_sending_again(self):
        node = self.nodes[0]
        node.sample()
        self.assertEqual(node.due()["seq"], 0)
        self.t += sim_nodes.RETRY_S - 1
        self.assertIsNone(node.due())
        self.t += 1
        self.assertEqual(node.due()["seq"], 0)


if __name__ == "__main__":
    unittest.main()
