"""Builds and sends the notification email over SMTP (Mailpit in dev)."""

import smtplib
import socket
from email.message import EmailMessage
from typing import Protocol

from app.core.contracts import NotificationJob


class Mailer(Protocol):
    def send(self, job: NotificationJob) -> None: ...


def build_message(job: NotificationJob, sender: str) -> EmailMessage:
    who = job.player_name
    tag = " ".join(x for x in (job.team, job.position) if x)
    if tag:
        who = f"{who} ({tag})"
    old, new = job.old_status or "Healthy", job.new_status or "Healthy"

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = f"{job.to_name} <{job.to_email}>"
    msg["Subject"] = f"Injury update: {who} {old} -> {new}"
    msg["X-Event-Id"] = job.event_id
    msg["X-Job-Id"] = job.job_id
    msg.set_content(
        f"Hi {job.to_name},\n\n"
        f"An injury status change was detected for a player you follow.\n\n"
        f"  Player: {who}\n"
        f"  Status: {old} -> {new}\n"
        f"  Detected: {job.detected_at:%Y-%m-%d %H:%M UTC}\n\n"
        f"Summary:\n{job.summary}\n\n"
        f"-- Fantasy Football Manager\n"
    )
    return msg


class SmtpMailer:
    def __init__(self, host: str, port: int, sender: str, timeout_s: float = 10.0):
        self._host, self._port, self._sender, self._timeout = host, port, sender, timeout_s
        # smtplib otherwise calls socket.getfqdn() per connection, which can take seconds.
        self._local_hostname = socket.gethostname()

    def send(self, job: NotificationJob) -> None:
        # One connection per message: simple and thread-safe across workers.
        with smtplib.SMTP(self._host, self._port, local_hostname=self._local_hostname,
                          timeout=self._timeout) as smtp:
            smtp.send_message(build_message(job, self._sender))
