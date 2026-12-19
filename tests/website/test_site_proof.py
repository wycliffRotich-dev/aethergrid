"""The open source page uses the approved design and every claim on it has a link (ADR 0123)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "site" / "proof.html"
REPO = "https://github.com/wycliffRotich-dev/aethergrid"

STYLESHEET = re.compile(r'<link rel="stylesheet" href="([^"]+)"')
STAT = re.compile(r'<a class="stat" href="([^"]+)"><b>([^<]+)</b>')
DEST = re.compile(r'<a class="dest" href="([^"]+)">')
IMG = re.compile(r"<img\b[^>]*>")
ICON_LINK = re.compile(r'<a class="ico"[^>]*>')
CONSULTANCY_VOICE = ["Book a consultation", "Book a technical consultation", "Tell me", "Hire me"]
STATS = [
    (f"{REPO}/tree/main/docs/adr", "115+"),
    (f"{REPO}/actions/workflows/ci.yml", "3,700+"),
    (f"{REPO}/commits/main", "730+"),
    (f"{REPO}/blob/main/LICENSE", "MIT"),
]
DESTINATIONS = [
    REPO,
    f"{REPO}/releases",
    f"{REPO}/tree/main/docs/adr",
    f"{REPO}#readme",
    "https://demo.aethergrid.co.ke",
    f"{REPO}/blob/main/SECURITY.md",
]


def page() -> str:
    return PAGE.read_text(encoding="utf-8")


def test_the_page_loads_the_design_tokens_and_not_the_old_stylesheet() -> None:
    sheets = STYLESHEET.findall(page())
    assert sheets[:4] == [
        "assets/tokens.css",
        "assets/home.css",
        "assets/architecture.css",
        "assets/proof.css",
    ]
    assert not any("site.css" in sheet for sheet in sheets), sheets


def test_each_headline_number_links_to_its_proof() -> None:
    assert STAT.findall(page()) == STATS


def test_the_decision_count_is_not_more_than_the_repo_holds() -> None:
    held = len(list((ROOT / "docs" / "adr").glob("[0-9][0-9][0-9][0-9]-*.md")))
    assert 115 <= held


def test_the_six_ways_to_verify_lead_where_they_say_in_order() -> None:
    assert DEST.findall(page()) == DESTINATIONS


def test_the_files_the_page_points_into_exist() -> None:
    for name in ["LICENSE", "SECURITY.md", "README.md", ".github/workflows/ci.yml"]:
        assert (ROOT / name).is_file(), name
    assert (ROOT / "docs" / "adr").is_dir()


@pytest.mark.parametrize("phrase", CONSULTANCY_VOICE)
def test_the_page_speaks_for_the_company(phrase: str) -> None:
    assert phrase not in page()


def test_the_page_has_one_main_heading_and_marks_itself_in_the_nav() -> None:
    text = page()
    assert text.count("<h1") == 1
    assert '<a href="proof.html" aria-current="page">' in text


def test_every_image_has_alt_text_and_every_icon_link_a_label() -> None:
    text = page()
    assert all('alt="' in tag for tag in IMG.findall(text))
    links = ICON_LINK.findall(text)
    assert links, "the page has no contact icons"
    assert all("aria-label=" in link for link in links)
