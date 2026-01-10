"""Webhook notifications for Slack and Discord."""

from dataclasses import dataclass
from typing import Optional

import httpx


@dataclass
class WebhookResult:
    """Result of sending a webhook."""

    success: bool
    status_code: Optional[int] = None
    error: Optional[str] = None


class WebhookSender:
    """Send notifications via webhooks."""

    @staticmethod
    async def send_slack(
        webhook_url: str,
        title: str,
        message: str,
        url: Optional[str] = None,
        color: str = "#ff0000",
        fields: Optional[list[dict]] = None,
    ) -> WebhookResult:
        """Send a Slack webhook notification.

        Args:
            webhook_url: Slack incoming webhook URL
            title: Message title
            message: Message body
            url: Optional link URL
            color: Attachment color (hex)
            fields: Optional list of field dicts {title, value, short}

        Returns:
            WebhookResult indicating success/failure
        """
        blocks = [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": title, "emoji": True},
            },
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": message},
            },
        ]

        if url:
            blocks.append(
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": f"<{url}|View Article>"},
                }
            )

        payload = {
            "blocks": blocks,
            "attachments": [{"color": color}],
        }

        if fields:
            payload["attachments"][0]["fields"] = fields

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(webhook_url, json=payload)
                return WebhookResult(
                    success=response.status_code == 200,
                    status_code=response.status_code,
                )
        except Exception as e:
            return WebhookResult(success=False, error=str(e))

    @staticmethod
    async def send_discord(
        webhook_url: str,
        title: str,
        message: str,
        url: Optional[str] = None,
        color: int = 15158332,  # Red
        fields: Optional[list[dict]] = None,
    ) -> WebhookResult:
        """Send a Discord webhook notification.

        Args:
            webhook_url: Discord webhook URL
            title: Embed title
            message: Embed description
            url: Optional URL for the embed
            color: Embed color (integer)
            fields: Optional list of field dicts {name, value, inline}

        Returns:
            WebhookResult indicating success/failure
        """
        embed = {
            "title": title,
            "description": message,
            "color": color,
        }

        if url:
            embed["url"] = url

        if fields:
            embed["fields"] = fields

        payload = {"embeds": [embed]}

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(webhook_url, json=payload)
                # Discord returns 204 on success
                return WebhookResult(
                    success=response.status_code in (200, 204),
                    status_code=response.status_code,
                )
        except Exception as e:
            return WebhookResult(success=False, error=str(e))

    @staticmethod
    async def send_suppression_alert(
        slack_url: Optional[str],
        discord_url: Optional[str],
        article_title: str,
        article_url: str,
        suppression_score: int,
        legitimacy_score: int,
        source_name: str,
        summary: Optional[str] = None,
    ) -> dict[str, WebhookResult]:
        """Send suppression alert to all configured webhooks.

        Returns:
            Dict mapping channel name to result
        """
        results = {}

        message = f"**Source:** {source_name}\n"
        message += f"**Suppression Score:** {suppression_score}/10\n"
        message += f"**Legitimacy Score:** {legitimacy_score}/10"

        if summary:
            message += f"\n\n{summary}"

        if slack_url:
            results["slack"] = await WebhookSender.send_slack(
                webhook_url=slack_url,
                title=f"⚠️ Potential Suppression: {article_title[:50]}",
                message=message,
                url=article_url,
                color="#ff6600",
            )

        if discord_url:
            results["discord"] = await WebhookSender.send_discord(
                webhook_url=discord_url,
                title=f"⚠️ Potential Suppression: {article_title[:50]}",
                message=message,
                url=article_url,
                color=16744192,  # Orange
            )

        return results

    @staticmethod
    async def send_removal_alert(
        slack_url: Optional[str],
        discord_url: Optional[str],
        article_title: str,
        article_url: str,
        removal_type: str,
        source_name: str,
    ) -> dict[str, WebhookResult]:
        """Send removal alert to all configured webhooks.

        Returns:
            Dict mapping channel name to result
        """
        results = {}

        message = f"**Source:** {source_name}\n"
        message += f"**Removal Type:** {removal_type}\n"
        message += f"**URL:** {article_url}"

        if slack_url:
            results["slack"] = await WebhookSender.send_slack(
                webhook_url=slack_url,
                title=f"🗑️ Article Removed: {article_title[:50]}",
                message=message,
                url=article_url,
                color="#ff0000",
            )

        if discord_url:
            results["discord"] = await WebhookSender.send_discord(
                webhook_url=discord_url,
                title=f"🗑️ Article Removed: {article_title[:50]}",
                message=message,
                url=article_url,
                color=15158332,  # Red
            )

        return results
