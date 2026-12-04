#!/usr/bin/env python3
"""Usage: statusline-week-proj.py PCT RESETS_AT -> projected week-end %.

Adds what past weeks typically burned from this point to reset, converted to %
via this week's %-per-token. Prints nothing without history.
Hourly token buckets come from local transcripts, rebuilt in the background.
ponytail: this machine only, rough price weights; log real % samples if still off.
"""
import json, os, statistics, subprocess, sys, time
from datetime import datetime
from pathlib import Path

HOME = Path.home() / ".claude"
CACHE = HOME / "week-usage-hours.json"
WEEK = 604800

def rebuild():
    hours, seen = {}, set()
    for f in (HOME / "projects").rglob("*.jsonl"):
        for line in f.open(errors="ignore"):
            if '"usage"' not in line:
                continue
            try:
                d = json.loads(line)
                m = d["message"]
                u = m["usage"]
                ts = datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
                key = m["id"]
            except (ValueError, KeyError, TypeError):
                continue  # partial or non-assistant line
            if key in seen:
                continue
            seen.add(key)
            name = m.get("model", "")
            price = next((v for k, v in (("fable", 10), ("opus", 5), ("sonnet", 3), ("haiku", 1)) if k in name), 3)
            h = str(int(ts // 3600))
            hours[h] = hours.get(h, 0) + price * (
                u.get("input_tokens", 0) + 1.25 * u.get("cache_creation_input_tokens", 0)
                + 0.1 * u.get("cache_read_input_tokens", 0) + 5 * u.get("output_tokens", 0))
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(hours))
    tmp.replace(CACHE)

def project(hours, pct, resets, now):
    def total(a, b):
        return sum(v for h, v in hours.items() if a <= int(h) * 3600 < b)
    start = resets - WEEK
    cur = total(start, now)
    first = min((int(h) * 3600 for h in hours), default=now)
    # only weeks fully covered by history, with any usage
    rest = [total(now - k * WEEK, resets - k * WEEK) for k in range(1, 7)
            if start - k * WEEK >= first and total(start - k * WEEK, resets - k * WEEK) > 0]
    if cur <= 0 or not rest:
        return None
    return pct + pct / cur * statistics.median(rest)

def main():
    if sys.argv[1] == "--rebuild":
        return rebuild()
    age = time.time() - CACHE.stat().st_mtime if CACHE.exists() else 1e9
    lock = CACHE.with_suffix(".lock")
    if age > 3600 and (not lock.exists() or time.time() - lock.stat().st_mtime > 600):
        lock.touch()
        subprocess.Popen([sys.executable, __file__, "--rebuild"], start_new_session=True, preexec_fn=lambda: os.nice(19),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if CACHE.exists():
        v = project(json.loads(CACHE.read_text()), float(sys.argv[1]), float(sys.argv[2]), time.time())
        if v is not None:
            print(round(v))

def demo():
    r = 10 * WEEK
    now = r - WEEK / 2
    h = {str(int(t // 3600)): v for t, v in [(r - 2 * WEEK, 10), (r - 1.25 * WEEK, 30), (r - 0.75 * WEEK, 10)]}
    assert project(h, 20, r, now) == 20 + 20 / 10 * 30
    assert project({}, 20, r, now) is None

if __name__ == "__main__":
    demo() if sys.argv[1] == "--test" else main()
