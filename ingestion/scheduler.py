"""APScheduler configuration for automated daily ingestion."""

import logging
import subprocess
import sys
from pathlib import Path

import yaml
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from rich.console import Console

console = Console()
ROOT = Path(__file__).parent.parent


def load_schedule_config() -> dict:
    with open(ROOT / "config" / "config.yaml") as f:
        return yaml.safe_load(f)["schedule"]


def run_daily_ingest():
    console.print("[bold green]Scheduler: starting daily ingest[/bold green]")
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "daily_ingest.py")],
        cwd=str(ROOT),
        capture_output=False,
    )
    if result.returncode != 0:
        console.print(f"[red]daily_ingest.py exited with code {result.returncode}[/red]")


def run_weekly_lint():
    """Ask Claude to health-check the wiki — runs as a query via the agent."""
    console.print("[bold blue]Scheduler: starting weekly wiki lint[/bold blue]")
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "ask.py"),
            "Please lint the wiki: check for orphan pages, stale entity pages (not updated in >30 days), "
            "missing concept pages, contradictions, and data gaps. Suggest 3-5 new sources or topics to investigate.",
            "--file-back",
        ],
        cwd=str(ROOT),
        capture_output=False,
    )
    if result.returncode != 0:
        console.print(f"[red]lint query exited with code {result.returncode}[/red]")


def build_scheduler() -> BlockingScheduler:
    cfg = load_schedule_config()
    time_str = cfg.get("daily_time", "07:00")
    hour, minute = map(int, time_str.split(":"))
    timezone = cfg.get("timezone", "America/New_York")
    weekdays_only = cfg.get("weekdays_only", True)

    scheduler = BlockingScheduler(timezone=timezone)

    # Daily ingest — weekdays only (Mon-Fri) or every day
    day_of_week = "mon-fri" if weekdays_only else "*"
    scheduler.add_job(
        run_daily_ingest,
        CronTrigger(day_of_week=day_of_week, hour=hour, minute=minute, timezone=timezone),
        id="daily_ingest",
        name="Daily data ingestion",
        misfire_grace_time=1800,  # 30 min grace window
    )

    # Weekly lint — Sunday at 18:00
    scheduler.add_job(
        run_weekly_lint,
        CronTrigger(day_of_week="sun", hour=18, minute=0, timezone=timezone),
        id="weekly_lint",
        name="Weekly wiki lint",
        misfire_grace_time=3600,
    )

    return scheduler
