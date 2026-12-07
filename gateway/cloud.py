"""Firestore listeners that bring the dashboard's wishes down to the station: mode, plant settings and commands.

This is the gateway's version of the downlink in contracts/gateway-cloud (the dashboard writes Firestore directly, so
there is no WebSocket): `gateways/{gw}.control_config.mode` is the `config` frame and `gateways/{gw}/commands/{id}` the
`command` frame.
"""
import logging
from datetime import timedelta

log = logging.getLogger("cloud")


def watch(sink, station):
    """Start the listeners; returns them (call .unsubscribe() to stop)."""
    from google.cloud.firestore_v1.base_query import FieldFilter

    def safely(handler):
        def on_snapshot(docs, changes, read_time):
            try:
                handler(docs, changes)
            except Exception:
                log.exception("could not apply a change from Firestore")

        return on_snapshot

    # The gateway document changes about every 30 s (the gateway writes `tank` and `control` into it), so the mode is
    # applied only when the cloud's value changes. Applied every time, it would undo a mode chosen on the touchscreen
    # before the choice reached Firestore.
    cloud_mode = {"seen": None}

    def gateway_doc(docs, changes):
        for d in docs:
            mode = ((d.to_dict() or {}).get("control_config") or {}).get("mode")
            if mode and mode != cloud_mode["seen"]:
                cloud_mode["seen"] = mode
                station.set_mode(mode)

    def nodes(docs, changes):
        for change in changes:
            if change.type.name == "REMOVED":
                station.gateway.forget(change.document.id)
        station.set_pots({d.id: (d.to_dict() or {}).get("config") or {} for d in docs})

    def plant_types(docs, changes):
        station.set_types({d.id: {"ranges": (d.to_dict() or {}).get("ranges") or {}} for d in docs})

    def commands(docs, changes):
        for change in changes:
            data = change.document.to_dict() or {}
            if change.type.name == "ADDED" and "result" not in data:
                station.command(change.document.id, data)

    # Only recent commands are read; older ones have long expired.
    since = station.gateway.now() - timedelta(minutes=10)
    return [
        sink.gateway.on_snapshot(safely(gateway_doc)),
        sink.gateway.collection("nodes").on_snapshot(safely(nodes)),
        sink.db.collection("plant_types").on_snapshot(safely(plant_types)),
        sink.gateway.collection("commands").where(filter=FieldFilter("ts", ">", since)).on_snapshot(safely(commands)),
    ]
