"""Read-only reconciliation of plan identities, manifests and the actual PNGs."""

import hashlib
import json
from pathlib import Path

from PIL import Image

from .manifest_store import _inside, _read_run, _token


def _png_matches(file: Path, item: dict, size=None) -> bool:
    with Image.open(file) as image:
        if image.format != "PNG" or (size and image.size != (size, size)):
            return False
        image.verify()
        return (image.info.get("asset_id") == item["asset_id"]
                and image.info.get("plan_signature") == item["plan_signature"])


def file_digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _reason(folder, item, signature, stage):
    if item is None:
        return "missing_entry"
    if item.get("plan_signature") != signature:
        return "plan_changed"
    if stage == "final" and item.get("status") != "completed":
        return "unfinished"
    try:
        path = _inside(folder, item["selected_file"])
        small = item["thumbnail_file"]
        large = small.replace("/_thumb64/", "/_thumb128/").removesuffix("_64px.png") + "_128px.png"
        if not _png_matches(path, item):
            return "invalid_image"
        for name, size in ((small, 64), (large, 128)):
            if not _png_matches(_inside(folder, name), item, size):
                return "invalid_thumbnail"
        if stage == "generate":
            # An RGB checkpoint can finish generation, never the final alpha gate.
            proof = _inside(folder, "generated/" + item["asset_id"] + ".json")
            checkpoint = json.loads(proof.read_text(encoding="utf-8"))
            if checkpoint != {"signature": signature, "sha256": file_digest(path)}:
                return "stale_checkpoint"
    except (OSError, ValueError, KeyError, AttributeError, SyntaxError, TypeError):
        return "missing_or_corrupt_file"
    return None


def scan(output_root: Path, run_id: str, style_profile: str, plans: dict[str, str],
         stage: str = "final") -> dict[str, str]:
    """Return only outstanding IDs. Invalid manifests are never reset silently."""
    if stage not in ("generate", "final"):
        raise ValueError("unknown stage")
    folder = _inside(output_root, _token(run_id))
    manifest = _read_run(_inside(folder, "manifest.json"), run_id, style_profile)
    by_id = {item["asset_id"]: item for item in manifest["items"]}
    return {
        asset_id: reason for asset_id, signature in plans.items()
        if (reason := _reason(folder, by_id.get(_token(asset_id)), signature, stage))
    }
