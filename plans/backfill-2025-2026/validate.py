"""Read-only validator for the 2025-2026 market-data backfill.

Grades raw/backfill/*_prices_2025-01-01_2026-06-19.json against acceptance.md
hard thresholds A-J. Never writes into raw/. Prints a per-file table and a final
`VERDICT: PASS` or `VERDICT: FAIL` line.

Usage:
  .venv/bin/python plans/backfill-2025-2026/validate.py
"""

import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BACKFILL = ROOT / "raw" / "backfill"
START, END = "2025-01-01", "2026-06-19"
FIRST_BAR, LAST_BAR = "2025-01-02", "2026-06-18"

UNIVERSE = ["^GSPC", "MSFT", "AAPL", "NVDA", "AMZN", "GOOGL", "GOOG", "META",
            "BRK-B", "LLY", "TSLA", "AVGO", "JPM", "V", "UNH", "WMT", "XOM",
            "MA", "JNJ", "PG", "HD", "ORCL"]
EXACT_366 = {"^GSPC", "MSFT"}
DAY_KEYS = {"date", "open", "high", "low", "close", "volume"}
TOP_KEYS = {"ticker", "start", "end", "trading_days", "days"}


def safe(sym):
    return sym.lstrip("^")


def check_file(sym):
    """Return (ok: bool, issues: list[str], summary: dict)."""
    issues = []
    fp = BACKFILL / f"{safe(sym)}_prices_{START}_{END}.json"
    summary = {"symbol": sym, "days": 0, "first": "-", "last": "-", "maxgap": 0}

    if not fp.exists():
        return False, ["A: file missing"], summary
    if fp.stat().st_size == 0:
        return False, ["J: zero-byte file"], summary
    try:
        d = json.loads(fp.read_text())
    except Exception as e:
        return False, [f"J: JSON parse error: {e}"], summary

    # E: top-level schema
    if set(d.keys()) != TOP_KEYS:
        issues.append(f"E: top keys {sorted(d.keys())}")
    if d.get("start") != START or d.get("end") != END:
        issues.append(f"E: start/end = {d.get('start')}/{d.get('end')}")

    days = d.get("days", [])
    n = len(days)
    summary["days"] = n
    if not days:
        return False, issues + ["J: empty days[]"], summary
    summary["first"] = days[0].get("date")
    summary["last"] = days[-1].get("date")

    # B: trading-day count
    if d.get("trading_days") != n:
        issues.append(f"B: trading_days {d.get('trading_days')} != len {n}")
    if not (360 <= n <= 372):
        issues.append(f"B: {n} days out of [360,372]")
    if sym in EXACT_366 and n != 366:
        issues.append(f"B: {sym} must be exactly 366, got {n}")

    # C: date bounds
    if summary["first"] != FIRST_BAR:
        issues.append(f"C: first {summary['first']} != {FIRST_BAR}")
    if summary["last"] != LAST_BAR:
        issues.append(f"C: last {summary['last']} != {LAST_BAR}")

    # D/E/F: per-bar
    prev = None
    big_gaps = []
    for i, bar in enumerate(days):
        if set(bar.keys()) != DAY_KEYS:
            issues.append(f"E: bar {i} keys {sorted(bar.keys())}")
            break
        try:
            cur = date.fromisoformat(bar["date"])
        except Exception:
            issues.append(f"E: bar {i} bad date {bar.get('date')}")
            break
        if prev is not None:
            gap = (cur - prev).days
            if gap > summary["maxgap"]:
                summary["maxgap"] = gap
            if gap > 4:
                big_gaps.append((prev.isoformat(), cur.isoformat(), gap))
            if gap > 6:
                issues.append(f"D: gap {gap}d {prev}->{cur}")
        prev = cur
        o, h, l, c, v = (bar["open"], bar["high"], bar["low"],
                         bar["close"], bar["volume"])
        if any(x is None for x in (o, h, l, c)):
            issues.append(f"F: null OHLC at {bar['date']}")
            continue
        if not all(isinstance(x, (int, float)) for x in (o, h, l, c)):
            issues.append(f"E: non-numeric OHLC at {bar['date']}")
            continue
        if v is not None and not isinstance(v, int):
            issues.append(f"E: volume not int/null at {bar['date']}")
        tol = 1e-6
        if h + tol < l:
            issues.append(f"F: high<low at {bar['date']}")
        if not (l - tol <= o <= h + tol):
            issues.append(f"F: open out of range at {bar['date']}")
        if not (l - tol <= c <= h + tol):
            issues.append(f"F: close out of range at {bar['date']}")

    summary["biggaps"] = big_gaps
    return (len(issues) == 0), issues, summary


def main():
    print(f"Validating {len(UNIVERSE)} symbols in {BACKFILL}\n")
    header = f"{'symbol':<7} {'days':>5} {'first':<11} {'last':<11} {'maxgap':>6}  status"
    print(header)
    print("-" * len(header))

    all_ok = True
    all_issues = {}
    all_gaps = {}
    for sym in UNIVERSE:
        ok, issues, s = check_file(sym)
        status = "PASS" if ok else "FAIL"
        if not ok:
            all_ok = False
            all_issues[sym] = issues
        if s.get("biggaps"):
            all_gaps[sym] = s["biggaps"]
        print(f"{sym:<7} {s['days']:>5} {str(s['first']):<11} "
              f"{str(s['last']):<11} {s['maxgap']:>6}  {status}")

    if all_gaps:
        print("\nGaps >4 calendar days (allowed only across known holiday weeks):")
        for sym, gaps in all_gaps.items():
            for a, b, g in gaps:
                print(f"  {sym}: {a} -> {b} ({g}d)")

    if all_issues:
        print("\nIssues:")
        for sym, issues in all_issues.items():
            for iss in issues:
                print(f"  {sym}: {iss}")

    # Scope containment (H) is checked separately via `git status` by the runner.
    print()
    print("VERDICT: PASS" if all_ok else "VERDICT: FAIL")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
