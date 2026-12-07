"""Robin's plans and Paystack checkout, priced in naira.

Prices and limits follow "Robin plans draft: Free, Pro and Max" (6 Dec 2026). They are
draft numbers for the pilot; the pilot's real cost per user sets the final ones.

Pro and Max are sold as prepaid periods (a week or a month), never as a stored balance:
the architecture doc notes Paystack's recurring billing may work for cards only, while
bank transfer and USSD don't renew. Robin never touches the person's money beyond its
own subscription.

Paystack stays switched off until `PAYSTACK_SECRET_KEY` is set as a server secret. Until
then checkout says payments aren't on yet, and test accounts can try Pro and Max for free.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Any, Callable, Literal

Period = Literal["week", "month"]
PERIOD_DAYS = {"week": 7, "month": 30}

# Prices in kobo (100 kobo = 1 naira), the unit Paystack charges in.
PRICES_KOBO: dict[str, dict[str, int]] = {
    "pro": {"month": 1_450_000, "week": 390_000},
    "max": {"month": 3_500_000, "week": 950_000},
}

PLAN_INFO: list[dict[str, Any]] = [
    {"id": "free", "name": "Free", "price": "₦0", "per": "Free for as long as you like",
     "items": ["1 goal", "3 automations", "5 reminders at a time", "Morning brief and evening report",
               "35 WhatsApp replies a day", "Connect 2 apps"]},
    {"id": "pro", "name": "Pro", "price": "₦14,500", "per": "a month, or ₦3,900 a week",
     "month": "₦14,500", "week": "₦3,900",
     "items": ["5 goals", "15 automations", "50 reminders at a time", "Smarter drafting and planning",
               "100 WhatsApp replies a day", "Connect 6 apps", "Voice notes when they arrive", "Email support"]},
    {"id": "max", "name": "Max", "price": "₦35,000", "per": "a month, or ₦9,500 a week",
     "month": "₦35,000", "week": "₦9,500",
     "items": ["Unlimited goals and automations", "Unlimited reminders", "Robin's strongest brain for most work",
               "300 WhatsApp replies a day", "Connect all your apps", "Stock tracking and reports",
               "Business WhatsApp, handed to you when needed", "Priority support on WhatsApp"]},
]
DRAFT_NOTE = "Draft prices. We'll confirm them before launch."

SCHEMA = """
CREATE TABLE IF NOT EXISTS payments (
  reference TEXT PRIMARY KEY, user_id TEXT NOT NULL, plan TEXT NOT NULL, period TEXT NOT NULL,
  amount_kobo INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'started',
  created_at TEXT NOT NULL, paid_at TEXT);
"""

PAYSTACK = "https://api.paystack.co"


class BillingError(Exception):
    """Safe to show the person."""


class PaymentsOff(BillingError):
    pass


def paystack_key() -> str | None:
    return os.environ.get("PAYSTACK_SECRET_KEY") or None


def _requests_http(method: str, url: str, key: str, body: dict | None = None) -> dict[str, Any]:
    import requests
    r = requests.request(method, url, json=body, timeout=20,
                         headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    return r.json()


Http = Callable[[str, str, str, "dict | None"], dict[str, Any]]


class Billing:
    def __init__(self, conn: sqlite3.Connection, *, key: Callable[[], str | None] = paystack_key,
                 http: Http = _requests_http, callback_url: str | None = None):
        self.conn, self.key, self.http = conn, key, http
        self.callback_url = callback_url or os.environ.get("PAYSTACK_CALLBACK_URL") or None
        conn.executescript(SCHEMA)
        conn.commit()

    @property
    def on(self) -> bool:
        return bool(self.key())

    def checkout(self, user_id: str, plan: str, period: Period, email: str, now: datetime) -> dict[str, Any]:
        """Starts a Paystack payment and returns the page the person pays on."""
        if plan not in PRICES_KOBO or period not in PERIOD_DAYS:
            raise BillingError("Pick Pro or Max, for a week or a month.")
        key = self.key()
        if not key:
            raise PaymentsOff("Payments aren't switched on yet. You can start on Free and move up later.")
        if not email or "@" not in email:
            raise BillingError("Paystack needs an email address for your receipt.")
        amount = PRICES_KOBO[plan][period]
        reference = f"robin_{uuid.uuid4().hex[:20]}"
        body: dict[str, Any] = {"email": email, "amount": amount, "currency": "NGN", "reference": reference,
                                "metadata": {"user_id": user_id, "plan": plan, "period": period}}
        if self.callback_url:
            body["callback_url"] = self.callback_url
        res = self.http("POST", f"{PAYSTACK}/transaction/initialize", key, body)
        if not res.get("status"):
            raise BillingError("Paystack couldn't start the payment. Please try again.")
        with self.conn:
            self.conn.execute("INSERT INTO payments (reference, user_id, plan, period, amount_kobo, created_at) "
                              "VALUES (?,?,?,?,?,?)", (reference, user_id, plan, period, amount, now.isoformat()))
        return {"reference": reference, "authorization_url": res["data"]["authorization_url"]}

    def _apply(self, reference: str, data: dict[str, Any], now: datetime) -> dict[str, Any] | None:
        """Marks a payment paid once Paystack confirms it, checking it matches what we asked for."""
        row = self.conn.execute("SELECT user_id, plan, period, amount_kobo, status FROM payments WHERE reference=?",
                                (reference,)).fetchone()
        if row is None:
            return None
        user_id, plan, period, amount, status = row
        if status == "paid":
            return {"user_id": user_id, "plan": plan, "period": period, "new": False}
        if data.get("status") != "success" or int(data.get("amount", 0)) != amount \
                or (data.get("currency") or "NGN") != "NGN":
            return None
        with self.conn:
            self.conn.execute("UPDATE payments SET status='paid', paid_at=? WHERE reference=?",
                              (now.isoformat(), reference))
        return {"user_id": user_id, "plan": plan, "period": period, "new": True}

    def verify(self, reference: str, user_id: str, now: datetime) -> dict[str, Any] | None:
        """Asks Paystack whether a payment went through (the app calls this after the pay page)."""
        key = self.key()
        if not key:
            raise PaymentsOff("Payments aren't switched on yet.")
        owner = self.conn.execute("SELECT user_id FROM payments WHERE reference=?", (reference,)).fetchone()
        if owner is None or owner[0] != user_id:
            raise BillingError("We couldn't find that payment.")
        res = self.http("GET", f"{PAYSTACK}/transaction/verify/{reference}", key, None)
        return self._apply(reference, res.get("data") or {}, now) if res.get("status") else None

    def webhook(self, raw: bytes, signature: str, now: datetime) -> dict[str, Any] | None:
        """Paystack's charge.success event. Signed with HMAC-SHA512 of the body using the secret key."""
        key = self.key()
        if not key:
            raise PaymentsOff("Payments aren't switched on yet.")
        expected = hmac.new(key.encode(), raw, hashlib.sha512).hexdigest()
        if not hmac.compare_digest(expected, signature or ""):
            raise BillingError("Bad signature.")
        event = json.loads(raw)
        if event.get("event") != "charge.success":
            return None
        data = event.get("data") or {}
        return self._apply(str(data.get("reference", "")), data, now)


def period_end(current: str | None, period: str, now: datetime) -> datetime:
    """A new period starts when the current one ends, so paying early never loses days."""
    start = max(now, datetime.fromisoformat(current)) if current else now
    return start + timedelta(days=PERIOD_DAYS[period])
