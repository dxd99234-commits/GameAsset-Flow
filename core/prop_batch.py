"""Read a prop sheet and select unfinished rows without touching the output tree."""

import csv
from dataclasses import asdict, dataclass, field, replace
from io import StringIO
from pathlib import Path, PureWindowsPath

import yaml
from PIL import Image

from . import gap_scanner, manifest_store, style_config, style_guard, vlm_qc
from .image_spec import TARGET_SIZES
from .plan_signature import digest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CSV = "examples/props.csv"
DEFAULT_RUN = "canvas_props_batch"
COLUMNS = ("asset_id", "name", "category", "rarity", "description", "target_size", "style_profile")


@dataclass(frozen=True)
class PropSpec:
    run_id: str
    asset_id: str
    name: str
    asset_type: str = field(default="prop", init=False)
    category: str
    rarity: str
    target_size: int
    style_profile: str
    description: str
    seed: int
    custom_style_prompt: str = ""
    trigger_words: tuple[str, ...] = ()
    lora_signature: str = ""
    allow_custom_category: bool = False
    attempt: int = 1
    retry_offset: int = 0

    @property
    def plan_signature(self) -> str:
        # Keep v0.2 digests byte-identical when no style override or LoRA is attached,
        # and keep the signature stable across automatic retry seed offsets.
        origin_seed = (self.seed - self.retry_offset) % (2**53)
        base = {
            "run_id": self.run_id, "asset_id": self.asset_id, "name": self.name,
            "asset_type": self.asset_type, "category": self.category, "rarity": self.rarity,
            "target_size": self.target_size, "style_profile": self.style_profile,
            "description": self.description, "seed": origin_seed,
        }
        payload = {"canvas_prop": 1, "spec": base}
        if self.custom_style_prompt or self.trigger_words or self.lora_signature:
            payload["style_ext"] = {
                "custom_style_prompt": self.custom_style_prompt,
                "trigger_words": list(self.trigger_words),
                "lora_signature": self.lora_signature,
            }
        return digest(payload)[:16]


def derive_seed(base_seed: int, asset_id: str) -> int:
    """Match the first generation attempt of the CLI runner."""
    return (base_seed + int(digest(asset_id)[:8], 16)) % (2**53)


def _csv_file(root: Path, csv_path: str) -> Path:
    name = str(csv_path).strip()
    windows = PureWindowsPath(name)
    if (not name or windows.anchor or ":" in name or "\x00" in name
            or ".." in windows.parts or windows.suffix.lower() != ".csv"):
        raise ValueError("csv_path must be a project-relative CSV path")
    path = root.joinpath(*windows.parts).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() != ".csv":
        raise ValueError("csv_path escapes the project directory")
    if not path.is_file():
        raise ValueError("CSV file not found under project root")
    return path


def _art_notes(root: Path) -> dict:
    for name in ("config.yaml", "config.example.yaml"):
        path = root / name
        if not path.is_file():
            continue
        if not path.resolve().is_relative_to(root):
            raise ValueError("configuration escapes the project directory")
        try:
            config = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
        except yaml.YAMLError:
            raise ValueError(f"invalid YAML in {name}") from None
        if config is None:
            return {}
        if not isinstance(config, dict) or not isinstance(config.get("art_notes", {}), dict):
            raise ValueError("art_notes must be a mapping")
        return config.get("art_notes", {})
    return {}


def _rows(text: str) -> list[dict]:
    reader = csv.DictReader(StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    try:
        header = reader.fieldnames or []
        if len(header) != len(COLUMNS) or set(header) != set(COLUMNS):
            raise ValueError("expected prop columns: " + ",".join(COLUMNS))
        rows, seen = [], set()
        for row in reader:
            if None in row or any(v is None or not v.strip() for v in row.values()):
                raise ValueError(f"line {reader.line_num}: missing or extra prop fields")
            row = {k: v.strip() for k, v in row.items()}
            key = manifest_store._token(row["asset_id"]).casefold()
            if key in seen:
                raise ValueError(f"line {reader.line_num}: duplicate asset_id")
            seen.add(key)
            rows.append(row)
    except csv.Error as exc:
        raise ValueError(f"invalid CSV near line {reader.line_num}") from exc
    return rows


def _completed(folder: Path, spec: PropSpec, item: dict | None) -> bool:
    if gap_scanner._reason(folder, item, spec.plan_signature, "final"):
        return False
    gate = item.get("rule_gate")
    if (item.get("asset_type") != "prop" or item.get("name") != spec.name
            or item.get("rarity") != spec.rarity or not isinstance(gate, dict)
            or gate.get("passed") is not True):
        return False
    # The shared scanner checks PNG metadata, CRCs and both thumbnail sizes.
    # An icon also needs the requested pixel dimensions and an actual alpha channel.
    try:
        with Image.open(manifest_store._inside(folder, item["selected_file"])) as image:
            return (image.size == (spec.target_size, spec.target_size) and image.mode == "RGBA"
                    and image.getchannel("A").getextrema() not in ((0, 0), (255, 255)))
    except (OSError, ValueError, SyntaxError):
        return False


def load_props(csv_path: str = DEFAULT_CSV, *, output_root: Path, run_id: str = DEFAULT_RUN,
               start_row: int = 1, limit: int = 0, base_seed: int = 42,
               use_art_notes: bool = True, skip_completed: bool = True, csv_text: str | None = "",
               project_root: Path = PROJECT_ROOT, style_bundle: dict | str | None = None,
               single_description: str = "", single_name: str = "", single_category: str = "generic",
               single_rarity: str = "common", single_target_size: int = 512,
               allow_custom_category: bool = False) -> list[PropSpec]:
    """Select a one-based CSV window or single manual prop before checking saved results."""
    manifest_store._token(run_id)
    if type(start_row) is not int or start_row < 1 or type(limit) is not int or limit < 0:
        raise ValueError("start_row must be positive and limit must be nonnegative")
    if type(base_seed) is not int:
        raise ValueError("base_seed must be an integer")
    root = Path(project_root).resolve()
    bundle = style_config.parse_style_bundle(style_bundle)
    profiles = style_guard.load_profiles()

    manual_desc = (single_description or "").strip()
    inline_csv = (csv_text or "").strip()
    if manual_desc and not inline_csv:
        style = (bundle["style_profile"] if bundle and bundle["style_profile"] else style_guard.DEFAULT_PROFILE)
        if style not in profiles:
            raise ValueError(f"unknown style_profile: {style}")
        cat = (single_category or "generic").strip() or "generic"
        if single_rarity not in manifest_store.RARITIES or single_rarity not in profiles[style]["rarity"]:
            raise ValueError(f"SINGLE: unknown rarity")
        if int(single_target_size) not in TARGET_SIZES:
            raise ValueError("SINGLE: invalid target_size")
        label = (single_name or "自定义道具").strip()
        aid = f"PROP_CUSTOM_{digest(label + '|' + manual_desc)[:6].upper()}"
        rows = [{
            "asset_id": aid, "name": label, "category": cat, "rarity": single_rarity,
            "description": manual_desc, "target_size": str(int(single_target_size)),
            "style_profile": style,
        }]
        custom_cat_ok = True
    else:
        text = inline_csv or _csv_file(root, csv_path).read_text(encoding="utf-8-sig")
        start = start_row - 1
        rows = _rows(text)[start:start + limit if limit else None]
        if not rows:
            return []
        custom_cat_ok = bool(allow_custom_category or bundle is not None)

    notes = _art_notes(root) if use_art_notes else {}
    style = bundle["style_profile"] if (bundle and bundle["style_profile"]) else rows[0]["style_profile"]
    if style not in profiles:
        raise ValueError(f"unknown style_profile: {style}")
    profile = profiles[style]
    custom_style = bundle["custom_style_prompt"] if bundle else ""
    triggers = tuple(bundle["trigger_words"]) if bundle else ()
    lora_sig = (
        bundle["signature"]
        if (bundle and (bundle["loras"] or custom_style or not bundle.get("enable_llm_expand", True)))
        else ""
    )

    # When switching styles inside a shared Pro batch run_id, auto-isolate by style slug
    # so existing manifests for another style never fail with style_profile mismatch.
    effective_run_id = run_id
    if bundle is not None:
        base_folder = manifest_store._inside(Path(output_root), run_id)
        base_manifest = manifest_store._inside(base_folder, "manifest.json")
        if base_manifest.is_file():
            try:
                manifest_store._read_run(base_manifest, run_id, style)
            except ValueError:
                slug = style.split("@", 1)[0]
                effective_run_id = f"{run_id}__{slug}"
                manifest_store._token(effective_run_id)

    specs = []
    for row in rows:
        key = row["asset_id"]
        if bundle is None and row["style_profile"] != style:
            raise ValueError("use a single style_profile per run")
        if not custom_cat_ok and row["category"] not in profile["categories"]:
            raise ValueError(f"{key}: unknown prop category")
        if row["rarity"] not in manifest_store.RARITIES or row["rarity"] not in profile["rarity"]:
            raise ValueError(f"{key}: unknown rarity")
        if row["target_size"] not in {str(n) for n in TARGET_SIZES}:
            raise ValueError(f"{key}: invalid target_size")
        note = notes.get(key, "")
        if not isinstance(note, str):
            raise ValueError(f"{key}: art note must be text")
        description = row["description"]
        if note.strip():
            description = note.strip() + ". " + description
        specs.append(PropSpec(
            run_id=effective_run_id, asset_id=key, name=row["name"], category=row["category"],
            rarity=row["rarity"], target_size=int(row["target_size"]), style_profile=style,
            description=description, seed=derive_seed(base_seed, key),
            custom_style_prompt=custom_style, trigger_words=triggers,
            lora_signature=lora_sig, allow_custom_category=custom_cat_ok,
        ))

    if not skip_completed:
        return specs
    folder = manifest_store._inside(Path(output_root), effective_run_id)
    path = manifest_store._inside(folder, "manifest.json")
    data = manifest_store._read_run(path, effective_run_id, style)
    index = {i["asset_id"]: i for i in data["items"]}
    pending: list[PropSpec] = []
    for s in specs:
        old = index.get(s.asset_id)
        if _completed(folder, s, old):
            continue
        # Auto-offset seed when retrying a previously failed (needs_review) item with the same plan_signature
        # so re-runs genuinely explore fresh seeds instead of regenerating the identical failing image.
        if (
            isinstance(old, dict)
            and old.get("plan_signature") == s.plan_signature
            and old.get("status") != "completed"
        ):
            prev_attempts = max(1, int(old.get("attempts") or 1))
            next_attempt = min(prev_attempts + 1, vlm_qc.MAX_ATTEMPTS)
            # Advance seed offset beyond previous attempt seed even if attempts hit the 5-cap.
            prev_seed = (old.get("provenance") or {}).get("seed")
            if isinstance(prev_seed, int):
                offset = max(prev_attempts, (prev_seed - s.seed) % (2**53) + 1)
            else:
                offset = prev_attempts
            s = replace(s, seed=(s.seed + offset) % (2**53), attempt=next_attempt, retry_offset=offset)
        pending.append(s)
    return pending
