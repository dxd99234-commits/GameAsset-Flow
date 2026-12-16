"""RGBA conversion, alpha trim, layout and preview images. All operations run on CPU."""

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps

TARGET_SIZES = (256, 512, 1024)
ALPHA_THRESHOLD = 8
MASK_MODES = ("transparency", "foreground")


def _uint8(values: np.ndarray) -> np.ndarray:
    if not np.isfinite(values).all():
        raise ValueError("non-finite pixel value")
    return np.rint(values.clip(0, 1) * 255).astype(np.uint8)


def from_pixels(
    pixels: np.ndarray, mask: np.ndarray | None = None, mask_mode: str = "transparency"
) -> Image.Image:
    """Adapt one normalized BHWC frame and an optional BHW mask."""
    if pixels.ndim != 4 or pixels.shape[0] != 1 or pixels.shape[-1] not in (3, 4):
        raise ValueError("expected a single RGB or RGBA frame")
    image = Image.fromarray(_uint8(pixels[0]))
    if mask is not None:
        if mask.shape != pixels.shape[:3]:
            raise ValueError("mask and frame dimensions must match")
        if mask_mode not in MASK_MODES:
            raise ValueError("unknown mask mode")
        # An explicitly supplied mask takes precedence over embedded alpha.
        alpha = 1.0 - mask[0] if mask_mode == "transparency" else mask[0]
        image.putalpha(Image.fromarray(_uint8(alpha)))
    return image


def to_pixels(image: Image.Image) -> np.ndarray:
    return np.asarray(image, dtype=np.float32)[None, ...] / 255.0


def check_parameters(target_size: int, alpha_threshold: int) -> None:
    if target_size not in TARGET_SIZES:
        raise ValueError(f"target size must be one of {TARGET_SIZES}")
    if not 1 <= alpha_threshold <= 255:
        raise ValueError("alpha_threshold must be between 1 and 255")


@dataclass(frozen=True)
class IconSet:
    image: Image.Image
    thumb64: Image.Image
    thumb128: Image.Image


def previews(image: Image.Image) -> IconSet:
    def resize(size):
        if image.width != image.height:
            return ImageOps.pad(image.convert("RGBA"), (size, size), Image.Resampling.LANCZOS,
                                color=(0, 0, 0, 0))
        return image.resize((size, size), Image.Resampling.LANCZOS)

    return IconSet(image, resize(64), resize(128))


def normalize_image(
    image: Image.Image, target_size: int = 512, subject_ratio: float = 0.78,
    alpha_threshold: int = ALPHA_THRESHOLD, *, smooth_upscale: bool = False,
) -> IconSet:
    """Fit the longest side of the visible bounding box without stretching."""
    check_parameters(target_size, alpha_threshold)
    if not 0 < subject_ratio <= 1:
        raise ValueError("subject_ratio must be in (0, 1]")
    if image.mode != "RGBA":
        raise ValueError("RGBA required, connect the alpha mask for RGB input")
    alpha = image.getchannel("A")
    if alpha.getextrema()[0] == 255:
        raise ValueError("fully opaque input, remove the background first")
    box = alpha.point([255 if a >= alpha_threshold else 0 for a in range(256)]).getbbox()
    if box is None:
        raise ValueError("no visible subject at this alpha threshold")

    crop = image.crop(box)
    scale = target_size * subject_ratio / max(crop.size)
    width, height = (max(1, round(n * scale)) for n in crop.size)
    # Pillow resizes RGBA in premultiplied space. Applying alpha again when
    # pasting would darken translucent edges and lose fine detail.
    # Large automatic upscales can stretch the faint Lanczos echo beyond
    # the two-pixel speck tolerance. Keep the original node default intact.
    kernel = Image.Resampling.BICUBIC if smooth_upscale and scale > 1 else Image.Resampling.LANCZOS
    crop = crop.resize((width, height), kernel)
    canvas = Image.new("RGBA", (target_size, target_size))
    canvas.paste(crop, ((target_size - width) // 2, (target_size - height) // 2))
    return previews(canvas)
