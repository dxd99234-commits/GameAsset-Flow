"""Resolve versioned profiles and filter only user-supplied prompt details."""

import json
import re
import unicodedata
from pathlib import Path

from . import style_config

PROFILE_DIR = (
    Path(__file__).resolve().parents[1]
    / "custom_nodes" / "comfyui_game_asset_nodes" / "style_profiles"
)
DEFAULT_PROFILE = "fantasy_handpainted@v1"
ASSET_TYPES = ("prop", "character", "scene")


def load_profiles(directory: Path = PROFILE_DIR) -> dict[str, dict]:
    """Use the declared identity, never the filename or directory iteration order."""
    profiles = {}
    for path in sorted(directory.rglob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            ident, version = data["id"], data["version"]
            if not all(isinstance(v, str) and re.fullmatch(r"[\w.-]+", v) for v in (ident, version)):
                raise ValueError("invalid id or version")
            ref = f"{ident}@{version}"
            if ref in profiles:
                raise ValueError(f"duplicate profile {ref}")
            if not isinstance(data["style_prompt"], str) or not data["style_prompt"].strip():
                raise ValueError("missing style prompt")
            for key in ("categories", "rarity", "composition"):
                if not isinstance(data[key], dict) or not data[key]:
                    raise ValueError(f"invalid {key}")
            if "lora_stack" in data:
                data["lora_stack"] = style_config.validate_lora_stack(data["lora_stack"])
            profiles[ref] = data
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{path.name}: {error}") from error
    if not profiles:
        raise ValueError("no style profiles found")
    return profiles


def _pattern(term: str) -> str:
    # ASCII word boundaries keep "key" out of "monkey" but allow "红色key".
    body = r"[\s_-]*".join(re.escape(part) for part in term.split())
    left = r"(?<![a-zA-Z0-9])" if term[0].isascii() and term[0].isalnum() else ""
    right = r"(?![a-zA-Z0-9])" if term[-1].isascii() and term[-1].isalnum() else ""
    return left + body + right


def _clean_details(details: str, terms: dict, category: str | None) -> tuple[str, list[str]]:
    blocked = list(terms.get("global", []))
    if category is not None:
        blocked.extend(terms.get("prop_only", []))
        aliases = terms.get("category_aliases", {})
        own = {v.casefold() for v in aliases.get(category, [])}
        for other, words in aliases.items():
            if other != category:
                blocked.extend(word for word in words if word.casefold() not in own)

    warnings = []
    words = sorted({s.strip() for s in blocked if s.strip()}, key=lambda s: (-len(s), s))
    text = unicodedata.normalize("NFKC", details)
    if words:
        regex = re.compile("|".join(map(_pattern, words)), re.IGNORECASE)

        def reject(match):
            warnings.append(f"已移除冲突词「{match.group()}」")
            return " "

        text = regex.sub(reject, text)
    text = re.sub(r"\s+", " ", text).strip(" ,;。；、")
    return re.sub(r"\s*[,;、]+(?:\s*[,;、]+)*\s*", ", ", text), warnings


def build_prompt(
    description: str,
    *,
    style_profile: str = DEFAULT_PROFILE,
    asset_type: str = "prop",
    category: str = "",
    rarity: str = "common",
    profiles_dir: Path = PROFILE_DIR,
    style_override: dict | None = None,
    allow_custom_category: bool = False,
    trigger_words: tuple[str, ...] | list[str] = (),
) -> tuple[str, list[str]]:
    profile = load_profiles(profiles_dir).get(style_profile)
    if profile is None:
        raise ValueError(f"unknown style profile {style_profile}")
    if asset_type not in ASSET_TYPES or asset_type not in profile["composition"]:
        raise ValueError(f"unsupported asset type {asset_type}")

    is_prop = asset_type == "prop"
    category_text = ""
    if is_prop:
        clean_cat = str(category or "").strip()
        if clean_cat in profile["categories"]:
            category_text = profile["categories"][clean_cat]
        elif allow_custom_category and clean_cat:
            category_text = f"A single stylized {clean_cat} game item with a clear readable silhouette"
        else:
            raise ValueError(f"unknown prop category {category}")
    if is_prop and rarity not in profile["rarity"]:
        raise ValueError(f"unknown prop rarity {rarity}")
    details, warnings = _clean_details(
        description, profile.get("conflict_terms", {}), category if (is_prop and category in profile["categories"]) else None
    )
    override = {} if style_override is None else style_override
    if (not isinstance(override, dict) or set(override) - {"style_prompt", "composition"}
            or any(not isinstance(v, str) or not v.strip() for v in override.values())):
        raise ValueError("invalid style override")
    triggers = style_config.normalize_triggers(trigger_words)
    style_text = override.get("style_prompt", profile["style_prompt"])
    comp_text = override.get("composition", profile["composition"][asset_type])
    if allow_custom_category:
        # Universal/multi-style mode: prioritize art style + user subject ahead of generic framing.
        parts = [
            ", ".join(triggers) if triggers else "",
            style_text,
            details,
            category_text if is_prop else "",
            profile["rarity"][rarity] if is_prop else "",
            comp_text,
        ]
    else:
        parts = [
            ", ".join(triggers) if triggers else "",
            category_text if is_prop else "",
            style_text,
            comp_text,
            details,
            profile["rarity"][rarity] if is_prop else "",
        ]
    return " ".join(part.rstrip(" .。") + "." for part in parts if part.strip()), warnings
