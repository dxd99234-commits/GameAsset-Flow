"""V3 schemas and tensor transport. Asset operations live in the shared core."""

import json
from pathlib import Path

import folder_paths
import torch
from comfy_api.latest import io

from .core import image_spec, manifest_store, quality_gate, style_guard

CATEGORY = "GameAsset-Flow"
Checked = io.Custom("GAME_ASSET_CHECKED")


def _metadata():
    return [
        io.Combo.Input("asset_type", options=list(style_guard.ASSET_TYPES)),
        io.Combo.Input("rarity", options=list(manifest_store.RARITIES)),
        io.Combo.Input("style_profile", options=list(style_guard.load_profiles()),
                       default=style_guard.DEFAULT_PROFILE),
    ]


def _spec():
    return [
        io.Combo.Input("target_size", options=[str(v) for v in image_spec.TARGET_SIZES], default="512"),
        io.Int.Input("alpha_threshold", default=image_spec.ALPHA_THRESHOLD, min=1, max=255),
    ]


def _array(tensor):
    return tensor.detach().float().cpu().numpy()


class GamePromptStyleGuard(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GamePromptStyleGuard · 风格护栏",
            category=CATEGORY,
            inputs=[
                io.String.Input("description", multiline=True, default=""),
                io.String.Input("category", default="bell", tooltip="仅道具使用，填写风格表中的类别名"),
                *_metadata(),
            ],
            outputs=[io.String.Output("final_prompt"), io.String.Output("warnings")],
        )

    @classmethod
    def execute(cls, description, category, asset_type, rarity, style_profile):
        text, warnings = style_guard.build_prompt(
            description, category=category, asset_type=asset_type, rarity=rarity,
            style_profile=style_profile,
        )
        return io.NodeOutput(text, "\n".join(warnings))


class GameAssetSpecNormalizer(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameAssetSpecNormalizer · 图标规格化",
            category=CATEGORY,
            inputs=[
                io.Image.Input("image"), *_spec(),
                io.Float.Input("subject_ratio", default=0.78, min=0.01, max=1.0, step=0.01),
                io.Combo.Input("mask_mode", options=list(image_spec.MASK_MODES),
                               tooltip="LoadImage 用 transparency，前景抠图遮罩用 foreground"),
                io.Mask.Input("mask", optional=True),
            ],
            outputs=[io.Image.Output("rgba"), io.Image.Output("thumb64"), io.Image.Output("thumb128")],
        )

    @classmethod
    def execute(cls, image, target_size, alpha_threshold, subject_ratio, mask_mode, mask=None):
        source = image_spec.from_pixels(
            _array(image), None if mask is None else _array(mask), mask_mode
        )
        icons = image_spec.normalize_image(source, int(target_size), subject_ratio, alpha_threshold)
        return io.NodeOutput(*(
            torch.from_numpy(image_spec.to_pixels(icon))
            for icon in (icons.image, icons.thumb64, icons.thumb128)
        ))


class GameAssetQualityGate(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameAssetQualityGate · 像素质检",
            category=CATEGORY,
            inputs=[io.Image.Input("image"), *_spec()],
            outputs=[Checked.Output("checked"), io.Boolean.Output("passed"),
                     io.String.Output("rule_gate")],
        )

    @classmethod
    def execute(cls, image, target_size, alpha_threshold):
        icon = image_spec.from_pixels(_array(image))
        report = quality_gate.check_image(icon, int(target_size), alpha_threshold)
        return io.NodeOutput(
            quality_gate.CheckedAsset(icon, report), report["passed"], json.dumps(report)
        )


class GameAssetManifestExporter(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=cls.__name__, display_name="GameAssetManifestExporter · 资产归档",
            category=CATEGORY, is_output_node=True,
            inputs=[
                Checked.Input("checked"),
                io.String.Input("run_id", default="sample_run"),
                io.String.Input("asset_id", default="PROP_BELL_001"),
                io.String.Input("name", default="退潮铃"),
                *_metadata(),
                io.String.Input("final_prompt", default="", multiline=True, optional=True),
                io.String.Input("provenance_json", default="{}", multiline=True, optional=True),
                io.String.Input("plan_signature", default="", optional=True),
                io.Combo.Input("tier", options=["R", "SR", "SSR", "group"], optional=True),
                io.String.Input("location_group", default="", optional=True),
            ],
            outputs=[io.String.Output("selected_file"), io.String.Output("item_json")],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        # Re-check files even when a host cache still holds the upstream tensors.
        return float("nan")

    @classmethod
    def execute(cls, checked, run_id, asset_id, name, asset_type, rarity, style_profile,
                final_prompt="", provenance_json="{}", plan_signature="", tier="R", location_group=""):
        item = manifest_store.export_asset(
            Path(folder_paths.get_output_directory()) / CATEGORY, checked,
            run_id=run_id, asset_id=asset_id, name=name, asset_type=asset_type, rarity=rarity,
            style_profile=style_profile, final_prompt=final_prompt,
            provenance=json.loads(provenance_json), plan_signature=plan_signature or None,
            tier=tier if asset_type == "character" else None,
            location_group=location_group if asset_type == "scene" else None,
        )
        return io.NodeOutput(item["selected_file"], json.dumps(item, ensure_ascii=False),
                             ui={"asset": [item["selected_file"]], "status": [item["status"]]})
