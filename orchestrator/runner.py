"""Plan CSV rows, reconcile durable progress and execute one asset step at a time."""

import csv
import hashlib
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from PIL import Image

from core import gap_scanner, manifest_store, style_guard, vlm_qc
from core.image_spec import TARGET_SIZES
from core.plan_signature import digest, plan_signature
from core.quality_gate import CheckedAsset, check_candidate
from core.tiering import character_plan

from .backends.base import Request
from .workflow import accepts_reference, validate_workflow
from .layout import DIRECTIONS, dimensions, lora_stack


@dataclass(frozen=True)
class Options:
    stage: str = "final"
    backend: str = "comfyui_local"
    qc: str = "off"
    seed: int = 42
    size: int | None = None
    width: int | None = None
    height: int | None = None
    threshold: int = 85
    max_attempts: int = 5
    image_model: str = ""
    vision_model: str = ""

    def __post_init__(self):
        vlm_qc.limit_attempts(self.max_attempts)
        if (self.width is None) != (self.height is None) or (self.size is not None and self.width is not None):
            raise ValueError("choose --size or provide both --width and --height")
        dims = (n for n in (self.size, self.width, self.height) if n is not None)
        if not 0 <= self.threshold <= 100 or any(type(n) is not int or not 0 < n <= 8192 or n % 8 for n in dims):
            raise ValueError("invalid threshold or generation size")
        if self.stage not in ("generate", "final") or self.qc not in ("off", "local_vlm", "compatible"):
            raise ValueError("unknown stage or review mode")


@dataclass(frozen=True)
class Job:
    asset_id: str
    name: str
    asset_type: str
    target_size: int | tuple[int, int]
    width: int
    height: int
    loras: list
    prompt: str
    signature: str
    group: str
    reference_id: str = ""


@dataclass
class Plan:
    jobs: list[Job]
    style: str
    graph: dict
    models: dict
    loras: list
    options: Options
    workflow_name: str
    reference: bytes | None = None
    ref_graph: dict | None = None
    ref_workflow_name: str = ""

    def gaps(self, root, run_id):
        gaps = gap_scanner.scan(root, run_id, self.style, {
            job.asset_id: job.signature for job in self.jobs
        }, self.options.stage)
        if self.ref_graph is not None:
            folder = root / run_id
            manifest = manifest_store._read_run(
                manifest_store._inside(folder, "manifest.json"), run_id, self.style)
            items = {i["asset_id"]: i for i in manifest["items"]}
            dependencies = {j.asset_id: j.reference_id for j in self.jobs if j.reference_id}
            gap_scanner.check_references(folder, items, dependencies, gaps)
        return gaps


HEADERS = {
    "prop": "asset_id name category rarity description target_size style_profile",
    "character": "asset_id name tier group_flag max_spec_override description outfit_variants style_profile",
    "scene": "asset_id location_group name view_type description layout_ref_id",
}


def _rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        kind = next((k for k, v in HEADERS.items() if reader.fieldnames == v.split()), None)
        if kind is None:
            raise ValueError("CSV header must match the prop, character or scene contract")
        rows = list(reader)
    if not rows or any(None in r or None in r.values() for r in rows):
        raise ValueError("empty CSV or malformed row")
    ids = [manifest_store._token(r["asset_id"]).casefold() for r in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate asset_id")
    if kind == "scene":
        rows.sort(key=lambda r: r["view_type"] != "establishing")
    return kind, rows


def _art_notes(config, asset_id, key):
    notes = config.get("art_notes", {})
    if not isinstance(notes, dict):
        raise ValueError("art_notes must map asset or step IDs to strings")
    parts = []
    for identifier in dict.fromkeys((asset_id, key)):
        value = notes.get(identifier, "")
        if not isinstance(value, str):
            raise ValueError(f"invalid art note for {identifier}")
        if value.strip():
            parts.append(value.strip())
    return ". ".join(parts)


def make_plan(csv_path: Path, workflow: Path, config: dict, opts: Options,
              limit: int | None = None, reference: Path | None = None, *,
              ref_workflow: Path | None = None, location_group: str | None = None) -> Plan:
    graph = json.loads(workflow.read_text(encoding="utf-8"))
    validate_workflow(graph)
    kind, rows = _rows(csv_path)
    if location_group:
        rows = [r for r in rows if r.get("location_group") == location_group]
        if not rows:
            raise ValueError("unknown location_group")
    ref_graph = None
    if ref_workflow is not None:
        ref_graph = json.loads(ref_workflow.read_text(encoding="utf-8"))
        validate_workflow(ref_graph)
        if not accepts_reference(ref_graph):
            raise ValueError("reference workflow must bind {{reference}}")
        if accepts_reference(graph) and reference is None:
            raise ValueError("the first workflow needs an external reference or a reference-free template")
        if opts.stage != "final":
            raise ValueError("--ref-workflow requires approved upstream results, use --stage final")
    config_models = dict(config["comfyui"]["models"])
    loras = config_models.pop("loras", [])
    overrides = config_models.pop("asset_loras", {})
    if not isinstance(overrides, dict):
        raise ValueError("asset_loras must map asset IDs to LoRA lists")
    style = config["style_profile"]
    profile = style_guard.load_profiles()[style]
    content = reference.read_bytes() if reference else None
    if reference and not accepts_reference(graph):
        raise ValueError("workflow must bind {{reference}}")
    if limit is not None and limit < 1:
        raise ValueError("limit must be positive")
    jobs = []
    ids = {}
    for row in rows[:limit]:
        if row.get("style_profile", style) != style:
            raise ValueError("use one configured style per run")
        if not row["name"].strip() or not row["description"].strip():
            raise ValueError("asset name and description required")
        size = int(row["target_size"]) if kind == "prop" else None
        stack = lora_stack(loras, overrides, row["asset_id"])
        if kind == "prop" and size not in TARGET_SIZES:
            raise ValueError("invalid target_size")
        group, steps = row.get("rarity", ""), [""]
        if kind == "character":
            group, steps = character_plan(row["tier"], row["group_flag"], row["max_spec_override"])
        elif kind == "scene":
            group = manifest_store._token(row["location_group"])
            ref = row["layout_ref_id"]
            if row["view_type"] not in ("establishing", "shot", "reverse_shot", "night_variant"):
                raise ValueError("unknown view_type")
            if row["view_type"] == "establishing":
                if ref:
                    raise ValueError("establishing view cannot reference itself")
            elif ref not in ids or ids[ref].group != group or ids[ref].reference_id:
                raise ValueError("scene must reference an establishing view in the same group")
        first = ""
        for step in steps:
            key = manifest_store._token(row["asset_id"] + ("__" + step if step else ""))
            ref_id = row.get("layout_ref_id", first)
            active_graph = ref_graph if ref_id and ref_graph is not None else graph
            width, height = dimensions(kind, step, opts)
            note = _art_notes(config, row["asset_id"], key)
            detail = row["description"]
            if note:
                detail = note + ". " + detail
            if kind == "prop" and any(n["class_type"] == "RemoveBackground" for n in active_graph.values()):
                detail += (". Paint the specified material accurately. Bold hand-painted 2D inventory icon, "
                           "broad opaque brush marks and a clean silhouette against a solid neutral field, "
                           "no ground shadow, no floating debris.")
            if kind != "prop":
                view = step or row["view_type"]
                detail = DIRECTIONS[view] + " " + detail
                if kind == "character":
                    detail += ". Illustrated 2D character concept art on a plain warm ivory ground."
                    if step == "outfit":
                        detail += " " + row["outfit_variants"]
            prompt, _ = style_guard.build_prompt(
                detail, style_profile=style, asset_type=kind, category=row.get("category", ""),
                rarity=row.get("rarity", "common"),
                style_override=config.get("style_overrides", {}).get(kind),
            )
            use_external = content and (not ref_id or ref_graph is None)
            refs = [hashlib.sha256(content).hexdigest()] if use_external else []
            if ref_id:
                refs.append(ids[ref_id].signature)
            settings = asdict(opts)
            settings.pop("width")
            settings.pop("height")
            settings["size"] = width if width == height else [width, height]
            signature = plan_signature(
                asset={**row, "step": step, "final_prompt": prompt}, style=profile, workflow=active_graph,
                models=config_models, loras=stack, references=refs,
                settings={**settings, "review_prompt": vlm_qc.prompt_version(kind)},
            )
            job = Job(key, row["name"], kind, size or (width, height), width, height, stack,
                      prompt, signature, group, ref_id)
            jobs.append(job)
            ids[key] = job
            first = first or key
    return Plan(jobs, style, graph, config_models, loras, opts, workflow.name, content,
                ref_graph, ref_workflow.name if ref_workflow else "")


def _restore(folder, item, signature, threshold):
    if not item or item.get("plan_signature") != signature:
        return None
    if gap_scanner._reason(folder, {**item, "status": "completed"}, signature, "final"):
        return None
    with Image.open(manifest_store._inside(folder, item["selected_file"])) as im:
        image = im.copy()
    review = item["vlm_qc"] if item["vlm_qc"]["enabled"] else None
    return (vlm_qc.preference(item["rule_gate"], review, threshold),
            CheckedAsset(image, item["rule_gate"]), review, item["provenance"])


async def run(plan: Plan, root: Path, run_id: str, backend, reviewer=None, log=print, *,
              keep_attempts: bool = False):
    opts = plan.options
    expected = {job.asset_id: job.signature for job in plan.jobs}
    if (reviewer is None) != (opts.qc == "off"):
        raise ValueError("reviewer must match the selected QC mode")
    gaps = plan.gaps(root, run_id)
    folder = root / run_id
    manifest = manifest_store._read_run(folder / "manifest.json", run_id, plan.style)
    entries = {i["asset_id"]: i for i in manifest["items"]}
    for job in plan.jobs:
        key = job.asset_id
        if key not in gaps:
            log(f"SKIP {key}")
            continue
        derived = bool(job.reference_id and plan.ref_graph is not None)
        graph = plan.ref_graph if derived else plan.graph
        workflow_name = plan.ref_workflow_name if derived else plan.workflow_name
        uses_seed = any("{{seed}}" in n["inputs"].values() for n in graph.values())
        reference = None if derived else plan.reference
        if reference is None and accepts_reference(graph):
            if not job.reference_id or job.reference_id not in entries:
                raise ValueError("this graph requires an input reference")
            ref = entries[job.reference_id]
            invalid = gap_scanner._reason(folder, ref, expected[job.reference_id], "final")
            if (invalid or not ref["rule_gate"]["passed"]
                    or (reviewer is not None and not vlm_qc.passes(ref["vlm_qc"], opts.threshold))):
                log(f"BLOCKED {key} waiting for {job.reference_id}")
                continue
            reference = manifest_store._inside(folder, ref["selected_file"]).read_bytes()
        best = None
        if gaps[key] not in ("reference_changed", "reference_unavailable"):
            best = _restore(folder, entries.get(key), job.signature, opts.threshold)
        used = entries[key]["attempts"] if best else 0
        budget = 1 if opts.stage == "generate" else opts.max_attempts
        if used >= budget:
            if opts.stage == "final":
                log(f"REVIEW {key} attempt limit reached")
                continue
            used, best = 0, None
        for attempt in range(used + 1, budget + 1):
            seed = (opts.seed + int(digest(key)[:8], 16) + attempt - 1) % (2**53)
            request = Request(graph, job.prompt, seed, job.width, job.height, plan.models, job.loras, reference)
            log(f"START {key} attempt={attempt}")
            started = time.monotonic()
            checked = check_candidate(await backend.generate(request), job.asset_type, job.target_size, opts.stage)
            review = None
            if reviewer is not None:
                brief = vlm_qc.review_prompt(job.name + ". " + job.prompt, job.asset_type)
                text = await reviewer.score(checked.image, brief)
                review = vlm_qc.parse_review(text)
            source = {
                "backend": opts.backend, "workflow": workflow_name,
                "base_model": opts.image_model or (
                    plan.models.get("diffusion_model", "")
                    if any(n["class_type"] == "UNETLoader" for n in graph.values()) else ""
                ),
                "loras": job.loras,
                "seed": seed if uses_seed and opts.backend == "comfyui_local" else None,
                "final_prompt": job.prompt, "duration_sec": round(time.monotonic() - started, 3),
            }
            rank = vlm_qc.preference(checked.report, review, opts.threshold)
            if keep_attempts or derived:
                manifest_store.record_attempt(
                    folder, key, job.signature, attempt, checked, review, source, rank[0],
                    job.reference_id if reference else "",
                    hashlib.sha256(reference).hexdigest() if reference else None, keep_image=keep_attempts,
                )
            if best is None or rank > best[0]:
                best = rank, checked, review, source
            _, selected, selected_review, selected_source = best
            item = manifest_store.export_asset(
                root, selected, run_id=run_id, asset_id=key, name=job.name, asset_type=job.asset_type,
                rarity=job.group if job.asset_type == "prop" else "common",
                tier=job.group if job.asset_type == "character" else None,
                location_group=job.group if job.asset_type == "scene" else None,
                plan_signature=job.signature, provenance=selected_source, attempts=attempt,
                vlm_qc=selected_review, threshold=opts.threshold, style_profile=plan.style,
            )
            entries[key] = item
            if opts.stage == "generate":
                path = manifest_store._inside(folder, item["selected_file"])
                proof = {"signature": job.signature, "sha256": gap_scanner.file_digest(path)}
                manifest_store._atomic_write(manifest_store._inside(folder, f"generated/{key}.json"),
                                             json.dumps(proof).encode("utf-8"))
            log(f"SAVED {key} {item['status']} attempts={attempt}")
            if item["status"] == "completed":
                break
    return entries
