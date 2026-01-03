"""CLI commands for Noremo."""

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from sqlalchemy import func, select

from noremo.cli.display import (
    console,
    create_progress,
    display_articles_table,
    display_removal_alert,
    display_removal_detail,
    display_removals_table,
    display_sources_table,
    display_status,
    display_suppression_alert,
    play_sound,
    print_error,
    print_info,
    print_success,
    print_warning,
)
from noremo.config import settings
from noremo.db import Article, Removal, Source, get_session, init_db
from noremo.db.models import ArticleStatus, SourceType
from noremo.logging import get_logger, log_removal, log_suppression, setup_logging

app = typer.Typer(
    name="noremo",
    help="News Removal Monitor - Detect censored and removed news articles",
    add_completion=False,
    invoke_without_command=True,
)


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose output"),
):
    """Noremo - News Removal Monitor."""
    setup_logging(verbose=verbose)

    # If no command provided, show status
    if ctx.invoked_subcommand is None:
        ctx.invoke(status)


@app.command()
def init():
    """Initialize the database."""

    async def _init():
        await init_db()
        print_success("Database initialized successfully")

    asyncio.run(_init())


@app.command("add-source")
def add_source(
    url: str = typer.Argument(..., help="URL of the news source"),
    source_type: str = typer.Option(
        "rss",
        "--type", "-t",
        help="Source type: rss, api, or scrape",
    ),
    name: Optional[str] = typer.Option(None, "--name", "-n", help="Name for the source"),
    interval: int = typer.Option(300, "--interval", "-i", help="Check interval in seconds"),
    config: Optional[str] = typer.Option(None, "--config", "-c", help="JSON config string"),
):
    """Add a new news source to monitor."""

    async def _add():
        # Validate source type
        if source_type not in ["rss", "api", "scrape"]:
            print_error(f"Invalid source type: {source_type}. Must be rss, api, or scrape")
            raise typer.Exit(1)

        # Parse config if provided
        config_dict = None
        if config:
            try:
                config_dict = json.loads(config)
            except json.JSONDecodeError:
                print_error("Invalid JSON config")
                raise typer.Exit(1)

        # Generate name if not provided
        source_name = name or url.split("//")[-1].split("/")[0]

        async with get_session() as session:
            # Check if source already exists
            existing = await session.execute(
                select(Source).where(Source.url == url)
            )
            if existing.scalar_one_or_none():
                print_warning(f"Source already exists: {url}")
                return

            source = Source(
                name=source_name,
                url=url,
                source_type=source_type,
                config=config_dict,
                check_interval=interval,
                active=True,
            )
            session.add(source)

        print_success(f"Added source: {source_name} ({source_type})")

    asyncio.run(_add())


@app.command("list-sources")
def list_sources(
    all_sources: bool = typer.Option(False, "--all", "-a", help="Show inactive sources too"),
):
    """List all news sources."""

    async def _list():
        async with get_session() as session:
            query = select(Source)
            if not all_sources:
                query = query.where(Source.active == True)
            query = query.order_by(Source.name)

            result = await session.execute(query)
            sources = result.scalars().all()

            if not sources:
                print_info("No sources configured. Use 'noremo add-source' to add one.")
                return

            display_sources_table(list(sources))

    asyncio.run(_list())


@app.command()
def scan(
    source_id: Optional[int] = typer.Option(None, "--source", "-s", help="Scan specific source"),
):
    """Scan sources for new articles."""
    from noremo.collectors import NewsAPICollector, RSSCollector, WebScraperCollector
    from noremo.processor.hasher import compute_content_hash

    async def _scan():
        logger = get_logger()
        start_time = datetime.now(timezone.utc)

        async with get_session() as session:
            # Get sources to scan
            query = select(Source).where(Source.active == True)
            if source_id:
                query = query.where(Source.id == source_id)

            result = await session.execute(query)
            sources = result.scalars().all()

            if not sources:
                print_warning("No active sources to scan")
                return

            total_new = 0

            with create_progress() as progress:
                task = progress.add_task("Scanning sources...", total=len(sources))

                for source in sources:
                    progress.update(task, description=f"Scanning: {source.name}")

                    # Create appropriate collector
                    collector = None
                    if source.source_type == SourceType.RSS.value:
                        collector = RSSCollector(source.url, source.config)
                    elif source.source_type == SourceType.API.value:
                        collector = NewsAPICollector(source.url, source.config)
                    elif source.source_type == SourceType.SCRAPE.value:
                        collector = WebScraperCollector(source.url, source.config)

                    if not collector:
                        progress.advance(task)
                        continue

                    try:
                        new_count = 0
                        async for article_data in collector.collect():
                            # Check if article already exists
                            existing = await session.execute(
                                select(Article).where(Article.url == article_data.url)
                            )
                            if existing.scalar_one_or_none():
                                continue

                            # Create new article with excerpt
                            content_hash = compute_content_hash(article_data.content)
                            # Extract first ~200 chars as excerpt, clean whitespace
                            excerpt = " ".join(article_data.content.split())[:200]
                            if len(article_data.content) > 200:
                                excerpt = excerpt.rsplit(" ", 1)[0] + "..."

                            article = Article(
                                source_id=source.id,
                                url=article_data.url,
                                title=article_data.title,
                                author=article_data.author,
                                excerpt=excerpt,
                                published_at=article_data.published_at,
                                content_hash=content_hash,
                                status=ArticleStatus.ACTIVE.value,
                            )
                            session.add(article)

                            # Create initial snapshot
                            from noremo.db.models import Snapshot
                            snapshot = Snapshot(
                                article=article,
                                title=article_data.title,
                                content=article_data.content,
                                content_hash=content_hash,
                                http_status=200,
                            )
                            session.add(snapshot)

                            new_count += 1
                            total_new += 1

                        # Update source last_checked
                        source.last_checked = datetime.now(timezone.utc)

                        logger.info(f"Scanned {source.name}: {new_count} new articles")

                    except Exception as e:
                        logger.error(f"Error scanning {source.name}: {e}")
                    finally:
                        await collector.close()
                        progress.advance(task)

            duration = (datetime.now(timezone.utc) - start_time).total_seconds()
            print_success(f"Scan complete: {total_new} new articles found ({duration:.1f}s)")

    asyncio.run(_scan())


@app.command()
def check(
    limit: int = typer.Option(100, "--limit", "-l", help="Maximum articles to check"),
    max_age_hours: int = typer.Option(24, "--max-age", help="Only check articles younger than this (hours)"),
):
    """Check stored articles for removal.

    Focuses on detecting quick removals (within 24 hours) which are more
    likely to indicate censorship or suppression.
    """
    from datetime import timedelta
    from noremo.detector import RemovalAnalyzer
    from noremo.logging import log_removal

    async def _check():
        logger = get_logger()
        start_time = datetime.now(timezone.utc)
        cutoff_time = start_time - timedelta(hours=max_age_hours)

        async with get_session() as session:
            # Only check fresh articles (< max_age_hours old) - quick removals are suspicious
            query = (
                select(Article)
                .where(Article.status == ArticleStatus.ACTIVE.value)
                .where(Article.first_seen_at >= cutoff_time)
                .order_by(Article.last_checked_at.asc().nullsfirst())
                .limit(limit)
            )

            result = await session.execute(query)
            articles = result.scalars().all()

            if not articles:
                print_info("No articles to check")
                return

            analyzer = RemovalAnalyzer(session)
            removal_count = 0

            try:
                with create_progress() as progress:
                    task = progress.add_task("Checking articles...", total=len(articles))

                    for article in articles:
                        # Load the source relationship
                        await session.refresh(article, ["source"])

                        event = await analyzer.check_article(article)

                        if event:
                            removal_count += 1

                            # Display alert with excerpt
                            display_removal_alert(
                                title=event.article_title,
                                url=event.article_url,
                                source=event.source_name,
                                removal_type=event.removal_type.value,
                                excerpt=article.excerpt,
                            )

                            # Log the removal
                            log_removal(
                                article_title=event.article_title,
                                article_url=event.article_url,
                                source_name=event.source_name,
                                removal_type=event.removal_type.value,
                                first_seen=event.first_seen_at,
                                last_seen=event.last_seen_at,
                                notes=event.notes,
                            )

                        progress.advance(task)

            finally:
                await analyzer.close()

            duration = (datetime.now(timezone.utc) - start_time).total_seconds()
            print_success(
                f"Check complete: {len(articles)} checked, {removal_count} removals found ({duration:.1f}s)"
            )

    asyncio.run(_check())


@app.command()
def monitor(
    scan_interval: int = typer.Option(
        300, "--scan-interval", help="Scan interval in seconds (default: 5 min)"
    ),
    check_interval: int = typer.Option(
        3600, "--check-interval", help="Check for removals interval in seconds (default: 1 hour)"
    ),
    analysis_interval: int = typer.Option(
        1800, "--analysis-interval", help="Suppression analysis interval in seconds (default: 30 min)"
    ),
    cleanup_interval: int = typer.Option(
        3600, "--cleanup-interval", help="Cleanup interval in seconds (default: 1 hour)"
    ),
):
    """Run continuous monitoring loop.

    - Scans for new articles every 5 minutes
    - Checks for quick removals every hour
    - Analyzes for suppression every 30 minutes
    - Cleans up old articles every hour
    """
    import signal
    import subprocess

    running = True

    def handle_signal(sig, frame):
        nonlocal running
        print_info("\nShutting down...")
        running = False

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    print_info(f"Starting monitor:")
    print_info(f"  Scan: every {scan_interval}s ({scan_interval//60}min)")
    print_info(f"  Check removals: every {check_interval}s ({check_interval//60}min)")
    print_info(f"  Suppression analysis: every {analysis_interval}s ({analysis_interval//60}min)")
    print_info(f"  Cleanup: every {cleanup_interval}s ({cleanup_interval//60}min)")
    print_info("Press Ctrl+C to stop")

    last_scan = datetime.min
    last_check = datetime.min
    last_analysis = datetime.min
    last_cleanup = datetime.min

    while running:
        now = datetime.now()

        # Run scan if interval elapsed
        if (now - last_scan).total_seconds() >= scan_interval:
            console.print("\n[blue]Running scan...[/blue]")
            try:
                subprocess.run(["noremo", "scan"], check=False)
            except Exception as e:
                print_error(f"Scan failed: {e}")
            last_scan = datetime.now()

        # Run check if interval elapsed
        if (now - last_check).total_seconds() >= check_interval:
            console.print("\n[blue]Running removal check...[/blue]")
            try:
                subprocess.run(["noremo", "check"], check=False)
            except Exception as e:
                print_error(f"Check failed: {e}")
            last_check = datetime.now()

        # Run suppression analysis if interval elapsed
        if (now - last_analysis).total_seconds() >= analysis_interval:
            console.print("\n[yellow]Running suppression analysis...[/yellow]")
            try:
                subprocess.run(["noremo", "analyze-suppression"], check=False)
            except Exception as e:
                print_error(f"Suppression analysis failed: {e}")
            last_analysis = datetime.now()

        # Run cleanup if interval elapsed
        if (now - last_cleanup).total_seconds() >= cleanup_interval:
            console.print("\n[dim]Running cleanup...[/dim]")
            try:
                subprocess.run(["noremo", "cleanup"], check=False)
            except Exception as e:
                print_error(f"Cleanup failed: {e}")
            last_cleanup = datetime.now()

        # Sleep a bit before next iteration
        if running:
            import time
            time.sleep(10)

    print_success("Monitor stopped")


@app.command()
def status():
    """Show monitoring status."""

    async def _status():
        async with get_session() as session:
            # Count sources
            sources_result = await session.execute(
                select(func.count()).select_from(Source).where(Source.active == True)
            )
            sources_count = sources_result.scalar()

            # Count articles
            articles_result = await session.execute(
                select(func.count()).select_from(Article)
            )
            articles_count = articles_result.scalar()

            # Count active articles
            active_result = await session.execute(
                select(func.count()).select_from(Article).where(
                    Article.status == ArticleStatus.ACTIVE.value
                )
            )
            active_count = active_result.scalar()

            # Count removed articles
            removed_result = await session.execute(
                select(func.count()).select_from(Article).where(
                    Article.status == ArticleStatus.REMOVED.value
                )
            )
            removed_count = removed_result.scalar()

            # Get last scan time
            last_scan_result = await session.execute(
                select(Source.last_checked)
                .where(Source.last_checked.isnot(None))
                .order_by(Source.last_checked.desc())
                .limit(1)
            )
            last_scan = last_scan_result.scalar()

            # Get last check time
            last_check_result = await session.execute(
                select(Article.last_checked_at)
                .where(Article.last_checked_at.isnot(None))
                .order_by(Article.last_checked_at.desc())
                .limit(1)
            )
            last_check = last_check_result.scalar()

            display_status(
                sources_count=sources_count,
                articles_count=articles_count,
                active_articles=active_count,
                removed_articles=removed_count,
                last_scan=last_scan,
                last_check=last_check,
            )

    asyncio.run(_status())


@app.command()
def cleanup(
    max_age_days: int = typer.Option(2, "--max-age", "-a", help="Delete articles older than this (days)"),
    dry_run: bool = typer.Option(False, "--dry-run", "-n", help="Show what would be deleted without deleting"),
):
    """Clean up old articles that weren't removed.

    Deletes articles older than max_age_days that are still active (not removed).
    This keeps the database small by only retaining articles during the critical
    window when quick removals would be detected.

    Removed articles and their data are preserved.
    """
    from datetime import timedelta
    from sqlalchemy import delete
    from noremo.db.models import Snapshot, SuppressedNews

    async def _cleanup():
        start_time = datetime.now(timezone.utc)
        cutoff_time = start_time - timedelta(days=max_age_days)

        async with get_session() as session:
            # Find old active articles (not removed)
            query = (
                select(Article)
                .where(Article.status == ArticleStatus.ACTIVE.value)
                .where(Article.first_seen_at < cutoff_time)
            )
            result = await session.execute(query)
            old_articles = result.scalars().all()

            if not old_articles:
                print_info("No old articles to clean up")
                return

            article_ids = [a.id for a in old_articles]

            if dry_run:
                print_info(f"Would delete {len(old_articles)} articles older than {max_age_days} days:")
                for article in old_articles[:10]:
                    age_hours = (start_time - article.first_seen_at).total_seconds() / 3600
                    console.print(f"  [dim]{article.id}[/dim] {article.title[:50]}... [dim]({age_hours:.0f}h old)[/dim]")
                if len(old_articles) > 10:
                    console.print(f"  [dim]... and {len(old_articles) - 10} more[/dim]")
                return

            # Delete related records first (respecting foreign keys)
            # Delete suppressed_news records
            await session.execute(
                delete(SuppressedNews).where(SuppressedNews.article_id.in_(article_ids))
            )

            # Delete snapshots
            await session.execute(
                delete(Snapshot).where(Snapshot.article_id.in_(article_ids))
            )

            # Delete articles
            await session.execute(
                delete(Article).where(Article.id.in_(article_ids))
            )

            print_success(f"Cleaned up {len(old_articles)} old articles (>{max_age_days} days)")

    asyncio.run(_cleanup())


@app.command()
def removals(
    limit: int = typer.Option(50, "--limit", "-l", help="Number of removals to show"),
    export: Optional[str] = typer.Option(None, "--export", "-e", help="Export to file (json/csv)"),
):
    """List detected removals."""

    async def _removals():
        async with get_session() as session:
            query = (
                select(Removal)
                .order_by(Removal.detected_at.desc())
                .limit(limit)
            )

            result = await session.execute(query)
            removal_list = result.scalars().all()

            if not removal_list:
                print_info("No removals detected yet")
                return

            # Load article relationships
            for removal in removal_list:
                await session.refresh(removal, ["article"])

            if export:
                # Export to file
                export_path = Path(export)

                if export_path.suffix == ".json":
                    data = []
                    for r in removal_list:
                        data.append({
                            "id": r.id,
                            "article_title": r.article.title if r.article else None,
                            "article_url": r.article.url if r.article else None,
                            "article_excerpt": r.article.excerpt if r.article else None,
                            "removal_type": r.removal_type,
                            "detected_at": r.detected_at.isoformat() if r.detected_at else None,
                            "redirect_url": r.redirect_url,
                            "notes": r.notes,
                        })
                    export_path.write_text(json.dumps(data, indent=2))
                elif export_path.suffix == ".csv":
                    import csv
                    with open(export_path, "w", newline="") as f:
                        writer = csv.writer(f)
                        writer.writerow(["id", "title", "excerpt", "url", "type", "detected_at", "notes"])
                        for r in removal_list:
                            writer.writerow([
                                r.id,
                                r.article.title if r.article else "",
                                r.article.excerpt if r.article else "",
                                r.article.url if r.article else "",
                                r.removal_type,
                                r.detected_at.isoformat() if r.detected_at else "",
                                r.notes or "",
                            ])
                else:
                    print_error("Export format must be .json or .csv")
                    return

                print_success(f"Exported {len(removal_list)} removals to {export_path}")
            else:
                display_removals_table(list(removal_list))

    asyncio.run(_removals())


@app.command()
def article(
    article_id: int = typer.Argument(..., help="Article ID to show"),
):
    """Show article details and history."""

    async def _article():
        async with get_session() as session:
            result = await session.execute(
                select(Article).where(Article.id == article_id)
            )
            art = result.scalar_one_or_none()

            if not art:
                print_error(f"Article not found: {article_id}")
                raise typer.Exit(1)

            # Load relationships
            await session.refresh(art, ["source", "snapshots", "removal"])

            # Display article info
            console.print(f"\n[bold]Article #{art.id}[/bold]")
            console.print(f"Title: [cyan]{art.title}[/cyan]")
            console.print(f"URL: {art.url}")
            console.print(f"Source: {art.source.name if art.source else 'Unknown'}")
            console.print(f"Status: [{art.status}]{art.status}[/{art.status}]")
            console.print(f"First seen: {art.first_seen_at}")
            console.print(f"Last seen: {art.last_seen_at}")
            console.print(f"Checks: {art.check_count}")

            # Show removal if exists
            if art.removal:
                console.print("\n[red bold]Removal detected:[/red bold]")
                display_removal_detail(art.removal)

            # Show snapshots
            if art.snapshots:
                console.print(f"\n[bold]Snapshots ({len(art.snapshots)}):[/bold]")
                for i, snap in enumerate(art.snapshots[:5]):
                    console.print(
                        f"  {i+1}. {snap.captured_at} - HTTP {snap.http_status} - "
                        f"hash: {snap.content_hash[:12]}..."
                    )
                if len(art.snapshots) > 5:
                    console.print(f"  ... and {len(art.snapshots) - 5} more")

    asyncio.run(_article())


@app.command("analyze-suppression")
def analyze_suppression(
    limit: int = typer.Option(100, "--limit", "-l", help="Maximum articles to analyze"),
    min_checks: int = typer.Option(2, "--min-checks", help="Minimum check count for eligibility"),
):
    """Analyze articles for potential news suppression."""
    from noremo.detector import SuppressionAnalyzer

    async def _analyze():
        logger = get_logger()
        start_time = datetime.now(timezone.utc)

        async with get_session() as session:
            analyzer = SuppressionAnalyzer(session)

            with create_progress() as progress:
                task = progress.add_task("Analyzing articles...", total=None)

                results = await analyzer.analyze_all_articles(
                    limit=limit,
                    min_checks=min_checks,
                )

                progress.update(task, completed=True)

            # Report findings
            suppressed_count = sum(1 for r in results if r.suppression_likelihood >= 5)
            high_legitimacy = sum(1 for r in results if r.legitimacy_rating >= 7)

            duration = (datetime.now(timezone.utc) - start_time).total_seconds()

            console.print(f"\n[bold]Suppression Analysis Complete[/bold]")
            console.print(f"Articles analyzed: {len(results)}")
            console.print(f"Potentially suppressed: [yellow]{suppressed_count}[/yellow]")
            console.print(f"High legitimacy: [green]{high_legitimacy}[/green]")
            console.print(f"Duration: {duration:.1f}s")

            # Show top candidates (high suppression + high legitimacy)
            candidates = [
                r for r in results
                if r.suppression_likelihood >= 5 and r.legitimacy_rating >= 6
            ]

            if candidates:
                # Log and alert for high-priority suppressions
                high_priority = [c for c in candidates if c.suppression_likelihood >= 7 and c.legitimacy_rating >= 7]
                if high_priority:
                    for c in high_priority[:3]:  # Alert for top 3
                        display_suppression_alert(
                            title=c.article_title,
                            legitimacy=c.legitimacy_rating,
                            suppression=c.suppression_likelihood,
                            indicators=c.indicators or [],
                        )
                        # Log to suppressed.log and suppressed.json
                        log_suppression(
                            article_title=c.article_title,
                            article_url=c.article_url,
                            article_excerpt=None,  # Not available in result
                            legitimacy_rating=c.legitimacy_rating,
                            suppression_likelihood=c.suppression_likelihood,
                            source_count=c.source_count,
                            indicators=c.indicators or [],
                            notes=c.notes,
                        )

                console.print(f"\n[bold red]Top Suppression Candidates:[/bold red]")
                for r in sorted(candidates, key=lambda x: x.suppression_likelihood, reverse=True)[:10]:
                    console.print(f"\n  [cyan]{r.article_title[:70]}...[/cyan]" if len(r.article_title) > 70 else f"\n  [cyan]{r.article_title}[/cyan]")
                    console.print(f"    Legitimacy: {r.legitimacy_rating}/10 | Suppression: {r.suppression_likelihood}/10")
                    console.print(f"    Sources: {r.source_count} | Indicators: {', '.join(r.indicators) or 'none'}")
                    console.print(f"    [dim]{r.notes}[/dim]")

    asyncio.run(_analyze())


@app.command("suppressed")
def list_suppressed(
    limit: int = typer.Option(50, "--limit", "-l", help="Number of results to show"),
    min_suppression: int = typer.Option(5, "--min-suppression", help="Minimum suppression score (1-10)"),
    min_legitimacy: int = typer.Option(5, "--min-legitimacy", help="Minimum legitimacy score (1-10)"),
    export: Optional[str] = typer.Option(None, "--export", "-e", help="Export to file (json/csv)"),
):
    """List potentially suppressed news stories."""
    from noremo.db.models import SuppressedNews

    async def _list():
        async with get_session() as session:
            from sqlalchemy import select

            query = (
                select(SuppressedNews)
                .where(SuppressedNews.suppression_likelihood >= min_suppression)
                .where(SuppressedNews.legitimacy_rating >= min_legitimacy)
                .order_by(SuppressedNews.suppression_likelihood.desc())
                .limit(limit)
            )

            result = await session.execute(query)
            records = result.scalars().all()

            if not records:
                print_info("No suppressed news candidates found. Run 'noremo analyze-suppression' first.")
                return

            # Load article relationships
            for record in records:
                await session.refresh(record, ["article"])

            if export:
                # Export to file
                export_path = Path(export)

                if export_path.suffix == ".json":
                    data = []
                    for r in records:
                        data.append({
                            "id": r.id,
                            "article_title": r.article.title if r.article else None,
                            "article_url": r.article.url if r.article else None,
                            "legitimacy_rating": r.legitimacy_rating,
                            "suppression_likelihood": r.suppression_likelihood,
                            "source_count": r.source_count,
                            "indicators": r.indicators,
                            "analyzed_at": r.analyzed_at.isoformat() if r.analyzed_at else None,
                            "notes": r.notes,
                            "keywords": r.keywords,
                        })
                    export_path.write_text(json.dumps(data, indent=2))
                elif export_path.suffix == ".csv":
                    import csv
                    with open(export_path, "w", newline="") as f:
                        writer = csv.writer(f)
                        writer.writerow([
                            "id", "title", "url", "legitimacy", "suppression",
                            "sources", "indicators", "analyzed_at", "notes"
                        ])
                        for r in records:
                            writer.writerow([
                                r.id,
                                r.article.title if r.article else "",
                                r.article.url if r.article else "",
                                r.legitimacy_rating,
                                r.suppression_likelihood,
                                r.source_count,
                                "|".join(r.indicators or []),
                                r.analyzed_at.isoformat() if r.analyzed_at else "",
                                r.notes or "",
                            ])
                else:
                    print_error("Export format must be .json or .csv")
                    return

                print_success(f"Exported {len(records)} records to {export_path}")
            else:
                # Display table
                from rich.table import Table

                table = Table(title="Potentially Suppressed News", show_lines=True)
                table.add_column("ID", style="dim", width=4)
                table.add_column("Title", style="cyan", max_width=50)
                table.add_column("Legit", justify="center", width=6)
                table.add_column("Supp", justify="center", width=6)
                table.add_column("Sources", justify="center", width=7)
                table.add_column("Indicators", max_width=25)

                for r in records:
                    title = r.article.title[:47] + "..." if r.article and len(r.article.title) > 50 else (r.article.title if r.article else "N/A")

                    # Color code scores
                    legit_style = "green" if r.legitimacy_rating >= 7 else "yellow" if r.legitimacy_rating >= 5 else "red"
                    supp_style = "red" if r.suppression_likelihood >= 7 else "yellow" if r.suppression_likelihood >= 5 else "green"

                    table.add_row(
                        str(r.id),
                        title,
                        f"[{legit_style}]{r.legitimacy_rating}/10[/{legit_style}]",
                        f"[{supp_style}]{r.suppression_likelihood}/10[/{supp_style}]",
                        str(r.source_count),
                        ", ".join(r.indicators[:3]) if r.indicators else "-",
                    )

                console.print(table)
                console.print(f"\n[dim]Showing {len(records)} records. Use --export to save full details.[/dim]")

    asyncio.run(_list())


@app.command("suppression-detail")
def suppression_detail(
    article_id: int = typer.Argument(..., help="Article ID to show suppression analysis for"),
):
    """Show detailed suppression analysis for an article."""
    from noremo.db.models import SuppressedNews

    async def _detail():
        async with get_session() as session:
            # Get suppression record
            result = await session.execute(
                select(SuppressedNews).where(SuppressedNews.article_id == article_id)
            )
            record = result.scalar_one_or_none()

            if not record:
                print_warning(f"No suppression analysis found for article {article_id}")
                print_info("Run 'noremo analyze-suppression' to analyze articles")
                return

            # Load article
            await session.refresh(record, ["article"])

            console.print(f"\n[bold]Suppression Analysis for Article #{article_id}[/bold]")
            console.print(f"Title: [cyan]{record.article.title}[/cyan]")
            console.print(f"URL: {record.article.url}")
            console.print(f"Analyzed: {record.analyzed_at}")

            console.print(f"\n[bold]Scores:[/bold]")
            console.print(f"  Legitimacy Rating: [{'green' if record.legitimacy_rating >= 7 else 'yellow' if record.legitimacy_rating >= 5 else 'red'}]{record.legitimacy_rating}/10[/]")
            console.print(f"  Suppression Likelihood: [{'red' if record.suppression_likelihood >= 7 else 'yellow' if record.suppression_likelihood >= 5 else 'green'}]{record.suppression_likelihood}/10[/]")

            console.print(f"\n[bold]Legitimacy Components:[/bold]")
            console.print(f"  Source Credibility: {record.source_credibility_score:.2f}")
            console.print(f"  Corroboration: {record.corroboration_score:.2f}")
            console.print(f"  Content Quality: {record.content_quality_score:.2f}")
            console.print(f"  Verifiability: {record.verifiability_score:.2f}")
            console.print(f"  Consistency: {record.consistency_score:.2f}")

            console.print(f"\n[bold]Coverage Analysis:[/bold]")
            console.print(f"  Source Count: {record.source_count}")
            console.print(f"  Coverage Breadth: {record.coverage_breadth_score:.2%}")

            if record.indicators:
                console.print(f"\n[bold]Suppression Indicators:[/bold]")
                for ind in record.indicators:
                    console.print(f"  [yellow]• {ind}[/yellow]")

            if record.keywords:
                console.print(f"\n[bold]Keywords:[/bold]")
                console.print(f"  {', '.join(record.keywords[:15])}")

            if record.notes:
                console.print(f"\n[bold]Analysis Notes:[/bold]")
                console.print(f"  [dim]{record.notes}[/dim]")

    asyncio.run(_detail())


if __name__ == "__main__":
    app()
