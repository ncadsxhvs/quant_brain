"""Investment agent: queries the wiki and answers investment questions via Claude API."""

import os
import re
from datetime import datetime
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from rich.console import Console
from rich.markdown import Markdown

load_dotenv()
console = Console()
ROOT = Path(__file__).parent.parent
WIKI = ROOT / "wiki"
PROMPTS = Path(__file__).parent / "prompts"


def _load_system_prompt() -> str:
    claude_md = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    agent_md = (PROMPTS / "agent_system.md").read_text(encoding="utf-8")
    return f"{agent_md}\n\n---\n\n## Wiki Schema Reference (CLAUDE.md)\n\n{claude_md}"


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
    if not str(p.resolve()).startswith(str(WIKI.resolve())):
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
    if not entry.startswith("## ["):
        entry = f"## [{now}] {entry}"
    log.write_text(current + "\n" + entry + "\n", encoding="utf-8")
    return "Log entry appended."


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


TOOLS = [
    {
        "name": "read_file",
        "description": "Read a file. Use relative paths from project root (e.g. 'wiki/index.md', 'wiki/entities/AAPL.md').",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Write a new wiki page to persist an analysis. Only wiki/ paths permitted. Use when user asks to file back the answer.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "list_files",
        "description": "List files in a directory to discover what's in the wiki.",
        "input_schema": {
            "type": "object",
            "properties": {"directory": {"type": "string"}},
            "required": ["directory"],
        },
    },
    {
        "name": "append_log",
        "description": "Log this query to wiki/log.md. Format: 'query | TICKER or TOPIC | One-line question description'",
        "input_schema": {
            "type": "object",
            "properties": {"entry": {"type": "string"}},
            "required": ["entry"],
        },
    },
]


class InvestmentAgent:
    def __init__(self):
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY not set. Add it to .env")
        self.client = anthropic.Anthropic(api_key=api_key)
        self.system_prompt = _load_system_prompt()
        self.messages: list[dict] = []
        self._wiki_index = _read_file("wiki/index.md")

    def ask(self, question: str, file_back: bool = False) -> str:
        user_content = [
            {
                "type": "text",
                "text": f"## Current wiki/index.md\n\n{self._wiki_index}",
                "cache_control": {"type": "ephemeral"},
            },
            {"type": "text", "text": question},
        ]
        if file_back:
            user_content.append({
                "type": "text",
                "text": "\n\nAfter answering, please file your analysis back to an appropriate wiki page.",
            })

        self.messages.append({"role": "user", "content": user_content})

        final_text = ""
        while True:
            response = self.client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=8096,
                system=[
                    {
                        "type": "text",
                        "text": self.system_prompt,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                tools=TOOLS,
                messages=self.messages,
            )

            self.messages.append({"role": "assistant", "content": response.content})

            # Collect text from this response
            for block in response.content:
                if hasattr(block, "text"):
                    final_text += block.text

            if response.stop_reason == "end_turn":
                break

            if response.stop_reason == "tool_use":
                tool_results = []
                for block in response.content:
                    if block.type == "tool_use":
                        result = _dispatch_tool(block.name, block.input)
                        console.print(
                            f"  [dim]{block.name}({next(iter(block.input.values()), '')}...)[/dim]"
                        )
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result,
                        })
                self.messages.append({"role": "user", "content": tool_results})
            else:
                break

        # Refresh wiki index in case agent updated it
        self._wiki_index = _read_file("wiki/index.md")
        return final_text
