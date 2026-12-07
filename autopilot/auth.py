"""Sign-in: Google or phone number, nothing else (owner's decision, 28 Nov 2026).

One account per person. An account can have a Google identity, a phone
identity, or both (link the second one while signed in). There are no
passwords.

- Phone: we text a 6-digit code. Codes expire after 10 minutes, allow 5 tries,
  and only the newest code works. A number can request a code at most once a
  minute and 5 times an hour, to stop abuse and SMS bills. Codes are stored
  hashed. Numbers are stored in E.164 form; local Nigerian numbers such as
  0803 123 4567 are understood.
- Google: the app signs in with Google and sends us the ID token. We verify it
  with Google's library against our OAuth client ID and require a verified email.

A successful sign-in returns a session token (random, stored hashed, 30 days).
Each new account is given its own instance database, which keeps every user's
data separate (System Architecture 2.4).

This is the control plane's accounts store. SQLite for the prototype; the
architecture plans PostgreSQL for it.
"""
from __future__ import annotations

import hashlib
import os
import hmac
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Protocol

import phonenumbers

from .gate import utcnow

CODE_TTL = timedelta(minutes=10)
CODE_ATTEMPTS = 5
RESEND_GAP = timedelta(minutes=1)
CODES_PER_HOUR = 5
SESSION_TTL = timedelta(days=30)
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}

# Google OAuth client IDs for Autopilot's apps (Google Cloud project 753844029234).
# These identify our apps; they are public and not secrets. A Google ID token is
# accepted only if it was issued to one of them. Android is added once the Android
# app has its signing key (SHA-1 fingerprint). Override with GOOGLE_CLIENT_IDS
# (comma-separated) in the environment.
GOOGLE_CLIENT_IDS = {
    "ios": "753844029234-jeuvccidckptssk0dm17059cant7t5ae.apps.googleusercontent.com",
    "web": "753844029234-8v1qot7m0amehf40u50p8vp700vgajcj.apps.googleusercontent.com",
}


def configured_google_client_ids() -> list[str]:
    raw = os.environ.get("GOOGLE_CLIENT_IDS", "")
    ids = [c.strip() for c in raw.split(",") if c.strip()]
    return ids or list(GOOGLE_CLIENT_IDS.values())


class AuthError(Exception):
    """Sign-in failed. The message is safe to show the user."""


class SmsSender(Protocol):
    def send(self, to: str, text: str) -> None: ...


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
    plan TEXT NOT NULL DEFAULT 'free', instance_path TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS identities (
    provider TEXT NOT NULL CHECK (provider IN ('phone', 'google', 'guest')),
    subject TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users(id),
    email TEXT, created_at TEXT NOT NULL,
    PRIMARY KEY (provider, subject));
CREATE TABLE IF NOT EXISTS otp_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT NOT NULL, code_hash TEXT NOT NULL,
    salt TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active');
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
"""


def _allow_guest_identities(conn: sqlite3.Connection) -> None:
    """Databases made before test sign-in only allow phone and Google identities.
    SQLite can't change a CHECK in place, so copy the table once into the new shape."""
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE name='identities'").fetchone()[0]
    if "'guest'" in sql:
        return
    with conn:
        conn.execute("ALTER TABLE identities RENAME TO identities_old")
        conn.executescript(SCHEMA.split("CREATE TABLE IF NOT EXISTS otp_codes")[0])
        conn.execute("INSERT INTO identities SELECT provider, subject, user_id, email, created_at FROM identities_old")
        conn.execute("DROP TABLE identities_old")


def normalize_phone(raw: str, default_region: str = "NG") -> str:
    try:
        n = phonenumbers.parse(raw, default_region)
    except phonenumbers.NumberParseException as e:
        raise AuthError("That doesn't look like a phone number.") from e
    if not phonenumbers.is_valid_number(n):
        raise AuthError("That doesn't look like a valid phone number.")
    return phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.E164)


def _hash_code(salt: str, code: str) -> str:
    return hashlib.sha256(f"{salt}:{code}".encode()).hexdigest()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def google_verifier(client_ids: str | list[str] | None = None) -> Callable[[str], dict[str, Any]]:
    """The real verifier: checks signature, expiry and audience with Google's keys.

    With no argument it accepts tokens issued to any of our configured apps."""
    audience = client_ids or configured_google_client_ids()
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    def verify(token: str) -> dict[str, Any]:
        try:
            return id_token.verify_oauth2_token(token, google_requests.Request(), audience=audience)
        except ValueError as e:
            raise AuthError("Google sign-in couldn't be verified. Please try again.") from e
    return verify


def _add_paid_until(conn: sqlite3.Connection) -> None:
    """Pro and Max are sold as prepaid periods; `paid_until` is when the current one ends."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    if "paid_until" not in cols:
        with conn:
            conn.execute("ALTER TABLE users ADD COLUMN paid_until TEXT")


class Accounts:
    def __init__(self, conn: sqlite3.Connection, instances_dir: str | Path, sms: SmsSender,
                 google_verify: Callable[[str], dict[str, Any]] | None = None):
        self.conn, self.sms, self.google_verify = conn, sms, google_verify
        self.instances_dir = Path(instances_dir)
        self.instances_dir.mkdir(parents=True, exist_ok=True)
        conn.executescript(SCHEMA)
        conn.commit()
        _allow_guest_identities(conn)
        _add_paid_until(conn)

    # ---- accounts --------------------------------------------------------
    def _user_for(self, provider: str, subject: str) -> str | None:
        row = self.conn.execute("SELECT user_id FROM identities WHERE provider=? AND subject=?",
                                (provider, subject)).fetchone()
        return row[0] if row else None

    def _sign_in(self, provider: str, subject: str, now: datetime, *, email: str | None = None,
                 link_to: str | None = None) -> dict[str, Any]:
        existing = self._user_for(provider, subject)
        if link_to:
            if existing and existing != link_to:
                raise AuthError("That sign-in is already used by another account.")
            if not self.conn.execute("SELECT 1 FROM users WHERE id=?", (link_to,)).fetchone():
                raise AuthError("Account not found.")
            user_id, created = link_to, False
        elif existing:
            user_id, created = existing, False
        else:
            user_id, created = f"usr_{uuid.uuid4().hex[:16]}", True
            with self.conn:
                self.conn.execute("INSERT INTO users (id, created_at, instance_path) VALUES (?,?,?)",
                                  (user_id, now.isoformat(), str(self.instances_dir / f"{user_id}.db")))
        if existing is None:
            with self.conn:
                self.conn.execute(
                    "INSERT INTO identities (provider, subject, user_id, email, created_at) VALUES (?,?,?,?,?)",
                    (provider, subject, user_id, email, now.isoformat()))
        return {"user_id": user_id, "new_account": created, "token": self._new_session(user_id, now)}

    def user(self, user_id: str, now: datetime | None = None) -> dict[str, Any]:
        row = self.conn.execute("SELECT id, plan, instance_path, paid_until FROM users WHERE id=?",
                                (user_id,)).fetchone()
        if row is None:
            raise AuthError("Account not found.")
        plan, paid_until = row[1], row[3]
        if paid_until and datetime.fromisoformat(paid_until) <= (now or utcnow()):
            # The prepaid period ran out: back to Free until they pay again.
            self.set_plan(user_id, "free", None)
            plan, paid_until = "free", None
        ids = self.conn.execute("SELECT provider, subject, email FROM identities WHERE user_id=?",
                                (user_id,)).fetchall()
        return {"id": row[0], "plan": plan, "paid_until": paid_until, "instance_path": row[2],
                "sign_ins": [{"provider": p, "subject": s, "email": e} for p, s, e in ids]}

    def set_plan(self, user_id: str, plan: str, paid_until: datetime | None) -> None:
        with self.conn:
            self.conn.execute("UPDATE users SET plan=?, paid_until=? WHERE id=?",
                              (plan, paid_until.isoformat() if paid_until else None, user_id))

    # ---- phone -------------------------------------------------------------
    def start_phone(self, raw_phone: str, now: datetime | None = None) -> str:
        now = now or utcnow()
        phone = normalize_phone(raw_phone)
        recent = [datetime.fromisoformat(r[0]) for r in self.conn.execute(
            "SELECT created_at FROM otp_codes WHERE phone=? AND created_at > ? ORDER BY created_at DESC",
            (phone, (now - timedelta(hours=1)).isoformat()))]
        if recent and now - recent[0] < RESEND_GAP:
            raise AuthError("Please wait a minute before asking for another code.")
        if len(recent) >= CODES_PER_HOUR:
            raise AuthError("Too many codes requested. Please try again in an hour.")
        code = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_hex(8)
        with self.conn:
            self.conn.execute("UPDATE otp_codes SET status='replaced' WHERE phone=? AND status='active'", (phone,))
            self.conn.execute(
                "INSERT INTO otp_codes (phone, code_hash, salt, created_at, expires_at) VALUES (?,?,?,?,?)",
                (phone, _hash_code(salt, code), salt, now.isoformat(), (now + CODE_TTL).isoformat()))
        self.sms.send(phone, f"Your Autopilot code is {code}. It expires in 10 minutes. "
                             "Never share it with anyone.")
        return phone

    def verify_phone(self, raw_phone: str, code: str, now: datetime | None = None, *,
                     link_to: str | None = None) -> dict[str, Any]:
        now = now or utcnow()
        phone = normalize_phone(raw_phone)
        row = self.conn.execute(
            "SELECT id, code_hash, salt, expires_at, attempts FROM otp_codes "
            "WHERE phone=? AND status='active' ORDER BY id DESC LIMIT 1", (phone,)).fetchone()
        if row is None:
            raise AuthError("Please request a new code.")
        cid, code_hash, salt, expires_at, attempts = row
        if now > datetime.fromisoformat(expires_at):
            with self.conn:
                self.conn.execute("UPDATE otp_codes SET status='expired' WHERE id=?", (cid,))
            raise AuthError("That code has expired. Please request a new one.")
        if not hmac.compare_digest(code_hash, _hash_code(salt, code.strip())):
            attempts += 1
            with self.conn:
                self.conn.execute("UPDATE otp_codes SET attempts=?, status=? WHERE id=?",
                                  (attempts, "locked" if attempts >= CODE_ATTEMPTS else "active", cid))
            if attempts >= CODE_ATTEMPTS:
                raise AuthError("Too many wrong tries. Please request a new code.")
            raise AuthError("That code isn't right. Please check and try again.")
        with self.conn:
            self.conn.execute("UPDATE otp_codes SET status='used' WHERE id=?", (cid,))
        return self._sign_in("phone", phone, now, link_to=link_to)

    # ---- Google ----------------------------------------------------------
    def sign_in_google(self, id_token: str, now: datetime | None = None, *,
                       link_to: str | None = None) -> dict[str, Any]:
        if self.google_verify is None:
            raise AuthError("Google sign-in isn't set up.")
        now = now or utcnow()
        claims = self.google_verify(id_token)
        if claims.get("iss") not in GOOGLE_ISSUERS:
            raise AuthError("Google sign-in couldn't be verified. Please try again.")
        if not claims.get("email_verified"):
            raise AuthError("Please use a Google account with a verified email.")
        return self._sign_in("google", claims["sub"], now, email=claims.get("email"), link_to=link_to)

    # ---- test accounts -----------------------------------------------------
    def create_guest(self, now: datetime | None = None, *, limit: int = 25) -> dict[str, Any]:
        """A throwaway account for testing, with no phone or Google. The caller decides
        whether test sign-in is switched on; `limit` caps how many can ever exist."""
        now = now or utcnow()
        made = self.conn.execute("SELECT COUNT(*) FROM identities WHERE provider='guest'").fetchone()[0]
        if made >= limit:
            raise AuthError("Test sign-in is full. Please sign in with your phone or Google.")
        return self._sign_in("guest", uuid.uuid4().hex, now)

    # ---- sessions --------------------------------------------------------
    def _new_session(self, user_id: str, now: datetime) -> str:
        token = secrets.token_urlsafe(32)
        with self.conn:
            self.conn.execute(
                "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
                (_hash_token(token), user_id, now.isoformat(), (now + SESSION_TTL).isoformat()))
        return token

    def authenticate(self, token: str, now: datetime | None = None) -> str:
        now = now or utcnow()
        row = self.conn.execute("SELECT user_id, expires_at, revoked FROM sessions WHERE token_hash=?",
                                (_hash_token(token),)).fetchone()
        if row is None or row[2] or now > datetime.fromisoformat(row[1]):
            raise AuthError("Please sign in again.")
        return row[0]

    def sign_out(self, token: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE sessions SET revoked=1 WHERE token_hash=?", (_hash_token(token),))

    def instance_path(self, token: str, now: datetime | None = None) -> Path:
        """The only way from a request to user data: a valid session gives one user's instance."""
        return Path(self.user(self.authenticate(token, now))["instance_path"])
