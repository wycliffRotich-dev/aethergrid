"""The security page uses the approved design and every link on it lands (ADR 0123)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "site" / "security.html"
ADR_DIR = ROOT / "docs" / "adr"
REPO_BLOB = "https://github.com/wycliffRotich-dev/aethergrid/blob/main/"

STYLESHEET = re.compile(r'<link rel="stylesheet" href="([^"]+)"')
ADR_CITATION = re.compile(r"ADR ((?:\d{4})(?:\s*(?:·|to|,)\s*\d{4})*)")
REPO_LINK = re.compile(r'href="' + re.escape(REPO_BLOB) + r'([^"#]+)"')
CARD = re.compile(r'<article class="rcard">(.*?)</article>', re.S)
ADR_LINK = re.compile(r'<a class="adr" href="[^"]+docs/adr/[^"]+">')
IMG = re.compile(r"<img\b[^>]*>")
ICON_LINK = re.compile(r'<a class="ico"[^>]*>')
CONSULTANCY_VOICE = ["Book a consultation", "Book a technical consultation", "I help", "Hire me"]


def page() -> str:
    return PAGE.read_text(encoding="utf-8")


def cited_adrs(text: str) -> set[int]:
    """Every ADR number cited, with "0085 to 0089" read as the whole range."""
    numbers: set[int] = set()
    for group in ADR_CITATION.findall(text):
        for start, end in re.findall(r"(\d{4})\s*to\s*(\d{4})", group):
            numbers.update(range(int(start), int(end) + 1))
        numbers.update(int(n) for n in re.findall(r"\d{4}", group))
    return numbers


def test_the_page_loads_the_design_tokens_and_not_the_old_stylesheet() -> None:
    sheets = STYLESHEET.findall(page())
    assert sheets[:4] == [
        "assets/tokens.css",
        "assets/home.css",
        "assets/architecture.css",
        "assets/security.css",
    ]
    assert not any("site.css" in sheet for sheet in sheets), sheets


def test_every_adr_the_page_cites_exists() -> None:
    cited = cited_adrs(page())
    assert cited, "the page cites no ADR, so this check would pass on nothing"
    existing = {int(path.name[:4]) for path in ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md")}
    assert sorted(cited - existing) == []


def test_every_link_into_the_repo_names_a_file_that_exists() -> None:
    targets = REPO_LINK.findall(page())
    assert len(targets) >= 25, targets
    missing = [target for target in targets if not (ROOT / target).is_file()]
    assert missing == []


def test_each_control_area_cites_its_decisions() -> None:
    cards = CARD.findall(page())
    assert len(cards) == 6
    assert all(len(ADR_LINK.findall(card)) >= 1 for card in cards)


def test_the_page_links_the_security_policy() -> None:
    assert f'href="{REPO_BLOB}SECURITY.md"' in page()


@pytest.mark.parametrize("phrase", CONSULTANCY_VOICE)
def test_the_page_speaks_for_the_company(phrase: str) -> None:
    assert phrase not in page()


def test_the_page_has_one_main_heading_and_marks_itself_in_the_nav() -> None:
    text = page()
    assert text.count("<h1") == 1
    assert '<a href="security.html" aria-current="page">' in text


def test_the_five_checks_are_in_order() -> None:
    names = re.findall(r'<ol class="flow gates">(.*?)</ol>', page(), re.S)
    assert names, "the page has no checks strip"
    assert re.findall(r"<b>([^<]+)</b>", names[0]) == [
        "Key",
        "Scope",
        "Rate limit",
        "Tenant",
        "Lease fence",
    ]


def test_every_image_has_alt_text_and_every_icon_link_a_label() -> None:
    text = page()
    assert all('alt="' in tag for tag in IMG.findall(text))
    links = ICON_LINK.findall(text)
    assert links, "the page has no contact icons"
    assert all("aria-label=" in link for link in links)
