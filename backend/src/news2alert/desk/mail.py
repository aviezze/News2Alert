"""Alerts and codes by email: through the owner's own mail account (for Gmail: an app password), or over https with the
key of a mail service, because free hosts block the ports for mail."""

import asyncio
import html
import smtplib
import ssl
from email.message import EmailMessage

import httpx
import structlog

from ..config import Settings

log = structlog.get_logger()
SERVICE = "https://api.brevo.com/v3/smtp/email"


class Mail:
    def __init__(self, server: str, user: str, password: str, to: str, port: int = 465, connect=smtplib.SMTP_SSL,
                 key: str = "", service: str = SERVICE, web: httpx.AsyncBaseTransport | None = None):  # fmt: skip
        self._server, self._port, self._user, self._password, self._to = server, port, user, password, to or user
        self._connect, self._key, self._service, self._web = connect, key, service, web
        self.on = bool(user and (key or (server and password)))

    @classmethod
    def of(cls, settings: Settings) -> "Mail":
        password, key = settings.mail_password.get_secret_value(), settings.mail_key.get_secret_value()
        return cls(settings.mail_server, settings.mail_user, password, settings.mail_to, key=key,
                   service=settings.mail_service)  # fmt: skip

    def _send(self, text: str, to: str, subject: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._user, to, subject
        message.set_content(text)
        with self._connect(self._server, self._port, timeout=20, context=ssl.create_default_context()) as post:
            post.login(self._user, self._password)
            post.send_message(message)

    async def _over_https(self, text: str, to: str, subject: str) -> None:
        lines = "".join(f"<p>{html.escape(line)}</p>" for line in text.splitlines() if line)
        letter = {
            "sender": {"name": "News2Alert", "email": self._user}, "to": [{"email": to}], "subject": subject,
            "textContent": text, "htmlContent": f"<html><body>{lines}</body></html>",
        }  # fmt: skip
        async with httpx.AsyncClient(timeout=20, transport=self._web) as client:
            (await client.post(self._service, json=letter, headers={"api-key": self._key})).raise_for_status()

    async def send(self, text: str, to: str | None = None, subject: str | None = None) -> bool:
        """To the owner unless `to` says otherwise. Never raises: a lost message must not stop the alerts on the page."""
        if not self.on:
            return False
        words = text if subject else f"{text}\n\nPrices are delayed. Not investment advice."
        letter = words, to or self._to, (subject or f"News2Alert: {text.splitlines()[0]}")[:150]
        try:
            await (self._over_https(*letter) if self._key else asyncio.to_thread(self._send, *letter))
            return True
        except (OSError, smtplib.SMTPException, httpx.HTTPError) as error:
            log.warning("mail.not_sent", problem=type(error).__name__)
            return False
