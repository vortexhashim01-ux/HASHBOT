"""The logo assets must ship with the app and stay transparent."""

from __future__ import annotations

from PIL import Image

from hashbot import ui


def test_logo_and_icon_exist() -> None:
    assert ui.LOGO.exists(), f"missing {ui.LOGO}"
    assert ui.ICON.exists(), f"missing {ui.ICON}"


def test_logo_has_a_transparent_background() -> None:
    """A white box behind the wordmark is the bug this guards against."""
    image = Image.open(ui.LOGO)
    assert image.mode == "RGBA"
    alpha = image.getchannel("A")
    assert alpha.getextrema()[0] == 0
    for corner in (
        (0, 0),
        (image.width - 1, 0),
        (0, image.height - 1),
        (image.width - 1, image.height - 1),
    ):
        assert image.getpixel(corner)[3] == 0


def test_icon_is_square() -> None:
    image = Image.open(ui.ICON)
    assert image.width == image.height
    assert image.width >= 128
