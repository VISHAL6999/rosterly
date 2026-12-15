"""Verification delivery over certificate-verified SMTP TLS. No console bypass."""

import os
import smtplib
import ssl
import certifi
from pathlib import Path
from email.message import EmailMessage
from email.utils import formatdate, make_msgid


class DeliveryError(RuntimeError):
    pass


class SMTPMailer:
    def __init__(self, origin):
        self.origin = origin
        self.host = os.getenv("ROSTERLY_SMTP_HOST", "").strip()
        self.mode = os.getenv("ROSTERLY_SMTP_TLS", "starttls")
        if self.mode not in ("starttls", "ssl"):
            raise ValueError(
                "ROSTERLY_SMTP_TLS must be starttls or ssl; plaintext mail is disabled."
            )
        self.port = int(
            os.getenv("ROSTERLY_SMTP_PORT", "465" if self.mode == "ssl" else "587")
        )
        self.user = os.getenv("ROSTERLY_SMTP_USER", "")
        secret = os.getenv("ROSTERLY_SMTP_PASSWORD_FILE")
        self.password = (
            Path(secret).read_text().rstrip("\r\n")
            if secret
            else os.getenv("ROSTERLY_SMTP_PASSWORD", "")
        )
        self.sender = os.getenv("ROSTERLY_MAIL_FROM", "").strip()
        self.ready = bool(self.host and self.sender and self.user and self.password)
        if self.sender and (
            "\n" in self.sender
            or "\r" in self.sender
            or self.sender.count("@") != 1
            or "<" in self.sender
            or ">" in self.sender
        ):
            raise ValueError(
                "ROSTERLY_MAIL_FROM must be a single sender address without display-name syntax."
            )

    def require_ready(self):
        if not self.ready:
            raise DeliveryError(
                "Corporate email verification is required. The administrator must configure SMTP delivery before accounts can be created or verified."
            )

    def check_connection(self):
        """Authenticate over verified TLS without sending mail or creating accounts."""
        self.require_ready()
        context = ssl.create_default_context(cafile=certifi.where())
        try:
            if self.mode == "ssl":
                with smtplib.SMTP_SSL(
                    self.host, self.port, timeout=15, context=context
                ) as smtp:
                    smtp.login(self.user, self.password)
                    status, _ = smtp.noop()
            else:
                with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
                    smtp.ehlo()
                    smtp.starttls(context=context)
                    smtp.ehlo()
                    smtp.login(self.user, self.password)
                    status, _ = smtp.noop()
            if status != 250:
                raise DeliveryError(
                    "SMTP did not confirm readiness. Ask your email administrator to check the service."
                )
        except (OSError, smtplib.SMTPException):
            raise DeliveryError(
                "SMTP connection or authentication failed. Check the host, TLS mode and app password privately. No email was sent."
            ) from None

    def send_code(self, recipient, code):
        """A 6-digit code for confirming an access change in Rosterly."""
        self.require_ready()
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = recipient
        message["Subject"] = f"Your Rosterly code: {code}"
        message["Date"] = formatdate(localtime=False)
        message["Message-ID"] = make_msgid()
        message.set_content(
            f"Your Rosterly verification code is {code}\n\nIt expires in 10 minutes and works once.\n"
            "If you did not try to change access in Rosterly, change your password now and tell your IT team.\n"
        )
        self._deliver(message, "The code email could not be sent. Try again, or use another method.")

    def send_invite(self, recipient, subject, body):
        """Welcome invite to join the company's Rosterly workspace."""
        self.require_ready()
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = recipient
        message["Subject"] = subject
        message["Date"] = formatdate(localtime=False)
        message["Message-ID"] = make_msgid()
        message.set_content(body)
        self._deliver(message, "The invite email could not be sent. Try again later.")

    def _deliver(self, message, failure):
        context = ssl.create_default_context(cafile=certifi.where())
        try:
            if self.mode == "ssl":
                with smtplib.SMTP_SSL(self.host, self.port, timeout=15, context=context) as smtp:
                    smtp.login(self.user, self.password)
                    smtp.send_message(message)
            else:
                with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
                    smtp.ehlo()
                    smtp.starttls(context=context)
                    smtp.ehlo()
                    smtp.login(self.user, self.password)
                    smtp.send_message(message)
        except (OSError, smtplib.SMTPException):
            raise DeliveryError(failure) from None

    def send_verification(self, recipient, token):
        self.require_ready()
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = recipient
        message["Subject"] = "Verify your corporate email for Rosterly"
        message["Date"] = formatdate(localtime=False)
        message["Message-ID"] = make_msgid()
        link = self.origin + "/#verify=" + token
        message.set_content(
            "Confirm access to your corporate mailbox to activate your Rosterly account.\n\n"
            + link
            + "\n\nThis link expires in 30 minutes and works once. Open it and choose Verify email.\nIf you did not request this account, ignore this message. No access is granted without verification.\n"
        )
        context = ssl.create_default_context(cafile=certifi.where())
        try:
            if self.mode == "ssl":
                with smtplib.SMTP_SSL(
                    self.host, self.port, timeout=15, context=context
                ) as smtp:
                    smtp.login(self.user, self.password)
                    smtp.send_message(message)
            else:
                with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
                    smtp.ehlo()
                    smtp.starttls(context=context)
                    smtp.ehlo()
                    smtp.login(self.user, self.password)
                    smtp.send_message(message)
        except (OSError, smtplib.SMTPException):
            # Do not expose upstream errors, credentials, addresses, or link tokens in logs.
            raise DeliveryError(
                "The verification email could not be sent. Contact the administrator or try resending later. Your account remains locked."
            ) from None
