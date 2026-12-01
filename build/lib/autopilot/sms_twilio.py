"""Twilio sender for phone sign-in codes (owner's choice, 28 Nov 2026).

Set these environment variables (never commit them):

    TWILIO_ACCOUNT_SID          starts with AC...
    TWILIO_AUTH_TOKEN
    TWILIO_MESSAGING_SERVICE_SID   recommended (starts with MG...), or
    TWILIO_FROM                    a Twilio number or approved sender ID

A Messaging Service is recommended for Nigeria: it picks a sender that Nigerian
networks accept and can hold a registered alphanumeric sender ID such as
"Autopilot". Delivery to Nigerian numbers can need that registration.
"""
from __future__ import annotations

import logging
import os
from typing import Any

from .auth import AuthError

log = logging.getLogger("autopilot.sms")


class TwilioSmsSender:
    def __init__(self, client: Any = None, *, messaging_service_sid: str | None = None,
                 from_: str | None = None):
        if client is None:
            from twilio.rest import Client
            client = Client(os.environ["TWILIO_ACCOUNT_SID"], os.environ["TWILIO_AUTH_TOKEN"])
        self.client = client
        self.messaging_service_sid = messaging_service_sid or os.environ.get("TWILIO_MESSAGING_SERVICE_SID")
        self.from_ = from_ or os.environ.get("TWILIO_FROM")
        if not (self.messaging_service_sid or self.from_):
            raise ValueError("Set TWILIO_MESSAGING_SERVICE_SID or TWILIO_FROM")

    def send(self, to: str, text: str) -> None:
        sender = ({"messaging_service_sid": self.messaging_service_sid} if self.messaging_service_sid
                  else {"from_": self.from_})
        try:
            msg = self.client.messages.create(to=to, body=text, **sender)
        except Exception as e:  # Twilio raises TwilioRestException; don't leak details to users
            # Log the error code only: the message body holds the sign-in code.
            log.error("SMS to %s failed: %s", to[:-4] + "****", getattr(e, "code", type(e).__name__))
            raise AuthError("We couldn't send the code. Please check the number and try again.") from e
        log.info("SMS queued to %s (%s)", to[:-4] + "****", getattr(msg, "sid", "?"))
