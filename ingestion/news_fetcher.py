"""Fetch financial news from RSS feeds and save to raw/news/YYYY-MM-DD/."""

import hashlib
import re
from datetime import date
from pathlib import Path

import feedparser
import yaml
from rich.console import Console

console = Console()
ROOT = Path(__file__).parent.parent
RAW_NEWS = ROOT / "raw" / "news"


def _load_config() -> tuple[list[str], dict[str, list[str]]]:
    with open(ROOT / "config" / "config.yaml") as f:
        cfg = yaml.safe_load(f)
    return cfg["watchlist"], cfg.get("news_aliases", {})


def load_sources() -> list[dict]:
    with open(ROOT / "config" / "sources.yaml") as f:
        return yaml.safe_load(f)["rss_feeds"]


def _build_keywords(watchlist: list[str], aliases: dict[str, list[str]]) -> list[str]:
    """Flatten watchlist + aliases into a single list of match strings."""
    keywords: list[str] = []
    for ticker in watchlist:
        # Only add raw ticker if it looks like a normal ticker (not ^GSPC style)
        if not ticker.startswith("^"):
            keywords.append(ticker.upper())
        keywords.extend(kw.upper() for kw in aliases.get(ticker, []))
    return keywords


def _slug(url: str) -> str:
    return hashlib.md5(url.encode()).hexdigest()[:12]


def _article_matches(title: str, summary: str, keywords: list[str]) -> bool:
    text = f"{title} {summary}".upper()
    return any(kw in text for kw in keywords)


def _entry_to_markdown(entry: dict, source_name: str) -> str:
    title = entry.get("title", "Untitled")
    link = entry.get("link", "")
    published = entry.get("published", "")
    summary = re.sub(r"<[^>]+>", "", entry.get("summary", "")).strip()
    return (
        f"# {title}\n\n"
        f"**Source**: {source_name}  \n"
        f"**Published**: {published}  \n"
        f"**URL**: {link}\n\n"
        f"## Summary\n\n{summary}\n"
    )


def fetch(dry_run: bool = False) -> list[Path]:
    sources = load_sources()
    watchlist, aliases = _load_config()
    keywords = _build_keywords(watchlist, aliases)

    today = date.today().isoformat()
    out_dir = RAW_NEWS / today
    saved: list[Path] = []
    seen_slugs: set[str] = {p.stem for p in out_dir.glob("*.md")} if out_dir.exists() else set()

    for source in sources:
        try:
            feed = feedparser.parse(source["url"])
        except Exception as e:
            console.print(f"[yellow]RSS parse error {source['name']}: {e}[/yellow]")
            continue

        for entry in feed.entries:
            title = entry.get("title", "")
            summary = entry.get("summary", "")
            link = entry.get("link", "")

            if not _article_matches(title, summary, keywords):
                continue

            slug = _slug(link)
            if slug in seen_slugs:
                continue
            seen_slugs.add(slug)

            content = _entry_to_markdown(entry, source["name"])
            filepath = out_dir / f"{slug}.md"

            if not dry_run:
                out_dir.mkdir(parents=True, exist_ok=True)
                filepath.write_text(content, encoding="utf-8")

            saved.append(filepath)

    return saved
