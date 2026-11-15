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


def test_edges_have_no_white_fringe() -> None:
    """Cutting white out naively leaves a pale halo that shows on dark backgrounds.

    Only the silhouette matters. A pale translucent pixel *inside* the artwork
    (the soft rim of a white eye, say) can never show a border, so it is not a
    fringe; what must never happen is a pale pixel on the outer edge.
    """
    for path in (ui.LOGO, ui.ICON):
        image = Image.open(path).convert("RGBA")
        pixels = image.load()
        width, height = image.size
        for y in range(height):
            for x in range(width):
                red, green, blue, alpha = pixels[x, y]
                if not (40 < alpha < 255) or min(red, green, blue) < 210:
                    continue
                on_silhouette = any(
                    0 <= x + dx < width
                    and 0 <= y + dy < height
                    and pixels[x + dx, y + dy][3] == 0
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                )
                assert not on_silhouette, f"pale fringe at {(x, y)} in {path.name}"
