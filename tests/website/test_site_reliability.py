"""The reliability page uses the approved design and every link on it lands (ADR 0123)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "site" / "how.html"
ADR_DIR = ROOT / "docs" / "adr"
REPO_BLOB = "https://github.com/wycliffRotich-dev/aethergrid/blob/main/"

STYLESHEET = re.compile(r'<link rel="stylesheet" href="([^"]+)"')
ADR_CITATION = re.compile(r"ADR ((?:\d{4})(?:\s*(?:·|to|,)\s*\d{4})*)")
REPO_LINK = re.compile(r'href="' + re.escape(REPO_BLOB) + r'([^"#]+)"')
SCENARIO = re.compile(r'<li class="scenario">(.*?)</li>', re.S)
ADR_LINK = re.compile(r'<a class="adr" href="[^"]+docs/adr/[^"]+">')
IMG = re.compile(r"<img\b[^>]*>")
ICON_LINK = re.compile(r'<a class="ico"[^>]*>')
CONSULTANCY_VOICE = ["Book a consultation", "Book a technical consultation", "Tell me", "Hire me"]
SCENARIOS = [
    "A worker disappears",
    "Two workers want the same job",
    "A job leaves processes behind",
    "The scheduler runs in two places",
    "Customers share one database",
    "You upgrade to a new release",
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
        "assets/reliability.css",
    ]
    assert not any("site.css" in sheet for sheet in sheets), sheets


def test_every_adr_the_page_cites_exists() -> None:
    cited = cited_adrs(page())
    assert cited, "the page cites no ADR, so this check would pass on nothing"
    existing = {int(path.name[:4]) for path in ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md")}
    assert sorted(cited - existing) == []


def test_every_link_into_the_repo_names_a_file_that_exists() -> None:
    targets = REPO_LINK.findall(page())
    assert len(targets) >= 17, targets
    missing = [target for target in targets if not (ROOT / target).is_file()]
    assert missing == []


def test_the_six_failure_scenarios_are_in_order_and_each_cites_its_decisions() -> None:
    rows = SCENARIO.findall(page())
    titles = [title for row in rows for title in re.findall(r"<h3>([^<]+)</h3>", row)]
    assert titles == SCENARIOS
    assert all(len(ADR_LINK.findall(row)) >= 2 for row in rows)


def test_the_page_links_the_recorded_run() -> None:
    assert page().count('href="https://demo.aethergrid.co.ke"') >= 1


@pytest.mark.parametrize("phrase", CONSULTANCY_VOICE)
def test_the_page_speaks_for_the_company(phrase: str) -> None:
    assert phrase not in page()


def test_the_page_has_one_main_heading_and_marks_itself_in_the_nav() -> None:
    text = page()
    assert text.count("<h1") == 1
    assert '<a href="how.html" aria-current="page">' in text


def test_every_image_has_alt_text_and_every_icon_link_a_label() -> None:
    text = page()
    assert all('alt="' in tag for tag in IMG.findall(text))
    links = ICON_LINK.findall(text)
    assert links, "the page has no contact icons"
    assert all("aria-label=" in link for link in links)
