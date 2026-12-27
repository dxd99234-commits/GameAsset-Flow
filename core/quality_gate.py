"""Deterministic icon checks. Ratios are normalized, not percentage points."""

from dataclasses import dataclass

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from .image_spec import ALPHA_THRESHOLD, check_parameters, normalize_image

NEIGHBORS = np.ones((3, 3), dtype=bool)


@dataclass(frozen=True)
class CheckedAsset:
    """Keep the pixels and their decision together across a node connection."""

    image: Image.Image
    report: dict
    vlm_qc: dict | None = None
    vlm_threshold: float = 85.0


def _halo_ratio(rgb: np.ndarray, visible: np.ndarray) -> float:
    # A white rim next to darker material is suspect. A uniformly white icon
    # or white RGB hidden under zero alpha should not be flagged.
    edge = visible & ~ndi.binary_erosion(visible, structure=NEIGHBORS, iterations=2)
    darkest = rgb.min(axis=2)
    bright = edge & (darkest >= 225)
    if not bright.any():
        return 0.0
    darker = visible & ~edge & (darkest < 175)
    near_dark = ndi.maximum_filter(darker, size=9)
    return float((bright & near_dark).sum() / edge.sum())


def check_image(
    image: Image.Image, target_size: int = 512, alpha_threshold: int = ALPHA_THRESHOLD
) -> dict:
    check_parameters(target_size, alpha_threshold)
    issues = []
    width, height = image.size
    if image.size != (target_size, target_size):
        issues.append("resolution_mismatch")

    has_alpha = "A" in image.getbands()
    rgba = np.asarray(image.convert("RGBA"))
    alpha = rgba[:, :, 3]
    visible = alpha >= alpha_threshold
    if not has_alpha:
        issues.append("missing_alpha")
    elif not visible.any():
        issues.append("empty_alpha")
    elif alpha.min() == 255:
        issues.append("opaque_alpha")

    coverage = float(visible.mean())
    clipped = bool(visible[[0, -1], :].any() or visible[:, [0, -1]].any())
    halo = 0.0
    if visible.any():
        if not 0.08 <= coverage <= 0.80:
            issues.append("alpha_coverage")
        if clipped:
            issues.append("border_clipped")

        # An outlying speck must not make a tiny subject appear full-size.
        labels, _ = ndi.label(visible, structure=NEIGHBORS)
        sizes = np.bincount(labels.ravel())[1:]
        main = int(sizes.argmax())
        y, x = ndi.find_objects(labels == main + 1, max_label=1)[0]
        extent = max((x.stop - x.start) / width, (y.stop - y.start) / height)
        if not 0.55 <= extent <= 0.95:
            issues.append("subject_extent")
        small = sizes <= max(4, round(width * height * 0.00006))
        small[main] = False
        if small.sum() > 4:
            # Lanczos can leave faint islands just outside a curved edge.
            # Ignore only components wholly faint AND within two pixels of it.
            near_main = ndi.maximum_filter(labels == main + 1, size=5)
            distinct = visible & ((alpha > 16) | ~near_main)
            small_ids = np.unique(labels[distinct])
            if small[small_ids - 1].sum() > 4:
                issues.append("isolated_fragments")

        halo = _halo_ratio(rgba[:, :, :3], visible)
        if halo > 0.18:
            issues.append("edge_halo")

    return {
        "passed": not issues,
        "width": width,
        "height": height,
        "alpha_coverage": round(coverage, 6),
        "edge_halo_ratio": round(halo, 6),
        "border_clipped": clipped,
        "issues": issues,
    }


def check_candidate(image: Image.Image, asset_type: str, target_size: int | tuple[int, int],
                    stage: str) -> CheckedAsset:
    if asset_type != "prop":
        # Full frames have no icon alpha, square crop or edge-clearance requirement.
        expected = (target_size, target_size) if isinstance(target_size, int) else target_size
        coverage = 1.0
        if "A" in image.getbands():
            coverage = float((np.asarray(image.getchannel("A")) >= ALPHA_THRESHOLD).mean())
        issues = []
        if image.size != expected:
            issues.append("resolution_mismatch")
        if not coverage:
            issues.append("empty_alpha")
        report = {
            "width": image.width, "height": image.height, "passed": not issues,
            "alpha_coverage": round(coverage, 6), "border_clipped": False,
            "edge_halo_ratio": 0.0, "issues": issues,
        }
    else:
        if stage == "final" and image.mode == "RGBA" and image.getextrema()[3][0] < 255:
            if image.getextrema()[3][1] >= 8:
                image = normalize_image(image, target_size, smooth_upscale=True).image
        report = check_image(image, target_size)
    if stage == "generate":
        report["issues"].append("generation_only")
        report["passed"] = False
    return CheckedAsset(image, report)
