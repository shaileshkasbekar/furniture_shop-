import logging
import smtplib
from email.message import EmailMessage

from flask import current_app

log = logging.getLogger(__name__)


def send_email(to, subject, body):
    """Send a plain-text email via SMTP. Returns True if sent.

    Without MAIL_SERVER configured:
      * development/testing: the message is printed to the local console so the flow can be tested;
      * production: nothing is sent and a warning (without the message content) is logged.
    """
    config = current_app.config
    if not config.get("MAIL_SERVER"):
        if current_app.debug or current_app.testing:
            print(f"\n----- DEV EMAIL to {to} -----\nSubject: {subject}\n\n{body}\n-----------------------------\n",
                  flush=True)
        else:
            log.warning("MAIL_SERVER is not configured; email '%s' was not sent.", subject)
        return False

    message = EmailMessage()
    message["From"] = config["MAIL_DEFAULT_SENDER"]
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(config["MAIL_SERVER"], config["MAIL_PORT"], timeout=15) as smtp:
            if config.get("MAIL_USE_TLS"):
                smtp.starttls()
            if config.get("MAIL_USERNAME"):
                smtp.login(config["MAIL_USERNAME"], config["MAIL_PASSWORD"])
            smtp.send_message(message)
        return True
    except (smtplib.SMTPException, OSError):
        log.exception("Sending email '%s' failed", subject)
        return False
