from PySide6.QtCore import QLocale

from app.common import ui_config


def test_ensure_arabic_numeral_locale_falls_back_when_zero_digit_is_non_ascii(monkeypatch):
    class FakeLocale:
        @staticmethod
        def zeroDigit():
            return "〇"

    applied = []
    monkeypatch.setattr(ui_config.QLocale, "system", staticmethod(lambda: FakeLocale()))
    monkeypatch.setattr(ui_config.QLocale, "setDefault", staticmethod(lambda loc: applied.append(loc)))

    assert ui_config.ensure_arabic_numeral_locale() is True
    assert len(applied) == 1
    assert applied[0].zeroDigit() == "0"
    assert applied[0].toString(2) == "2"


def test_ensure_arabic_numeral_locale_keeps_system_locale_when_already_arabic(monkeypatch):
    class FakeLocale:
        @staticmethod
        def zeroDigit():
            return "0"

    applied = []
    monkeypatch.setattr(ui_config.QLocale, "system", staticmethod(lambda: FakeLocale()))
    monkeypatch.setattr(ui_config.QLocale, "setDefault", staticmethod(lambda loc: applied.append(loc)))

    assert ui_config.ensure_arabic_numeral_locale() is False
    assert applied == []


def test_c_locale_formats_arabic_digits():
    loc = QLocale.c()
    assert loc.zeroDigit() == "0"
    assert loc.toString(2) == "2"
