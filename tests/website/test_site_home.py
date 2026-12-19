"""The home page uses the approved design and every claim on it traces to the repo (ADR 0123)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
HOME = SITE / "index.html"
DEMO = SITE / "assets" / "lease-demo.js"
ADR_DIR = ROOT / "docs" / "adr"

STYLESHEET = re.compile(r'<link rel="stylesheet" href="([^"]+)"')
ADR_CITATION = re.compile(r"ADR ((?:\d{4})(?:\s*(?:·|to|,)\s*\d{4})*)")
ADR_COUNT_CLAIM = re.compile(r"<b>(\d+)\+</b><span>architecture decisions")
IMG = re.compile(r"<img\b[^>]*>")
ICON_LINK = re.compile(r'<a class="ico"[^>]*>')

CONTACT_LINKS = [
    "mailto:wycliffe@aethergrid.co.ke",
    "https://wa.me/254745275288",
    "https://www.linkedin.com/in/rotichkipleting/",
    "https://github.com/wycliffRotich-dev",
]
CONSULTANCY_VOICE = ["Book a consultation", "I help", "I build", "Hire me"]


def home() -> str:
    return HOME.read_text(encoding="utf-8")


def cited_adrs(text: str) -> set[int]:
    """Every ADR number cited, with "0085 to 0089" read as the whole range."""
    numbers: set[int] = set()
    for group in ADR_CITATION.findall(text):
        for start, end in re.findall(r"(\d{4})\s*to\s*(\d{4})", group):
            numbers.update(range(int(start), int(end) + 1))
        numbers.update(int(n) for n in re.findall(r"\d{4}", group))
    return numbers


def existing_adrs() -> set[int]:
    return {int(path.name[:4]) for path in ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md")}


def test_the_home_page_loads_the_design_tokens_and_not_the_old_stylesheet() -> None:
    sheets = STYLESHEET.findall(home())
    assert "assets/tokens.css" in sheets
    assert "assets/home.css" in sheets
    assert not any("site.css" in sheet for sheet in sheets), sheets


def test_the_reader_of_the_citation_rule_sees_ranges() -> None:
    assert cited_adrs("ADR 0085 to 0087 and ADR 0034 · 0036") == {85, 86, 87, 34, 36}


def test_every_adr_the_home_page_cites_exists() -> None:
    cited = cited_adrs(home())
    assert cited, "the home page cites no ADR, so this check would pass on nothing"
    missing = sorted(cited - existing_adrs())
    assert missing == [], f"cited but not in docs/adr: {missing}"


def test_the_decision_count_on_the_home_page_is_not_more_than_the_repo_holds() -> None:
    match = ADR_COUNT_CLAIM.search(home())
    assert match, "the home page no longer states how many decisions there are"
    assert int(match.group(1)) <= len(existing_adrs())


@pytest.mark.parametrize("phrase", CONSULTANCY_VOICE)
def test_the_home_page_speaks_for_the_company(phrase: str) -> None:
    assert phrase not in home()


@pytest.mark.parametrize("href", CONTACT_LINKS)
def test_the_home_page_links_each_contact(href: str) -> None:
    assert f'href="{href}"' in home()


def test_the_home_page_has_one_main_heading() -> None:
    assert home().count("<h1") == 1


def test_every_image_on_the_home_page_has_alt_text() -> None:
    missing = [tag for tag in IMG.findall(home()) if 'alt="' not in tag]
    assert missing == []


def test_every_icon_link_on_the_home_page_has_a_label() -> None:
    links = ICON_LINK.findall(home())
    assert links, "the home page has no contact icons"
    assert all("aria-label=" in link for link in links)


def test_the_lease_illustration_says_it_is_one_and_links_the_recording() -> None:
    text = home()
    panel = text[text.index('id="lease-demo"') :]
    assert "illustration" in panel[:600]
    assert 'href="https://demo.aethergrid.co.ke"' in panel


def test_the_lease_illustration_stops_moving_for_readers_who_ask() -> None:
    script = DEMO.read_text(encoding="utf-8")
    assert "prefers-reduced-motion: reduce" in script
    assert 'src="assets/lease-demo.js"' in home()
