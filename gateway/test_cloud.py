import unittest
from datetime import datetime, timezone
from importlib.util import find_spec

SKIP = find_spec("google.cloud.firestore_v1") is None


class Watch:
    """Stands in for a Firestore query: remembers the callback that wants its snapshots."""

    def __init__(self, name):
        self.name = name
        self.callback = None

    def on_snapshot(self, callback):
        self.callback = callback
        return self

    def collection(self, name):
        return Watch(name)

    def where(self, **kwargs):
        return self

    def unsubscribe(self):
        pass


class Doc:
    def __init__(self, data):
        self.data = data

    def to_dict(self):
        return self.data


class FakeSink:
    def __init__(self):
        self.gateway = Watch("gateway")
        self.nodes = Watch("nodes")
        self.commands = Watch("commands")
        self.types = Watch("plant_types")
        self.gateway.collection = lambda name: {"nodes": self.nodes, "commands": self.commands}[name]
        self.db = type("Db", (), {"collection": lambda _, name: self.types})()


class FakeStation:
    def __init__(self):
        self.modes = []
        self.gateway = type("G", (), {"now": staticmethod(lambda: datetime(2026, 12, 7, tzinfo=timezone.utc))})()

    def set_mode(self, mode):
        self.modes.append(mode)


@unittest.skipIf(SKIP, "google-cloud-firestore is not installed")
class ModeListenerTest(unittest.TestCase):
    def setUp(self):
        import cloud

        self.sink, self.station = FakeSink(), FakeStation()
        cloud.watch(self.sink, self.station)
        self.snapshot = self.sink.gateway.callback

    def doc(self, mode, **more):
        return [Doc({"control_config": {"mode": mode}, **more})]

    def test_the_first_snapshot_sets_the_mode(self):
        self.snapshot(self.doc("auto"), [], None)
        self.assertEqual(self.station.modes, ["auto"])

    def test_the_gateways_own_writes_do_not_set_the_mode_again(self):
        """The gateway document changes about every 30 s: a mode chosen on the touchscreen must not be undone."""
        self.snapshot(self.doc("manual"), [], None)
        for tank in range(5):
            self.snapshot(self.doc("manual", tank={"ts": tank}), [], None)
        self.assertEqual(self.station.modes, ["manual"])

    def test_a_change_in_the_cloud_is_applied(self):
        self.snapshot(self.doc("manual"), [], None)
        self.snapshot(self.doc("auto"), [], None)
        self.snapshot(self.doc("manual"), [], None)
        self.assertEqual(self.station.modes, ["manual", "auto", "manual"])

    def test_a_document_without_a_mode_is_ignored(self):
        self.snapshot([Doc({}), Doc({"control_config": {}})], [], None)
        self.assertEqual(self.station.modes, [])


@unittest.skipIf(SKIP, "google-cloud-firestore is not installed")
class NodeListenerTest(unittest.TestCase):
    def test_only_a_deleted_pot_is_forgotten(self):
        import cloud

        sink, station, forgotten, pots = FakeSink(), FakeStation(), [], []
        station.gateway.forget = forgotten.append
        station.set_pots = pots.append
        cloud.watch(sink, station)

        def change(kind, node_id):
            return type("C", (), {"type": type("T", (), {"name": kind})(), "document": type("D", (), {"id": node_id})()})()

        sink.nodes.callback([], [change("MODIFIED", "node-a"), change("REMOVED", "node-b")], None)
        self.assertEqual((forgotten, pots), (["node-b"], [{}]))


if __name__ == "__main__":
    unittest.main()
