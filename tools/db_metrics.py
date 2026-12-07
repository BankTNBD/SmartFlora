"""Packet delivery rate and availability of each node over the last 24 h, from the gateway's own delivery log
(table `received` in outbox.db). Standard library only; opens the database read-only.

  python3 db_metrics.py [/var/lib/smartflora/outbox.db] [hours]
"""
import sqlite3
import statistics
import sys
from datetime import datetime, timedelta, timezone

GAP_S = 15  # a silence longer than this counts as down time (samples come every 5 s)


def metrics(rows, start, end):
    """rows: (boot, seq, age_s, at) of the accepted samples of one node."""
    got = sorted({(boot, seq): datetime.fromisoformat(at.replace("Z", "+00:00")) - timedelta(seconds=age or 0)
                  for boot, seq, age, at in rows}.items())
    got = [(key, t) for key, t in got if start <= t <= end]
    if len(got) < 2:
        return None
    hours, previous = {}, None  # hour number -> [received, expected]
    for (boot, seq), t in got:
        h = hours.setdefault(int((t - start).total_seconds() // 3600), [0, 0])
        h[0] += 1
        h[1] += seq - previous[1] if previous and previous[0] == boot else 1
        previous = (boot, seq)
    times = sorted(t for _, t in got)
    down = sum(g for g in ((b - a).total_seconds() for a, b in zip(times, times[1:])) if g > GAP_S)
    span = (times[-1] - times[0]).total_seconds()
    received, expected = (sum(h[i] for h in hours.values()) for i in (0, 1))
    return {"hours": span / 3600, "received": received, "expected": expected, "pdr": 100 * received / expected,
            "hourly": [100 * r / e for r, e in hours.values()], "availability": 100 * (1 - down / span),
            "boots": len({boot for (boot, _), _ in got}), "late": sum((age or 0) > GAP_S for _, _, age, _ in rows)}


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "/var/lib/smartflora/outbox.db"
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=float(sys.argv[2]) if len(sys.argv) > 2 else 24)
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    nodes = [n for (n,) in db.execute("SELECT DISTINCT node_id FROM received ORDER BY node_id")]
    for node in nodes:
        rows = db.execute("SELECT boot, seq, age_s, at FROM received WHERE node_id = ? AND status = 'accepted'",
                          (node,)).fetchall()
        m = metrics(rows, start, end)
        if m is None:
            print(f"{node}: not enough samples in the window")
            continue
        h = m["hourly"]
        print(f"{node}: {m['hours']:.1f} h of data\n"
              f"  packet delivery {m['pdr']:.2f}% ({m['received']}/{m['expected']})\n"
              f"  per hour: mean {statistics.mean(h):.2f}%, min {min(h):.2f}%, max {max(h):.2f}%, n={len(h)}\n"
              f"  availability {m['availability']:.2f}% (gaps > {GAP_S} s), boots seen {m['boots']}\n"
              f"  late (buffered, all log) {m['late']}")


if __name__ == "__main__":
    main()
