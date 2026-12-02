"""Gửi email giao dịch (xác minh, đặt lại mật khẩu).

Có SMTP_HOST thì gửi qua SMTP; không có thì chỉ ghi nội dung ra log để thử cục bộ.
`outbox` giữ vài thư gần nhất trong bộ nhớ (test đọc từ đây). Gửi chạy ở luồng riêng, không làm chậm request.
"""
import logging
import smtplib
import threading
from dataclasses import dataclass
from email.message import EmailMessage

from .config import get_settings

log = logging.getLogger("uvicorn.error")


@dataclass
class Mail:
    to: str
    subject: str
    body: str


outbox: list[Mail] = []


def _deliver(mail: Mail) -> None:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = s.smtp_from or s.smtp_user
    msg["To"] = mail.to
    msg["Subject"] = mail.subject
    msg.set_content(mail.body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            if s.smtp_starttls:
                smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
    except (OSError, smtplib.SMTPException) as e:
        log.error("Không gửi được email tới %s: %s", mail.to, e)


def send(to: str, subject: str, body: str) -> None:
    mail = Mail(to, subject, body)
    outbox.append(mail)
    del outbox[:-50]
    if not get_settings().smtp_host:
        log.warning("[email chưa cấu hình SMTP] tới %s — %s\n%s", to, subject, body)
        return
    threading.Thread(target=_deliver, args=(mail,), daemon=True, name="mail").start()
