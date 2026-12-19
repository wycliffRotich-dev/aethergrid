"""The next page is ready before the click, so the handoff is hard to notice (ADR 0123)."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "site" / "assets" / "home.css"
REBUILT = ["index.html", "architecture.html", "security.html", "how.html", "proof.html", "why.html"]
SPECULATION = re.compile(r'<script type="speculationrules">(.*?)</script>', re.S)
FONTS = re.compile(r'href="(https://fonts\.googleapis\.com/css2\?[^"]+)"')


def page(name: str) -> str:
    return (ROOT / "site" / name).read_text(encoding="utf-8")


def css() -> str:
    return re.sub(r"/\*.*?\*/", "", SHARED.read_text(encoding="utf-8"), flags=re.S)


@pytest.mark.parametrize("name", REBUILT)
def test_each_page_prerenders_the_site_page_a_reader_is_about_to_open(name: str) -> None:
    rules = SPECULATION.findall(page(name))
    assert len(rules) == 1, "expected exactly one speculation rules block"
    prerender = json.loads(rules[0])["prerender"]
    assert prerender == [
        {
            "where": {"or": [{"href_matches": "/"}, {"href_matches": "/*.html"}]},
            "eagerness": "moderate",
        }
    ]


@pytest.mark.parametrize("name", REBUILT)
def test_text_never_reflows_when_the_fonts_arrive(name: str) -> None:
    urls = FONTS.findall(page(name))
    assert len(urls) == 1
    assert "display=optional" in urls[0]
    assert "display=swap" not in urls[0]


def test_the_cross_fade_is_long_enough_to_read_as_one_page() -> None:
    rule = re.search(r"::view-transition-new\(root\)\s*\{([^}]*)\}", css())
    assert rule, "no cross-fade rule for the new page"
    duration = re.search(r"animation-duration:\s*(\d+)ms", rule.group(1))
    assert duration and 200 <= int(duration.group(1)) <= 400
    assert "animation-timing-function:" in rule.group(1)


def test_links_within_a_page_scroll_smoothly_unless_motion_is_reduced() -> None:
    allowed = re.search(
        r"@media \(prefers-reduced-motion: no-preference\)\s*\{(.*?)\n\}", css(), re.S
    )
    assert allowed and "scroll-behavior: smooth" in allowed.group(1)
    outside = css().replace(allowed.group(0), "")
    assert "scroll-behavior: smooth" not in outside
