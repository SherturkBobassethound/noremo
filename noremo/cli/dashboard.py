"""Dashboard UI for Noremo using Textual."""

import asyncio
from datetime import datetime

from textual.app import App, ComposeResult
from textual.containers import Container, Horizontal, Vertical, ScrollableContainer
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    Static,
)
from textual.binding import Binding

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from noremo.db import Article, Removal, Source, get_session
from noremo.db.models import ArticleStatus, SuppressedNews


class StatusPanel(Static):
    """Panel showing monitoring status."""

    def compose(self) -> ComposeResult:
        yield Label("Loading status...", id="status-content")

    async def refresh_status(self) -> None:
        """Refresh the status display."""
        try:
            async with get_session() as session:
                # Count sources
                sources_result = await session.execute(
                    select(func.count()).select_from(Source).where(Source.active == True)
                )
                sources_count = sources_result.scalar() or 0

                # Count articles
                articles_result = await session.execute(
                    select(func.count()).select_from(Article)
                )
                articles_count = articles_result.scalar() or 0

                # Count removed articles
                removed_result = await session.execute(
                    select(func.count()).select_from(Article).where(
                        Article.status == ArticleStatus.REMOVED.value
                    )
                )
                removed_count = removed_result.scalar() or 0

                # Count suppression records
                suppressed_result = await session.execute(
                    select(func.count()).select_from(SuppressedNews).where(
                        SuppressedNews.suppression_likelihood >= 5
                    )
                )
                suppressed_count = suppressed_result.scalar() or 0

                status_text = (
                    f"[bold cyan]📊 Monitoring Status[/bold cyan]\n\n"
                    f"  Sources:     [green]{sources_count}[/green]\n"
                    f"  Articles:    [blue]{articles_count}[/blue]\n"
                    f"  Removals:    [red]{removed_count}[/red]\n"
                    f"  Suppressed:  [yellow]{suppressed_count}[/yellow]\n"
                )

                label = self.query_one("#status-content", Label)
                label.update(status_text)
        except Exception as e:
            label = self.query_one("#status-content", Label)
            label.update(f"[red]Error loading status: {e}[/red]")


class CommandButtons(Static):
    """Panel with command buttons."""

    def compose(self) -> ComposeResult:
        yield Label("[bold]Commands[/bold]\n", classes="section-title")
        yield Button("🔍 Scan Sources", id="btn-scan", variant="primary")
        yield Button("✓ Check Articles", id="btn-check", variant="primary")
        yield Button("📡 Start Monitor", id="btn-monitor", variant="success")
        yield Button("📊 Status", id="btn-status", variant="default")
        yield Button("📰 List Sources", id="btn-sources", variant="default")
        yield Button("🔴 List Removals", id="btn-removals", variant="warning")
        yield Button("🕵️ Analyze Suppression", id="btn-analyze", variant="warning")
        yield Button("📋 List Suppressed", id="btn-suppressed", variant="warning")
        yield Button("🔄 Refresh", id="btn-refresh", variant="default")
        yield Button("❌ Quit", id="btn-quit", variant="error")


class OutputLog(Static):
    """Output log for command results."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._log_lines: list[str] = []

    def compose(self) -> ComposeResult:
        yield Label("[dim]Command output will appear here...[/dim]", id="output-content")

    def log(self, message: str) -> None:
        """Add a message to the log."""
        label = self.query_one("#output-content", Label)
        timestamp = datetime.now().strftime("%H:%M:%S")
        self._log_lines.append(f"[dim]{timestamp}[/dim] {message}")
        # Keep last 50 lines
        self._log_lines = self._log_lines[-50:]
        label.update("\n".join(self._log_lines))


class CLIPanel(Static):
    """CLI input panel for running commands."""

    def compose(self) -> ComposeResult:
        yield Label("[bold]CLI[/bold] [dim](type command, e.g. 'scan' or 'status')[/dim]", classes="section-title")
        yield Input(placeholder="Enter command...", id="cli-input")


class NoremoDashboard(App):
    """Main dashboard application for Noremo."""

    CSS = """
    Screen {
        layout: horizontal;
    }

    #left-panel {
        width: 25;
        height: 100%;
        padding: 1;
        border: solid $primary;
    }

    #main-content {
        width: 1fr;
        height: 100%;
        padding: 1;
        border: solid $accent;
    }

    #right-panel {
        width: 30;
        height: 100%;
        padding: 1;
        border: solid $secondary;
    }

    CommandButtons {
        height: auto;
    }

    CommandButtons Button {
        width: 100%;
        margin-bottom: 1;
    }

    StatusPanel {
        height: auto;
        padding: 1;
        background: $surface;
        border: solid $primary;
        margin-bottom: 1;
    }

    OutputLog {
        height: 1fr;
        padding: 1;
        background: $surface;
        border: solid $secondary;
    }

    #output-content {
        width: 100%;
    }

    #removals-table {
        height: 8;
        margin-bottom: 1;
    }

    #suppressed-table {
        height: 10;
        margin-bottom: 1;
    }

    .section-title {
        text-align: center;
        height: auto;
        padding: 1 0;
    }

    CLIPanel {
        height: auto;
        padding: 1;
        background: $surface;
        border: solid $accent;
        margin-top: 1;
    }

    CLIPanel Input {
        width: 100%;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("r", "refresh", "Refresh"),
        Binding("s", "scan", "Scan"),
        Binding("c", "check", "Check"),
    ]

    TITLE = "Noremo Dashboard"
    SUB_TITLE = "News Removal Monitor"

    def __init__(self):
        super().__init__()
        self._monitor_process: asyncio.subprocess.Process | None = None
        self._monitor_task: asyncio.Task | None = None

    def compose(self) -> ComposeResult:
        yield Header()

        with ScrollableContainer(id="left-panel"):
            yield StatusPanel()
            yield CommandButtons()
            yield CLIPanel()

        with ScrollableContainer(id="main-content"):
            yield Label("[bold]Removals[/bold]", classes="section-title")
            yield DataTable(id="removals-table", zebra_stripes=True, cursor_type="row")
            yield Label("[bold]Suppressed[/bold]", classes="section-title")
            yield DataTable(id="suppressed-table", zebra_stripes=True, cursor_type="row")

        with Container(id="right-panel"):
            yield Label("[bold]Output Log[/bold]\n", classes="section-title")
            yield OutputLog()

        yield Footer()

    async def on_mount(self) -> None:
        """Initialize the dashboard."""
        self.log_output("[cyan]Initializing dashboard...[/cyan]")
        await self.refresh_all()
        self.log_output("[green]Dashboard ready[/green]")

    async def refresh_all(self) -> None:
        """Refresh all data displays."""
        try:
            status_panel = self.query_one(StatusPanel)
            await status_panel.refresh_status()

            await self._refresh_removals_table()
            await self._refresh_suppressed_table()
        except Exception as e:
            self.log_output(f"[red]Error refreshing: {e}[/red]")

    async def _refresh_removals_table(self) -> None:
        """Refresh the removals table data."""
        table = self.query_one("#removals-table", DataTable)

        # Set up columns if not already done
        if not table.columns:
            table.add_columns("ID", "Title", "Type", "Detected", "Source")

        table.clear()

        try:
            async with get_session() as session:
                # Expire all cached objects to ensure fresh data
                session.expire_all()

                # Use eager loading to fetch relationships in one query
                query = (
                    select(Removal)
                    .options(
                        selectinload(Removal.article).selectinload(Article.source)
                    )
                    .order_by(Removal.detected_at.desc())
                    .limit(100)
                )
                result = await session.execute(query)
                removals = result.scalars().all()

                for removal in removals:
                    title = removal.article.title if removal.article else "N/A"
                    if len(title) > 50:
                        title = title[:47] + "..."

                    detected = removal.detected_at.strftime("%Y-%m-%d %H:%M") if removal.detected_at else "N/A"

                    source_name = "Unknown"
                    if removal.article and removal.article.source:
                        source_name = removal.article.source.name

                    table.add_row(
                        str(removal.id),
                        title,
                        removal.removal_type or "unknown",
                        detected,
                        source_name,
                    )
                self.log_output(f"[dim]Loaded {len(removals)} removals[/dim]")
                if removals:
                    table.move_cursor(row=0)

            # Force UI refresh after updating data
            table.refresh()
        except Exception as e:
            table.add_row("Error", str(e), "", "", "")
            self.log_output(f"[red]Removals error: {e}[/red]")

    async def _refresh_suppressed_table(self) -> None:
        """Refresh the suppressed table data."""
        table = self.query_one("#suppressed-table", DataTable)

        # Set up columns if not already done
        if not table.columns:
            table.add_columns("ID", "Title", "Legit", "Supp", "Sources", "Indicators")

        table.clear()

        try:
            async with get_session() as session:
                # Expire all cached objects to ensure fresh data
                session.expire_all()

                # Use eager loading to fetch relationships in one query
                query = (
                    select(SuppressedNews)
                    .options(selectinload(SuppressedNews.article))
                    .where(SuppressedNews.suppression_likelihood >= 3)
                    .order_by(SuppressedNews.suppression_likelihood.desc())
                    .limit(100)
                )
                result = await session.execute(query)
                records = result.scalars().all()

                for record in records:
                    title = record.article.title if record.article else "N/A"
                    if len(title) > 45:
                        title = title[:42] + "..."

                    indicators = ", ".join(record.indicators[:2]) if record.indicators else "-"
                    if len(indicators) > 20:
                        indicators = indicators[:17] + "..."

                    table.add_row(
                        str(record.id),
                        title,
                        f"{record.legitimacy_rating}/10",
                        f"{record.suppression_likelihood}/10",
                        str(record.source_count),
                        indicators,
                    )
                self.log_output(f"[dim]Loaded {len(records)} suppressed[/dim]")
                if records:
                    table.move_cursor(row=0)

            # Force UI refresh after updating data
            table.refresh()
        except Exception as e:
            table.add_row("Error", str(e), "", "", "", "")
            self.log_output(f"[red]Suppressed error: {e}[/red]")

    def log_output(self, message: str) -> None:
        """Log a message to the output panel."""
        output_log = self.query_one(OutputLog)
        output_log.log(message)

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button presses."""
        button_id = event.button.id

        if button_id == "btn-quit":
            self.exit()
        elif button_id == "btn-refresh":
            self.log_output("[cyan]Refreshing data...[/cyan]")
            await self.refresh_all()
            self.log_output("[green]✓ Data refreshed[/green]")
        elif button_id == "btn-scan":
            await self.run_command("scan")
        elif button_id == "btn-check":
            await self.run_command("check")
        elif button_id == "btn-monitor":
            await self.toggle_monitor()
        elif button_id == "btn-status":
            await self.run_command("status")
        elif button_id == "btn-sources":
            await self.run_command("list-sources")
        elif button_id == "btn-removals":
            await self.run_command("removals")
        elif button_id == "btn-analyze":
            await self.run_command("analyze-suppression")
        elif button_id == "btn-suppressed":
            await self.run_command("suppressed")

    async def run_command(self, command: str) -> None:
        """Run a noremo CLI command."""
        self.log_output(f"[cyan]Running: noremo {command}...[/cyan]")

        try:
            process = await asyncio.create_subprocess_exec(
                "noremo", command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await process.communicate()

            if stdout:
                # Just show a summary, not full output
                lines = stdout.decode().strip().split("\n")
                for line in lines[-3:]:  # Show last 3 lines
                    self.log_output(line)

            if stderr:
                self.log_output(f"[red]{stderr.decode().strip()}[/red]")

            if process.returncode == 0:
                self.log_output(f"[green]✓ {command} completed[/green]")
            else:
                self.log_output(f"[red]✗ {command} failed (code {process.returncode})[/red]")

            # Refresh data after command
            await self.refresh_all()

        except FileNotFoundError:
            self.log_output("[red]Error: noremo command not found. Is it installed?[/red]")
        except Exception as e:
            self.log_output(f"[red]Error: {e}[/red]")

    async def toggle_monitor(self) -> None:
        """Start or stop the monitor process."""
        if self._monitor_process is not None and self._monitor_process.returncode is None:
            # Monitor is running, stop it
            self.log_output("[yellow]Stopping monitor...[/yellow]")
            self._monitor_process.terminate()
            try:
                await asyncio.wait_for(self._monitor_process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                self._monitor_process.kill()
            self._monitor_process = None
            if self._monitor_task:
                self._monitor_task.cancel()
                self._monitor_task = None
            self.log_output("[green]Monitor stopped[/green]")
            # Update button text
            btn = self.query_one("#btn-monitor", Button)
            btn.label = "📡 Start Monitor"
            btn.variant = "success"
        else:
            # Start the monitor
            self.log_output("[cyan]Starting monitor...[/cyan]")
            try:
                self._monitor_process = await asyncio.create_subprocess_exec(
                    "noremo", "monitor",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
                # Start background task to read output
                self._monitor_task = asyncio.create_task(self._read_monitor_output())
                self.log_output("[green]Monitor started in background[/green]")
                # Update button text
                btn = self.query_one("#btn-monitor", Button)
                btn.label = "🛑 Stop Monitor"
                btn.variant = "error"
            except FileNotFoundError:
                self.log_output("[red]Error: noremo command not found[/red]")
            except Exception as e:
                self.log_output(f"[red]Error starting monitor: {e}[/red]")

    async def _read_monitor_output(self) -> None:
        """Read and display monitor output."""
        if not self._monitor_process or not self._monitor_process.stdout:
            return
        try:
            while True:
                line = await self._monitor_process.stdout.readline()
                if not line:
                    break
                decoded = line.decode().strip()
                if decoded:
                    self.log_output(f"[dim][monitor][/dim] {decoded}")
                    # Refresh data periodically when monitor outputs
                    if "completed" in decoded.lower() or "finished" in decoded.lower():
                        await self.refresh_all()
        except asyncio.CancelledError:
            pass
        except Exception as e:
            self.log_output(f"[red]Monitor read error: {e}[/red]")

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        """Handle CLI input submission."""
        command = event.value.strip()
        if not command:
            return

        # Clear the input
        event.input.value = ""

        # Parse and run the command
        if command.lower() in ("quit", "exit", "q"):
            self.exit()
            return

        # Handle 'noremo' prefix if user typed it
        if command.startswith("noremo "):
            command = command[7:]

        await self.run_command(command)

    async def action_quit(self) -> None:
        """Quit the application."""
        # Stop monitor if running
        if self._monitor_process is not None and self._monitor_process.returncode is None:
            self._monitor_process.terminate()
            try:
                await asyncio.wait_for(self._monitor_process.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                self._monitor_process.kill()
        if self._monitor_task:
            self._monitor_task.cancel()
        self.exit()

    async def action_refresh(self) -> None:
        """Refresh all data."""
        self.log_output("[cyan]Refreshing data...[/cyan]")
        await self.refresh_all()
        self.log_output("[green]✓ Data refreshed[/green]")

    async def action_scan(self) -> None:
        """Run scan command."""
        await self.run_command("scan")

    async def action_check(self) -> None:
        """Run check command."""
        await self.run_command("check")


def run_dashboard() -> None:
    """Run the dashboard application."""
    app = NoremoDashboard()
    app.run()


if __name__ == "__main__":
    run_dashboard()
