"""Tests for the salience filter."""

from __future__ import annotations

from sdr_memory.salience import is_salient


class TestRejectPatterns:
    def test_procedural_let_me(self) -> None:
        ok, reason = is_salient("let me check that file for you")
        assert ok is False
        assert reason == "procedural_narration"

    def test_procedural_i_will(self) -> None:
        ok, reason = is_salient("I will search the database now")
        assert ok is False
        assert reason == "procedural_narration"

    def test_procedural_starting(self) -> None:
        ok, reason = is_salient("starting the analysis pipeline")
        assert ok is False
        assert reason == "procedural_narration"

    def test_procedural_spanish(self) -> None:
        ok, reason = is_salient("voy a revisar el archivo de configuracion")
        assert ok is False
        assert reason == "procedural_narration"

    def test_procedural_searching(self) -> None:
        ok, reason = is_salient("searching for the relevant logs in the system")
        assert ok is False
        assert reason == "procedural_narration"


class TestPathOnly:
    def test_unix_path(self) -> None:
        ok, reason = is_salient("/usr/local/bin/python3")
        assert ok is False
        assert reason == "path_only"

    def test_home_path(self) -> None:
        ok, reason = is_salient("~/projects/myapp/config.yml")
        assert ok is False
        assert reason == "path_only"


class TestHighSignal:
    def test_error_keyword(self) -> None:
        ok, reason = is_salient("error in auth module")
        assert ok is True
        assert reason == "high_signal_keyword"

    def test_timeout_keyword(self) -> None:
        ok, reason = is_salient("db timeout 30s")
        assert ok is True
        assert reason == "high_signal_keyword"

    def test_billing_keyword(self) -> None:
        ok, reason = is_salient("billing cycle failed")
        assert ok is True
        assert reason == "high_signal_keyword"

    def test_resolved_keyword(self) -> None:
        ok, reason = is_salient("resolved: dns issue")
        assert ok is True
        assert reason == "high_signal_keyword"

    def test_payment_keyword(self) -> None:
        ok, reason = is_salient("payment rejected")
        assert ok is True
        assert reason == "high_signal_keyword"

    def test_sev_keyword(self) -> None:
        ok, reason = is_salient("sev1 incident active")
        assert ok is True
        assert reason == "high_signal_keyword"


class TestLengthFallback:
    def test_long_text_accepted(self) -> None:
        text = "this is a sufficiently long declarative statement that provides useful context"
        ok, reason = is_salient(text)
        assert ok is True
        assert reason == "length_fallback"


class TestTooShort:
    def test_empty(self) -> None:
        ok, reason = is_salient("")
        assert ok is False
        assert reason == "too_short"

    def test_very_short(self) -> None:
        ok, reason = is_salient("ok")
        assert ok is False
        assert reason == "too_short"

    def test_seven_chars(self) -> None:
        ok, reason = is_salient("1234567")
        assert ok is False
        assert reason == "too_short"


class TestLowInformation:
    def test_short_generic(self) -> None:
        ok, reason = is_salient("nothing here at all")
        assert ok is False
        assert reason == "low_information"
