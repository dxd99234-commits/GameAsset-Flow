"""Run one local, model-free graph with the installed ComfyUI V3 loader and executor."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from PIL import Image

from icon_fixture import tide_bell

ROOT = Path(__file__).resolve().parents[1]
NODE_NAMES = [
    "GamePromptStyleGuard", "GameAssetSpecNormalizer", "GameAssetQualityGate",
    "GameAssetManifestExporter", "GameAssetCsvBatchLoader",
    "GameCharacterCsvLoader", "GameCharacterRigBuilder", "GameCharacterViewAligner",
    "GameSceneCsvLoader", "GameSceneLayerPacker",
    "GameStyleConfig", "GameLoraStackApply", "GameAssetOutputViewer", "GameAssetPropStudio",
    "GameAssetCharacterStudio",
]
RUN = "phase1_bell"
ASSET = "PROP_BELL_001"


def single_image_graph():
    meta = {"asset_type": "prop", "rarity": "common", "style_profile": "fantasy_handpainted@v1"}
    spec = {"target_size": "512", "alpha_threshold": 8}
    return {
        "1": {"class_type": "LoadImage", "inputs": {"image": "bell.png"}},
        "2": {"class_type": NODE_NAMES[0], "inputs": {
            **meta, "category": "bell", "description": "退潮铃，蓝绿釉面，铜色提环，罗盘"}},
        "3": {"class_type": NODE_NAMES[1], "inputs": {
            **spec, "image": ["1", 0], "mask": ["1", 1], "mask_mode": "transparency",
            "subject_ratio": 0.78}},
        "4": {"class_type": NODE_NAMES[2], "inputs": {**spec, "image": ["3", 0]}},
        "5": {"class_type": NODE_NAMES[3], "inputs": {
            **meta, "checked": ["4", 0], "run_id": RUN, "asset_id": ASSET,
            "name": "退潮铃", "final_prompt": ["2", 0],
            "provenance_json": json.dumps({
                "backend": "comfyui_local", "workflow": "phase1_synthetic_rgba",
                "base_model": "", "loras": [], "seed": None, "duration_sec": None,
            })}},
    }


def verify(folder):
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert set(manifest) == {"schema_version", "run_id", "style_profile", "items"}
    assert manifest["schema_version"] == "1.0" and manifest["run_id"] == RUN
    assert manifest["style_profile"] == "fantasy_handpainted@v1"
    item, = manifest["items"]
    assert item["asset_id"] == ASSET and item["name"] == "退潮铃"
    assert item["status"] == "completed" and item["attempts"] == 1
    assert item["asset_type"] == "prop" and item["rarity"] == "common"
    assert len(item["plan_signature"]) == 16 and item["vlm_qc"]["enabled"] is False
    assert item["rule_gate"]["passed"] is True, item["rule_gate"]
    assert not item["rule_gate"]["issues"]
    text = item["provenance"]["final_prompt"]
    assert "退潮铃" in text and "罗盘" not in text
    for size, name in [(512, item["selected_file"]), (64, item["thumbnail_file"]),
                       (128, item["thumbnail_file"].replace("64", "128"))]:
        with Image.open(folder / name) as icon:
            icon.load()
            assert icon.size == (size, size) and icon.mode == "RGBA"
            assert icon.info["asset_id"] == ASSET
            assert json.loads(icon.info["provenance"]) == item["provenance"]
            assert icon.info["plan_signature"] == item["plan_signature"]
    print("rule_gate", json.dumps(item["rule_gate"], sort_keys=True))
    print("verified manifest 1.0, one completed item, 512 / 64 / 128 RGBA, PNG provenance")


async def run(host, work):
    for subdir in ("input", "output", "custom_nodes", "user", "temp"):
        (work / subdir).mkdir(parents=True, exist_ok=True)
    tide_bell().save(work / "input" / "bell.png")
    sys.path.insert(0, str(host))
    sys.argv = ["comfy_smoke", "--cpu", "--offline", "--base-directory", str(work),
                "--database-url", "sqlite:///:memory:", "--disable-all-custom-nodes",
                "--whitelist-custom-nodes", "comfyui_game_asset_nodes"]
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    import comfy.options
    comfy.options.enable_args_parsing()
    import execution
    import folder_paths
    import nodes
    import server
    from comfy.cli_args import args
    from comfy_api.latest import io
    from comfyui_version import __version__

    assert args.cpu and Path(folder_paths.get_output_directory()).resolve() == work / "output"
    folder_paths.add_model_folder_path("custom_nodes", str(ROOT / "custom_nodes"))
    host_server = server.PromptServer(asyncio.get_running_loop(), execution.NoAssets(args))
    await nodes.init_public_apis()
    await nodes.init_external_custom_nodes()
    for key in NODE_NAMES:
        module = nodes.NODE_CLASS_MAPPINGS[key]
        assert issubclass(module, io.ComfyNode) and module.GET_SCHEMA().node_id == key
        assert module.GET_SCHEMA().category == "GameAsset-Flow"
    print("ComfyUI", __version__, "CPU V3 registered", len(NODE_NAMES))
    graph = single_image_graph()
    valid, error, outputs, errors = await execution.validate_prompt(RUN, graph, None)
    assert valid and not errors and set(outputs) == {"5"}, (error, errors)
    executor = execution.PromptExecutor(
        host_server, cache_args={"ram": 0, "ram_inactive": 0}
    )
    await executor.execute_async(graph, RUN, execute_outputs=outputs)
    assert executor.success and "5" in executor.history_result["outputs"], executor.status_messages
    verify(work / "output" / "GameAsset-Flow" / RUN)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comfy-root", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, default=ROOT / "outputs" / "phase1-smoke")
    opts = parser.parse_args()
    asyncio.run(run(opts.comfy_root.resolve(), opts.work_dir.resolve()))
