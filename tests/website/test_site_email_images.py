"""The email signature loads its images from the site (ADR 0123)."""

import struct
from pathlib import Path

import pytest

ASSETS = Path(__file__).resolve().parents[2] / "site" / "assets"
PNG = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 60_000

# Each image and its smallest width: icons are shown at 18px and the logo at
# 200px, so these are sharp on a phone screen at twice or more.
EMAIL_IMAGES = {
    "email-logo.png": 300,
    "aethergrid-icon.png": 36,
    "github-icon.png": 36,
    "linkedin-icon.png": 36,
}


@pytest.mark.parametrize(("name", "min_width"), EMAIL_IMAGES.items())
def test_each_email_image_is_a_small_png(name: str, min_width: int) -> None:
    path = ASSETS / name
    assert path.is_file(), f"{name} is missing from site/assets"
    head = path.read_bytes()[:24]
    assert head[:8] == PNG, f"{name} is not a PNG"
    width, height = struct.unpack(">II", head[16:24])
    assert width >= min_width
    if min_width == 36:
        assert width == height, f"{name} is not square"
    assert path.stat().st_size <= MAX_BYTES
