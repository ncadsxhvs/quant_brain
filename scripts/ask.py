"""CLI entry point for the investment agent.

Usage:
  python scripts/ask.py "What is the NVDA investment thesis?"
  python scripts/ask.py --file-back "Compare AAPL vs MSFT on valuation"
  python scripts/ask.py --chat   # Multi-turn interactive session
"""

import sys
from pathlib import Path

import click
from rich.console import Console
from rich.markdown import Markdown
from rich.rule import Rule

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from agent.investment_agent import InvestmentAgent

console = Console()


def _print_answer(text: str):
    console.print()
    console.print(Markdown(text))
    console.print()


@click.command()
@click.argument("question", required=False)
@click.option("--file-back", is_flag=True, help="File the answer back to the wiki as a new page.")
@click.option("--chat", is_flag=True, help="Start an interactive multi-turn session.")
def main(question: str | None, file_back: bool, chat: bool):
    console.print(Rule("[bold blue]quant_brain investment agent[/bold blue]"))

    try:
        agent = InvestmentAgent()
    except RuntimeError as e:
        console.print(f"[red]{e}[/red]")
        sys.exit(1)

    if chat:
        console.print("[dim]Multi-turn session. Type 'exit' or 'quit' to end.[/dim]")
        console.print("[dim]Prefix your message with '!file' to file the answer back to wiki.[/dim]\n")
        while True:
            try:
                user_input = console.input("[bold cyan]You:[/bold cyan] ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if user_input.lower() in ("exit", "quit", "q"):
                break
            if not user_input:
                continue
            do_file = user_input.startswith("!file ")
            if do_file:
                user_input = user_input[6:].strip()
            answer = agent.ask(user_input, file_back=do_file)
            console.print(Rule("[dim]Agent[/dim]", style="dim"))
            _print_answer(answer)
        return

    if not question:
        console.print("[red]Provide a question or use --chat for interactive mode.[/red]")
        console.print("Example: python scripts/ask.py \"What is the NVDA investment thesis?\"")
        sys.exit(1)

    answer = agent.ask(question, file_back=file_back)
    _print_answer(answer)


if __name__ == "__main__":
    main()
