"""Wiki maintenance agent: reads raw/ files and updates wiki/ via Claude API."""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

import anthropic
import yaml
from dotenv import load_dotenv
from rich.console import Console

load_dotenv()
console = Console()
ROOT = Path(__file__).parent.parent
WIKI = ROOT / "wiki"
PROMPTS = Path(__file__).parent / "prompts"


def _load_system_prompt() -> str:
    claude_md = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    ingest_md = (PROMPTS / "ingest_system.md").read_text(encoding="utf-8")
    return f"{ingest_md}\n\n---\n\n## Wiki Schema (CLAUDE.md)\n\n{claude_md}"


def _read_wiki_index() -> str:
    idx = WIKI / "index.md"
    return idx.read_text(encoding="utf-8") if idx.exists() else "# Wiki Index\n\n(empty)"


def _read_file(path: str) -> str:
    p = ROOT / path
    if not p.exists():
        return f"[File not found: {path}]"
    try:
        return p.read_text(encoding="utf-8")
    except Exception as e:
        return f"[Error reading {path}: {e}]"


def _write_file(path: str, content: str) -> str:
    p = ROOT / path
    if not str(p).startswith(str(WIKI)):
        return f"[Rejected: can only write to wiki/ — got {path}]"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"Written: {path}"


def _list_files(directory: str) -> str:
    p = ROOT / directory
    if not p.exists():
        return f"[Directory not found: {directory}]"
    files = sorted(str(f.relative_to(ROOT)) for f in p.rglob("*") if f.is_file())
    return "\n".join(files) if files else "(empty)"


def _append_log(entry: str) -> str:
    log = WIKI / "log.md"
    current = log.read_text(encoding="utf-8") if log.exists() else "# Wiki Log\n\n"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    # Allow agent to pass the description; prepend timestamp if not already formatted
    if not entry.startswith("## ["):
        entry = f"## [{now}] {entry}"
    log.write_text(current + "\n" + entry + "\n", encoding="utf-8")
    return "Log entry appended."


TOOLS = [
    {
        "name": "read_file",
        "description": "Read a file from the project. Use relative paths from project root (e.g. 'wiki/index.md', 'raw/news/2026-06-18/abc123.md').",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Relative path from project root"}},
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Write or overwrite a file. Only wiki/ paths are permitted.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative path in wiki/ (e.g. 'wiki/entities/AAPL.md')"},
                "content": {"type": "string", "description": "Full file content to write"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "list_files",
        "description": "List all files in a directory (recursive). Use to discover what's in wiki/ or raw/.",
        "input_schema": {
            "type": "object",
            "properties": {"directory": {"type": "string", "description": "Relative path to directory"}},
            "required": ["directory"],
        },
    },
    {
        "name": "append_log",
        "description": "Append one log entry to wiki/log.md. Format: 'TYPE | TICKER or TOPIC | Brief description'",
        "input_schema": {
            "type": "object",
            "properties": {"entry": {"type": "string", "description": "Log entry text"}},
            "required": ["entry"],
        },
    },
]


def _dispatch_tool(name: str, inputs: dict) -> str:
    if name == "read_file":
        return _read_file(inputs["path"])
    if name == "write_file":
        return _write_file(inputs["path"], inputs["content"])
    if name == "list_files":
        return _list_files(inputs["directory"])
    if name == "append_log":
        return _append_log(inputs["entry"])
    return f"[Unknown tool: {name}]"


def _build_user_message(new_files: list[Path]) -> str:
    lines = [
        "Process the following new raw files into the wiki. "
        "Start by reading wiki/index.md, then handle each file in order.\n\n",
        "## New files to process\n",
    ]
    for f in new_files:
        lines.append(f"- `{f.relative_to(ROOT)}`")
    return "\n".join(lines)


def ingest(new_files: list[Path], batch_size: int = 10) -> None:
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        console.print("[red]ANTHROPIC_API_KEY not set. Add it to .env[/red]")
        return

    client = anthropic.Anthropic(api_key=api_key)
    system_prompt = _load_system_prompt()
    wiki_index = _read_wiki_index()

    # Process in batches to stay within context limits
    for i in range(0, len(new_files), batch_size):
        batch = new_files[i : i + batch_size]
        console.print(f"  Processing batch {i // batch_size + 1}: {len(batch)} files")

        messages = [
            {
                "role": "user",
                "content": [
                    # Cache the wiki index as a static prefix — large but rarely changes
                    {
                        "type": "text",
                        "text": f"## Current wiki/index.md\n\n{wiki_index}",
                        "cache_control": {"type": "ephemeral"},
                    },
                    {
                        "type": "text",
                        "text": _build_user_message(batch),
                    },
                ],
            }
        ]

        # Agentic loop: run until Claude stops using tools
        while True:
            response = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=8096,
                system=[
                    {
                        "type": "text",
                        "text": system_prompt,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                tools=TOOLS,
                messages=messages,
            )

            # Append assistant response to messages
            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "end_turn":
                break

            if response.stop_reason == "tool_use":
                tool_results = []
                for block in response.content:
                    if block.type == "tool_use":
                        result = _dispatch_tool(block.name, block.input)
                        console.print(f"    [dim]{block.name}({list(block.input.keys())[0] if block.input else ''})[/dim]")
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result,
                        })

                messages.append({"role": "user", "content": tool_results})
            else:
                # Unexpected stop reason
                break

        # Reload wiki index for next batch (agent may have updated it)
        wiki_index = _read_wiki_index()
        console.print(f"  [green]Batch {i // batch_size + 1} complete[/green]")
