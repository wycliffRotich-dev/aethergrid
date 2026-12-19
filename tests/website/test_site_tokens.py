"""The approved design tokens exist and every text pair meets WCAG AA (ADR 0123)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOKENS = ROOT / "site" / "assets" / "tokens.css"
ROOT_BLOCK = re.compile(r":root\s*\{([^}]*)\}")
DECLARATION = re.compile(r"--([a-z0-9-]+)\s*:\s*([^;]+);")
HEX = re.compile(r"#[0-9a-fA-F]{6}")

APPROVED_COLOURS = {
    "bg": "#0B0F14",
    "bg-raised": "#11171F",
    "bg-sunken": "#0E141B",
    "line": "#1E2630",
    "line-strong": "#2C3642",
    "text": "#E7ECF2",
    "text-muted": "#AEB8C4",
    "text-faint": "#8C97A4",
    "accent": "#F2B544",
    "accent-hover": "#FFD58A",
    "on-accent": "#0B0F14",
    "info": "#5BA8FF",
    "ok": "#3DD68C",
    "danger-text": "#F08A8D",
    "on-danger": "#FFFFFF",
}
FONTS = {
    "font-display": "Space Grotesk",
    "font-body": "Inter",
    "font-mono": "JetBrains Mono",
}
TEXT_PAIRS = [
    ("text", "bg"),
    ("text-muted", "bg"),
    ("text-faint", "bg"),
    ("text-muted", "bg-raised"),
    ("text-faint", "bg-raised"),
    ("accent", "bg"),
    ("on-accent", "accent"),
    ("info", "bg"),
    ("ok", "bg"),
    ("danger-text", "bg"),
    ("on-danger", "danger"),
]
AA_BODY_TEXT = 4.5


def tokens() -> dict[str, str]:
    """Return every custom property declared in the :root block of tokens.css."""
    assert TOKENS.is_file(), "site/assets/tokens.css is missing"
    block = ROOT_BLOCK.search(TOKENS.read_text(encoding="utf-8"))
    assert block, "site/assets/tokens.css has no :root block"
    return {name: value.strip() for name, value in DECLARATION.findall(block.group(1))}


def colour(name: str) -> str:
    value = tokens().get(name, "")
    assert HEX.fullmatch(value), f"--{name} is {value!r}, not a six-digit hex colour"
    return value


def luminance(hex_colour: str) -> float:
    """Relative luminance as WCAG 2.2 defines it."""
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(foreground: str, background: str) -> float:
    light, dark = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


@pytest.mark.parametrize("name, value", sorted(APPROVED_COLOURS.items()))
def test_each_approved_colour_is_a_token(name: str, value: str) -> None:
    assert colour(name).upper() == value, f"--{name} should be {value}"


@pytest.mark.parametrize("name, family", sorted(FONTS.items()))
def test_each_font_token_names_the_approved_family(name: str, family: str) -> None:
    assert family in tokens().get(name, ""), f"--{name} should name {family}"


@pytest.mark.parametrize("text, background", TEXT_PAIRS, ids=lambda pair: str(pair))
def test_each_text_pair_meets_wcag_aa(text: str, background: str) -> None:
    ratio = contrast(colour(text), colour(background))
    assert ratio >= AA_BODY_TEXT, f"--{text} on --{background} is {ratio:.2f}:1"


def test_tokens_stop_motion_for_readers_who_ask() -> None:
    assert TOKENS.is_file(), "site/assets/tokens.css is missing"
    css = re.sub(r"\s+", "", TOKENS.read_text(encoding="utf-8"))
    assert "@media(prefers-reduced-motion:reduce)" in css
