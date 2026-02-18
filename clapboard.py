#!/usr/bin/env python3
"""
╔═══════════════════════════════════╗
║   CLAPBOARD - Media CLI Dashboard ║
║   by Robin 🪶  (overnight build)  ║
╚═══════════════════════════════════╝

Terminal dashboard for the entire media pipeline:
- rdt-client download status
- Radarr / Sonarr library & queue
- Disk space
- Service health

Usage:
    python3 clapboard.py           # One-shot snapshot
    python3 clapboard.py --watch   # Live refresh every 5s
    python3 clapboard.py --json    # JSON output for scripting
    python3 clapboard.py --missing # Show missing movies/episodes
"""

import argparse
import json
import os
import sys
import time
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import requests
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.columns import Columns
from rich.progress import Progress, BarColumn, TextColumn
from rich.layout import Layout
from rich.text import Text
from rich.rule import Rule
from rich import box
from rich.live import Live
from rich.align import Align
from rich.padding import Padding

# ─── Configuration ────────────────────────────────────────────────────────────

CONFIG = {
    "rdt_url": "http://127.0.0.1:6500",
    "radarr_url": "http://127.0.0.1:7878/radarr",
    "radarr_key": "dc421cc522c8468695290fbc7a2ddf8c",
    "sonarr_url": "http://127.0.0.1:8989/sonarr",
    "sonarr_key": "b37e50d9433b4aaaa47f0a34830a22f2",
    "prowlarr_url": "http://127.0.0.1:9696",
    "prowlarr_key": "bb008ed6e4694f26ae3061c5849e48e0",
    "jellyfin_url": "http://127.0.0.1:8096",
    "media_path": "/Volumes/Media",
    "observer_url": "http://127.0.0.1:8765",
}

TIMEOUT = 5
console = Console()

# ─── API helpers ──────────────────────────────────────────────────────────────

def get(url: str, params: dict = None) -> Optional[dict | list]:
    try:
        r = requests.get(url, params=params, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception:
        return None


def post(url: str, json_data: dict = None, params: dict = None) -> Optional[dict]:
    try:
        r = requests.post(url, json=json_data, params=params, timeout=TIMEOUT)
        return r.json()
    except Exception:
        return None


def fmt_size(bytes_val: int) -> str:
    """Format bytes to human readable."""
    if bytes_val == 0:
        return "0 B"
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(bytes_val) < 1024:
            return f"{bytes_val:.1f} {unit}"
        bytes_val /= 1024
    return f"{bytes_val:.1f} PB"


def fmt_eta(seconds: int) -> str:
    """Format seconds to human readable ETA."""
    if seconds <= 0 or seconds > 86400 * 7:
        return "—"
    td = timedelta(seconds=seconds)
    if td.total_seconds() < 60:
        return f"{int(td.total_seconds())}s"
    elif td.total_seconds() < 3600:
        return f"{int(td.total_seconds() // 60)}m"
    else:
        h = int(td.total_seconds() // 3600)
        m = int((td.total_seconds() % 3600) // 60)
        return f"{h}h{m:02d}m"


def state_emoji(state: str) -> str:
    mapping = {
        "downloading": "⬇️",
        "uploading": "⬆️",
        "seeding": "🌱",
        "pausedDL": "⏸",
        "pausedUP": "✅",
        "stalledDL": "⚠️",
        "error": "❌",
        "checkingDL": "🔍",
        "metaDL": "🔎",
        "queuedDL": "🕐",
        "moving": "📦",
        "completed": "✅",
        "downloading_metadata": "🔎",
    }
    return mapping.get(state, "❓")


# ─── Data fetchers ────────────────────────────────────────────────────────────

def fetch_rdt():
    """Get all torrents from rdt-client."""
    data = get(f"{CONFIG['rdt_url']}/api/v2/torrents/info")
    if not data:
        return None
    return data


def fetch_radarr_movies():
    """Get all movies from Radarr."""
    return get(f"{CONFIG['radarr_url']}/api/v3/movie",
               params={"apikey": CONFIG["radarr_key"]})


def fetch_radarr_queue():
    """Get Radarr download queue."""
    data = get(f"{CONFIG['radarr_url']}/api/v3/queue",
               params={"apikey": CONFIG["radarr_key"], "pageSize": 50})
    return data


def fetch_sonarr_series():
    """Get all series from Sonarr."""
    return get(f"{CONFIG['sonarr_url']}/api/v3/series",
               params={"apikey": CONFIG["sonarr_key"]})


def fetch_sonarr_queue():
    """Get Sonarr download queue."""
    data = get(f"{CONFIG['sonarr_url']}/api/v3/queue",
               params={"apikey": CONFIG["sonarr_key"], "pageSize": 50})
    return data


def fetch_sonarr_wanted():
    """Get missing/wanted episodes with series names."""
    data = get(f"{CONFIG['sonarr_url']}/api/v3/wanted/missing",
               params={"apikey": CONFIG["sonarr_key"], "pageSize": 10,
                       "sortKey": "airDateUtc", "sortDirection": "descending",
                       "includeSeries": "true"})
    return data


def fetch_radarr_diskspace():
    """Get disk space from Radarr."""
    return get(f"{CONFIG['radarr_url']}/api/v3/diskspace",
               params={"apikey": CONFIG["radarr_key"]})


def fetch_observer():
    """Get pipeline observer status."""
    return get(f"{CONFIG['observer_url']}/api/status")


def check_service(name: str, url: str) -> bool:
    try:
        r = requests.get(url, timeout=3, allow_redirects=True)
        return r.status_code < 500
    except Exception:
        return False


def get_media_stats():
    """Get local media library stats."""
    media = Path(CONFIG["media_path"])
    stats = {}
    for folder in ["Movies", "TV", "anime"]:
        p = media / folder
        if p.exists():
            items = list(p.iterdir())
            stats[folder] = len([x for x in items if x.is_dir() or x.is_file()])
    return stats


def get_disk_info():
    """Get disk usage for media volume."""
    media = Path(CONFIG["media_path"])
    if media.exists():
        try:
            usage = shutil.disk_usage(media)
            return {
                "total": usage.total,
                "used": usage.used,
                "free": usage.free,
                "pct": (usage.used / usage.total) * 100 if usage.total > 0 else 0,
            }
        except Exception:
            pass
    return None


# ─── Dashboard renderers ──────────────────────────────────────────────────────

def render_header():
    now = datetime.now().strftime("%A %d %b %Y · %H:%M:%S")
    title = Text("🎬  CLAPBOARD", style="bold white")
    subtitle = Text(f"  {now}", style="dim")
    header = Text.assemble(title, "  ", subtitle)
    return Panel(Align.center(header), style="bold blue", padding=(0, 1))


def render_services():
    """Service health panel."""
    services = [
        ("rdt-client", f"{CONFIG['rdt_url']}/", "6500"),
        ("Radarr",     f"{CONFIG['radarr_url']}/", "7878"),
        ("Sonarr",     f"{CONFIG['sonarr_url']}/", "8989"),
        ("Prowlarr",   f"{CONFIG['prowlarr_url']}/", "9696"),
        ("Jellyfin",   f"{CONFIG['jellyfin_url']}/", "8096"),
        ("Observer",   f"{CONFIG['observer_url']}/", "8765"),
    ]

    parts = []
    for name, url, port in services:
        ok = check_service(name, url)
        dot = "[green]●[/green]" if ok else "[red]●[/red]"
        parts.append(f"{dot} {name}")

    return Panel(
        "  ".join(parts),
        title="[bold]Services[/bold]",
        border_style="dim",
        padding=(0, 1),
    )


def render_disk(disk):
    """Disk space panel."""
    if not disk:
        return Panel("[red]Media drive unavailable[/red]", title="[bold]Disk[/bold]")

    pct = disk["pct"]
    color = "green" if pct < 70 else "yellow" if pct < 85 else "red"

    bar_width = 30
    filled = int(bar_width * pct / 100)

    from rich.text import Text as RichText
    text = RichText()
    text.append("█" * filled, style=color)
    text.append("░" * (bar_width - filled), style="dim")
    text.append(f"  {pct:.1f}% used  ", style="bold")
    text.append(f"{fmt_size(disk['free'])} free", style="dim")
    text.append(f" / {fmt_size(disk['total'])} total", style="dim")
    return Panel(text, title="[bold]💾 Media Drive[/bold]", border_style="dim", padding=(0, 1))


def render_library(media_stats, movies, series):
    """Library overview panel."""
    table = Table(box=box.SIMPLE, show_header=False, padding=(0, 2))
    table.add_column("Icon", style="bold", width=3)
    table.add_column("Label", style="bold white")
    table.add_column("Count", justify="right", style="cyan")
    table.add_column("Detail", style="dim")

    # Movies
    movie_count = len(movies) if movies else 0
    movies_with_file = len([m for m in (movies or []) if m.get("hasFile")]) if movies else 0
    missing_movies = movie_count - movies_with_file
    table.add_row("🎬", "Movies",
                  str(movie_count),
                  f"{movies_with_file} downloaded · {missing_movies} missing")

    # TV
    series_count = len(series) if series else 0
    monitored = len([s for s in (series or []) if s.get("monitored")]) if series else 0
    table.add_row("📺", "TV Series",
                  str(series_count),
                  f"{monitored} monitored")

    # Local files
    for folder, count in (media_stats or {}).items():
        if count > 0:
            icon = {"Movies": "📁", "TV": "📂", "anime": "🍜"}.get(folder, "📁")
            table.add_row(icon, f"  {folder} (files)", str(count), "on disk")

    return Panel(table, title="[bold]📚 Library[/bold]", border_style="blue")


def render_rdt_downloads(torrents):
    """rdt-client active downloads panel."""
    if torrents is None:
        return Panel("[red]rdt-client unavailable[/red]", title="[bold]Downloads[/bold]")

    # Group by state
    active = [t for t in torrents if t.get("state") not in ("pausedUP", "seeding", "error")]
    errors = [t for t in torrents if t.get("state") == "error"]
    paused_up = [t for t in torrents if t.get("state") == "pausedUP"]

    lines = []

    # Summary line
    summary = Text()
    summary.append(f"  Total: {len(torrents)}  ", style="dim")
    summary.append(f"✓ {len(paused_up)} done  ", style="green")
    summary.append(f"⬇ {len(active)} active  ", style="yellow")
    summary.append(f"✗ {len(errors)} errors", style="red")
    lines.append(summary)

    if active:
        lines.append(Text(""))
        t_active = Text()
        t_active.append("  Active:", style="bold yellow")
        lines.append(t_active)
        for t in sorted(active, key=lambda x: x.get("progress", 0), reverse=True)[:5]:
            name = t.get("name", "Unknown")[:55]
            pct = t.get("progress", 0) * 100
            state = t.get("state", "?")
            cat = t.get("category", "")
            speed = t.get("dlspeed", 0)
            eta = fmt_eta(t.get("eta", 0))

            bar_w = 20
            filled = int(bar_w * pct / 100)

            row1 = Text()
            row1.append(f"  {state_emoji(state)} ")
            row1.append(name, style="white")
            lines.append(row1)

            row2 = Text()
            row2.append("    ")
            row2.append("█" * filled, style="cyan")
            row2.append("░" * (bar_w - filled), style="dim")
            row2.append(f" {pct:.0f}%", style="bold")
            if cat:
                row2.append(f" [{cat}]", style="dim")
            if speed > 0:
                row2.append(f"  {fmt_size(speed)}/s", style="green")
            if eta != "—":
                row2.append(f" ETA {eta}", style="dim")
            lines.append(row2)

    if errors:
        lines.append(Text(""))
        t_err = Text()
        t_err.append("  Errors:", style="bold red")
        lines.append(t_err)
        for t in errors[:3]:
            name = t.get("name", "Unknown")[:55]
            lines.append(Text(f"  ❌ {name}", style="red"))

    if not active and not errors:
        lines.append(Text("  [green]All downloads complete ✓[/green]"))

    from rich.console import Group
    content = Group(*lines)
    return Panel(content, title="[bold]⬇️  rdt-client[/bold]", border_style="cyan")


def render_arr_queue(radarr_q, sonarr_q):
    """Radarr + Sonarr queue panel."""
    table = Table(box=box.SIMPLE, padding=(0, 1), expand=True)
    table.add_column("Source", style="dim", width=8)
    table.add_column("Title", style="white", no_wrap=True, max_width=50)
    table.add_column("Status", width=12)
    table.add_column("Size", justify="right", style="dim", width=10)

    has_items = False

    if radarr_q:
        for item in (radarr_q.get("records") or [])[:5]:
            has_items = True
            status = item.get("status", "?")
            color = {"completed": "green", "downloading": "cyan", "failed": "red",
                     "warning": "yellow", "delay": "yellow"}.get(status, "white")
            size = item.get("size", 0)
            table.add_row(
                "[magenta]RADARR[/magenta]",
                item.get("title", "?")[:50],
                f"[{color}]{status}[/{color}]",
                fmt_size(size) if size else "—",
            )

    if sonarr_q:
        for item in (sonarr_q.get("records") or [])[:8]:
            has_items = True
            status = item.get("status", "?")
            color = {"completed": "green", "downloading": "cyan", "failed": "red",
                     "warning": "yellow"}.get(status, "white")
            size = item.get("size", 0)
            table.add_row(
                "[blue]SONARR[/blue]",
                item.get("title", "?")[:50],
                f"[{color}]{status}[/{color}]",
                fmt_size(size) if size else "—",
            )

    total_r = (radarr_q or {}).get("totalRecords", 0)
    total_s = (sonarr_q or {}).get("totalRecords", 0)
    title = f"[bold]📋 Queue[/bold] [dim]Radarr:{total_r} · Sonarr:{total_s}[/dim]"

    if not has_items:
        return Panel("[dim]Queue is empty[/dim]", title=title, border_style="dim")

    return Panel(table, title=title, border_style="blue", padding=(0, 0))


def render_missing(movies, sonarr_wanted):
    """Missing content panel."""
    table = Table(box=box.SIMPLE, padding=(0, 1), expand=True)
    table.add_column("Type", style="dim", width=8)
    table.add_column("Title", style="white")
    table.add_column("Year/Ep", style="dim", width=12)
    table.add_column("Monitored", width=10)

    has_items = False

    # Missing movies
    if movies:
        missing = [m for m in movies if not m.get("hasFile") and m.get("monitored")]
        for m in missing[:5]:
            has_items = True
            table.add_row(
                "[magenta]MOVIE[/magenta]",
                m.get("title", "?")[:50],
                str(m.get("year", "?")),
                "[green]✓[/green]" if m.get("monitored") else "[dim]—[/dim]",
            )

    # Missing episodes
    if sonarr_wanted and sonarr_wanted.get("records"):
        for ep in sonarr_wanted["records"][:5]:
            has_items = True
            show = ep.get("series", {}).get("title", "?")
            ep_num = f"S{ep.get('seasonNumber', 0):02d}E{ep.get('episodeNumber', 0):02d}"
            table.add_row(
                "[blue]EP[/blue]",
                f"{show}: {ep.get('title', '?')}"[:50],
                ep_num,
                "[green]✓[/green]",
            )

    total_missing_movies = len([m for m in (movies or []) if not m.get("hasFile") and m.get("monitored")])
    total_missing_eps = (sonarr_wanted or {}).get("totalRecords", 0)
    title = f"[bold]🔍 Missing[/bold] [dim]Movies:{total_missing_movies} · Episodes:{total_missing_eps}[/dim]"

    if not has_items:
        return Panel("[green]Nothing missing! Library is complete ✓[/green]",
                     title=title, border_style="dim")

    return Panel(table, title=title, border_style="yellow", padding=(0, 0))


def render_observer(obs):
    """Pipeline observer stats."""
    if not obs:
        return None

    text = Text()
    text.append("  Status: ", style="bold")
    text.append(f"{obs.get('status', '?')}  ", style="green")
    text.append("Active: ", style="bold")
    text.append(f"{obs.get('active_downloads', 0)}  ")
    text.append("Today: ", style="bold")
    text.append(f"{obs.get('completed_today', 0)} completed  ", style="green")
    text.append("Events: ", style="bold")
    text.append(f"{obs.get('events_today', 0)}  ")
    text.append(f"Updated: {obs.get('last_update', '?')}", style="dim")
    return Panel(text, title="[bold]🔭 Pipeline Observer[/bold]", border_style="dim", padding=(0, 1))


# ─── Search ───────────────────────────────────────────────────────────────────

def search_media(query: str):
    """Search movies and series in the library."""
    q = query.lower()
    console.print(f"\n[bold]🔍 Searching for:[/bold] [cyan]{query}[/cyan]\n")

    # Search Radarr
    movies = fetch_radarr_movies()
    movie_hits = [m for m in (movies or []) if q in m.get("title", "").lower()]
    if movie_hits:
        console.print("[bold magenta]🎬 Movies:[/bold magenta]")
        for m in movie_hits:
            has = "✅" if m.get("hasFile") else "❌"
            mon = "[green]monitored[/green]" if m.get("monitored") else "[dim]unmonitored[/dim]"
            status = m.get("status", "announced")
            console.print(f"  {has} [white]{m['title']}[/white] [dim]({m.get('year', '?')})[/dim] · {mon} · {status}")
        console.print()

    # Search Sonarr
    series = fetch_sonarr_series()
    series_hits = [s for s in (series or []) if q in s.get("title", "").lower()]
    if series_hits:
        console.print("[bold blue]📺 TV Series:[/bold blue]")
        for s in series_hits:
            total_eps = s.get("statistics", {}).get("episodeCount", 0)
            on_disk = s.get("statistics", {}).get("episodeFileCount", 0)
            missing = total_eps - on_disk
            mon = "[green]monitored[/green]" if s.get("monitored") else "[dim]unmonitored[/dim]"
            console.print(f"  📺 [white]{s['title']}[/white] · {on_disk}/{total_eps} eps · {missing} missing · {mon}")
        console.print()

    if not movie_hits and not series_hits:
        console.print(f"  [dim]Nothing found for '{query}' in your library.[/dim]")
        console.print(f"  [dim]Tip: Add to Radarr at http://192.168.1.20:7878 or Sonarr at http://192.168.1.20:8989[/dim]")


# ─── Main render ──────────────────────────────────────────────────────────────

def build_dashboard():
    """Fetch all data and build dashboard."""
    # Parallel-ish fetching (still sequential but fast with timeout)
    torrents = fetch_rdt()
    movies = fetch_radarr_movies()
    series = fetch_sonarr_series()
    radarr_q = fetch_radarr_queue()
    sonarr_q = fetch_sonarr_queue()
    sonarr_wanted = fetch_sonarr_wanted()
    disk = get_disk_info()
    media_stats = get_media_stats()
    obs = fetch_observer()

    from rich.console import Group

    renderables = [
        render_header(),
        render_services(),
        Rule(style="dim"),
        Columns([
            render_disk(disk),
            render_observer(obs) or Panel("[dim]Observer offline[/dim]"),
        ], equal=True, expand=True),
        Columns([
            render_library(media_stats, movies, series),
            render_rdt_downloads(torrents),
        ], equal=True, expand=True),
        render_arr_queue(radarr_q, sonarr_q),
        render_missing(movies, sonarr_wanted),
        Text("  [dim]Run with --watch for live updates · --missing for full list · Ctrl+C to quit[/dim]"),
    ]

    return Group(*renderables)


def print_json_output():
    """JSON output for scripting."""
    torrents = fetch_rdt()
    movies = fetch_radarr_movies()
    series = fetch_sonarr_series()
    radarr_q = fetch_radarr_queue()
    sonarr_q = fetch_sonarr_queue()
    disk = get_disk_info()

    out = {
        "timestamp": datetime.now().isoformat(),
        "rdt_client": {
            "total": len(torrents) if torrents else 0,
            "active": len([t for t in (torrents or []) if t.get("state") not in ("pausedUP", "seeding", "error")]),
            "errors": len([t for t in (torrents or []) if t.get("state") == "error"]),
        },
        "radarr": {
            "total": len(movies) if movies else 0,
            "with_file": len([m for m in (movies or []) if m.get("hasFile")]),
            "missing": len([m for m in (movies or []) if not m.get("hasFile") and m.get("monitored")]),
            "queue": (radarr_q or {}).get("totalRecords", 0),
        },
        "sonarr": {
            "total": len(series) if series else 0,
            "queue": (sonarr_q or {}).get("totalRecords", 0),
        },
        "disk": disk,
    }
    print(json.dumps(out, indent=2, default=str))


def print_missing():
    """Print full missing content list."""
    movies = fetch_radarr_movies()
    sonarr_wanted = fetch_sonarr_wanted()

    console.print(Rule("[bold]Missing Movies[/bold]"))
    if movies:
        missing = [m for m in movies if not m.get("hasFile") and m.get("monitored")]
        if missing:
            for m in missing:
                console.print(f"  [magenta]🎬[/magenta] {m['title']} ({m.get('year', '?')})")
        else:
            console.print("  [green]All movies downloaded![/green]")

    console.print(Rule("[bold]Missing Episodes[/bold]"))
    if sonarr_wanted and sonarr_wanted.get("records"):
        total = sonarr_wanted.get("totalRecords", 0)
        console.print(f"  [dim]Total missing: {total}[/dim]\n")
        for ep in sonarr_wanted["records"][:20]:
            show = ep.get("series", {}).get("title", "?")
            ep_num = f"S{ep.get('seasonNumber', 0):02d}E{ep.get('episodeNumber', 0):02d}"
            console.print(f"  [blue]📺[/blue] {show} · {ep_num} · {ep.get('title', '?')}")
    else:
        console.print("  [green]No missing episodes![/green]")


# ─── Entry point ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="🎬 CLAPBOARD - Media Pipeline CLI Dashboard",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 clapboard.py              # One-shot dashboard
  python3 clapboard.py --watch      # Live refresh every 5s
  python3 clapboard.py --watch 10   # Refresh every 10s
  python3 clapboard.py --json       # JSON output
  python3 clapboard.py --missing    # Full missing content list
        """,
    )
    parser.add_argument("--watch", nargs="?", const=5, type=int, metavar="SECONDS",
                        help="Live refresh mode (default: 5s)")
    parser.add_argument("--json", action="store_true", help="JSON output")
    parser.add_argument("--missing", action="store_true", help="Show missing content")
    parser.add_argument("--search", metavar="QUERY", help="Search movies/series in library")
    args = parser.parse_args()

    if args.json:
        print_json_output()
        return

    if args.missing:
        print_missing()
        return

    if args.search:
        search_media(args.search)
        return

    if args.watch is not None:
        refresh = args.watch
        console.print(f"[dim]🔄 Live mode — refreshing every {refresh}s · Ctrl+C to quit[/dim]\n")
        try:
            with Live(build_dashboard(), console=console, refresh_per_second=1, screen=True) as live:
                while True:
                    time.sleep(refresh)
                    live.update(build_dashboard())
        except KeyboardInterrupt:
            console.print("\n[dim]Bye! 👋[/dim]")
        return

    # One-shot
    console.print(build_dashboard())


if __name__ == "__main__":
    main()
