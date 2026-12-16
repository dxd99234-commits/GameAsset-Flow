"""Deterministic render dimensions, view directions and model-only LoRA stacks."""

import math

SIZES = {
    "portrait": (896, 1120), "full_body": (768, 1344), "front": (768, 1344),
    "three_views": (1536, 960), "expressions": (1344, 896),
    "outfit": (832, 1216), "contact_sheet": (1536, 1024), "group_reference": (1344, 896),
}

DIRECTIONS = {
    "portrait": "Character design, single centered head and shoulders portrait, entire hair and upper chest visible. Direct gaze and a calm expression.",
    "full_body": "Using the portrait as identity reference, draw ONE standing full-length figure from the top of the hair to the boots. Pull the camera back. Show both hands and both feet with clear margins.",
    "front": "Front-facing full-length character reference with boots in view.",
    "three_views": "Replace the single portrait with exactly THREE full-length standing figures: front, strict left-facing profile, back. One row with aligned boots, equal scale. The SAME person in identical clothing from each angle, boots and hair fully visible. No insets.",
    "expressions": "Expression sheet with exactly three busts of the same person side by side. From left to right: joyful wide smile, startled open mouth, concentrated frown. Preserve face, hair and costume.",
    "outfit": "Show one full-length outfit variation from head to toe. Preserve the identity and hairstyle of the reference. Change the clothing as specified in the brief.",
    "contact_sheet": "Compose a character model sheet with a full-length standing figure on the left and two smaller face studies on the right, front and profile. Keep the hands visible and omit text.",
    "group_reference": "Full-length ensemble design with distinct poses.",
    "establishing": "Wide establishing view. Define the spatial landmarks and their exact positions.",
    "shot": "Reframe the same place from eye level. Change the camera position as specified.",
    "reverse_shot": "Reverse shot, turn the camera around by 180 degrees. Follow the new viewpoint in the brief, not the old camera angle.",
    "night_variant": "Relight the reference for night. Preserve the original camera angle, framing, geometry and landmark positions. Change lighting only.",
}


def dimensions(kind, step, opts):
    if opts.width is not None:
        return opts.width, opts.height
    if opts.size is not None:
        return opts.size, opts.size
    if kind == "scene":
        return 1280, 720
    if kind == "character":
        return SIZES[step]
    return 768, 768


def lora_stack(base, overrides, asset_id):
    """Named asset entries replace same-name weights in place. [] clears the stack."""
    custom = overrides.get(asset_id)
    if custom == []:
        return []
    if not isinstance(base, list) or (custom is not None and not isinstance(custom, list)):
        raise ValueError("LoRAs must be lists of name and weight")
    merged = {}
    for item in base + (custom or []):
        if not isinstance(item, dict) or set(item) != {"name", "weight"}:
            raise ValueError("expected LoRA name and weight")
        name, weight = item["name"], item["weight"]
        if (not isinstance(name, str) or not name.strip() or type(weight) not in (float, int)
                or not math.isfinite(weight)):
            raise ValueError("invalid LoRA name or weight")
        merged[name] = item
    return list(merged.values())
