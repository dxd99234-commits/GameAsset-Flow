"""V3-only extension. Keep the project core inside this plugin's import namespace."""

from pathlib import Path

from comfy_api.latest import ComfyExtension

# The host can load a linked package under an arbitrary module name. Resolve the
# real checkout without adding a generic "core" package to the host's sys.path.
__path__.append(str(Path(__file__).resolve().parents[2]))

from .nodes import (  # noqa: E402
    GameAssetManifestExporter,
    GameAssetQualityGate,
    GameAssetSpecNormalizer,
    GamePromptStyleGuard,
)


class GameAssetExtension(ComfyExtension):
    async def get_node_list(self):
        return [
            GamePromptStyleGuard,
            GameAssetSpecNormalizer,
            GameAssetQualityGate,
            GameAssetManifestExporter,
        ]


async def comfy_entrypoint():
    return GameAssetExtension()
