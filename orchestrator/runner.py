"""Plan CSV rows, reconcile durable progress and execute one asset step at a time."""

import csv
import hashlib
import json
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from PIL import Image

from core import gap_scanner, manifest_store, style_guard, vlm_qc
from core.image_spec import TARGET_SIZES
from core.plan_signature import digest, plan_signature
from core.quality_gate import CheckedAsset, check_candidate
from core.tiering import character_plan

from .backends.base import Request
from .workflow import accepts_reference, validate_workflow


@dataclass(frozen=True)
class Options:
    stage: str = "final"
    backend: str = "comfyui_local"
    qc: str = "off"
    seed: int = 42
    size: int = 768
    threshold: int = 85
    max_attempts: int = 5
    image_model: str = ""
    vision_model: str = ""

    def __post_init__(self):
        vlm_qc.limit_attempts(self.max_attempts)
        if not 0 <= self.threshold <= 100 or not 0 < self.size <= 8192 or self.size % 8:
            raise ValueError("invalid threshold or generation size")
        if self.stage not in ("generate", "final") or self.qc not in ("off", "local_vlm", "compatible"):
            raise ValueError("unknown stage or review mode")


@dataclass(frozen=True)
class Job:
    asset_id: str
    name: str
    asset_type: str
    target_size: int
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

    def gaps(self, root, run_id):
        return gap_scanner.scan(root, run_id, self.style, {
            job.asset_id: job.signature for job in self.jobs
        }, self.options.stage)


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


def make_plan(csv_path: Path, workflow: Path, config: dict, opts: Options,
              limit: int | None = None, reference: Path | None = None) -> Plan:
    graph = json.loads(workflow.read_text(encoding="utf-8"))
    validate_workflow(graph)
    kind, rows = _rows(csv_path)
    config_models = dict(config["comfyui"]["models"])
    loras = config_models.pop("loras", [])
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
        size = int(row.get("target_size", 512))
        if size not in TARGET_SIZES:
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
            detail = row["description"]
            if step:
                detail += ". " + step.replace("_", " ")
                if step == "outfit":
                    detail += " " + row["outfit_variants"]
            prompt, _ = style_guard.build_prompt(
                detail, style_profile=style, asset_type=kind, category=row.get("category", ""),
                rarity=row.get("rarity", "common"),
            )
            refs = [hashlib.sha256(content).hexdigest()] if content else []
            if ref_id:
                refs.append(ids[ref_id].signature)
            signature = plan_signature(
                asset={**row, "step": step, "final_prompt": prompt}, style=profile, workflow=graph,
                models=config_models, loras=loras, references=refs,
                settings={**asdict(opts), "review_prompt": vlm_qc.PROMPT_VERSION},
            )
            job = Job(key, row["name"], kind, size, prompt, signature, group, ref_id)
            jobs.append(job)
            ids[key] = job
            first = first or key
    return Plan(jobs, style, graph, config_models, loras, opts, workflow.name, content)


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


async def run(plan: Plan, root: Path, run_id: str, backend, reviewer=None, log=print):
    opts = plan.options
    uses_seed = any("{{seed}}" in n["inputs"].values() for n in plan.graph.values())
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
        reference = plan.reference
        if reference is None and accepts_reference(plan.graph):
            if not job.reference_id or job.reference_id not in entries:
                raise ValueError("this graph requires an input reference")
            ref = entries[job.reference_id]
            if ref["status"] != "completed":
                log(f"BLOCKED {key} waiting for {job.reference_id}")
                continue
            reference = manifest_store._inside(folder, ref["selected_file"]).read_bytes()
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
            size = job.target_size if job.asset_type != "prop" else opts.size
            request = Request(plan.graph, job.prompt, seed, size, size, plan.models, plan.loras, reference)
            log(f"START {key} attempt={attempt}")
            started = time.monotonic()
            checked = check_candidate(await backend.generate(request), job.asset_type, job.target_size, opts.stage)
            review = None
            if reviewer is not None:
                text = await reviewer.score(checked.image, vlm_qc.review_prompt(job.name + ". " + job.prompt))
                review = vlm_qc.parse_review(text)
            source = {
                "backend": opts.backend, "workflow": plan.workflow_name,
                "base_model": opts.image_model or (
                    plan.models.get("diffusion_model", "")
                    if any(n["class_type"] == "UNETLoader" for n in plan.graph.values()) else ""
                ),
                "loras": plan.loras,
                "seed": seed if uses_seed and opts.backend == "comfyui_local" else None,
                "final_prompt": job.prompt, "duration_sec": round(time.monotonic() - started, 3),
            }
            rank = vlm_qc.preference(checked.report, review, opts.threshold)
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
