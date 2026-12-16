"""Schema and bindings for API-format ComfyUI graphs, with no canvas coordinates."""

import copy

from jsonschema import Draft202012Validator

from .backends.base import Request

SCHEMA = Draft202012Validator({
    "type": "object", "minProperties": 1,
    "propertyNames": {"pattern": "^[A-Za-z0-9_.:-]+$"},
    "additionalProperties": {
        "type": "object", "required": ["class_type", "inputs"],
        "properties": {
            "class_type": {"type": "string", "minLength": 1},
            "inputs": {"type": "object", "additionalProperties": {"oneOf": [
                {"type": ["string", "number", "boolean"]},
                {"type": "array", "prefixItems": [
                    {"type": "string"}, {"type": "integer", "minimum": 0}
                ], "minItems": 2, "maxItems": 2},
            ]}},
        },
    },
})
FIELDS = {
    "KSampler": "model seed steps cfg sampler_name scheduler positive negative latent_image denoise",
    "UNETLoader": "unet_name weight_dtype", "CLIPLoader": "clip_name type",
    "VAELoader": "vae_name", "CLIPTextEncode": "clip text", "ConditioningZeroOut": "conditioning",
    "EmptyLatentImage": "width height batch_size", "VAEDecode": "samples vae",
    "JoinImageWithAlpha": "image alpha", "InvertMask": "mask",
    "LoadBackgroundRemovalModel": "bg_removal_name",
    "RemoveBackground": "bg_removal_model image", "VAEEncode": "pixels vae",
    "ReferenceLatent": "conditioning latent",
    "LoadImage": "image", "SaveImage": "images filename_prefix", "PreviewImage": "images",
    "LoraLoaderModelOnly": "model lora_name strength_model", "PreviewAny": "source",
    "TextGenerateV2": "clip prompt max_length sampling_mode",
}
SLOTS = {"prompt", "seed", "width", "height", "diffusion_model", "text_encoder", "vae", "reference", "background_removal"}


def validate_workflow(graph: dict, *, bound=False) -> None:
    error = next(SCHEMA.iter_errors(graph), None)
    if error:
        raise ValueError(f"invalid API graph at {error.json_path}: {error.validator}")
    parents = {}
    for key, node in graph.items():
        kind, inputs = node["class_type"], node["inputs"]
        missing = set(FIELDS.get(kind, "").split()) - inputs.keys()
        if missing:
            raise ValueError(f"{key} {kind} missing {sorted(missing)}")
        parents[key] = []
        for field, value in inputs.items():
            if field in ("latent_image", "model", "samples", "images", "clip", "vae",
                         "positive", "negative", "conditioning", "pixels", "latent",
                         "bg_removal_model", "mask", "alpha") and not isinstance(value, list):
                raise ValueError(f"missing link at {key}.{field}")
            if isinstance(value, list):
                if value[0] not in graph:
                    raise ValueError(f"dangling link {key}.{field}")
                parents[key].append(value[0])
            elif isinstance(value, str) and not bound and ("{{" in value or "}}" in value):
                if not any(value == "{{" + slot + "}}" for slot in SLOTS):
                    raise ValueError(f"unknown placeholder at {key}.{field}")
            elif field in ("seed", "steps", "width", "height", "batch_size", "max_length"):
                if type(value) is not int or value < (0 if field == "seed" else 1):
                    raise ValueError(f"invalid integer at {key}.{field}")
            elif field in ("cfg", "denoise", "strength_model") and type(value) not in (float, int):
                raise ValueError(f"invalid number at {key}.{field}")
    if not any(n["class_type"] in ("SaveImage", "PreviewImage", "PreviewAny",
                                    "GameAssetManifestExporter") for n in graph.values()):
        raise ValueError("no output node")
    done, stack = set(), set()

    def visit(key):
        if key in stack:
            raise ValueError("workflow contains a cycle")
        if key in done:
            return
        stack.add(key)
        for upstream in parents[key]:
            visit(upstream)
        stack.remove(key)
        done.add(key)

    for key in graph:
        visit(key)


def accepts_reference(graph: dict) -> bool:
    return any("{{reference}}" in node["inputs"].values() for node in graph.values())


def bind(request: Request, uploaded: str | None = None) -> dict:
    validate_workflow(request.workflow)
    graph = copy.deepcopy(request.workflow)
    bindings = {**request.models, "prompt": request.prompt, "seed": request.seed,
                "width": request.width, "height": request.height, "reference": uploaded}
    if uploaded and not accepts_reference(graph):
        raise ValueError("workflow has no reference binding")
    for node in graph.values():
        for field, value in node["inputs"].items():
            if isinstance(value, str) and value.startswith("{{"):
                slot = value[2:-2]
                if bindings.get(slot) is None:
                    raise ValueError(f"missing binding {slot}")
                node["inputs"][field] = bindings[slot]
    if request.loras:
        loaders = [key for key, node in graph.items() if node["class_type"] == "UNETLoader"]
        if len(loaders) != 1:
            raise ValueError("model-only LoRA injection needs one UNETLoader")
        source = [loaders[0], 0]
        sinks = [n["inputs"] for n in graph.values() if n["inputs"].get("model") == source]
        if not sinks:
            raise ValueError("no model input for LoRA injection")
        for i, lora in enumerate(request.loras):
            key = f"ga_lora_{i}"
            if key in graph or not lora.get("name"):
                raise ValueError("invalid LoRA binding")
            graph[key] = {"class_type": "LoraLoaderModelOnly", "inputs": {
                "model": source, "lora_name": lora["name"], "strength_model": lora["weight"],
            }}
            source = [key, 0]
        for sink in sinks:
            sink["model"] = source
    validate_workflow(graph, bound=True)
    return graph
