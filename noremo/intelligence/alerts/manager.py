"""Alert manager for routing and deduplication."""

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from noremo.config import settings
from noremo.db.models import AlertEvent, Article, SuppressedNews
from noremo.intelligence.alerts.desktop import DesktopNotifier
from noremo.intelligence.alerts.webhook import WebhookSender


class AlertManager:
    """Manages alert routing, sending, and deduplication."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def should_alert(
        self,
        article_id: int,
        channel: str,
        cooldown_minutes: Optional[int] = None,
    ) -> bool:
        """Check if an alert should be sent (respecting cooldown).

        Args:
            article_id: The article ID
            channel: Alert channel (desktop, slack, discord)
            cooldown_minutes: Override for cooldown period

        Returns:
            True if alert should be sent
        """
        if not settings.alerts_enabled:
            return False

        cooldown = cooldown_minutes or settings.alert_cooldown_minutes
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=cooldown)

        stmt = select(AlertEvent).where(
            AlertEvent.article_id == article_id,
            AlertEvent.channel == channel,
            AlertEvent.sent_at >= cutoff,
            AlertEvent.success == True,
        )
        result = await self.session.execute(stmt)
        recent_alert = result.scalar_one_or_none()

        return recent_alert is None

    async def log_alert(
        self,
        article_id: int,
        alert_type: str,
        channel: str,
        success: bool,
        payload: Optional[dict] = None,
        error_message: Optional[str] = None,
    ) -> AlertEvent:
        """Log an alert event to the database.

        Args:
            article_id: The article ID
            alert_type: Type of alert (suppression, removal)
            channel: Alert channel
            success: Whether the alert was sent successfully
            payload: Optional alert payload
            error_message: Optional error message if failed

        Returns:
            Created AlertEvent
        """
        event = AlertEvent(
            article_id=article_id,
            alert_type=alert_type,
            channel=channel,
            success=success,
            payload=payload,
            error_message=error_message,
        )
        self.session.add(event)
        await self.session.commit()
        return event

    async def send_suppression_alert(
        self,
        article: Article,
        suppressed_news: SuppressedNews,
    ) -> dict[str, bool]:
        """Send suppression alerts to all configured channels.

        Args:
            article: The article
            suppressed_news: The suppression analysis

        Returns:
            Dict mapping channel to success status
        """
        results = {}
        source_name = article.source.name if article.source else "Unknown"

        # Check thresholds
        if suppressed_news.suppression_likelihood < settings.alert_min_suppression:
            return results
        if suppressed_news.legitimacy_rating < settings.alert_min_legitimacy:
            return results

        # Desktop notification
        if settings.desktop_notifications:
            if await self.should_alert(article.id, "desktop"):
                success = DesktopNotifier.notify_suppression(
                    article_title=article.title,
                    suppression_score=suppressed_news.suppression_likelihood,
                    legitimacy_score=suppressed_news.legitimacy_rating,
                    source_name=source_name,
                )
                results["desktop"] = success
                await self.log_alert(
                    article_id=article.id,
                    alert_type="suppression",
                    channel="desktop",
                    success=success,
                )

        # Slack webhook
        if settings.slack_webhook_url:
            if await self.should_alert(article.id, "slack"):
                webhook_results = await WebhookSender.send_suppression_alert(
                    slack_url=settings.slack_webhook_url,
                    discord_url=None,
                    article_title=article.title,
                    article_url=article.url,
                    suppression_score=suppressed_news.suppression_likelihood,
                    legitimacy_score=suppressed_news.legitimacy_rating,
                    source_name=source_name,
                    summary=suppressed_news.llm_summary,
                )
                if "slack" in webhook_results:
                    result = webhook_results["slack"]
                    results["slack"] = result.success
                    await self.log_alert(
                        article_id=article.id,
                        alert_type="suppression",
                        channel="slack",
                        success=result.success,
                        error_message=result.error,
                    )

        # Discord webhook
        if settings.discord_webhook_url:
            if await self.should_alert(article.id, "discord"):
                webhook_results = await WebhookSender.send_suppression_alert(
                    slack_url=None,
                    discord_url=settings.discord_webhook_url,
                    article_title=article.title,
                    article_url=article.url,
                    suppression_score=suppressed_news.suppression_likelihood,
                    legitimacy_score=suppressed_news.legitimacy_rating,
                    source_name=source_name,
                    summary=suppressed_news.llm_summary,
                )
                if "discord" in webhook_results:
                    result = webhook_results["discord"]
                    results["discord"] = result.success
                    await self.log_alert(
                        article_id=article.id,
                        alert_type="suppression",
                        channel="discord",
                        success=result.success,
                        error_message=result.error,
                    )

        return results

    async def send_removal_alert(
        self,
        article: Article,
        removal_type: str,
    ) -> dict[str, bool]:
        """Send removal alerts to all configured channels.

        Args:
            article: The removed article
            removal_type: Type of removal

        Returns:
            Dict mapping channel to success status
        """
        results = {}
        source_name = article.source.name if article.source else "Unknown"

        # Desktop notification
        if settings.desktop_notifications:
            if await self.should_alert(article.id, "desktop"):
                success = DesktopNotifier.notify_removal(
                    article_title=article.title,
                    removal_type=removal_type,
                    source_name=source_name,
                )
                results["desktop"] = success
                await self.log_alert(
                    article_id=article.id,
                    alert_type="removal",
                    channel="desktop",
                    success=success,
                )

        # Slack webhook
        if settings.slack_webhook_url:
            if await self.should_alert(article.id, "slack"):
                webhook_results = await WebhookSender.send_removal_alert(
                    slack_url=settings.slack_webhook_url,
                    discord_url=None,
                    article_title=article.title,
                    article_url=article.url,
                    removal_type=removal_type,
                    source_name=source_name,
                )
                if "slack" in webhook_results:
                    result = webhook_results["slack"]
                    results["slack"] = result.success
                    await self.log_alert(
                        article_id=article.id,
                        alert_type="removal",
                        channel="slack",
                        success=result.success,
                        error_message=result.error,
                    )

        # Discord webhook
        if settings.discord_webhook_url:
            if await self.should_alert(article.id, "discord"):
                webhook_results = await WebhookSender.send_removal_alert(
                    slack_url=None,
                    discord_url=settings.discord_webhook_url,
                    article_title=article.title,
                    article_url=article.url,
                    removal_type=removal_type,
                    source_name=source_name,
                )
                if "discord" in webhook_results:
                    result = webhook_results["discord"]
                    results["discord"] = result.success
                    await self.log_alert(
                        article_id=article.id,
                        alert_type="removal",
                        channel="discord",
                        success=result.success,
                        error_message=result.error,
                    )

        return results

    async def test_alerts(self) -> dict[str, bool]:
        """Send test alerts to all configured channels.

        Returns:
            Dict mapping channel to success status
        """
        results = {}

        # Test desktop
        if settings.desktop_notifications:
            success = DesktopNotifier.notify(
                title="Noremo Test Alert",
                message="This is a test notification from Noremo.",
                subtitle="Alert system is working!",
            )
            results["desktop"] = success

        # Test Slack
        if settings.slack_webhook_url:
            result = await WebhookSender.send_slack(
                webhook_url=settings.slack_webhook_url,
                title="🧪 Noremo Test Alert",
                message="This is a test notification from Noremo.\nYour Slack webhook is configured correctly!",
                color="#00ff00",
            )
            results["slack"] = result.success

        # Test Discord
        if settings.discord_webhook_url:
            result = await WebhookSender.send_discord(
                webhook_url=settings.discord_webhook_url,
                title="🧪 Noremo Test Alert",
                message="This is a test notification from Noremo.\nYour Discord webhook is configured correctly!",
                color=65280,  # Green
            )
            results["discord"] = result.success

        return results

    async def get_alert_history(
        self,
        limit: int = 50,
        channel: Optional[str] = None,
    ) -> list[AlertEvent]:
        """Get recent alert history.

        Args:
            limit: Maximum number of alerts to return
            channel: Optional filter by channel

        Returns:
            List of AlertEvent records with articles eager-loaded
        """
        from sqlalchemy.orm import selectinload

        # Eager load article relationship to avoid N+1 queries
        stmt = (
            select(AlertEvent)
            .options(selectinload(AlertEvent.article))
            .order_by(AlertEvent.sent_at.desc())
            .limit(limit)
        )

        if channel:
            stmt = stmt.where(AlertEvent.channel == channel)

        result = await self.session.execute(stmt)
        return list(result.scalars().all())
