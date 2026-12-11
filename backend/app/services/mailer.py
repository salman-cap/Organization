from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Protocol

from app.core.config import settings


class Mailer(Protocol):
    @property
    def exposes_action_link(self) -> bool: ...

    @property
    def can_deliver_to_user(self) -> bool: ...

    def send_action_link(self, recipient: str, subject: str, action_url: str) -> None: ...

    def send_notification(self, recipient: str, subject: str, body: str) -> None: ...


class ConsoleMailer:
    @property
    def exposes_action_link(self) -> bool:
        return False

    @property
    def can_deliver_to_user(self) -> bool:
        return True

    def send_action_link(self, recipient: str, subject: str, action_url: str) -> None:
        print(f"[development mail] To: {recipient}\nSubject: {subject}\n{action_url}")

    def send_notification(self, recipient: str, subject: str, body: str) -> None:
        print(f"[development mail] To: {recipient}\nSubject: {subject}\n{body}")


class AdminLinkMailer:
    @property
    def exposes_action_link(self) -> bool:
        return True

    @property
    def can_deliver_to_user(self) -> bool:
        return False

    def send_action_link(self, recipient: str, subject: str, action_url: str) -> None:
        del recipient, subject, action_url

    def send_notification(self, recipient: str, subject: str, body: str) -> None:
        del recipient, subject, body  # no transport configured: nothing can be sent


class SMTPMailer:
    @property
    def exposes_action_link(self) -> bool:
        return False

    @property
    def can_deliver_to_user(self) -> bool:
        return True

    def send_action_link(self, recipient: str, subject: str, action_url: str) -> None:
        if not settings.smtp_host or not settings.smtp_from_email:
            raise RuntimeError("SMTP host and sender address must be configured.")

        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = settings.smtp_from_email
        message["To"] = recipient
        message.set_content(
            f"{subject}\n\nComplete this action using the link below:\n{action_url}"
        )

        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            if settings.smtp_username:
                if settings.smtp_password is None:
                    raise RuntimeError("SMTP password is required when SMTP username is set.")
                smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
            smtp.send_message(message)

    def send_notification(self, recipient: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = settings.smtp_from_email or ""
        message["To"] = recipient
        message.set_content(body)
        _smtp_send(message)


def _smtp_send(message: EmailMessage) -> None:
    if not settings.smtp_host or not settings.smtp_from_email:
        raise RuntimeError("SMTP host and sender address must be configured.")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        if settings.smtp_use_tls:
            smtp.starttls()
        if settings.smtp_username:
            if settings.smtp_password is None:
                raise RuntimeError("SMTP password is required when SMTP username is set.")
            smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        smtp.send_message(message)


def get_mailer() -> Mailer:
    if settings.smtp_host and settings.smtp_from_email:
        return SMTPMailer()
    if settings.environment.strip().lower() in {"development", "dev", "test"}:
        return ConsoleMailer()
    return AdminLinkMailer()
