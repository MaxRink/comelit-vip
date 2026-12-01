"""Every translation has exactly the keys of the English one, and the same placeholders."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

BASE = Path(__file__).parent.parent / "custom_components" / "comelit_vip"
LANGUAGES = ("de", "it")
# Keys a translation may leave out. Empty on purpose: a new string is translated in the same change.
ALLOWED_MISSING: dict[str, set[str]] = {language: set() for language in LANGUAGES}


def _leaves(node: dict, prefix: str = "") -> dict[str, str]:
    found: dict[str, str] = {}
    for key, value in node.items():
        found |= _leaves(value, f"{prefix}{key}.") if isinstance(value, dict) else {f"{prefix}{key}": value}
    return found


def _load(file: str) -> dict[str, str]:
    return _leaves(json.loads((BASE / file).read_text(encoding="utf-8")))


def _placeholders(text: str) -> list[str]:
    return sorted(re.findall(r"\{[^{}]*\}", text))


def test_strings_and_english_have_the_same_keys():
    assert sorted(_load("strings.json")) == sorted(_load("translations/en.json"))


@pytest.mark.parametrize("language", LANGUAGES)
def test_translation_has_exactly_the_english_keys(language):
    english, translated = _load("translations/en.json"), _load(f"translations/{language}.json")
    missing = sorted(set(english) - set(translated) - ALLOWED_MISSING[language])
    extra = sorted(set(translated) - set(english))
    assert not missing, f"{language}.json lacks {len(missing)} keys: {missing}"
    assert not extra, f"{language}.json has {len(extra)} keys that en.json does not: {extra}"


@pytest.mark.parametrize("language", LANGUAGES)
def test_translation_keeps_the_placeholders(language):
    english, translated = _load("translations/en.json"), _load(f"translations/{language}.json")
    wrong = {
        key: (_placeholders(english[key]), _placeholders(text))
        for key, text in translated.items()
        if key in english and _placeholders(english[key]) != _placeholders(text)
    }
    assert not wrong, f"{language}.json has other placeholders than en.json: {wrong}"
