import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from autopilot.auth import Accounts, AuthError, normalize_phone
from autopilot.runtime import open_instance

NOW = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)


class FakeSms:
    def __init__(self):
        self.sent = []

    def send(self, to, text):
        self.sent.append((to, text))

    def last_code(self):
        return re.search(r"\b(\d{6})\b", self.sent[-1][1]).group(1)


def google(claims_by_token):
    def verify(token):
        if token not in claims_by_token:
            raise AuthError("Google sign-in couldn't be verified. Please try again.")
        return claims_by_token[token]
    return verify


ADA = {"iss": "https://accounts.google.com", "sub": "g-123", "email": "ada@example.com",
       "email_verified": True}


@pytest.fixture
def sms():
    return FakeSms()


@pytest.fixture
def acc(tmp_path, sms):
    return Accounts(sqlite3.connect(":memory:"), tmp_path / "instances", sms,
                    google({"good": ADA, "unverified": {**ADA, "sub": "g-9", "email_verified": False},
                            "wrong-iss": {**ADA, "iss": "evil.example"}}))


def test_nigerian_numbers_are_normalized():
    assert normalize_phone("0803 123 4567") == "+2348031234567"
    assert normalize_phone("+234 803 123 4567") == "+2348031234567"
    with pytest.raises(AuthError):
        normalize_phone("12345")


def test_phone_sign_in_creates_one_account_and_returns_a_session(acc, sms):
    acc.start_phone("08031234567", NOW)
    assert sms.sent[0][0] == "+2348031234567"
    first = acc.verify_phone("08031234567", sms.last_code(), NOW)
    assert first["new_account"] and acc.authenticate(first["token"], NOW) == first["user_id"]

    acc.start_phone("+2348031234567", NOW + timedelta(minutes=5))
    again = acc.verify_phone("0803 123 4567", sms.last_code(), NOW + timedelta(minutes=5))
    assert again["user_id"] == first["user_id"] and not again["new_account"]


def test_codes_are_stored_hashed(acc, sms):
    acc.start_phone("08031234567", NOW)
    stored = acc.conn.execute("SELECT code_hash FROM otp_codes").fetchone()[0]
    assert sms.last_code() not in stored


def test_wrong_code_then_lockout_after_five_tries(acc, sms):
    acc.start_phone("08031234567", NOW)
    real = sms.last_code()
    wrong = "000000" if real != "000000" else "111111"
    for _ in range(4):
        with pytest.raises(AuthError, match="isn't right"):
            acc.verify_phone("08031234567", wrong, NOW)
    with pytest.raises(AuthError, match="Too many wrong"):
        acc.verify_phone("08031234567", wrong, NOW)
    with pytest.raises(AuthError, match="request a new code"):
        acc.verify_phone("08031234567", real, NOW)


def test_code_expires_after_ten_minutes(acc, sms):
    acc.start_phone("08031234567", NOW)
    with pytest.raises(AuthError, match="expired"):
        acc.verify_phone("08031234567", sms.last_code(), NOW + timedelta(minutes=11))


def test_only_the_newest_code_works_and_codes_are_single_use(acc, sms):
    acc.start_phone("08031234567", NOW)
    old = sms.last_code()
    acc.start_phone("08031234567", NOW + timedelta(minutes=2))
    new = sms.last_code()
    if old != new:
        with pytest.raises(AuthError):
            acc.verify_phone("08031234567", old, NOW + timedelta(minutes=2))
    acc.verify_phone("08031234567", new, NOW + timedelta(minutes=2))
    with pytest.raises(AuthError, match="request a new code"):
        acc.verify_phone("08031234567", new, NOW + timedelta(minutes=2))


def test_code_requests_are_rate_limited(acc):
    acc.start_phone("08031234567", NOW)
    with pytest.raises(AuthError, match="wait a minute"):
        acc.start_phone("08031234567", NOW + timedelta(seconds=30))
    for i in range(1, 5):
        acc.start_phone("08031234567", NOW + timedelta(minutes=2 * i))
    with pytest.raises(AuthError, match="Too many codes"):
        acc.start_phone("08031234567", NOW + timedelta(minutes=12))
    acc.start_phone("08031234567", NOW + timedelta(hours=1, minutes=1))


def test_google_sign_in(acc):
    r = acc.sign_in_google("good", NOW)
    assert r["new_account"]
    assert acc.user(r["user_id"])["sign_ins"] == [
        {"provider": "google", "subject": "g-123", "email": "ada@example.com"}]
    assert acc.sign_in_google("good", NOW)["user_id"] == r["user_id"]


@pytest.mark.parametrize("token,message", [
    ("forged", "couldn't be verified"), ("unverified", "verified email"), ("wrong-iss", "couldn't be verified")])
def test_bad_google_tokens_are_refused(acc, token, message):
    with pytest.raises(AuthError, match=message):
        acc.sign_in_google(token, NOW)


def test_link_phone_to_a_google_account_then_sign_in_with_either(acc, sms):
    g = acc.sign_in_google("good", NOW)
    acc.start_phone("08031234567", NOW)
    linked = acc.verify_phone("08031234567", sms.last_code(), NOW, link_to=g["user_id"])
    assert linked["user_id"] == g["user_id"]
    assert {s["provider"] for s in acc.user(g["user_id"])["sign_ins"]} == {"google", "phone"}
    acc.start_phone("08031234567", NOW + timedelta(minutes=2))
    assert acc.verify_phone("08031234567", sms.last_code(), NOW + timedelta(minutes=2))["user_id"] == g["user_id"]


def test_cannot_link_a_number_that_belongs_to_someone_else(acc, sms):
    acc.start_phone("08031234567", NOW)
    acc.verify_phone("08031234567", sms.last_code(), NOW)
    g = acc.sign_in_google("good", NOW)
    acc.start_phone("08031234567", NOW + timedelta(minutes=2))
    with pytest.raises(AuthError, match="another account"):
        acc.verify_phone("08031234567", sms.last_code(), NOW + timedelta(minutes=2), link_to=g["user_id"])


def test_sessions_expire_and_can_be_signed_out(acc):
    token = acc.sign_in_google("good", NOW)["token"]
    with pytest.raises(AuthError):
        acc.authenticate(token, NOW + timedelta(days=31))
    acc.sign_out(token)
    with pytest.raises(AuthError):
        acc.authenticate(token, NOW)
    with pytest.raises(AuthError):
        acc.authenticate("made-up-token", NOW)


def test_each_account_gets_its_own_instance(acc, sms):
    a = acc.sign_in_google("good", NOW)
    acc.start_phone("08031234567", NOW)
    b = acc.verify_phone("08031234567", sms.last_code(), NOW)
    pa, pb = acc.instance_path(a["token"], NOW), acc.instance_path(b["token"], NOW)
    assert pa != pb
    ia = open_instance(pa)
    ia.gate.audit("only-for-a")
    ia.close()
    ib = open_instance(pb)
    assert ib.gate.audit_trail() == []
    ib.close()


def test_google_verifier_accepts_our_ios_and_web_apps(monkeypatch):
    import autopilot.auth as auth
    seen = {}

    def fake_verify(token, request, audience=None, clock_skew_in_seconds=0):
        seen["audience"] = audience
        return ADA

    monkeypatch.setattr("google.oauth2.id_token.verify_oauth2_token", fake_verify)
    monkeypatch.delenv("GOOGLE_CLIENT_IDS", raising=False)
    assert auth.google_verifier()("tok")["sub"] == "g-123"
    assert set(seen["audience"]) == set(auth.GOOGLE_CLIENT_IDS.values())
    assert all(a.endswith(".apps.googleusercontent.com") for a in seen["audience"])

    monkeypatch.setenv("GOOGLE_CLIENT_IDS", "a.apps.googleusercontent.com, b.apps.googleusercontent.com")
    auth.google_verifier()("tok")
    assert seen["audience"] == ["a.apps.googleusercontent.com", "b.apps.googleusercontent.com"]


def test_google_verifier_turns_bad_tokens_into_a_friendly_error(monkeypatch):
    import autopilot.auth as auth

    def bad(*a, **k):
        raise ValueError("Token used too late")

    monkeypatch.setattr("google.oauth2.id_token.verify_oauth2_token", bad)
    with pytest.raises(AuthError, match="couldn't be verified"):
        auth.google_verifier()("tok")


def test_old_databases_are_upgraded_to_allow_test_accounts(tmp_path):
    import sqlite3 as sq
    from autopilot.auth import Accounts as Acc
    conn = sq.connect(":memory:")
    conn.executescript("""
        CREATE TABLE users (id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
            plan TEXT NOT NULL DEFAULT 'free', instance_path TEXT NOT NULL);
        CREATE TABLE identities (
            provider TEXT NOT NULL CHECK (provider IN ('phone', 'google')),
            subject TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users(id),
            email TEXT, created_at TEXT NOT NULL, PRIMARY KEY (provider, subject));
        INSERT INTO users VALUES ('usr_1', '2026-12-01', 'free', 'x.db');
        INSERT INTO identities VALUES ('google', 'g-1', 'usr_1', 'a@example.com', '2026-12-01');
    """)
    accounts = Acc(conn, tmp_path / "i", sms=None)
    assert accounts.user("usr_1")["sign_ins"][0]["email"] == "a@example.com"
    assert accounts.create_guest()["new_account"]
    Acc(conn, tmp_path / "i", sms=None)   # second start: nothing to do
