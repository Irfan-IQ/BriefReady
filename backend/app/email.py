"""Minimal transactional email helper with an explicit dev-log fallback."""

from email.message import EmailMessage
import logging
import smtplib

from app.config import get_settings

logger = logging.getLogger("briefready.email")


def send_email(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    if not settings.smtp_host:
        # Dev-only fallback when SMTP is not configured; never used with secrets/passwords.
        logger.info("[DEV EMAIL] To: %s | Subject: %s\n%s", to, subject, body)
        return

    msg = EmailMessage()
    msg["From"] = settings.smtp_from_address
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_username or settings.smtp_port == 587:
            smtp.starttls()
        if settings.smtp_username and settings.smtp_password:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(msg)
