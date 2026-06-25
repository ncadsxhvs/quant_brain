"""Daily event notifier: FOMC, triple-witching, NYSE holidays, watchlist earnings.

Writes wiki/alerts/YYYY-MM-DD.md (always) and emails a digest (only when events
present in next 7 days and SMTP_* env vars are set).

Usage:
  python scripts/notify_dates.py
  python scripts/notify_dates.py --window 14
  python scripts/notify_dates.py --dry-run
"""

import json
import os
import smtplib
import sys
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

import click
import yaml
from rich.console import Console
from rich.rule import Rule

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

console = Console()
CONFIG = ROOT / "config" / "config.yaml"
FOMC_FILE = ROOT / "config" / "fomc_dates.yaml"
RAW_CAL = ROOT / "raw" / "calendar"
ALERTS_DIR = ROOT / "wiki" / "alerts"


# ---------- Event sources ----------

def fomc_in_window(today: date, window_days: int) -> list[dict]:
    if not FOMC_FILE.exists():
        return []
    with open(FOMC_FILE) as f:
        cfg = yaml.safe_load(f) or {}
    horizon = today + timedelta(days=window_days)
    out = []
    for m in cfg.get("meetings", []):
        d_start = m["start"] if isinstance(m["start"], date) else date.fromisoformat(str(m["start"]))
        d_presser = m["presser"] if isinstance(m["presser"], date) else date.fromisoformat(str(m["presser"]))
        if today <= d_presser <= horizon or today <= d_start <= horizon:
            out.append({
                "start": d_start.isoformat(),
                "presser": d_presser.isoformat(),
                "sep": m.get("sep", False),
            })
    return out


def witching_in_window(today: date, window_days: int) -> list[dict]:
    """3rd Friday of Mar/Jun/Sep/Dec — index options + futures expiry."""
    horizon = today + timedelta(days=window_days)
    out = []
    for d in _date_range(today, horizon):
        if d.month in (3, 6, 9, 12) and d.weekday() == 4:  # Friday
            # 3rd Friday: day 15-21
            if 15 <= d.day <= 21:
                out.append({"date": d.isoformat(), "type": "triple-witching"})
    return out


def nyse_in_window(today: date, window_days: int) -> list[dict]:
    """NYSE holidays and early closes. Falls back gracefully if pandas_market_calendars missing."""
    try:
        import pandas_market_calendars as mcal
    except Exception as e:
        console.print(f"[yellow]pandas_market_calendars unavailable: {e}[/yellow]")
        return []

    import pandas as pd
    horizon = today + timedelta(days=window_days)
    nyse = mcal.get_calendar("NYSE")
    # Full holidays (closed)
    holidays = set()
    for h in nyse.holidays().holidays:
        ts = pd.Timestamp(h)
        h_date = ts.date()
        if today <= h_date <= horizon:
            holidays.add(h_date)

    # Early closes
    early = []
    sched = nyse.schedule(start_date=today.isoformat(), end_date=horizon.isoformat())
    for ts, row in sched.iterrows():
        d = ts.date() if hasattr(ts, "date") else ts
        close_local = row["market_close"].tz_convert("America/New_York")
        if (close_local.hour, close_local.minute) < (16, 0):
            early.append({"date": d.isoformat(), "close_et": close_local.strftime("%H:%M ET")})

    out = [{"date": d.isoformat(), "type": "holiday"} for d in sorted(holidays)]
    out.extend({"date": e["date"], "type": "early-close", "close_et": e["close_et"]} for e in early)
    return out


def earnings_in_window(today: date, window_days: int) -> list[dict]:
    """Read most recent raw/calendar/*_earnings.json, filter to next N days."""
    if not RAW_CAL.exists():
        return []
    files = sorted(RAW_CAL.glob("*_earnings.json"))
    if not files:
        return []
    latest = files[-1]
    try:
        events = json.loads(latest.read_text())
    except Exception:
        return []
    horizon = today + timedelta(days=window_days)
    out = []
    for e in events:
        d_str = e.get("earnings_date")
        if not d_str:
            continue
        try:
            d = date.fromisoformat(d_str)
        except Exception:
            continue
        if today <= d <= horizon:
            out.append({
                "ticker": e.get("ticker"),
                "date": d.isoformat(),
                "eps_estimate": e.get("eps_estimate"),
            })
    return sorted(out, key=lambda x: x["date"])


# ---------- Rendering ----------

def render_markdown(today: date, fomc, witching, nyse, earnings, total) -> str:
    def section(title: str, rows: list[str]) -> str:
        body = "\n".join(rows) if rows else "- (none)"
        return f"### {title}\n\n{body}\n"

    f_lines = [
        f"- {m['start']} → **{m['presser']}** — decision + press conf{' + SEP' if m['sep'] else ''}"
        for m in fomc
    ]
    w_lines = [f"- {w['date']} ({_dow(w['date'])}) — triple-witching" for w in witching]
    def _nyse_label(n: dict) -> str:
        if n["type"] == "holiday":
            return "holiday (closed)"
        return f"early close {n.get('close_et', '')}"

    n_lines = [
        f"- {n['date']} ({_dow(n['date'])}) — {_nyse_label(n)}"
        for n in nyse
    ]
    e_lines = [
        f"- {e['date']} ({_dow(e['date'])}) — **{e['ticker']}**"
        + (f" — EPS est {e['eps_estimate']}" if e.get("eps_estimate") is not None else "")
        for e in earnings
    ]

    return (
        f"---\n"
        f"date: {today.isoformat()}\n"
        f"events: {total}\n"
        f"---\n\n"
        f"# Alerts — {today.isoformat()} ({_dow(today.isoformat())})\n\n"
        f"## Watchlist earnings (next 7 days)\n\n{(chr(10).join(e_lines) if e_lines else '- (none)')}\n\n"
        f"## Upcoming events\n\n"
        f"{section('FOMC meetings', f_lines)}\n"
        f"{section('Triple witching', w_lines)}\n"
        f"{section('NYSE holiday / early close', n_lines)}"
    )


def render_email_subject(today: date, total: int) -> str:
    return f"[quant_brain] {today.isoformat()} — {total} upcoming event(s)"


def render_email_body(md: str) -> str:
    return md  # plain markdown — Gmail renders it readably


# ---------- Email ----------

def send_email(subject: str, body: str) -> bool:
    host = os.environ.get("SMTP_HOST")
    port = os.environ.get("SMTP_PORT")
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASS")
    to = os.environ.get("SMTP_TO")

    if not all([host, port, user, password, to]):
        console.print("[yellow]email skipped (SMTP_* env vars not set)[/yellow]")
        return False

    msg = EmailMessage()
    msg["From"] = user
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        with smtplib.SMTP(host, int(port), timeout=30) as s:
            s.starttls()
            s.login(user, password)
            s.send_message(msg)
        console.print(f"  [green]email sent[/green] → {to}")
        return True
    except Exception as e:
        console.print(f"[red]email failed: {e}[/red]")
        return False


# ---------- Helpers ----------

def _date_range(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def _dow(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%a")


def _fomc_freshness_warning(today: date) -> str | None:
    if not FOMC_FILE.exists():
        return "config/fomc_dates.yaml missing — calendar will not surface FOMC meetings"
    try:
        with open(FOMC_FILE) as f:
            cfg = yaml.safe_load(f) or {}
        last = max(date.fromisoformat(str(m["presser"])) for m in cfg.get("meetings", []))
    except Exception as e:
        return f"could not parse config/fomc_dates.yaml: {e}"
    if (last - today).days < 30:
        return f"FOMC seed runs out {last.isoformat()} — refresh from federalreserve.gov"
    return None


# ---------- Main ----------

@click.command()
@click.option("--window", default=14, type=int,
              help="Days to look ahead. FOMC uses full window; everything else clamped to 7.")
@click.option("--dry-run", is_flag=True, help="Do not write file or send email.")
def main(window: int, dry_run: bool):
    today = date.today()
    console.print(Rule(f"[bold green]notify_dates[/bold green] [cyan]{today.isoformat()}[/cyan]"))

    warn = _fomc_freshness_warning(today)
    if warn:
        console.print(f"  [yellow]WARN[/yellow] {warn}")

    # Earnings list is intentionally narrower (7d) — quarterly cadence makes longer windows noisy.
    fomc = fomc_in_window(today, window)
    witching = witching_in_window(today, window)
    nyse = nyse_in_window(today, window)
    earnings = earnings_in_window(today, min(window, 7))

    total = len(fomc) + len(witching) + len(nyse) + len(earnings)
    console.print(f"  FOMC: {len(fomc)}  witching: {len(witching)}  "
                  f"NYSE: {len(nyse)}  earnings: {len(earnings)}  → {total}")

    md = render_markdown(today, fomc, witching, nyse, earnings, total)

    if dry_run:
        console.print(Rule("rendered markdown"))
        console.print(md)
        return

    # Always write the file (audit trail)
    ALERTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = ALERTS_DIR / f"{today.isoformat()}.md"
    out_path.write_text(md, encoding="utf-8")
    console.print(f"  wrote {out_path}")

    # Email only when there's something to report
    if total > 0:
        subject = render_email_subject(today, total)
        send_email(subject, render_email_body(md))
    else:
        console.print("  [dim]no events in next 7d — email skipped[/dim]")


if __name__ == "__main__":
    main()
