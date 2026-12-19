"""The why page uses the approved design and every outcome on it cites its decisions (ADR 0123)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "site" / "why.html"
ADR_DIR = ROOT / "docs" / "adr"
REPO_BLOB = "https://github.com/wycliffRotich-dev/aethergrid/blob/main/"

STYLESHEET = re.compile(r'<link rel="stylesheet" href="([^"]+)"')
ADR_CITATION = re.compile(r"ADR ((?:\d{4})(?:\s*(?:·|to|,)\s*\d{4})*)")
REPO_LINK = re.compile(r'href="' + re.escape(REPO_BLOB) + r'([^"#]+)"')
CARD = re.compile(r'<article class="rcard">(.*?)</article>', re.S)
ADR_LINK = re.compile(r'<a class="adr" href="[^"]+docs/adr/[^"]+">')
IMG = re.compile(r"<img\b[^>]*>")
ICON_LINK = re.compile(r'<a class="ico"[^>]*>')
CONSULTANCY_VOICE = [
    "Book a consultation",
    "Book a technical consultation",
    "technical consultation gives you",
    "Tell me",
    "Hire me",
]
OUTCOMES = [
    "Pay for compute that is working, not waiting",
    "Sleep through the night when a machine fails",
    "Answer “what happened?” in seconds",
    "One platform, many customers, no shared data",
    "Upgrade with confidence",
    "Verify everything yourself",
]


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
        "assets/why.css",
    ]
    assert not any("site.css" in sheet for sheet in sheets), sheets


def test_every_adr_the_page_cites_exists() -> None:
    cited = cited_adrs(page())
    assert cited, "the page cites no ADR, so this check would pass on nothing"
    existing = {int(path.name[:4]) for path in ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md")}
    assert sorted(cited - existing) == []


def test_every_link_into_the_repo_names_a_file_that_exists() -> None:
    targets = REPO_LINK.findall(page())
    assert len(targets) >= 18, targets
    missing = [target for target in targets if not (ROOT / target).is_file()]
    assert missing == []


def test_the_six_outcomes_are_in_order_and_each_cites_three_decisions() -> None:
    cards = CARD.findall(page())
    titles = [title for card in cards for title in re.findall(r"<h3>([^<]+)</h3>", card)]
    assert titles == OUTCOMES
    assert all(len(ADR_LINK.findall(card)) == 3 for card in cards)


def test_the_page_links_the_recorded_run() -> None:
    assert 'href="https://demo.aethergrid.co.ke"' in page()


@pytest.mark.parametrize("phrase", CONSULTANCY_VOICE)
def test_the_page_speaks_for_the_company(phrase: str) -> None:
    assert phrase not in page()


def test_the_page_has_one_main_heading() -> None:
    assert page().count("<h1") == 1


def test_every_image_has_alt_text_and_every_icon_link_a_label() -> None:
    text = page()
    assert all('alt="' in tag for tag in IMG.findall(text))
    links = ICON_LINK.findall(text)
    assert links, "the page has no contact icons"
    assert all("aria-label=" in link for link in links)
