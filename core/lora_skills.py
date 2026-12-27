"""Framework-free, data-driven LoRA prompt-expansion skill loader & matcher.

Each trained LoRA can ship a companion JSON skill in:
  custom_nodes/comfyui_game_asset_nodes/lora_skills/<skill_id>.json

When that LoRA is active in GameStyleConfig, GameAsset-Flow automatically loads its
skill so the local LLM (Qwen3-VL) expands prompts strictly according to that LoRA's
proven template, glossary, few-shot examples, and forbidden-term guardrails.
"""

import fnmatch
import json
import re
from pathlib import Path

SKILLS_DIR = (
    Path(__file__).resolve().parent.parent
    / "custom_nodes"
    / "comfyui_game_asset_nodes"
    / "lora_skills"
)


def load_lora_skills(skills_dir: Path | None = None) -> dict[str, dict]:
    """Load all valid LoRA prompt-expansion skill JSON files."""
    folder = Path(skills_dir) if skills_dir is not None else SKILLS_DIR
    if not folder.exists():
        return {}
    skills: dict[str, dict] = {}
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not data.get("id"):
            continue
        skill_id = str(data["id"]).strip()
        skills[skill_id] = data
    return skills


def match_lora_skill(loras: list[dict] | None, skills_dir: Path | None = None) -> dict | None:
    """Return the first matching LoRA skill for the active LoRA stack, or None."""
    if not loras:
        return None
    skills = load_lora_skills(skills_dir=skills_dir)
    if not skills:
        return None
    for entry in loras:
        if not isinstance(entry, dict):
            continue
        raw = str(entry.get("file") or entry.get("name") or "").strip().replace("\\", "/")
        if not raw:
            continue
        base = raw.rsplit("/", 1)[-1].casefold()
        rel = raw.casefold()
        for skill in skills.values():
            patterns = skill.get("match_loras") or []
            for pat in patterns:
                p = str(pat or "").strip().replace("\\", "/").casefold()
                if not p:
                    continue
                if fnmatch.fnmatch(base, p) or fnmatch.fnmatch(rel, p):
                    return skill
    return None


def strip_forbidden_terms(text: str, forbidden_terms: list[str] | tuple[str, ...] | None) -> tuple[str, list[str]]:
    """Remove forbidden style/micro-texture words cleanly while preserving valid English grammar."""
    if not text or not forbidden_terms:
        return text, []
    cleaned = text
    removed: list[str] = []
    # Longest phrases first so multi-word phrases like "finely engraved" strip cleanly before sub-words.
    ordered = sorted({str(t).strip() for t in forbidden_terms if str(t).strip()}, key=len, reverse=True)
    for term in ordered:
        pat = re.compile(rf"\b{re.escape(term)}\b", re.IGNORECASE)
        if pat.search(cleaned):
            cleaned = pat.sub("", cleaned)
            removed.append(term)
    if removed:
        cleaned = re.sub(r"\s+([,.;:])", r"\1", cleaned)
        cleaned = re.sub(r",\s*,+", ",", cleaned)
        cleaned = re.sub(r"\b(?:with|and)\s*,", ",", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned, removed


def resolve_skill_asset(
    skill: dict | None,
    rel_path: str | None,
    skills_dir: Path | None = None,
) -> Path | None:
    """Safely resolve an auxiliary asset (e.g. qc_skill.reference_image) inside skills_dir."""
    if not isinstance(skill, dict) or not rel_path:
        return None
    raw = str(rel_path).strip().replace("\\", "/")
    if not raw or raw.startswith("/") or ":" in raw:
        return None
    folder = (Path(skills_dir) if skills_dir is not None else SKILLS_DIR).resolve()
    candidate = (folder / raw).resolve()
    if not candidate.is_relative_to(folder) or not candidate.is_file():
        return None
    return candidate
