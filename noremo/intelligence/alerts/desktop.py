"""macOS desktop notifications."""

import platform
import subprocess
from typing import Optional


class DesktopNotifier:
    """Send desktop notifications on macOS."""

    @staticmethod
    def is_supported() -> bool:
        """Check if desktop notifications are supported."""
        return platform.system() == "Darwin"

    @staticmethod
    def notify(
        title: str,
        message: str,
        subtitle: Optional[str] = None,
        sound: bool = True,
        sound_name: str = "Glass",
    ) -> bool:
        """Send a desktop notification.

        Args:
            title: Notification title
            message: Notification body
            subtitle: Optional subtitle
            sound: Whether to play a sound
            sound_name: Name of sound to play (Glass, Ping, Pop, etc.)

        Returns:
            True if notification was sent successfully
        """
        if not DesktopNotifier.is_supported():
            return False

        # Build AppleScript
        script_parts = [f'display notification "{message}"']
        script_parts.append(f'with title "{title}"')

        if subtitle:
            script_parts.append(f'subtitle "{subtitle}"')

        if sound:
            script_parts.append(f'sound name "{sound_name}"')

        script = " ".join(script_parts)

        try:
            subprocess.run(
                ["osascript", "-e", script],
                check=True,
                capture_output=True,
                timeout=5,
            )
            return True
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return False

    @staticmethod
    def notify_suppression(
        article_title: str,
        suppression_score: int,
        legitimacy_score: int,
        source_name: str,
    ) -> bool:
        """Send a notification about potential suppression.

        Args:
            article_title: Title of the article
            suppression_score: Suppression likelihood (1-10)
            legitimacy_score: Legitimacy rating (1-10)
            source_name: Name of the source

        Returns:
            True if notification was sent
        """
        # Truncate title if too long
        if len(article_title) > 80:
            article_title = article_title[:77] + "..."

        title = "Potential News Suppression Detected"
        subtitle = f"Suppression: {suppression_score}/10 | Legitimacy: {legitimacy_score}/10"
        message = f"{article_title}\nSource: {source_name}"

        return DesktopNotifier.notify(
            title=title,
            message=message,
            subtitle=subtitle,
            sound=True,
            sound_name="Sosumi",  # More attention-grabbing sound
        )

    @staticmethod
    def notify_removal(
        article_title: str,
        removal_type: str,
        source_name: str,
    ) -> bool:
        """Send a notification about article removal.

        Args:
            article_title: Title of the removed article
            removal_type: Type of removal (http_404, redirect, etc.)
            source_name: Name of the source

        Returns:
            True if notification was sent
        """
        if len(article_title) > 80:
            article_title = article_title[:77] + "..."

        title = "Article Removed"
        subtitle = f"Type: {removal_type}"
        message = f"{article_title}\nSource: {source_name}"

        return DesktopNotifier.notify(
            title=title,
            message=message,
            subtitle=subtitle,
            sound=True,
        )
