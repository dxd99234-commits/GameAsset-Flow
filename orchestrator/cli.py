"""Command line for offline planning, explicit inference and aggregate reporting."""

import argparse
import asyncio
import json
import os
import sys
from collections import Counter
from contextlib import AsyncExitStack
from pathlib import Path
from statistics import mean

import aiohttp
import yaml

from core.manifest_store import _atomic_write
from .backends.cloud_backend import CloudBackend
from .backends.comfyui_backend import ComfyUIBackend
from .runner import Options, make_plan, run
from .workflow import validate_workflow

DEFAULT_GRAPH = Path("workflows/01_prop_icon_batch_api.json")


def parser():
    root = argparse.ArgumentParser(prog="python -m orchestrator")
    sub = root.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate").add_argument("--workflow", type=Path, required=True)
    stats = sub.add_parser("report")
    stats.add_argument("--manifest", type=Path, required=True)
    stats.add_argument("--out", type=Path)
    for action in ("scan", "run"):
        cmd = sub.add_parser(action)
        cmd.add_argument("--csv", type=Path, required=True)
        cmd.add_argument("--workflow", type=Path, default=DEFAULT_GRAPH)
        cmd.add_argument("--config", type=Path, default=Path("config.yaml"))
        cmd.add_argument("--out", type=Path)
        cmd.add_argument("--run-id", default="default")
        cmd.add_argument("--stage", choices=["generate", "final"], default="final")
        cmd.add_argument("--backend", choices=["comfyui_local", "cloud_api"], default="comfyui_local")
        cmd.add_argument("--qc", choices=["off", "local_vlm", "compatible"])
        cmd.add_argument("--limit", type=int)
        cmd.add_argument("--location-group")
        cmd.add_argument("--ref-workflow", type=Path)
        cmd.add_argument("--keep-attempts", action="store_true")
        cmd.add_argument("--reference", type=Path)
        cmd.add_argument("--size", type=int, help="Square generation dimensions")
        cmd.add_argument("--width", type=int)
        cmd.add_argument("--height", type=int)
        cmd.add_argument("--seed", type=int, default=42)
        cmd.add_argument("--verbose", action="store_true")
    return root


def report(manifest):
    items = manifest["items"]
    total = len(items)
    count = sum(i["status"] == "completed" for i in items)
    attempts = Counter(i["attempts"] - 1 for i in items)
    times = [i["provenance"].get("duration_sec") for i in items]
    times = [v for v in times if v is not None]
    seconds = f"{mean(times):.2f} 秒" if times else "无计时数据"
    distribution = "，".join(f"重试 {n} 次有 {attempts[n]} 项" for n in sorted(attempts)) or "无记录"
    raw = sum("generation_only" in i["rule_gate"]["issues"] for i in items)
    return (
        f"# 批次 {manifest['run_id']}\n\n"
        "| 指标 | 结果 |\n| --- | --- |\n"
        f"| 清单条目 | {total} |\n| 仅完成生图 | {raw} |\n"
        f"| 成品通过率 | {count}/{total}（{count / max(total, 1):.1%}） |\n"
        f"| 重试分布 | {distribution} |\n| 入选轮次平均耗时 | {seconds} |\n"
    )


async def dispatch(args):
    if args.cmd == "validate":
        validate_workflow(json.loads(args.workflow.read_text(encoding="utf-8")))
        print("Valid ComfyUI API workflow")
        return
    if args.cmd == "report":
        text = report(json.loads(args.manifest.read_text(encoding="utf-8")))
        if args.out:
            if args.out.resolve() == args.manifest.resolve() or args.out.suffix.lower() != ".md":
                raise ValueError("report output must be a separate .md file")
            _atomic_write(args.out, text.encode("utf-8"))
        print(text)
        return

    cfg_path = args.config
    if not cfg_path.exists() and cfg_path == Path("config.yaml"):
        cfg_path = Path("config.example.yaml")
    config = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    host, vlm = config["comfyui"], config["vlm"]
    root = args.out or Path(config["output_dir"])
    mode = args.qc or ("local_vlm" if vlm["enabled"] else "off")
    cloud = args.backend == "cloud_api"
    encoder = vlm.get("model") or host["models"].get("text_encoder", "")
    opts = Options(
        stage=args.stage, backend=args.backend, qc=mode, seed=args.seed, size=args.size,
        width=args.width, height=args.height,
        threshold=vlm["threshold"], max_attempts=vlm["max_attempts"],
        image_model=os.environ.get("GAMEASSET_CLOUD_MODEL", "") if cloud else "",
        vision_model=(os.environ.get("GAMEASSET_VISION_MODEL", "") if mode == "compatible"
                      else encoder if mode == "local_vlm" else ""),
    )
    plan = make_plan(args.csv, args.workflow, config, opts, args.limit, args.reference,
                     ref_workflow=args.ref_workflow, location_group=args.location_group)
    if args.cmd == "scan":
        gaps = plan.gaps(root, args.run_id)
        print(json.dumps({"stage": opts.stage, "planned": len(plan.jobs), "pending": gaps},
                         ensure_ascii=False, indent=2))
        return

    def show(event, data):
        if args.verbose:
            print(event, data.get("prompt_id"), data.get("node", ""), data.get("value", ""), flush=True)

    async with AsyncExitStack() as stack:
        local = None
        if not cloud or mode == "local_vlm":
            local = await stack.enter_async_context(
                ComfyUIBackend(host["base_url"], encoder=encoder, progress=show)
            )
        backend = CloudBackend() if cloud else local
        scorer = (CloudBackend(vision=True) if mode == "compatible"
                  else local if mode == "local_vlm" else None)
        await run(plan, root, args.run_id, backend, scorer, log=lambda line: print(line, flush=True),
                  keep_attempts=args.keep_attempts)


def main(argv=None):
    try:
        asyncio.run(dispatch(parser().parse_args(argv)))
    except KeyboardInterrupt:
        print("Interrupted. Completed entries are on disk.", file=sys.stderr)
        return 130
    except (ValueError, RuntimeError, KeyError, OSError, aiohttp.ClientError, yaml.YAMLError) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0
