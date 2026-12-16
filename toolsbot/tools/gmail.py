"""Gmail tool: sends mail through Gmail SMTP with an app password.

Set GMAIL_ADDRESS and GMAIL_APP_PASSWORD in .env (Google Account -> Security
-> App passwords). Every email is shown in full on an approval card first.
"""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage

from ..config import env


def configured() -> bool:
    return bool(env("GMAIL_ADDRESS") and env("GMAIL_APP_PASSWORD"))


def send(to: str, subject: str, body: str) -> None:
    if not configured():
        raise RuntimeError("Gmail is not set up: add GMAIL_ADDRESS and GMAIL_APP_PASSWORD to .env")
    msg = EmailMessage()
    msg["From"] = env("GMAIL_ADDRESS")
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30) as s:
        s.login(env("GMAIL_ADDRESS"), env("GMAIL_APP_PASSWORD"))
        s.send_message(msg)
