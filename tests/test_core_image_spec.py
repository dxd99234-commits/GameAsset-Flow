import numpy as np
import pytest
from PIL import Image, ImageDraw

from core.image_spec import from_pixels, normalize_image, to_pixels
from icon_fixture import tide_bell


@pytest.mark.parametrize("size", [256, 512, 1024])
@pytest.mark.parametrize("rotate", [False, True])
def test_trim_center_and_thumbnails(size, rotate):
    image = Image.new("RGBA", (603, 357))
    ImageDraw.Draw(image).rectangle((92, 11, 491, 210), fill=(30, 120, 90, 128))
    image.putpixel((601, 350), (255, 255, 255, 7))
    if rotate:
        image = image.transpose(Image.Transpose.ROTATE_90)
    result = normalize_image(image, size)
    for icon, n in [(result.image, size), (result.thumb64, 64), (result.thumb128, 128)]:
        assert icon.size == (n, n) and icon.mode == "RGBA"
        assert icon.getpixel((0, 0))[3] == 0
        assert icon.getpixel((n // 2, n // 2))[3] == 128
    x0, y0, x1, y1 = result.image.getchannel("A").getbbox()
    h, w = sorted((y1-y0, x1-x0))
    assert abs(w - size * 0.78) <= 1 and abs(2*h-w) <= 1
    assert abs(x0+x1-size) <= 1 and abs(y0+y1-size) <= 1
    assert (y1-y0 > x1-x0) == rotate


def test_inclusive_threshold_and_one_pixel_width():
    source = Image.new("RGBA", (4, 999))
    ImageDraw.Draw(source).line((2, 1, 2, 990), fill=(1, 2, 3, 8))
    icon = normalize_image(source, 256, alpha_threshold=8).image
    assert icon.getchannel("A").getbbox() == (127, 28, 128, 228)
    with pytest.raises(ValueError, match="visible"):
        normalize_image(source, alpha_threshold=9)


@pytest.mark.parametrize("source,options", [
    (Image.new("RGB", (3, 3)), {}), (Image.new("RGBA", (3, 3), "white"), {}),
    (Image.new("RGBA", (3, 3)), {}), (None, {"target_size": 300}),
    (None, {"subject_ratio": 0}), (None, {"subject_ratio": 1.1}),
    (None, {"alpha_threshold": 0}), (None, {"alpha_threshold": 256}),
])
def test_reject_missing_subject_or_bad_parameters(source, options):
    with pytest.raises(ValueError):
        normalize_image(source or tide_bell(), **options)


def test_round_trip_rgba_and_mask_conventions():
    original = tide_bell()
    pixels = to_pixels(original)
    rgb, alpha = pixels[..., :3], pixels[..., 3]
    assert pixels.dtype == np.float32
    assert from_pixels(rgb).mode == "RGB"
    for image in [from_pixels(pixels), from_pixels(rgb, 1-alpha),
                  from_pixels(rgb, alpha, "foreground"), from_pixels(pixels, 1-alpha)]:
        assert image.tobytes() == original.tobytes()


def test_reject_bad_arrays():
    array = np.zeros((1, 8, 8, 3), dtype=np.float32)
    for bad in (array[0], array[..., :2], np.repeat(array, 2, axis=0), array + np.nan):
        with pytest.raises(ValueError):
            from_pixels(bad)
    with pytest.raises(ValueError, match="dimensions"):
        from_pixels(array, np.zeros((1, 7, 8)))
    with pytest.raises(ValueError, match="mask mode"):
        from_pixels(array, np.zeros((1, 8, 8)), "bad")
