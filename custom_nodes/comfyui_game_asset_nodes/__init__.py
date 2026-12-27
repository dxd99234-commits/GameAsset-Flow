"""V3-only extension. Keep the project core inside this plugin's import namespace."""

import os
import subprocess
import sys
from pathlib import Path

from comfy_api.latest import ComfyExtension

# The host can load a linked package under an arbitrary module name. Resolve the
# real checkout without adding a generic "core" package to the host's sys.path.
__path__.append(str(Path(__file__).resolve().parents[2]))

WEB_DIRECTORY = "./web"

from .core import style_config  # noqa: E402
from .nodes import (  # noqa: E402
    CATEGORY,
    GameAssetCsvBatchLoader,
    GameAssetManifestExporter,
    GameAssetOutputViewer,
    GameAssetQualityGate,
    GameAssetSpecNormalizer,
    GameCharacterCsvLoader,
    GameCharacterRigBuilder,
    GameCharacterViewAligner,
    GameLoraStackApply,
    GamePromptStyleGuard,
    GameSceneCsvLoader,
    GameSceneLayerPacker,
    GameStyleConfig,
)
from .prop_studio import GameAssetPropStudio  # noqa: E402
from .character_studio import GameAssetCharacterStudio  # noqa: E402
from . import prop3d_studio  # noqa: E402
from .prop3d_studio import GameAssetProp3DStudio  # noqa: E402

_ROUTES_REGISTERED = False


def _open_in_file_manager(folder: Path) -> None:
    if sys.platform.startswith("win"):
        os.startfile(str(folder))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])


def _register_routes() -> None:
    global _ROUTES_REGISTERED
    if _ROUTES_REGISTERED:
        return
    try:
        from aiohttp import web
        import folder_paths
        from server import PromptServer
    except ImportError:
        return
    server = getattr(PromptServer, "instance", None)
    if server is None or not hasattr(server, "routes"):
        return

    @server.routes.post("/gameasset/open_output_dir")
    async def open_output_dir(request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        rel = str(body.get("output_dir") or "").strip()
        try:
            out_root = Path(folder_paths.get_output_directory())
            target = style_config.resolve_safe_output_dir(out_root, rel, namespace=CATEGORY)
            allowed = (out_root.resolve() / CATEGORY).resolve()
            # Walk up inside the allowed namespace if the exact leaf folder does not exist yet.
            actual = target
            while not actual.exists() and actual != allowed and actual.is_relative_to(allowed):
                actual = actual.parent
            if not actual.exists():
                actual = allowed
                actual.mkdir(parents=True, exist_ok=True)
            _open_in_file_manager(actual)
            return web.json_response({
                "ok": True,
                "opened": actual.relative_to(out_root.resolve()).as_posix(),
            })
        except ValueError as err:
            return web.json_response({"ok": False, "error": str(err)}, status=400)
        except OSError as err:
            return web.json_response({"ok": False, "error": str(err)}, status=500)

    @server.routes.post("/gameasset/upload_ref_image")
    async def upload_ref_image(request):
        try:
            reader = await request.multipart()
            field = await reader.next()
            if field is None or field.name != "image":
                return web.json_response({"ok": False, "error": "missing image field"}, status=400)
            raw_name = Path(field.filename or "ref_character.png").name
            ext = Path(raw_name).suffix.lower()
            if ext not in (".png", ".jpg", ".jpeg", ".webp"):
                return web.json_response({"ok": False, "error": "unsupported image format"}, status=400)
            safe_stem = "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in Path(raw_name).stem)[:48] or "ref"
            in_root = Path(folder_paths.get_input_directory()).resolve()
            dest_dir = in_root / "gameasset_refs"
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = (dest_dir / f"{safe_stem}{ext}").resolve()
            if not dest.is_relative_to(in_root):
                return web.json_response({"ok": False, "error": "invalid path"}, status=400)
            data = await field.read(decode=False)
            dest.write_bytes(data)
            rel = dest.relative_to(in_root).as_posix()
            return web.json_response({"ok": True, "filename": rel})
        except Exception as err:
            return web.json_response({"ok": False, "error": str(err)}, status=500)

    @server.routes.get("/gameasset/prop3d/library")
    async def prop3d_library(request):
        try:
            return web.json_response(prop3d_studio.list_library_payload())
        except Exception as err:
            return web.json_response({"ok": False, "error": str(err)}, status=500)

    @server.routes.get("/gameasset/prop3d/file")
    async def prop3d_file(request):
        scope = str(request.query.get("scope") or "").strip()
        rel = str(request.query.get("rel") or "").strip()
        try:
            target = prop3d_studio.resolve_scoped_file(scope, rel)
            ctype = {
                ".glb": "model/gltf-binary",
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".json": "application/json; charset=utf-8",
            }.get(target.suffix.lower(), "application/octet-stream")
            return web.FileResponse(path=target, headers={"Content-Type": ctype, "Cache-Control": "no-cache"})
        except ValueError as err:
            return web.json_response({"ok": False, "error": str(err)}, status=400)
        except FileNotFoundError:
            return web.json_response({"ok": False, "error": "file not found"}, status=404)
        except Exception as err:
            return web.json_response({"ok": False, "error": str(err)}, status=500)

    _ROUTES_REGISTERED = True


class GameAssetExtension(ComfyExtension):
    async def on_load(self):
        _register_routes()

    async def get_node_list(self):
        return [
            GamePromptStyleGuard,
            GameAssetSpecNormalizer,
            GameAssetQualityGate,
            GameAssetManifestExporter,
            GameAssetCsvBatchLoader,
            GameCharacterCsvLoader,
            GameCharacterRigBuilder,
            GameCharacterViewAligner,
            GameSceneCsvLoader,
            GameSceneLayerPacker,
            GameStyleConfig,
            GameLoraStackApply,
            GameAssetOutputViewer,
            GameAssetPropStudio,
            GameAssetCharacterStudio,
            GameAssetProp3DStudio,
        ]


async def comfy_entrypoint():
    return GameAssetExtension()
