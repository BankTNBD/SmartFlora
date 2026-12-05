#!/usr/bin/env python3
"""How often the AI's advice matches a person's, on cases of greenhouse readings (ai.py).

    python ai_eval.py cases                                  write designed cases and the sheet to label them
    python ai_eval.py cases --log ai_decisions.jsonl         add real cases: what the gateway sent the model
    GEMINI_API_KEY=... python ai_eval.py run --rounds 3      ask the model about every labelled case
    python ai_eval.py report                                 print the results again, without asking

Fill in the columns `watering` and `ventilation` of labels.csv with less, same or more (l, s, m and น้อยลง, เท่าเดิม,
มากขึ้น also work) before running: only labelled cases are asked, so the labels are made without seeing the answers.
Everything is kept in one folder (--dir, default docs/results/ai-eval): cases.json (exactly what the model is sent),
labels.csv, results.jsonl (one line per call; a later run asks only what is still missing) and report.txt.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import random
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import ai
from control import ADVICE, BUILTIN_RANGES

DEFAULT_DIR = Path(__file__).resolve().parent.parent / "docs" / "results" / "ai-eval"
QUESTIONS = tuple(ai.QUESTIONS)  # ("watering", "ventilation")
DESIGNED = 40
SEED = 2110356
ATTEMPTS = 3
RETRY_WAIT_S = 20  # the free tier limits calls and tokens per minute
GIVE_UP_AFTER = 3  # calls in a row that failed every attempt: a wrong key or no quota, not bad luck

WORDS = {"less": "less", "l": "less", "น้อยลง": "less", "same": "same", "s": "same", "เท่าเดิม": "same",
         "more": "more", "m": "more", "มากขึ้น": "more"}

COLUMNS = (("เวลา", None), ("พืช", None), ("ความชื้นดิน %", "soil_moisture_pct"), ("อุณหภูมิอากาศ °C", "air_temp_c"),
           ("ความชื้นอากาศ %", "air_humidity_pct"), ("อุณหภูมิดิน °C", "soil_temp_c"), ("แสง lux", "light_lux"),
           ("น้ำในถัง %", None), ("ปั๊มทำงาน (วินาทีใน 1 ชม.)", None), ("พัดลมทำงาน (% ของเวลา)", None))
HEADER = ("case", "source", *(name for name, _ in COLUMNS), *QUESTIONS, "note")

# --- Designed cases ----------------------------------------------------------------------------------------------------

# Where a value ends up, given the plant's optimal range (low, high), and how far it moved during the hour.
SOIL = (lambda lo, hi: lo - 10, lambda lo, hi: lo + 3, lambda lo, hi: (lo + hi) / 2, lambda lo, hi: hi - 2,
        lambda lo, hi: hi + 8)
TEMP = (lambda lo, hi: lo - 3, lambda lo, hi: (lo + hi) / 2, lambda lo, hi: hi - 0.5, lambda lo, hi: hi + 4)
HUM = (lambda lo, hi: lo - 12, lambda lo, hi: (lo + hi) / 2, lambda lo, hi: hi - 2, lambda lo, hi: hi + 10)
SOIL_CHANGE = (-8, -3, 0, 4)
TEMP_CHANGE = (-3, 0, 3)
HUM_CHANGE = (-8, 0, 8)
TIMES = (("06:30", 1500), ("10:00", 18000), ("13:30", 40000), ("16:30", 12000), ("20:00", 30), ("02:00", 0))
TANK = (80, 65, 50, 35, 12)


def _balanced(rng, values, n):
    """n picks that use every value about equally often, in random order."""
    picks = [values[i % len(values)] for i in range(n)]
    rng.shuffle(picks)
    return picks


def designed_states(n=DESIGNED, seed=SEED):
    """n states in the form the gateway sends them (ai.describe_state), spread over dry to wet soil, cool to hot and
    dry to humid air, rising and falling, day and night. The same n and seed give the same states."""
    rng = random.Random(seed)
    dims = [_balanced(rng, v, n) for v in (tuple(BUILTIN_RANGES), SOIL, TEMP, HUM, SOIL_CHANGE, TEMP_CHANGE,
                                           HUM_CHANGE, TIMES, TANK)]
    states = []
    for plant, soil_at, temp_at, hum_at, soil_by, temp_by, hum_by, (clock, lux), tank in zip(*dims):
        ranges = BUILTIN_RANGES[plant]
        if lux < 100 and temp_at is TEMP[-1]:  # no hot spell in the dark
            temp_at = TEMP[1]
        temp = temp_at(*ranges["temp"])
        ends = {"soil_moisture_pct": (soil_at(*ranges["soil"]), soil_by), "air_temp_c": (temp, temp_by),
                "air_humidity_pct": (hum_at(*ranges["hum"]), hum_by), "soil_temp_c": (temp - 2, temp_by / 2),
                "light_lux": (lux, 0)}
        pumped = rng.randrange(20, 50, 10) if soil_by > 0 else 0
        fanned = rng.uniform(0.2, 0.7) if temp >= ranges["temp"][1] - 1 else 0.0
        samples, steps = [], 3600 // ai.SERIES_STEP_S
        for i in range(steps + 1):
            left = 1 - i / steps  # 1 an hour ago, 0 now
            readings = {}
            for field, (end, change) in ends.items():
                if field == "light_lux":
                    readings[field] = round(max(0, end * (1 + rng.uniform(-0.05, 0.05))))
                else:
                    noise = rng.uniform(-0.3, 0.3) if left else 0
                    readings[field] = round(min(100, max(0, end - change * left + noise)), 1)
            samples.append({"at": i * ai.SERIES_STEP_S, "pots": {"pot": readings}, "tank": tank,
                            "pump_s": pumped / steps if i else 0, "fan_s": fanned * ai.SERIES_STEP_S if i else 0,
                            "seconds": ai.SERIES_STEP_S if i else 0})
        state = ai.describe_state(samples, {"pot": {"plant": plant}}, {}, 3600, {"pump": "same", "fan": "same"})
        state["local_time"] = clock
        states.append(state)
    return states


# --- Cases and labels --------------------------------------------------------------------------------------------------

def fingerprint(state):
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()[:12]


def logged_states(lines):
    """The states in a decision log (ai.Advisor), oldest first; lines that are not one are skipped."""
    states = []
    for line in lines:
        try:
            state = json.loads(line)["state"]
            if state["pots"]:
                states.append(state)
        except (ValueError, KeyError, TypeError):
            continue
    return states


def spread_out(items, n):
    """At most n of the items, evenly spread from the first to the last."""
    if len(items) <= n:
        return list(items)
    if n < 2:
        return list(items[:n])
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]


def add_cases(cases, states, source, limit=None):
    """Append the states not already among the cases, numbered D01... (designed) or R01... (real)."""
    seen = {fingerprint(c["state"]) for c in cases}
    new = []
    for state in states:
        key = fingerprint(state)
        if key not in seen:
            seen.add(key)
            new.append(state)
    if limit is not None:
        new = spread_out(new, limit)
    count = sum(c["source"] == source for c in cases)
    cases += [{"id": f"{source[0].upper()}{count + i:02d}", "source": source, "state": s}
              for i, s in enumerate(new, 1)]
    return len(new)


def _trend(points):
    """"68 → 64 → 59": an hour ago, halfway, now."""
    if not points:
        return "-"
    picked = spread_out(points, 3)
    return " → ".join(f"{v:g}" for _, v in picked)


def sheet_row(case):
    state = case["state"]
    pots = state["pots"]
    several = len(pots) > 1

    def per_pot(text):
        return " ; ".join((f"[{p['pot']}] " if several else "") + text(p) for p in pots)

    def reading(field):
        def text(p):
            ranges = p["optimal_ranges"].get(field)
            return _trend(p["readings"].get(field)) + (f" (เหมาะ {ranges[0]:g}–{ranges[1]:g})" if ranges else "")
        return per_pot(text)

    other = {"เวลา": state["local_time"], "พืช": per_pot(lambda p: p["plant"]),
             "น้ำในถัง %": _trend(state["tank_water_level_pct"]),
             "ปั๊มทำงาน (วินาทีใน 1 ชม.)": str(state["pump_ran_seconds"]),
             "พัดลมทำงาน (% ของเวลา)": str(round(100 * state["fan_ran_share"]))}
    return {"case": case["id"], "source": case["source"],
            **{name: reading(field) if field else other[name] for name, field in COLUMNS}}


def read_sheet(path):
    """{case id: row} of labels.csv, {} when there is none."""
    if not path.exists():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if rows and not {"case", *QUESTIONS} <= set(rows[0]):
        raise ValueError(f"{path}: needs the columns case, {', '.join(QUESTIONS)}")
    return {r["case"].strip(): r for r in rows if (r.get("case") or "").strip()}


def write_sheet(path, cases, old):
    """One row per case, keeping what was already filled in."""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:  # the BOM makes Excel read the Thai
        writer = csv.DictWriter(f, HEADER)
        writer.writeheader()
        for case in cases:
            kept = old.get(case["id"], {})
            writer.writerow({**sheet_row(case), **{k: kept.get(k) or "" for k in (*QUESTIONS, "note")}})


def labels_of(rows):
    """({case id: {question: advice}} of the fully labelled rows, how many rows are not). A word that is neither a
    label nor blank is an error."""
    labels, unlabelled, bad = {}, 0, []
    for case_id, row in rows.items():
        given = {q: (row.get(q) or "").strip().lower() for q in QUESTIONS}
        bad += [f"{case_id} {q}: {w!r}" for q, w in given.items() if w and w not in WORDS]
        if all(w in WORDS for w in given.values()):
            labels[case_id] = {q: WORDS[w] for q, w in given.items()}
        else:
            unlabelled += 1
    if bad:
        raise ValueError(f"use less, same or more in labels.csv, not: {'; '.join(bad)}")
    return labels, unlabelled


def load_cases(folder):
    path = folder / "cases.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def load_results(folder):
    path = folder / "results.jsonl"
    if not path.exists():
        return []
    results = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            results.append(json.loads(line))
        except ValueError:  # cut off by an interrupted run
            continue
    return results


def answered(results, model):
    """{(state fingerprint, round): result} of the successful calls to this model."""
    return {(r["state"], r["round"]): r for r in results if r.get("model") == model and "answers" in r}


# --- Asking ------------------------------------------------------------------------------------------------------------

def run(folder, ask, model, rounds=1, pause=2.0, say=print, sleep=time.sleep, clock=time.monotonic):
    """Ask about every labelled case what is still missing, `rounds` times. Returns False when it gave up."""
    cases = load_cases(folder)
    labels, unlabelled = labels_of(read_sheet(folder / "labels.csv"))
    done = answered(load_results(folder), model)
    todo = [(c, r) for r in range(1, rounds + 1) for c in cases
            if c["id"] in labels and (fingerprint(c["state"]), r) not in done]
    say(f"{len(labels)} labelled cases ({unlabelled} rows not labelled); {len(todo)} calls to make")
    failed_in_a_row = 0
    with open(folder / "results.jsonl", "a", encoding="utf-8") as out:
        for i, (case, round_no) in enumerate(todo, 1):
            record = {"case": case["id"], "state": fingerprint(case["state"]), "round": round_no, "model": model}
            for attempt in range(1, ATTEMPTS + 1):
                began = clock()
                try:
                    answers = ask(case["state"])
                except Exception as e:
                    say(f"  {case['id']} round {round_no}, attempt {attempt}: {str(e)[:200]}")
                    outcome = {"error": str(e)[:500]}
                else:
                    outcome = {"answers": answers}
                outcome.update(latency_ms=round(1000 * (clock() - began)),
                               ts=datetime.now(timezone.utc).isoformat(timespec="seconds"))
                out.write(json.dumps({**record, **outcome}, ensure_ascii=False) + "\n")
                out.flush()
                if "answers" in outcome:
                    failed_in_a_row = 0
                    say(f"  {i}/{len(todo)} {case['id']} round {round_no}: {outcome['latency_ms']} ms")
                    break
                if attempt < ATTEMPTS:
                    sleep(RETRY_WAIT_S)
            else:
                failed_in_a_row += 1
                if failed_in_a_row >= GIVE_UP_AFTER:
                    say(f"stopping: {GIVE_UP_AFTER} cases in a row failed; run again once it is fixed")
                    return False
            if i < len(todo):
                sleep(pause)
    return True


# --- Results -----------------------------------------------------------------------------------------------------------

def wilson(right, n, z=1.96):
    """95 % confidence interval of a proportion, in percent."""
    p = right / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    scale = 1 + z * z / n
    return 100 * (centre - half) / scale, 100 * (centre + half) / scale


def share(right, n):
    return f"{100 * right / n:5.1f} %  ({right}/{n})" if n else "    -    (0/0)"


def evaluate(cases, labels, results, model, min_confidence):
    """Numbers per question, and the latencies of the calls; only cases that are labelled and answered count. The
    headline numbers use each case's first answer."""
    done = answered(results, model)
    rounds = sorted({r for _, r in done})
    rows = []  # (case, {round: answers})
    for case in cases:
        key = fingerprint(case["state"])
        mine = {r: done[key, r]["answers"] for r in rounds if (key, r) in done}
        if case["id"] in labels and mine:
            rows.append((case, mine))
    questions = {}
    for q in QUESTIONS:
        first = [(case, labels[case["id"]][q], mine[min(mine)][q]) for case, mine in rows]
        applied = [a["choice"] if a["confidence"] >= min_confidence else "same" for _, _, a in first]
        by_round = []
        for r in rounds:
            asked = [(labels[c["id"]][q], mine[r][q]["choice"]) for c, mine in rows if r in mine]
            if asked and len(asked) == len(rows):  # a round that did not get to every case is not comparable
                by_round.append(100 * sum(a == b for a, b in asked) / len(asked))
        repeated = [mine for _, mine in rows if len(mine) > 1]
        sure = [(label, a) for _, label, a in first if a["confidence"] >= min_confidence]
        right = [a["confidence"] for _, label, a in first if a["choice"] == label]
        wrong = [a["confidence"] for _, label, a in first if a["choice"] != label]
        sources = {}
        for case, label, a in first:
            count = sources.setdefault(case["source"], [0, 0])
            count[0] += a["choice"] == label
            count[1] += 1
        questions[q] = {
            "n": len(first),
            "right": len(right),
            "right_applied": sum(choice == label for choice, (_, label, _) in zip(applied, first)),
            "right_baseline": sum(label == "same" for _, label, _ in first),
            "opposite": sum({choice, label} == {"less", "more"} for choice, (_, label, _) in zip(applied, first)),
            "sure": len(sure),
            "right_sure": sum(a["choice"] == label for label, a in sure),
            "confidence_right": statistics.mean(right) if right else None,
            "confidence_wrong": statistics.mean(wrong) if wrong else None,
            "sources": sources,
            "by_round": by_round,
            "repeated": len(repeated),
            "stable": sum(len({a[q]["choice"] for a in mine.values()}) == 1 for mine in repeated),
            "confusion": {t: {p: sum(label == t and a["choice"] == p for _, label, a in first) for p in ADVICE}
                          for t in ADVICE},
            "mismatches": [(case["id"], label, a["choice"], a["confidence"]) for case, label, a in first
                           if a["choice"] != label],
        }
    ids = {fingerprint(c["state"]) for c, _ in rows}
    calls = [r for r in results if r.get("model") == model and r.get("state") in ids]
    return {"cases": len(rows), "labelled": len(labels), "rounds": len(rounds), "questions": questions,
            "latency_ms": [r["latency_ms"] for r in calls if "answers" in r],
            "failed_calls": sum("error" in r for r in calls),
            "from": min((r["ts"] for r in calls), default=None), "to": max((r["ts"] for r in calls), default=None)}


def report(e, model, min_confidence):
    if not e["cases"]:
        return f"Nothing to report: no labelled case has an answer from {model} yet."
    out = [f"AI advice against the labels: {model}, {e['cases']} of {e['labelled']} labelled cases answered, "
           f"{e['rounds']} round(s), calls {e['from']} to {e['to']}"]
    for name, q in e["questions"].items():
        low, high = wilson(q["right"], q["n"])
        out += ["", name,
                f"  accuracy, the model's choice            {share(q['right'], q['n'])}  95 % interval {low:.0f}-{high:.0f} %",
                f"  accuracy as applied (sure >= {min_confidence:g})      {share(q['right_applied'], q['n'])}",
                f"  without AI (always 'same')              {share(q['right_baseline'], q['n'])}",
                f"  opposite advice applied (less <> more)  {q['opposite']}",
                f"  answers sure enough to be used          {share(q['sure'], q['n'])}",
                f"    accuracy among them                   {share(q['right_sure'], q['sure'])}"]
        if q["confidence_right"] is not None and q["confidence_wrong"] is not None:
            out.append(f"  mean confidence when right / wrong      {q['confidence_right']:.2f} / {q['confidence_wrong']:.2f}")
        if len(q["sources"]) > 1:
            out += [f"  {source + ' cases':40}{share(*count)}" for source, count in sorted(q["sources"].items())]
        if len(q["by_round"]) > 1:
            out.append(f"  accuracy per round                      mean {statistics.mean(q['by_round']):.1f}, "
                       f"min {min(q['by_round']):.1f}, max {max(q['by_round']):.1f} % (n={len(q['by_round'])})")
        if q["repeated"]:
            out.append(f"  same choice in every round              {share(q['stable'], q['repeated'])}")
        out.append("  rows: your label, columns: the model's choice")
        out.append("          " + "".join(f"{p:>6}" for p in ADVICE))
        out += [f"    {t:6}" + "".join(f"{q['confusion'][t][p]:6}" for p in ADVICE) for t in ADVICE]
        if q["mismatches"]:
            out.append("  differs (case: label / model, confidence)")
            out += [f"    {c}: {label} / {choice} {confidence:.2f}" for c, label, choice, confidence in q["mismatches"]]
    ms = e["latency_ms"]
    out += ["", f"response time  mean {statistics.mean(ms):.0f}, median {statistics.median(ms):.0f}, min {min(ms)}, "
                f"max {max(ms)} ms (n={len(ms)}); failed calls {e['failed_calls']}"]
    return "\n".join(out)


# --- Command line ------------------------------------------------------------------------------------------------------

def make_cases(args, folder):
    cases = load_cases(folder)
    old = read_sheet(folder / "labels.csv")
    if args.log:
        with open(args.log, encoding="utf-8", errors="replace") as f:
            added = add_cases(cases, logged_states(f), "real", args.real)
    else:
        added = add_cases(cases, designed_states(args.designed), "designed")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    write_sheet(folder / "labels.csv", cases, old)
    print(f"{added} cases added, {len(cases)} in all. Label them in {folder / 'labels.csv'}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="folder of the evaluation (default %(default)s)")
    asking = argparse.ArgumentParser(add_help=False)
    asking.add_argument("--model", default=ai.DEFAULTS["model"])
    asking.add_argument("--min-confidence", type=float, default=ai.DEFAULTS["min_confidence"],
                        help="a less sure answer is applied as 'same' (default %(default)s, as in the gateway)")
    commands = parser.add_subparsers(dest="command", required=True)
    cases = commands.add_parser("cases", parents=[shared], help="write cases and the sheet to label them")
    cases.add_argument("--designed", type=int, default=DESIGNED, help="designed cases (default %(default)s)")
    cases.add_argument("--log", help="add real cases from a decision log instead")
    cases.add_argument("--real", type=int, default=20, help="at most this many from the log (default %(default)s)")
    runner = commands.add_parser("run", parents=[shared, asking], help="ask the model about the labelled cases")
    runner.add_argument("--rounds", type=int, default=1, help="ask each case this many times (default %(default)s)")
    runner.add_argument("--pause", type=float, default=2.0, help="seconds between calls (default %(default)s)")
    commands.add_parser("report", parents=[shared, asking], help="print the results")
    args = parser.parse_args(argv)
    folder = args.dir
    try:
        if args.command == "cases":
            make_cases(args, folder)
            return 0
        if not load_cases(folder):
            sys.exit(f"no cases in {folder}: run `python ai_eval.py cases` first")
        complete = True
        if args.command == "run":
            key = os.environ.get("GEMINI_API_KEY")
            if not key:
                sys.exit("set GEMINI_API_KEY first")
            ask = ai.gemini(args.model, key, ai.DEFAULTS["timeout_s"])
            complete = run(folder, ask, args.model, args.rounds, args.pause)
        labels, _ = labels_of(read_sheet(folder / "labels.csv"))
    except ValueError as e:
        sys.exit(str(e))
    result = evaluate(load_cases(folder), labels, load_results(folder), args.model, args.min_confidence)
    text = report(result, args.model, args.min_confidence)
    print("\n" + text)
    if result["cases"]:
        (folder / "report.txt").write_text(text + "\n", encoding="utf-8")
    return 0 if complete and result["cases"] else 1


if __name__ == "__main__":
    sys.exit(main())
