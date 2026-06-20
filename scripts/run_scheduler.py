"""Start the APScheduler daemon for automated daily ingestion.

Usage:
  python scripts/run_scheduler.py

To run in background (macOS):
  nohup python scripts/run_scheduler.py > logs/scheduler.log 2>&1 &
"""

import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from rich.console import Console
from rich.rule import Rule

from ingestion.scheduler import build_scheduler

console = Console()


def main():
    console.print(Rule("[bold green]quant_brain scheduler starting[/bold green]"))

    scheduler = build_scheduler()

    jobs = scheduler.get_jobs()
    for job in jobs:
        console.print(f"  [cyan]{job.name}[/cyan] — next run: {job.next_run_time}")

    console.print("\n[dim]Scheduler running. Ctrl+C to stop.[/dim]")

    try:
        scheduler.start()
    except KeyboardInterrupt:
        console.print("\n[yellow]Scheduler stopped.[/yellow]")
        scheduler.shutdown()


if __name__ == "__main__":
    main()
