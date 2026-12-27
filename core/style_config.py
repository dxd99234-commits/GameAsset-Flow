"""Framework-free style bundle, multi-LoRA normalization, and safe output directory helpers."""

import json
import math
from pathlib import Path, PureWindowsPath

from . import lora_skills
from .plan_signature import digest

SCHEMA_VERSION = "1.0"
NONE_LORA = "none"
MAX_STRENGTH = 2.0


def normalize_lora_name(name: str | None) -> str:
    """Validate a ComfyUI loras-relative filename or return empty string for bypass."""
    raw = str(name or "").strip()
    if not raw or raw.casefold() in {NONE_LORA, "off", "disabled", "(none)"}:
        return ""
    win = PureWindowsPath(raw)
    if win.anchor or ":" in raw or "\x00" in raw or ".." in win.parts:
        raise ValueError(f"invalid lora path: {raw}")
    if win.suffix.lower() not in {".safetensors", ".pt", ".ckpt", ".bin"}:
        raise ValueError(f"unsupported lora extension: {raw}")
    return "/".join(win.parts)


def normalize_triggers(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = [part.strip() for part in value.replace("，", ",").split(",")]
    elif isinstance(value, (list, tuple)):
        items = [str(part).strip() for part in value]
    else:
        raise ValueError("trigger_words must be text or list of strings")
    result, seen = [], set()
    for item in items:
        if not item:
            continue
        key = item.casefold()
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result


def normalize_lora_entry(entry: dict) -> dict | None:
    if not isinstance(entry, dict):
        raise ValueError("lora entry must be a mapping")
    file_path = normalize_lora_name(entry.get("file") or entry.get("name"))
    if not file_path:
        return None
    model_strength = float(entry.get("strength_model", 1.0))
    clip_strength = float(entry.get("strength_clip", 0.0))
    for label, val in (("strength_model", model_strength), ("strength_clip", clip_strength)):
        if not math.isfinite(val) or abs(val) > MAX_STRENGTH:
            raise ValueError(f"{label} out of safe range [-{MAX_STRENGTH}, {MAX_STRENGTH}]")
    if model_strength == 0.0 and clip_strength == 0.0:
        return None
    return {
        "file": file_path,
        "strength_model": round(model_strength, 4),
        "strength_clip": round(clip_strength, 4),
        "trigger_words": normalize_triggers(entry.get("trigger_words", [])),
    }


def validate_lora_stack(entries) -> list[dict]:
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise ValueError("lora_stack must be a list")
    cleaned = []
    for entry in entries:
        item = normalize_lora_entry(entry)
        if item is not None:
            cleaned.append(item)
    return cleaned


def build_style_bundle(
    style_profile: str,
    *,
    custom_style_prompt: str = "",
    custom_negative: str = "",
    enable_lora: bool = True,
    preset_loras: list[dict] | None = None,
    manual_loras: list[dict] | None = None,
    enable_llm_expand: bool = True,
    enable_vlm_qc: bool = False,
    vlm_threshold: float = 85.0,
) -> dict:
    """Create a deterministic JSON-serializable style + LoRA bundle shared across all pipelines."""
    custom_prompt = str(custom_style_prompt or "").strip()
    extra_neg = str(custom_negative or "").strip()
    active_loras: list[dict] = []
    triggers: list[str] = []
    matched_skill = None
    if enable_lora:
        for group in (preset_loras or [], manual_loras or []):
            for item in validate_lora_stack(group):
                active_loras.append(item)
                for word in item["trigger_words"]:
                    if word.casefold() not in {t.casefold() for t in triggers}:
                        triggers.append(word)
        matched_skill = lora_skills.match_lora_skill(active_loras)
        if matched_skill and not triggers:
            for word in normalize_triggers(matched_skill.get("default_trigger")):
                if word.casefold() not in {t.casefold() for t in triggers}:
                    triggers.append(word)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "style_profile": str(style_profile or "").strip(),
        "custom_style_prompt": custom_prompt,
        "custom_negative": extra_neg,
        "enable_lora": bool(enable_lora),
        "enable_llm_expand": bool(enable_llm_expand),
        "loras": active_loras,
        "trigger_words": triggers,
    }
    if matched_skill:
        payload["lora_skill_id"] = str(matched_skill["id"])
        payload["lora_skill_name"] = str(matched_skill.get("name") or matched_skill["id"])
    if enable_vlm_qc:
        payload["enable_vlm_qc"] = True
        payload["vlm_threshold"] = float(max(0.0, min(100.0, float(vlm_threshold))))
    payload["signature"] = digest(payload)[:12]
    return payload


def parse_style_bundle(raw) -> dict | None:
    if raw is None:
        return None
    if isinstance(raw, dict):
        data = raw
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        data = json.loads(text)
    else:
        raise ValueError("style_bundle must be a JSON string or dict")
    if not isinstance(data, dict):
        raise ValueError("style_bundle must decode to an object")
    return build_style_bundle(
        data.get("style_profile", ""),
        custom_style_prompt=data.get("custom_style_prompt", ""),
        custom_negative=data.get("custom_negative", ""),
        enable_lora=bool(data.get("enable_lora", True)),
        manual_loras=data.get("loras", []),
        enable_llm_expand=bool(data.get("enable_llm_expand", True)),
        enable_vlm_qc=bool(data.get("enable_vlm_qc", False)),
        vlm_threshold=float(data.get("vlm_threshold", 85.0)),
    )


def resolve_safe_output_dir(output_root: Path, relative_dir: str, namespace: str = "GameAsset-Flow") -> Path:
    """Resolve an output directory strictly inside <output_root>/<namespace>."""
    base = Path(output_root).resolve()
    allowed = (base / namespace).resolve()
    raw = str(relative_dir or "").strip().replace("\\", "/")
    if not raw:
        return allowed
    parts = [p for p in raw.split("/") if p]
    if parts and parts[0] == namespace:
        parts = parts[1:]
    if not parts:
        return allowed
    rel = "/".join(parts)
    from . import manifest_store as store

    candidate = store._inside(allowed, rel)
    resolved = candidate.resolve()
    if not resolved.is_relative_to(allowed):
        raise ValueError("output directory escapes allowed GameAsset-Flow root")
    if resolved.is_file():
        return resolved.parent
    return resolved
