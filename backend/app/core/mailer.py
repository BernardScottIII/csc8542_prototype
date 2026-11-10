"""Builds and sends the notification email over SMTP (Mailpit in dev)."""

import smtplib
import socket
from email.message import EmailMessage
from html import escape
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
    msg.add_alternative(_html(job, who, old, new), subtype="html")
    return msg


_STATUS_COLORS = {"out": "#c62828", "ir": "#c62828", "pup": "#c62828", "doubtful": "#ef6c00",
                  "questionable": "#f9a825", "healthy": "#2e7d32"}


def _badge(status: str) -> str:
    color = _STATUS_COLORS.get(status.lower(), "#546e7a")
    return (f'<span style="background:{color};color:#fff;padding:2px 10px;border-radius:12px;'
            f'font-weight:600;font-size:13px">{escape(status)}</span>')


def _html(job: NotificationJob, who: str, old: str, new: str) -> str:
    note = "" if job.summary_ok else (
        '<p style="color:#78909c;font-size:12px;margin:8px 0 0">'
        "AI summary unavailable; showing the raw status change.</p>")
    return f"""\
<div style="font-family:Segoe UI,Arial,sans-serif;max-width:560px;margin:0 auto;color:#263238">
  <div style="background:#1b5e20;color:#fff;padding:16px 20px;border-radius:8px 8px 0 0">
    <div style="font-size:12px;letter-spacing:1px;opacity:.8">FANTASY FOOTBALL MANAGER</div>
    <div style="font-size:20px;font-weight:600;margin-top:4px">Injury update</div>
  </div>
  <div style="border:1px solid #cfd8dc;border-top:0;padding:20px;border-radius:0 0 8px 8px">
    <p style="margin:0 0 16px">Hi {escape(job.to_name)}, a player you follow has a new injury status.</p>
    <div style="font-size:18px;font-weight:600">{escape(who)}</div>
    <div style="margin:10px 0 18px">{_badge(old)} &nbsp;&rarr;&nbsp; {_badge(new)}</div>
    <div style="background:#f5f7f8;border-left:4px solid #1b5e20;padding:12px 14px;border-radius:4px">
      <div style="font-size:12px;color:#607d8b;margin-bottom:6px">SUMMARY</div>
      <div style="line-height:1.5">{escape(job.summary)}</div>{note}
    </div>
    <p style="color:#90a4ae;font-size:12px;margin:18px 0 0">
      Detected {job.detected_at:%Y-%m-%d %H:%M} UTC &middot; event {escape(job.event_id[:8])}</p>
  </div>
</div>"""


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
