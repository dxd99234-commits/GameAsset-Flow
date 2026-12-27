"""Root ComfyUI V3 extension entrypoint.

Allows installing GameAsset-Flow either by:
  1. Direct `git clone` into `<ComfyUI>/custom_nodes/GameAsset-Flow`, OR
  2. Mounting `custom_nodes/` via ComfyUI's `extra_model_paths.yaml`.

Imports the inner V3 plugin lazily inside `comfy_entrypoint()` so plain Python /
pytest runs outside a ComfyUI host never fail on `comfy_api` imports.
"""

WEB_DIRECTORY = "./custom_nodes/comfyui_game_asset_nodes/web"


async def comfy_entrypoint():
    if __package__:
        from .custom_nodes.comfyui_game_asset_nodes import comfy_entrypoint as _entry
    else:
        from custom_nodes.comfyui_game_asset_nodes import comfy_entrypoint as _entry
    return await _entry()


__all__ = ["WEB_DIRECTORY", "comfy_entrypoint"]
