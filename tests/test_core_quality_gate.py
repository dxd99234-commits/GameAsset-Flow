import numpy as np
import pytest
from PIL import Image, ImageDraw

from core.image_spec import normalize_image
from core.quality_gate import check_image
from icon_fixture import tide_bell


def square(box=(28, 28, 227, 227), fill="#185673"):
    image = Image.new("RGBA", (256, 256))
    ImageDraw.Draw(image).rectangle(box, fill=fill)
    return image


def test_clean_and_repeatable():
    original = square()
    report = check_image(original, 256)
    assert report == check_image(original.copy(), 256) == {
        "width": 256, "height": 256, "passed": True, "alpha_coverage": round(40000/65536, 6),
        "edge_halo_ratio": 0.0, "border_clipped": False, "issues": [],
    }


@pytest.mark.parametrize("image,issue", [
    (Image.new("RGB", (256, 256), "white"), "missing_alpha"),
    (Image.new("RGBA", (256, 256), "white"), "opaque_alpha"),
    (Image.new("RGBA", (256, 256)), "empty_alpha"),
    (Image.new("RGBA", (256, 256), (0, 0, 0, 3)), "empty_alpha"),
    (square((126, 127, 135, 136)), "alpha_coverage"),
    (square((2, 2, 253, 253)), "alpha_coverage"),
    (square((76, 76, 179, 179)), "subject_extent"),
    (square((5, 90, 249, 160)), "subject_extent"),
    (square().crop((0, 0, 255, 256)), "resolution_mismatch"),
])
def test_reject_defects(image, issue):
    result = check_image(image, 256)
    assert result["passed"] is False and issue in result["issues"]


@pytest.mark.parametrize("box", [(0, 30, 179, 220), (34, 0, 210, 174),
                                  (80, 39, 255, 200), (30, 74, 222, 255)])
def test_touching_any_side(box):
    result = check_image(square(box), 256)
    assert result["border_clipped"] and "border_clipped" in result["issues"]


@pytest.mark.parametrize("alpha", [64, 255])
def test_white_fringe_and_naturally_white_subject(alpha):
    icon = square()
    ImageDraw.Draw(icon).rectangle((28, 28, 227, 227), outline=(252, 252, 252, alpha), width=2)
    result = check_image(icon, 256)
    assert result["edge_halo_ratio"] == 1 and "edge_halo" in result["issues"]
    assert check_image(square(fill="white"), 256)["passed"]
    rgba = np.array(square())
    rgba[rgba[..., 3] == 0, :3] = 255
    assert check_image(Image.fromarray(rgba), 256)["passed"]


@pytest.mark.parametrize("x,alpha,count,expected", [
    (6, 255, 4, True), (6, 255, 5, False), (6, 8, 5, False),
    (26, 8, 10, True), (26, 255, 5, False), (26, 17, 5, False),
])
def test_independent_specks_vs_resampling_echo(x, alpha, count, expected):
    icon = square()
    for i in range(count):
        icon.putpixel((x, 50+10*i), (10, 40, 80, alpha))
    result = check_image(icon, 256)
    assert result["passed"] is expected
    assert ("isolated_fragments" in result["issues"]) is not expected


def test_curved_lanczos_contour_does_not_trigger_fragment_gate():
    assert check_image(normalize_image(tide_bell()).image)["passed"]


def test_outlier_cannot_hide_small_subject():
    icon = square((90, 90, 167, 167))
    for point in [(21, 21), (225, 225)]:
        icon.putpixel(point, (0, 0, 0, 255))
    assert "subject_extent" in check_image(icon, 256)["issues"]
