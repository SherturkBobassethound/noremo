"""Display utilities for CLI output."""

import platform
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.table import Table
from rich.text import Text

from noremo.db.models import Article, Removal, Source

console = Console()

# Sound configuration
_sound_enabled = True
_MACOS_SOUNDS = {
    "alert": "/System/Library/Sounds/Glass.aiff",
    "warning": "/System/Library/Sounds/Sosumi.aiff",
    "critical": "/System/Library/Sounds/Basso.aiff",
}


def set_sound_enabled(enabled: bool) -> None:
    """Enable or disable sound notifications."""
    global _sound_enabled
    _sound_enabled = enabled


def play_sound(sound_type: str = "alert") -> None:
    """Play a notification sound.

    Args:
        sound_type: One of "alert", "warning", or "critical"
    """
    if not _sound_enabled:
        return

    system = platform.system()

    try:
        if system == "Darwin":  # macOS
            sound_file = _MACOS_SOUNDS.get(sound_type, _MACOS_SOUNDS["alert"])
            if Path(sound_file).exists():
                subprocess.Popen(
                    ["afplay", sound_file],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        elif system == "Linux":
            # Try paplay (PulseAudio) or fall back to terminal bell
            try:
                subprocess.Popen(
                    ["paplay", "/usr/share/sounds/freedesktop/stereo/bell.oga"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except FileNotFoundError:
                print("\a", end="", flush=True)  # Terminal bell
        else:
            # Windows or unknown - use terminal bell
            print("\a", end="", flush=True)
    except Exception:
        # Silently fail if sound doesn't work
        pass


def print_success(message: str) -> None:
    """Print a success message."""
    console.print(f"[green]✓[/green] {message}")


def print_error(message: str) -> None:
    """Print an error message."""
    console.print(f"[red]✗[/red] {message}")


def print_warning(message: str) -> None:
    """Print a warning message."""
    console.print(f"[yellow]![/yellow] {message}")


def print_info(message: str) -> None:
    """Print an info message."""
    console.print(f"[cyan]ℹ[/cyan] {message}")


def format_datetime(dt: Optional[datetime]) -> str:
    """Format a datetime for display."""
    if not dt:
        return "N/A"
    return dt.strftime("%Y-%m-%d %H:%M")


def display_sources_table(sources: list[Source]) -> None:
    """Display a table of sources."""
    table = Table(title="News Sources")
    table.add_column("ID", style="dim", width=6)
    table.add_column("Name", style="cyan")
    table.add_column("Type", style="magenta")
    table.add_column("URL", style="blue", max_width=50)
    table.add_column("Active", justify="center")
    table.add_column("Last Checked")

    for source in sources:
        active = "[green]●[/green]" if source.active else "[red]○[/red]"
        table.add_row(
            str(source.id),
            source.name,
            source.source_type,
            source.url[:50] + "..." if len(source.url) > 50 else source.url,
            active,
            format_datetime(source.last_checked),
        )

    console.print(table)


def display_articles_table(articles: list[Article], title: str = "Articles") -> None:
    """Display a table of articles."""
    table = Table(title=title)
    table.add_column("ID", style="dim", width=6)
    table.add_column("Title", style="cyan", max_width=50)
    table.add_column("Status", justify="center")
    table.add_column("First Seen")
    table.add_column("Last Seen")
    table.add_column("Checks", justify="right")

    status_colors = {
        "active": "green",
        "removed": "red",
        "modified": "yellow",
        "redirected": "magenta",
        "unknown": "dim",
    }

    for article in articles:
        status_color = status_colors.get(article.status, "white")
        status = f"[{status_color}]{article.status}[/{status_color}]"

        title_text = article.title[:47] + "..." if len(article.title) > 50 else article.title

        table.add_row(
            str(article.id),
            title_text,
            status,
            format_datetime(article.first_seen_at),
            format_datetime(article.last_seen_at),
            str(article.check_count),
        )

    console.print(table)


def display_removals_table(removals: list[Removal]) -> None:
    """Display a table of detected removals."""
    table = Table(title="[red]Detected Removals[/red]")
    table.add_column("ID", style="dim", width=6)
    table.add_column("Article", style="cyan", max_width=40)
    table.add_column("Type", style="red")
    table.add_column("Detected At")
    table.add_column("Confirmed", justify="center")

    for removal in removals:
        title = removal.article.title if removal.article else "Unknown"
        title = title[:37] + "..." if len(title) > 40 else title

        confirmed = "[green]✓[/green]" if removal.confirmed else "[dim]○[/dim]"

        table.add_row(
            str(removal.id),
            title,
            removal.removal_type,
            format_datetime(removal.detected_at),
            confirmed,
        )

    console.print(table)


def display_removal_detail(removal: Removal) -> None:
    """Display detailed information about a removal."""
    article = removal.article

    content = Text()
    content.append("Article: ", style="bold")
    content.append(f"{article.title}\n")
    content.append("URL: ", style="bold")
    content.append(f"{article.url}\n")
    content.append("Source: ", style="bold")
    content.append(f"{article.source.name if article.source else 'Unknown'}\n")

    if article.excerpt:
        content.append("\nExcerpt: ", style="bold")
        content.append(f"{article.excerpt}\n", style="dim")

    content.append("\nRemoval Type: ", style="bold")
    content.append(f"{removal.removal_type}\n", style="red")
    content.append("Detected At: ", style="bold")
    content.append(f"{format_datetime(removal.detected_at)}\n")

    if removal.redirect_url:
        content.append("Redirect URL: ", style="bold")
        content.append(f"{removal.redirect_url}\n")

    content.append("\nFirst Seen: ", style="bold")
    content.append(f"{format_datetime(article.first_seen_at)}\n")
    content.append("Last Seen: ", style="bold")
    content.append(f"{format_datetime(article.last_seen_at)}\n")

    if removal.notes:
        content.append("\nNotes: ", style="bold")
        content.append(removal.notes)

    panel = Panel(
        content,
        title="[red]Removal Details[/red]",
        border_style="red",
    )
    console.print(panel)


def display_status(
    sources_count: int,
    articles_count: int,
    active_articles: int,
    removed_articles: int,
    last_scan: Optional[datetime],
    last_check: Optional[datetime],
) -> None:
    """Display monitoring status."""
    table = Table(title="Noremo Status", show_header=False)
    table.add_column("Metric", style="bold")
    table.add_column("Value", style="cyan")

    table.add_row("Sources", str(sources_count))
    table.add_row("Total Articles", str(articles_count))
    table.add_row("Active Articles", f"[green]{active_articles}[/green]")
    table.add_row("Removed Articles", f"[red]{removed_articles}[/red]")
    table.add_row("Last Scan", format_datetime(last_scan))
    table.add_row("Last Check", format_datetime(last_check))

    console.print(table)


def create_progress() -> Progress:
    """Create a progress bar for operations."""
    return Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    )


def display_removal_alert(
    title: str,
    url: str,
    source: str,
    removal_type: str,
    excerpt: Optional[str] = None,
) -> None:
    """Display a prominent alert for a detected removal."""
    # Play alert sound
    play_sound("critical")

    content = Text()
    content.append("REMOVAL DETECTED\n\n", style="bold red")
    content.append("Article: ", style="bold")
    content.append(f"{title}\n")
    content.append("Source: ", style="bold")
    content.append(f"{source}\n")
    content.append("Type: ", style="bold")
    content.append(f"{removal_type}\n")
    if excerpt:
        content.append("\n")
        content.append(f"{excerpt}\n", style="dim italic")
    content.append("\nURL: ", style="bold")
    content.append(url, style="dim")

    panel = Panel(
        content,
        border_style="red",
        title="[red bold]⚠ ALERT[/red bold]",
    )
    console.print(panel)


def display_suppression_alert(
    title: str,
    legitimacy: int,
    suppression: int,
    indicators: list[str],
) -> None:
    """Display an alert for a high-probability suppression detection."""
    # Play warning sound
    play_sound("warning")

    content = Text()
    content.append("POTENTIAL SUPPRESSION\n\n", style="bold yellow")
    content.append("Article: ", style="bold")
    content.append(f"{title}\n")
    content.append("Legitimacy: ", style="bold")
    content.append(f"{legitimacy}/10\n", style="green" if legitimacy >= 7 else "yellow")
    content.append("Suppression: ", style="bold")
    content.append(f"{suppression}/10\n", style="red" if suppression >= 7 else "yellow")
    if indicators:
        content.append("Indicators: ", style="bold")
        content.append(", ".join(indicators[:3]), style="dim")

    panel = Panel(
        content,
        border_style="yellow",
        title="[yellow bold]⚠ SUPPRESSION ALERT[/yellow bold]",
    )
    console.print(panel)
