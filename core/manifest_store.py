"""Commit a run's image files before atomically publishing its UTF-8 manifest."""

import hashlib
import json
import os
import re
import stat
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from filelock import FileLock
from PIL import Image, PngImagePlugin

from .image_spec import previews
from .quality_gate import CheckedAsset
from .style_guard import ASSET_TYPES, DEFAULT_PROFILE
from .tiering import STEPS
from .vlm_qc import limit_attempts, passes

RARITIES = ("common", "uncommon", "rare", "epic")
SCHEMA_VERSION = "1.0"


def _token(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,95}", value) or re.fullmatch(
        r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", value, re.I
    ):
        raise ValueError("invalid run_id or asset_id")
    return value


def _inside(base: Path, relative: str) -> Path:
    # Resolving two paths independently during mkdir can return different
    # Windows aliases. Only allow simple components and refuse redirections.
    path = base
    for part in relative.split("/"):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", part) or part.endswith("."):
            raise ValueError("output escapes its directory")
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        flags = getattr(info, "st_file_attributes", 0)
        if stat.S_ISLNK(info.st_mode) or flags & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("output contains a symlink or reparse point")
    return path


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _json(value) -> str:
    # ASCII escapes allow multilingual values in PNG tEXt (Latin-1).
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _png(image: Image.Image, metadata: dict) -> bytes:
    info = PngImagePlugin.PngInfo()
    for key, value in metadata.items():
        info.add_text(key, _json(value) if not isinstance(value, str) else value)
    buf = BytesIO()
    image.save(buf, "PNG", pnginfo=info)
    return buf.getvalue()


def _read_run(path: Path, run_id: str, style_profile: str) -> dict:
    header = dict(schema_version=SCHEMA_VERSION, run_id=run_id, style_profile=style_profile)
    if not path.exists():
        return {**header, "items": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or any(data.get(k) != v for k, v in header.items()):
        raise ValueError("manifest version, run or style mismatch")
    items = data.get("items")
    if not isinstance(items, list) or not all(isinstance(i, dict) and "asset_id" in i for i in items):
        raise ValueError("invalid manifest items")
    if len({_token(i["asset_id"]).casefold() for i in items}) != len(items):
        raise ValueError("duplicate asset_id in manifest")
    return data


def _paths(asset_id: str, asset_type: str, group: str, version: int) -> tuple[str, str, str]:
    folder = f"{asset_type}s/{group}"
    stem = f"{asset_id}_v{version:02d}"
    # Keep the v01 thumbnail convention. Later versions live in separate folders.
    prefix = "" if version == 1 else f"v{version:02d}/"
    return (
        f"{folder}/{stem}.png",
        f"{folder}/_thumb64/{prefix}{asset_id}_64px.png",
        f"{folder}/_thumb128/{prefix}{asset_id}_128px.png",
    )


def _source(provenance: dict | None, final_prompt: str) -> dict:
    source = dict(backend="comfyui_local", workflow="", base_model="", loras=[],
                  seed=None, final_prompt="", duration_sec=None)
    if provenance is not None:
        if not isinstance(provenance, dict) or provenance.keys() - source.keys():
            raise ValueError("invalid provenance fields")
        source.update(provenance)
    if final_prompt:
        source["final_prompt"] = final_prompt
    if not isinstance(source["loras"], list) or not all(
        isinstance(entry, dict) and set(entry) == {"name", "weight"} for entry in source["loras"]
    ):
        raise ValueError("invalid LoRA list")
    return source


def export_asset(
    output_root: Path, checked: CheckedAsset, *, run_id: str, asset_id: str, name: str,
    asset_type: str = "prop", rarity: str = "common", style_profile: str = DEFAULT_PROFILE,
    provenance: dict | None = None, final_prompt: str = "", plan_signature: str | None = None,
    tier: str | None = None, location_group: str | None = None, attempts: int = 1,
    vlm_qc: dict | None = None, threshold: float = 85,
) -> dict:
    """Upsert one item. A retry of the same result reuses its files and entry."""
    _token(asset_id)
    folder = _inside(output_root, _token(run_id))
    limit_attempts(attempts)
    group = rarity
    if asset_type == "character":
        group = tier or rarity
        if group not in STEPS:
            raise ValueError("invalid character tier")
        rarity = group
    elif asset_type == "scene":
        group = _token(location_group or "")
    elif asset_type not in ASSET_TYPES or rarity not in RARITIES:
        raise ValueError("invalid asset type or rarity")
    if not name.strip():
        raise ValueError("missing name")
    if vlm_qc is None or vlm_qc.get("enabled") is False:
        review = {"enabled": False, "passed": None, "score": None, "dimensions": {},
                  "hard_failures": [], "issues": []}
        visual_ok = True
    else:
        review = {**vlm_qc, "enabled": True}
        visual_ok = passes(review, threshold)
    completed = checked.report["passed"] is True and visual_ok
    if not re.fullmatch(r"[\w.-]+@[\w.-]+", style_profile):
        raise ValueError("invalid style reference")
    source = _source(provenance, final_prompt)
    meta = dict(asset_id=asset_id, asset_type=asset_type, style_profile=style_profile,
                run_id=run_id, provenance=source)
    # For standalone exports hash the declared inputs, excluding elapsed time.
    # A caller with a full execution plan can provide its own signature.
    if plan_signature is None:
        inputs = {**meta, "name": name, "rarity": rarity, "provenance": dict(source, duration_sec=None)}
        if asset_type == "scene":
            inputs["location_group"] = group
        plan_signature = hashlib.sha256(_json(inputs).encode()).hexdigest()[:16]
    if not re.fullmatch(r"(?:[a-f0-9]{8}|[a-f0-9]{16})", plan_signature):
        raise ValueError("invalid plan signature")
    meta["plan_signature"] = plan_signature
    images = previews(checked.image)
    files = [_png(img, meta) for img in (images.image, images.thumb64, images.thumb128)]
    folder.mkdir(parents=True, exist_ok=True)
    # A cross-process OS lock covers the entire read/modify/publish operation.
    with FileLock(str(_inside(folder, ".manifest.lock")), timeout=30):
        manifest = _inside(folder, "manifest.json")
        data = _read_run(manifest, run_id, style_profile)
        index = {item["asset_id"]: item for item in data["items"]}
        old = index.get(asset_id)
        if old is None and any(k.casefold() == asset_id.casefold() for k in index):
            raise ValueError("case-insensitive asset_id collision")
        version = 1
        if old:
            match = re.search(r"_v(\d+)\.png$", old["selected_file"])
            if not match:
                raise ValueError("invalid previous selected_file")
            version = int(match[1])
            prior = _inside(folder, old["selected_file"])
            moved = old["selected_file"] != _paths(asset_id, asset_type, group, version)[0]
            if moved or (prior.exists() and prior.read_bytes() != files[0]) or (
                old["asset_type"], old["rarity"]
            ) != (asset_type, rarity):
                version += 1
        names = _paths(asset_id, asset_type, group, version)
        for relative, blob in zip(names, files, strict=True):
            path = _inside(folder, relative)
            if not path.exists() or path.read_bytes() != blob:
                _atomic_write(path, blob)

        item = {
            "asset_id": asset_id, "asset_type": asset_type, "name": name, "rarity": rarity,
            "plan_signature": plan_signature,
            "status": "completed" if completed else "needs_review",
            "attempts": attempts, "selected_file": names[0], "thumbnail_file": names[1],
            "rule_gate": checked.report,
            "vlm_qc": review,
            "provenance": source,
        }
        if old != item:
            index[asset_id] = item
            data["items"] = [index[k] for k in sorted(index)]
            text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
            _atomic_write(manifest, text.encode("utf-8"))
        return item


def record_attempt(folder: Path, asset_id: str, signature: str, attempt: int,
                   checked: CheckedAsset, review: dict | None, source: dict, passed: bool,
                   reference_id: str, reference_sha256: str | None, *, keep_image=True) -> None:
    """Keep the actual candidate and its own decision, independent of best-of selection."""
    prefix = f"attempts/{_token(asset_id)}/{_token(signature)}/{attempt:02d}"
    metadata = {"asset_id": asset_id, "plan_signature": signature, "provenance": source}
    evidence = {
        **metadata, "attempt": attempt, "passed": passed, "rule_gate": checked.report,
        "vlm_qc": review, "reference_id": reference_id, "reference_sha256": reference_sha256,
    }
    if keep_image:
        _atomic_write(_inside(folder, prefix + ".png"), _png(checked.image, metadata))
    _atomic_write(_inside(folder, prefix + ".json"),
                  (json.dumps(evidence, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode())
