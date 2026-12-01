import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from autopilot.auth import Accounts, AuthError
from autopilot.sms_twilio import TwilioSmsSender

NOW = datetime(2026, 11, 28, 19, tzinfo=timezone.utc)


class FakeTwilio:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        if self.fail:
            err = Exception("boom"); err.code = 21211
            raise err
        self.sent.append(kw)
        return SimpleNamespace(sid="SM123")


def test_uses_messaging_service_when_set():
    tw = FakeTwilio()
    TwilioSmsSender(tw, messaging_service_sid="MG1").send("+2348031234567", "Your code is 123456")
    assert tw.sent == [{"to": "+2348031234567", "body": "Your code is 123456", "messaging_service_sid": "MG1"}]


def test_falls_back_to_from_number():
    tw = FakeTwilio()
    TwilioSmsSender(tw, from_="+15550001111").send("+2348031234567", "hi")
    assert tw.sent[0]["from_"] == "+15550001111"


def test_needs_a_sender(monkeypatch):
    monkeypatch.delenv("TWILIO_MESSAGING_SERVICE_SID", raising=False)
    monkeypatch.delenv("TWILIO_FROM", raising=False)
    with pytest.raises(ValueError):
        TwilioSmsSender(FakeTwilio())


def test_failed_send_gives_a_friendly_error_and_never_logs_the_code(caplog, tmp_path):
    acc = Accounts(sqlite3.connect(":memory:"), tmp_path, TwilioSmsSender(FakeTwilio(fail=True), from_="+1555"))
    with pytest.raises(AuthError, match="couldn't send the code"):
        acc.start_phone("08031234567", NOW)
    assert "Your Autopilot code" not in caplog.text and "4567" not in caplog.text


def test_phone_sign_in_end_to_end_through_twilio(tmp_path):
    tw = FakeTwilio()
    acc = Accounts(sqlite3.connect(":memory:"), tmp_path, TwilioSmsSender(tw, messaging_service_sid="MG1"))
    acc.start_phone("08031234567", NOW)
    code = tw.sent[0]["body"].split("code is ")[1][:6]
    assert acc.verify_phone("08031234567", code, NOW)["new_account"]
