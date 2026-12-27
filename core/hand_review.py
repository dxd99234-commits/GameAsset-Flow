"""Crop both wrists in their original orientation and check the visual review contract."""

import hashlib
import json
import math
import re

from PIL import Image, ImageDraw, ImageFont

CHECKS = ("palm_to_camera", "reversed_thumb", "malformed_fingers")
SIDES = ("near", "far")
PROMPT = (
    "Inspect ONLY the anatomy of both hands in this painted right-facing character. "
    "The two magnified crops preserve orientation. Left crop = near hand (character's right), "
    "right crop = far hand (character's left). Look at actual knuckles, palm lines and thumb placement. "
    "A relaxed curled fist or edge view is acceptable. Naturally occluded fingers inside a fist are OK. "
    "Flag a palm facing the viewer with spread fingers, a thumb clearly on the wrong side, or "
    "obvious extra, missing, fused or twisted digits. If a hand is too obscured to inspect mark "
    "readable false. Report what you see in English. Return only one JSON object in this format, "
    "replacing BOOL with true or false for every field: "
    '{"near":{"readable":BOOL,"palm_to_camera":BOOL,"reversed_thumb":BOOL,"malformed_fingers":BOOL,'
    '"observation":"short visual evidence"},"far":{"readable":BOOL,"palm_to_camera":BOOL,'
    '"reversed_thumb":BOOL,"malformed_fingers":BOOL,"observation":"short visual evidence"}}'
)


def hand_panel(image, keypoints):
    """Use forearm length as a local scale. No flipping, retouching or pose replacement."""
    bg = Image.new("RGB", image.size, "#e9e4d7")
    bg.paste(image, mask=image.getchannel("A"))
    panel = Image.new("RGB", (1024, 552), "#102731")
    draw = ImageDraw.Draw(panel)
    font = ImageFont.load_default(size=20)
    for i, side in enumerate(("right", "left")):
        wrist, elbow = [keypoints[side+"_"+j][:2] for j in ("wrist", "elbow")]
        radius = max(12, math.ceil(math.dist(wrist, elbow)*.95))
        x, y = [round(a+.22*(a-b)) for a, b in zip(wrist, elbow, strict=True)]
        crop = Image.new("RGB", (2*radius, 2*radius), "#e9e4d7")
        crop.paste(bg, (radius-x, radius-y))
        panel.paste(crop.resize((504, 504), Image.Resampling.LANCZOS), (i*512+4, 44))
        draw.text((i*512+14, 10), ("NEAR   /   RIGHT", "FAR   /   LEFT")[i], "#71d8c1", font)
    return panel


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate review field")
    return data


def assess(raw, panel):
    """Reject incomplete, contradictory or malformed evidence. Preserve the original answer."""
    report = dict(raw=raw, prompt=PROMPT, node="TextGenerateV2", passed=False, issues=[],
                  panel_sha256=hashlib.sha256(panel.tobytes()).hexdigest())
    fenced = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", raw, flags=re.S | re.I)
    try:
        data = json.loads(fenced[1] if fenced else raw, object_pairs_hook=_unique)
        if not isinstance(data, dict) or set(data) != set(SIDES):
            raise ValueError
        for side in SIDES:
            hand = data[side]
            if not isinstance(hand, dict) or set(hand) != {"observation", "readable", *CHECKS}:
                raise ValueError
            if any(type(hand[key]) is not bool for key in ("readable", *CHECKS)):
                raise ValueError
            if not isinstance(hand["observation"], str) or not hand["observation"].strip():
                raise ValueError
            if not hand["readable"]:
                report["issues"].append("unreadable:"+side)
            report["issues"].extend(k+":"+side for k in CHECKS if hand[k])
    except ValueError:
        report["issues"].append("invalid_hand_review")
        return report
    report.update(hands=data, passed=not report["issues"])
    return report
