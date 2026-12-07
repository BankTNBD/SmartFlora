"""Simulated sensor nodes for the scalability test: each one speaks to the broker the way the ESP32 firmware does
(contracts/node-gateway): its own MQTT connection and Last Will, a retained status, telemetry every 5 s, and each
sample kept and sent again, oldest first, until the gateway acknowledges it.

The password is asked for, or taken from MQTT_PASSWORD. From a computer on the same network (needs paho-mqtt 2):
  python3 -m venv tools/.venv && tools/.venv/bin/pip install 'paho-mqtt>=2.0,<3'      # once
  tools/.venv/bin/python tools/sim_nodes.py --host smartflora-gw.local               # 2 nodes until Ctrl+C
On the Pi, with the gateway's virtualenv:
  ~/gateway/.venv/bin/python sim_nodes.py --count 5

Their readings count in the auto mode averages like any pot's, so keep the gateway in manual mode meanwhile.
"""
import argparse
import collections
import getpass
import json
import os
import queue
import random
import time

FW_VERSION = "sim-1.0"  # marks a simulated node wherever the status is shown
BACKLOG = 720
RETRY_S = 5

# reading -> (low, high, largest change per sample, decimals)
RANGES = {
    "soil_moisture_pct": (55, 75, 0.6, 0),
    "soil_temp_c": (23, 27, 0.1, 1),
    "air_temp_c": (25, 29, 0.2, 1),
    "air_humidity_pct": (55, 70, 0.8, 1),
    "light_lux": (200, 900, 25, 0),
}


class SimNode:
    """One node without its network: samples, the backlog and the acks."""

    def __init__(self, number, boot, clock=time.monotonic, rng=None):
        self.node_id = f"node-{number:012x}"
        self.boot = boot
        self.clock = clock
        self.rng = rng or random.Random(number)
        self.started = clock()
        self.seq = 0
        self.backlog = collections.deque(maxlen=BACKLOG)  # (seq, sampled at, readings)
        self.sent_at = None  # when the oldest sample was last sent, None: due now
        self.values = {k: self.rng.uniform(low, high) for k, (low, high, _, _) in RANGES.items()}

    def topic(self, kind):
        return f"smartflora/v1/{self.node_id}/{kind}"

    def sample(self):
        readings = {}
        for key, (low, high, step, decimals) in RANGES.items():
            self.values[key] = min(high, max(low, self.values[key] + self.rng.uniform(-step, step)))
            readings[key] = round(self.values[key], decimals) if decimals else round(self.values[key])
        readings["soil_moisture_raw"] = round(readings["soil_moisture_pct"] * 20)
        if len(self.backlog) == BACKLOG:
            self.sent_at = None  # the oldest is about to be dropped
        self.backlog.append((self.seq, self.clock(), readings))
        self.seq += 1

    def due(self):
        """The telemetry to publish now, or None. Only the oldest: the gateway takes a node's samples in order."""
        now = self.clock()
        if not self.backlog or (self.sent_at is not None and now - self.sent_at < RETRY_S):
            return None
        seq, sampled, readings = self.backlog[0]
        self.sent_at = now
        return {"node_id": self.node_id, "boot": self.boot, "seq": seq, "age_s": int(now - sampled),
                "uptime_s": int(sampled - self.started), "readings": readings, "faults": []}

    def ack(self, msg):
        if self.backlog and msg.get("boot") == self.boot and msg.get("seq") == self.backlog[0][0]:
            self.backlog.popleft()
            self.sent_at = None
            return True
        return False

    def resend(self):
        """After a reconnect: send the oldest at once."""
        self.sent_at = None

    def online(self):
        return {"node_id": self.node_id, "state": "online", "fw_version": FW_VERSION,
                "uptime_s": int(self.clock() - self.started), "rssi_dbm": self.rng.randint(-65, -50),
                "reset_reason": "power_on",
                "sensors": {"ds18b20": "ok", "soil": "ok", "dht22": "ok", "bh1750": "ok"}}

    def offline(self):
        return {"node_id": self.node_id, "state": "offline"}


def connect(node, mqtt, args, password):
    acks = queue.Queue()  # from the MQTT thread to the main loop
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=node.node_id)
    client.username_pw_set(args.user, password)
    client.will_set(node.topic("status"), json.dumps(node.offline()), qos=1, retain=True)

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"{node.node_id}: broker refused the connection: {reason_code}", flush=True)
            return
        client.subscribe(node.topic("ack"), qos=1)
        client.publish(node.topic("status"), json.dumps(node.online()), qos=1, retain=True)
        node.resend()
        print(f"{node.node_id}: connected", flush=True)

    client.on_connect = on_connect
    client.on_message = lambda client, userdata, message: acks.put(message.payload)
    client.connect(args.host, args.port)
    client.loop_start()
    return client, acks


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", type=int, default=1883)
    p.add_argument("--user", default=os.environ.get("MQTT_USER", "smartflora"))
    p.add_argument("--count", type=int, default=2, help="how many nodes (default 2)")
    p.add_argument("--interval", type=float, default=5, help="seconds between samples (default 5, as the firmware)")
    p.add_argument("--duration", type=float, help="stop after this many seconds")
    args = p.parse_args(argv)
    if args.count < 1 or args.interval <= 0:
        p.error("--count and --interval must be positive")
    password = os.environ.get("MQTT_PASSWORD") or getpass.getpass(f"MQTT password of {args.user}: ")

    import paho.mqtt.client as mqtt  # here, so the tests run without it

    boot = int(time.time())  # grows on every run, as the firmware's boot counter does
    links = []
    try:
        for number in range(1, args.count + 1):
            node = SimNode(number, boot)
            links.append((node, *connect(node, mqtt, args, password)))
        start = next_sample = time.monotonic()
        next_report = start + 15
        acked = collections.Counter()
        while args.duration is None or time.monotonic() - start < args.duration:
            sample_now = time.monotonic() >= next_sample
            if sample_now:
                next_sample += args.interval
            for node, client, acks in links:
                if sample_now:
                    node.sample()
                while not acks.empty():
                    try:
                        acked[node.node_id] += node.ack(json.loads(acks.get()))
                    except (ValueError, AttributeError):
                        pass  # not an ack object
                if client.is_connected():
                    msg = node.due()
                    if msg:
                        client.publish(node.topic("telemetry"), json.dumps(msg), qos=1)
            if time.monotonic() >= next_report:
                next_report += 15
                for node, _, _ in links:
                    print(f"{node.node_id}: {node.seq} samples, {acked[node.node_id]} acknowledged, "
                          f"{len(node.backlog)} waiting", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        for node, client, _ in links:
            if client.is_connected():  # a clean disconnect sends no Last Will, so say it ourselves
                client.publish(node.topic("status"), json.dumps(node.offline()), qos=1, retain=True).wait_for_publish(2)
            client.disconnect()
            client.loop_stop()


if __name__ == "__main__":
    main()
