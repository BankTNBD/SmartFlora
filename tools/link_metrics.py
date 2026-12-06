#!/usr/bin/env python3
"""Packet delivery ratio and uptime of the sensor nodes, from a log of their MQTT messages.

Record on the gateway for the whole test (one line; use the broker's own user and password):

    nohup mosquitto_sub -h localhost -u smartflora -P PASSWORD -t 'smartflora/v1/+/telemetry' -t 'smartflora/v1/+/status' -F '%I %t %p' >> ~/telemetry.log &

then, at any time:

    python3 link_metrics.py ~/telemetry.log
    python3 link_metrics.py ~/telemetry.log --start 2026-12-06T08:00:00 --end 2026-12-07T08:00:00

A node numbers every sample (`seq`, from 0 after each reset) and counts its resets (`boot`). Since firmware 0.5.0 it keeps
a sample until the gateway acknowledges it, so one may arrive late (`age_s` says by how much) or more than once; only the
first copy counts, and a number missing from the log is a sample that never reached it.

  packet delivery   samples logged / samples numbered between the first and the last one logged of each boot
  delivered late    samples whose first copy was more than --gap seconds old: they waited in the node's buffer
  with restarts     the same, also counting as lost the samples numbered before the first one logged after a reset
  availability      share of the time, from the node's first message to the end of the log, not spent in data gaps
                    (silences longer than --gap seconds, each less the one period that is normally between messages)
  resets            how far the boot counter advanced

Samples after the last one logged before a reset, or before the end of the log, cannot be counted: those silences show
up under availability only. A pause of mosquitto_sub or of the broker looks like loss, so leave both running.
"""
import argparse
import json
import statistics
import sys
from datetime import datetime

PERIOD_S = 5  # CYCLE_MS in firmware/node/src/main.cpp
GAP_S = 15
MATCH_S = 60  # an "online" status this close to a boot's first sample, in time and uptime, belongs to that boot


def parse_line(line):
    """(time, node_id, "telemetry" | "status", payload) of one `-F '%I %t %p'` line, or None if it is not one."""
    try:
        stamp, topic, text = line.strip().split(" ", 2)
        time = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S%z")
        root, version, node, kind = topic.split("/")
        payload = json.loads(text)
    except ValueError:
        return None
    if (root, version) != ("smartflora", "v1") or kind not in ("telemetry", "status") or not isinstance(payload, dict):
        return None
    if kind == "telemetry" and not all(isinstance(payload.get(k), int) for k in ("boot", "seq", "uptime_s")):
        return None
    return time, node, kind, payload


def seconds(a, b):
    return (b - a).total_seconds()


def node_metrics(telemetry, statuses, log_end, period=PERIOD_S, gap=GAP_S):
    """telemetry and statuses: [(time, payload)] of one node, in the order logged."""
    first = {}  # (boot, seq) -> (time, payload) of the first copy
    for time, p in telemetry:
        first.setdefault((p["boot"], p["seq"]), (time, p))
    boots = {}  # boot -> {seq: (time, payload)}, in the order the boots appeared
    for (boot, seq), sample in first.items():
        boots.setdefault(boot, {})[seq] = sample

    expected_at = []  # (time, delivered) for every numbered sample; the time of a lost one is interpolated
    longest_loss = 0
    before_first = 0
    longest_run = (0.0, 0)  # seconds logged without a reset, the uptime reached
    for i, (boot, samples) in enumerate(boots.items()):
        seqs = sorted(samples)
        if i:
            before_first += seqs[0]
        for a, b in zip(seqs, seqs[1:]):
            lost = b - a - 1
            longest_loss = max(longest_loss, lost)
            step = (samples[b][0] - samples[a][0]) / (b - a)
            expected_at += [(samples[a][0] + step * k, False) for k in range(1, lost + 1)]
        expected_at += [(samples[s][0], True) for s in seqs]
        times = [t for t, _ in samples.values()]
        run = (seconds(min(times), max(times)), max(p["uptime_s"] for _, p in samples.values()))
        longest_run = max(longest_run, run)

    arrivals = sorted((t, boot) for (boot, _), (t, _) in first.items())
    start = arrivals[0][0]
    window = seconds(start, log_end)
    gaps = []  # (from, length in seconds, reset in between: True, False, or None when nothing came after)
    for (a, boot_a), (b, boot_b) in zip(arrivals, arrivals[1:] + [(log_end, None)]):
        if seconds(a, b) > gap:
            gaps.append((a, seconds(a, b), None if boot_b is None else boot_a != boot_b))
    down = sum(length - period for _, length, _ in gaps)

    hours = {}  # whole hour since the first message -> [delivered, expected]
    for time, delivered in expected_at:
        count = hours.setdefault(int(seconds(start, time) // 3600), [0, 0])
        count[0] += delivered
        count[1] += 1
    whole = int(window // 3600)
    hourly = [100 * d / n for h, (d, n) in sorted(hours.items()) if h < whole]

    order = list(boots)
    monotonic = order == sorted(order)
    online = [(t, p) for t, p in statuses if p.get("state") == "online"]
    # The broker replays the retained status when the log starts: whatever precedes the first sample may be old.
    during = [p for t, p in statuses if t > start]
    connects = [p for p in during if p.get("state") == "online"]
    reasons = []  # reset_reason of each later boot seen, "unknown" without a matching status
    for boot in order[1:]:
        time, p = min(boots[boot].values(), key=lambda s: s[0])
        match = [s.get("reset_reason", "unknown") for t, s in online
                 if abs(seconds(time, t)) <= MATCH_S and abs(s.get("uptime_s", -10**9) - p["uptime_s"]) <= MATCH_S]
        reasons.append(match[-1] if match else "unknown")

    late = [p["age_s"] for _, p in first.values() if isinstance(p.get("age_s"), int) and p["age_s"] > gap]
    delivered = len(first)
    expected = len(expected_at)
    return {
        "start": start,
        "window_s": window,
        "delivered": delivered,
        "expected": expected,
        "duplicates": len(telemetry) - delivered,
        "late": len(late),
        "longest_delay_s": max(late, default=0),
        "pdr": 100 * delivered / expected,
        "pdr_with_restarts": 100 * delivered / (expected + before_first),
        "lost_before_first": before_first,
        "longest_loss": longest_loss,
        "hourly": hourly,
        "availability": 100 * (1 - down / window) if window > 0 else None,
        "down_s": down,
        "gaps": gaps,
        "resets": order[-1] - order[0] if monotonic else len(order) - 1,
        "boot_counter_went_back": not monotonic,
        "reset_reasons": reasons,
        "longest_run_s": longest_run[0],
        "longest_run_uptime_s": longest_run[1],
        "offline": sum(p.get("state") == "offline" for p in during),
        "rssi": [p["rssi_dbm"] for p in connects if "rssi_dbm" in p],
        "heap": [p["free_heap_bytes"] for p in connects if "free_heap_bytes" in p],
    }


def analyse(lines, start=None, end=None, period=PERIOD_S, gap=GAP_S):
    """{"start", "end", "unreadable", "nodes": {node_id: node_metrics(...)}} for the lines between start and end."""
    nodes = {}  # node_id -> {"telemetry": [...], "status": [...]}
    unreadable = 0
    times = []
    for line in lines:
        parsed = parse_line(line)
        if parsed is None:
            unreadable += bool(line.strip())
            continue
        time, node, kind, payload = parsed
        if (start and time < start) or (end and time > end):
            continue
        times.append(time)
        nodes.setdefault(node, {"telemetry": [], "status": []})[kind].append((time, payload))
    if not times:
        return {"start": None, "end": None, "unreadable": unreadable, "nodes": {}}
    log_end = end or max(times)
    return {
        "start": min(times),
        "end": log_end,
        "unreadable": unreadable,
        "nodes": {n: node_metrics(m["telemetry"], m["status"], log_end, period, gap)
                  for n, m in sorted(nodes.items()) if m["telemetry"]},
    }


def clock(s):
    h, rest = divmod(round(s), 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}"


def spread(values, unit, digits=2):
    return (f"mean {statistics.mean(values):.{digits}f}, min {min(values):.{digits}f}, "
            f"max {max(values):.{digits}f} {unit} (n={len(values)})")


def report(result, gap=GAP_S, show=10):
    if not result["nodes"]:
        return f"No telemetry in the log ({result['unreadable']} unreadable lines)."
    stamp = "%Y-%m-%d %H:%M:%S %z"
    out = [f"Log: {result['start']:{stamp}} to {result['end']:{stamp}} "
           f"({clock(seconds(result['start'], result['end']))}), {result['unreadable']} unreadable lines"]
    for node, m in result["nodes"].items():
        out += ["", node,
                f"  observed                   {clock(m['window_s'])} from its first message",
                f"  packet delivery            {m['pdr']:.2f} %  ({m['delivered']} of {m['expected']} samples; "
                f"{m['duplicates']} duplicates ignored)",
                "    per whole hour           " + (spread(m["hourly"], "%") if m["hourly"] else "less than an hour logged"),
                f"    longest loss             {m['longest_loss']} samples in a row",
                f"    delivered late           {m['late']} samples over {gap:g} s old, the oldest {m['longest_delay_s']} s",
                f"    with restarts            {m['pdr_with_restarts']:.2f} %  "
                f"({m['lost_before_first']} samples lost before the first message after a reset)"]
        if m["availability"] is not None:
            out.append(f"  availability               {m['availability']:.2f} %  "
                       f"(gaps over {gap:g} s: {len(m['gaps'])}, {clock(m['down_s'])} without data)")
        longest = sorted(m["gaps"], key=lambda g: -g[1])[:show]
        for since, length, reset in sorted(longest):
            note = {True: ", the node reset", False: "", None: ", still silent at the end of the log"}[reset]
            out.append(f"    {since:%m-%d %H:%M:%S}  {clock(length)}{note}")
        if len(m["gaps"]) > show:
            out.append(f"    (the {show} longest of {len(m['gaps'])})")
        reasons = f"  ({', '.join(m['reset_reasons'])})" if m["reset_reasons"] else ""
        out.append(f"  resets                     {m['resets']}{reasons}")
        if m["boot_counter_went_back"]:
            out.append("    the boot counter went back (flash erased?): resets counted from the boots seen")
        out.append(f"  longest run without reset  {clock(m['longest_run_s'])} logged, "
                   f"node uptime reached {clock(m['longest_run_uptime_s'])}")
        out.append(f"  broker reported offline    {m['offline']} times")
        if m["rssi"]:
            out.append(f"  Wi-Fi RSSI at connect      {spread(m['rssi'], 'dBm', 0)}")
        if m["heap"]:
            out.append(f"  free heap at connect       {spread(m['heap'], 'bytes', 0)}")
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log", help="file written by mosquitto_sub -F '%%I %%t %%p' ('-' reads standard input)")
    when = lambda text: datetime.fromisoformat(text).astimezone()  # without an offset: this computer's time zone
    parser.add_argument("--start", type=when, help="ignore earlier lines, e.g. 2026-12-06T08:00:00")
    parser.add_argument("--end", type=when, help="ignore later lines, and measure silence up to this time")
    parser.add_argument("--period", type=float, default=PERIOD_S, help="seconds between samples (default %(default)s)")
    parser.add_argument("--gap", type=float, default=GAP_S, help="a longer silence is a data gap (default %(default)s s)")
    args = parser.parse_args(argv)
    if args.log == "-":
        result = analyse(sys.stdin, args.start, args.end, args.period, args.gap)
    else:
        with open(args.log, encoding="utf-8", errors="replace") as f:
            result = analyse(f, args.start, args.end, args.period, args.gap)
    print(report(result, args.gap))
    return 0 if result["nodes"] else 1


if __name__ == "__main__":
    sys.exit(main())
