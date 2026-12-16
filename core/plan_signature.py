"""Canonical plan identity. Filesystem paths, clock time and credentials stay outside."""

import hashlib
import json


def digest(value) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                           allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def plan_signature(*, asset: dict, style: dict, workflow: dict, models: dict, loras: list,
                   settings: dict, references: list) -> str:
    # Ordered LoRA and reference lists affect execution even if their elements match.
    return digest({
        "version": 2, "asset": asset, "style": style, "workflow_sha256": digest(workflow),
        "models": models, "loras": loras, "settings": settings, "references": references,
    })[:16]
