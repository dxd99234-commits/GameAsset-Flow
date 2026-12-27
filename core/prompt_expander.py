"""Framework-free, data-driven prompt expansion helpers for local LLM (Qwen3-VL) rewriting.

All art-style guidance lives in the style profile JSONs (`llm_style_guide`), never hardcoded in Python,
and automatically yields rendering authority when a user attaches one or more Krea 2 style LoRAs.
"""

import re

from . import lora_skills, style_config, style_guard

_THINK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)
_PREFIX_RE = re.compile(
    r"^(?:final\s+prompt|image\s+prompt|prompt|output|description)\s*[:：]\s*",
    re.IGNORECASE,
)
_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]+")
_META_LEAK_RE = re.compile(
    r",?\s*(?:rendered\s+in|in)\s+(?:the\s+)?krea\s*2[^,.]*(?:style|iconography|lora)[^,.]*",
    re.IGNORECASE,
)

# Neutral rarity hierarchy (avoids realistic metalwork/engraving bias that conflicts with stylized art).
RARITY_HINTS = {
    "common": "Common tier: simple practical silhouette, clean modest finish, minimal decoration.",
    "uncommon": "Uncommon tier: stronger silhouette contrast, crisp accent trim, clear visual hierarchy.",
    "rare": "Rare tier: bold signature decorative accents and focal centerpiece rendered strictly in the chosen art style's level of simplification (never shift toward realism).",
    "epic": "Epic legendary tier: iconic heroic silhouette with dramatic signature crest motifs and soft energy glow hugging the form while keeping the requested colors and chosen art style consistent.",
}


def _format_style_guide(
    *,
    style_profile: str,
    style_prompt: str,
    custom_style_prompt: str,
    llm_style_guide: dict | None,
    lora_active: bool,
) -> list[str]:
    custom = str(custom_style_prompt or "").strip()
    guide = llm_style_guide if isinstance(llm_style_guide, dict) else {}
    is_neutral_base = style_profile.startswith("generic_universal@")

    # LoRA-active mode: let the attached Krea 2 LoRA drive brushwork and rendering style.
    if lora_active:
        if custom:
            return [
                f"Art Style (LoRA-assisted): {custom}",
                "LoRA Coordination: A custom Krea 2 style LoRA is active. Keep style phrasing light and supportive so the LoRA leads brushwork, shading, and texture without conflicting visual terms.",
            ]
        if is_neutral_base:
            return [
                "LoRA Priority Mode: A custom Krea 2 style LoRA is active on the neutral base. Do NOT impose a competing art style (no cartoon outlines, no ink-wash, no photorealistic PBR jargon). Focus cleanly on subject structure, silhouette, proportions, colors, and clean icon framing so the LoRA defines the rendering style.",
            ]
        comp = str(guide.get("visual_composition") or style_prompt or "").strip()
        return [
            f"Art Style (LoRA-assisted): {comp}",
            "LoRA Coordination: A custom Krea 2 style LoRA is active. Keep style wording concise and harmonious so the LoRA remains the primary visual authority.",
        ]

    # Pure base-model mode: enforce the JSON-defined style guide (or user custom style) strictly.
    if custom:
        return [
            f"Target Art Style & Composition: {custom}",
            "Style Discipline: Adapt all subject materials and details into this target art style's exact level of abstraction and visual language.",
        ]

    lines: list[str] = []
    comp = str(guide.get("visual_composition") or style_prompt or "").strip()
    if comp:
        lines.append(f"Target Art Style & Composition: {comp}")
    rules = str(guide.get("adaptation_rules") or "").strip()
    if rules:
        lines.append(f"Style Adaptation & Guardrails: {rules}")
    keywords = guide.get("style_keywords")
    if isinstance(keywords, list) and keywords:
        clean_kw = [str(k).strip() for k in keywords if str(k).strip()]
        if clean_kw:
            lines.append("Key Style Anchors (include naturally near the start of the prompt): " + "; ".join(clean_kw))
    return lines


def _build_skill_prompt_request(
    subject_line: str,
    *,
    skill: dict,
    section_key: str,
    category: str = "",
    outfit: str = "",
) -> str:
    """Build a strict, few-shot template-locked instruction from a dedicated LoRA Skill JSON."""
    sec = skill.get(section_key) or {}
    skill_name = str(skill.get("name") or skill.get("id") or "Custom LoRA Skill")
    template = str(sec.get("template") or "").strip()
    word_budget = str(sec.get("word_budget") or "24-40 English words, one single sentence").strip()
    rules = [str(r).strip() for r in (sec.get("rules") or []) if str(r).strip()]
    glossary = sec.get("glossary") if isinstance(sec.get("glossary"), dict) else {}
    examples = sec.get("few_shot_examples") if isinstance(sec.get("few_shot_examples"), list) else []

    lines = [
        f"You are executing a strict LoRA Prompt Skill [{skill_name}].",
        "You MUST strictly follow the template, glossary, and examples below. Do NOT improvise style prose or deviate from the sentence pattern.",
        f"Length limit: {word_budget}. Output 100% English ONLY (zero Chinese, zero quotes, zero markdown).",
    ]
    if template:
        lines.append(f"Mandatory Template: {template}")
    if rules:
        lines.append("Strict Rules:")
        for idx, rule in enumerate(rules, start=1):
            lines.append(f"{idx}. {rule}")
    if glossary:
        lines.append("Mandatory Term Glossary (use these exact English concepts when matched):")
        for zh_term, en_phrase in glossary.items():
            lines.append(f"- {zh_term} => {en_phrase}")
    if examples:
        lines.append("Reference Examples (imitate this exact structure and rhythm):")
        for ex in examples:
            if isinstance(ex, dict) and ex.get("input") and ex.get("output"):
                lines.append(f"Input: {ex['input']}")
                lines.append(f"Output: {ex['output']}")
    lines.append("")
    if category:
        lines.append(f"Category: {category}")
    if outfit:
        lines.append(f"Outfit: {outfit}")
    lines.append(f"Input: {subject_line}")
    lines.append("Output:")
    return "\n".join(lines)


def build_expansion_request(
    description: str,
    *,
    name: str = "",
    style_profile: str = style_guard.DEFAULT_PROFILE,
    style_prompt: str = "",
    custom_style_prompt: str = "",
    llm_style_guide: dict | None = None,
    lora_active: bool = False,
    lora_skill: dict | None = None,
    asset_type: str = "prop",
    category: str = "generic",
    rarity: str = "common",
) -> str:
    """Build a compact data-driven instruction for local Qwen3-VL prompt expansion."""
    clean_desc = str(description or "").strip()
    clean_name = str(name or "").strip()
    subject_line = f"{clean_name} — {clean_desc}" if (clean_name and clean_name not in clean_desc) else clean_desc

    # Dedicated LoRA Skill takes top priority when an active LoRA has a companion skill JSON.
    if (
        lora_active
        and isinstance(lora_skill, dict)
        and asset_type == "prop"
        and isinstance(lora_skill.get("prop_skill"), dict)
        and not str(custom_style_prompt or "").strip()
    ):
        return _build_skill_prompt_request(
            subject_line, skill=lora_skill, section_key="prop_skill", category=category
        )

    rarity_guide = RARITY_HINTS.get(rarity, "") if asset_type == "prop" else ""
    if asset_type == "prop":
        framing = (
            "Framing requirement: ONE single complete isolated game inventory icon centered on a plain uniform "
            "solid light-gray matte background. Use a classic 45-degree diagonal presentation for elongated items "
            "(swords, weapons, staves, keys) or three-quarter view for compact items, full silhouette completely "
            "visible with generous empty margin on all four sides, crisp clean outer edges for alpha cutout."
        )
    elif asset_type == "character":
        framing = (
            "Framing requirement: full-body orthographic character reference sheet on a clean solid ivory matte "
            "background, consistent outfit, proportions, hair and footwear across views."
        )
    else:
        framing = "Framing requirement: clean side-view 2D game environment composition with clear depth layers."

    is_neutral_base = style_profile.startswith("generic_universal@")
    if lora_active and is_neutral_base and not str(custom_style_prompt or "").strip() and asset_type == "prop":
        # Dedicated concise pure-subject caption mode for Krea 2 style LoRAs:
        # avoids 100-word dilution, meta-word leakage ("Krea 2 / LoRA / icon style"),
        # and realistic micro-texture adjectives ("brushed steel / finely engraved") that fight the LoRA.
        return "\n".join([
            "LoRA Priority Mode: Translate the user's game item into ONE concise, purely factual English caption (25-45 English words, one single sentence).",
            "Rules:",
            "1. Describe ONLY the core object type, essential structural parts (e.g. blade, crossguard, leather grip, pommel), and main colors in plain simple English.",
            "2. Keep it concise (25-45 words) so the active visual style model controls proportions, bulkiness, shading, and surface material.",
            "3. STRICTLY FORBIDDEN: NEVER write any art-style, rendering, or micro-texture words (no 'stylized', 'icon style', 'minimalist', '2D', '3D', 'illustration', 'realistic', 'brushed', 'polished reflective', 'finely engraved', 'filigree', 'scratches', 'studio lighting', 'alpha edges', 'margins', 'Krea', 'LoRA', or 'no ...').",
            "4. Start with 'isolated ' and end with 'centered on a solid neutral light gray background.'",
            "5. Output ONLY the single English sentence. Zero Chinese, zero markdown, zero quotes.",
            "",
            f"Item Category: {category}",
            f"User Subject: {subject_line}",
            "English caption:",
        ])

    style_lines = _format_style_guide(
        style_profile=style_profile,
        style_prompt=style_prompt,
        custom_style_prompt=custom_style_prompt,
        llm_style_guide=llm_style_guide,
        lora_active=lora_active,
    )
    lines = [
        "You are a senior game concept artist writing ONE vivid English prompt for a single-pass image generator.",
        "Rules:",
        "1. Translate and expand the user's subject into concrete visual shape, proportions, colors, and structure (70-115 English words, one single paragraph, 100% English with zero Chinese characters).",
        "2. ALWAYS design a COMPLETE, recognizable, functional game item with all essential structural parts explicitly described (e.g., any sword/weapon MUST clearly describe its blade, guard/crossguard, grip/hilt, and pommel — NEVER generate a bare hiltless blade or floating rod).",
        "3. STRICTLY obey every color, proportion, and cultural motif the user asked for, while rendering every detail strictly at the Target Art Style's abstraction level.",
        "4. Place the Target Art Style's core visual anchors right at the beginning of the prompt so batch items stay visually unified.",
        "5. Output ONLY the final positive English prompt paragraph. No markdown, no quotes, no bullet points, no Chinese, no explanations, and NEVER write negative phrases like 'no additional elements', 'no textures', or 'no watermark'.",
        "",
        f"Asset Type: {asset_type}" + (f" ({category})" if asset_type == "prop" and category else ""),
        f"User Subject: {subject_line}",
        *style_lines,
    ]
    if rarity_guide:
        lines.append(f"Rarity Level: {rarity_guide}")
    lines.append(framing)
    return "\n".join(lines)


def sanitize_expanded_prompt(
    raw_text: str,
    *,
    trigger_words: tuple[str, ...] | list[str] = (),
    fallback_prompt: str = "",
    conflict_terms: dict | None = None,
    category: str | None = None,
    lora_skill: dict | None = None,
    skill_section: str = "prop_skill",
) -> tuple[str, list[str]]:
    """Clean LLM output, remove thinking/wrappers/stray CJK, enforce conflict/skill filters, and prepend LoRA triggers."""
    text = str(raw_text or "")
    text = _THINK_RE.sub(" ", text).strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    paragraphs = [p.strip() for p in re.split(r"\r?\n+", text) if p.strip()]
    cleaned = " ".join(paragraphs) if paragraphs else ""
    cleaned = _PREFIX_RE.sub("", cleaned).strip().strip('"\'“”‘’').strip()
    # Remove any stray untranslated Chinese characters (e.g. "head高昂") while keeping English clean.
    cleaned = _CJK_RE.sub(" ", cleaned)
    # Strip any meta-leakage where a small LLM echoes "rendered in Krea 2's stylized icon style"
    cleaned = _META_LEAK_RE.sub("", cleaned)
    # Strip trailing negative clauses ("no additional elements...", "no text...", "no clutter...")
    cleaned = re.sub(
        r",?\s*\bno\s+(?:additional|extra|other|background|text|watermark|shadows?|clutter|textures?)\b[^.]*\.?$",
        ".",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+,", ",", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if len(cleaned) < 20:
        return fallback_prompt, ["本地扩写输出过短，已自动回退至标准画风模板"]

    warnings: list[str] = []
    if conflict_terms:
        cleaned, warnings = style_guard._clean_details(cleaned, conflict_terms, category)
    if isinstance(lora_skill, dict):
        sec = lora_skill.get(skill_section) if isinstance(lora_skill.get(skill_section), dict) else {}
        forbidden = sec.get("forbidden_terms") or []
        if forbidden:
            cleaned, stripped = lora_skills.strip_forbidden_terms(cleaned, forbidden)
            if stripped:
                warnings.append(f"LoRA Skill 已自动过滤冲突词：{', '.join(stripped)}")
    triggers = style_config.normalize_triggers(trigger_words)
    if triggers:
        prefix = ", ".join(triggers)
        if not cleaned.casefold().startswith(prefix.casefold()):
            cleaned = f"{prefix}, {cleaned}"
    return cleaned, warnings


# Clean universal RTMPose-safe pose & studio framing blocks (zero Mistbell Isles clothing hardcoding).
CHARACTER_POSE_WALK_LEAD = (
    "Solo single full-body standing adult character centered alone in frame. "
    "Two boots in matching parallel orientation, both flat soles on the exact same horizontal ground level and both toes facing RIGHT. "
    "Widely spaced uncrossed legs like an upside down V, with a very clear triangular empty space between the knees and boots; "
    "the screen-right foot is slightly forward, the screen-left foot slightly back. "
    "Right-facing three-quarter idle stance, the face looks slightly back toward us with both eyes and nose bridge visible, "
    "hips and shoulders all turned to the right about 45 degrees (35-55 degrees)."
)

CHARACTER_POSE_FRONT_LEAD = (
    "Solo single full-body standing adult character centered alone in frame in a wide, stable orthographic front A-pose, "
    "level camera at eye height. Face, shoulders, hips and toes face straight toward the viewer. "
    "Both straight arms extend diagonally down and outward at 40 degrees with wide triangular background gaps "
    "between arms and waist, both hands empty and wide apart. Straight uncrossed legs planted wide apart in an "
    "inverted V with a large clear gap of empty background between thighs, knees and boots."
)

CHARACTER_STUDIO_WALK_TAIL = (
    "Short waist-length fitted upper garment, clear waist belt, fitted trousers and distinct boots with knees and ankles clearly unobstructed, no long robe or cloak. "
    "Both arms extended diagonally down to either side, hands below waist level, relaxed loose half-fists. "
    "Near right arm reaches back, far left arm reaches forward to the right at waist level. "
    "Both hands and elbows fully visible against the background, fingers gently curled, back of the near hand facing outward toward us, "
    "thumbs forward tucked against index fingers, no open palms facing the viewer, clear triangular air spaces between waist and both arms. "
    "Eye-level full-body view isolated from head to boot soles with generous margin on all four sides on a plain uniform solid warm ivory background, "
    "flat diffuse lighting without cast shadows."
)

CHARACTER_STUDIO_TAIL = (
    "Fitted hip-length upper garment, clear waist belt, separate tailored trousers and distinct boots with knees "
    "and ankles clearly unobstructed. Eye-level full-body orthographic view isolated from head to boot soles with "
    "generous empty margin on all four sides on a plain uniform solid warm ivory matte background, flat diffuse studio lighting."
)

CHARACTER_POSE_WALK_CHIBI_LEAD = (
    "Right-facing three-quarter 45-degree side-scroller view of one cute chunky 3.5-head chibi-heroic stylized game character "
    "(big expressive head, compact stout torso, short sturdy limbs, oversized chunky boots) facing clearly toward the RIGHT edge of the frame. "
    "Head, nose, shoulders, torso, and BOTH oversized chunky boots turned 45 degrees to the RIGHT with BOTH toes pointing RIGHT on the same flat horizontal ground line. "
    "Short sturdy legs spread wide apart in an inverted V with clear empty background between knees and boots, right foot forward, left foot back. "
    "Both short sturdy arms held straight out and downward wide away from the waist leaving huge empty background air gaps between arms and torso; "
    "near right arm angled back, far left arm reaching forward toward the right, hands empty."
)

CHARACTER_POSE_FRONT_CHIBI_LEAD = (
    "One chunky 3.5-head chibi-heroic stylized game character (compact 3.5-head proportions: big expressive head, "
    "stout rounded torso, short sturdy limbs, oversized chunky boots) in a wide symmetric front A-pose for 2D rigging. "
    "Face, shoulders, hips and toes face straight toward the viewer. Both arms extend diagonally down and outward at 40 degrees "
    "leaving clear empty gaps between arms and waist, both hands empty. Legs planted wide apart in an inverted V with clear empty space between boots."
)

# Back-compat aliases used by core/character_rig.py
CHARACTER_POSE_WALK = f"{CHARACTER_POSE_WALK_LEAD} {CHARACTER_STUDIO_WALK_TAIL}"
CHARACTER_POSE_FRONT = f"{CHARACTER_POSE_FRONT_LEAD} {CHARACTER_STUDIO_TAIL}"


def _format_character_style_guide(
    *,
    style_profile: str,
    style_prompt: str,
    custom_style_prompt: str,
    llm_style_guide: dict | None,
    lora_active: bool,
) -> list[str]:
    custom = str(custom_style_prompt or "").strip()
    guide = llm_style_guide if isinstance(llm_style_guide, dict) else {}
    is_neutral_base = style_profile.startswith("generic_universal@")

    if lora_active:
        if custom:
            return [
                f"Character Art Style (LoRA-assisted): {custom}",
                "LoRA Coordination: A custom Krea 2 style LoRA is active. Keep style wording concise so the LoRA drives final brushwork and rendering.",
            ]
        if is_neutral_base:
            return [
                "LoRA Priority Mode: A custom Krea 2 style LoRA is active on the neutral base. Do NOT force a competing art style (no heavy cartoon outlines, no ink-wash, no photorealistic PBR jargon). Focus cleanly on the character's identity, hair, colors, and rig-friendly costume so the LoRA leads the rendering style.",
            ]
        comp = str(guide.get("character_composition") or guide.get("visual_composition") or style_prompt or "").strip()
        return [
            f"Character Art Style (LoRA-assisted): {comp}",
            "LoRA Coordination: A custom Krea 2 style LoRA is active. Keep style phrasing harmonious and let the LoRA remain the primary rendering authority.",
        ]

    if custom:
        return [
            f"Target Character Art Style: {custom}",
            "Style Discipline: Render the character's face, hair, proportions, and outfit strictly in this target art style's visual language while keeping limbs and joints clearly separable for 2D rigging.",
        ]

    lines: list[str] = []
    comp = str(guide.get("character_composition") or guide.get("visual_composition") or style_prompt or "").strip()
    if comp:
        lines.append(f"Target Character Art Style: {comp}")
    rules = str(guide.get("character_rules") or guide.get("adaptation_rules") or "").strip()
    if rules:
        lines.append(f"Character Rigging & Style Guardrails: {rules}")
    keywords = guide.get("character_keywords") or guide.get("style_keywords")
    if isinstance(keywords, list) and keywords:
        clean_kw = [str(k).strip() for k in keywords if str(k).strip()]
        if clean_kw:
            lines.append("Key Style Anchors (include naturally at the start): " + "; ".join(clean_kw))
    return lines


def build_character_expansion_request(
    description: str,
    *,
    name: str = "",
    outfit: str = "",
    rig_view: str = "three_quarter_right",
    style_profile: str = style_guard.DEFAULT_PROFILE,
    style_prompt: str = "",
    custom_style_prompt: str = "",
    llm_style_guide: dict | None = None,
    lora_active: bool = False,
    lora_skill: dict | None = None,
) -> str:
    """Build a data-driven Qwen3-VL instruction to expand character appearance & rig-friendly outfit."""
    clean_desc = str(description or "").strip()
    clean_name = str(name or "").strip()
    clean_outfit = str(outfit or "").strip()
    subject = f"{clean_name} — {clean_desc}" if (clean_name and clean_name not in clean_desc) else clean_desc
    if (
        lora_active
        and isinstance(lora_skill, dict)
        and isinstance(lora_skill.get("character_skill"), dict)
        and not str(custom_style_prompt or "").strip()
    ):
        return _build_skill_prompt_request(
            subject, skill=lora_skill, section_key="character_skill", outfit=clean_outfit
        )
    style_lines = _format_character_style_guide(
        style_profile=style_profile,
        style_prompt=style_prompt,
        custom_style_prompt=custom_style_prompt,
        llm_style_guide=llm_style_guide,
        lora_active=lora_active,
    )
    view_label = (
        "single standing right-facing three-quarter 2D character (static idle stance, describe costume/appearance ONLY)"
        if rig_view == "three_quarter_right"
        else "single standing front A-pose 2D character (describe costume/appearance ONLY)"
    )
    lines = [
        "You are a senior 2D game character concept artist translating a Chinese/English brief into ONE vivid English prompt paragraph for Krea 2.",
        "Rules:",
        "1. Translate ALL Chinese words into concrete, vivid English visual details covering build, face, hairstyle, color palette, costume, and target rendering style (35-60 English words, one single paragraph).",
        "2. STRICTLY output 100% English ONLY — never repeat or copy any Chinese characters from the brief.",
        "3. STRICTLY preserve the user's requested theme, era, colors, and outfit details. Never invent unrelated capes, shawls, brooches, or handheld weapons (both hands stay empty).",
        "4. Keep clothing fitted and clean: short waist-length top/tunic/armor, visible waist belt, tailored sleeves, separate fitted trousers and distinct boots.",
        "5. Describe ONLY ONE single character's appearance, outfit, and rendering brushwork in fluent English.",
        "6. NEVER write pose, camera, rigging, or sheet words such as 'rigging', '2D rigging', 'articulation', 'separation', 'character sheet', 'model sheet', 'turnaround', 'stance', 'three-quarter', 'walk', 'walking', 'stride', 'dynamic pose', 'action', or 'sprite sheet' (these trigger duplicate figures; the system adds single-figure pose rules automatically). No markdown, no quotes, no bullet points.",
        "",
        f"Rig Target: {view_label}",
        f"Character Subject (translate to English): {subject}",
    ]
    if clean_outfit:
        lines.append(f"Requested Outfit (translate to English): {clean_outfit}")
    lines.extend(style_lines)
    lines.append("Write the single English paragraph now:")
    return "\n".join(lines)


def assemble_character_rig_prompt(
    raw_character_text: str,
    *,
    rig_view: str = "three_quarter_right",
    trigger_words: tuple[str, ...] | list[str] = (),
    fallback_prompt: str = "",
    conflict_terms: dict | None = None,
    lora_skill: dict | None = None,
    stylized_chibi: bool = False,
) -> tuple[str, list[str]]:
    """Combine Qwen-expanded character style/design with strict non-Mistbell RTMPose pose framing."""
    cjk_count = sum(len(m.group(0)) for m in _CJK_RE.finditer(str(raw_character_text or "")))
    if cjk_count > 12:
        return fallback_prompt, ["本地角色扩写包含过多未翻译中文，已自动回退至标准画风模板"]
    body, warnings = sanitize_expanded_prompt(
        raw_character_text,
        trigger_words=(),
        fallback_prompt="",
        conflict_terms=conflict_terms,
        category=None,
        lora_skill=lora_skill,
        skill_section="character_skill",
    )
    if not body or len(body.split()) < 10:
        return fallback_prompt, [*warnings, "本地角色扩写内容过短，已自动回退至标准画风模板"]
    # Strip multi-figure / reference-sheet trigger phrases that cause Krea 2 to draw duplicate characters.
    body = re.sub(
        r"\b(?:for\s+2d\s+(?:skeletal\s+)?rigging|2d\s+(?:skeletal\s+)?rigging|character\s+sheet|model\s+sheet|turnaround\s+sheet|sprite\s+sheet|reference\s+sheet)\b",
        "",
        body,
        flags=re.IGNORECASE,
    )
    body = re.sub(r"\s+,", ",", body)
    body = re.sub(r"\s{2,}", " ", body).strip(" ,.")
    if stylized_chibi:
        pose_lead = CHARACTER_POSE_WALK_CHIBI_LEAD if rig_view == "three_quarter_right" else CHARACTER_POSE_FRONT_CHIBI_LEAD
        studio_tail = CHARACTER_STUDIO_TAIL
    else:
        pose_lead = CHARACTER_POSE_WALK_LEAD if rig_view == "three_quarter_right" else CHARACTER_POSE_FRONT_LEAD
        studio_tail = CHARACTER_STUDIO_WALK_TAIL if rig_view == "three_quarter_right" else CHARACTER_STUDIO_TAIL
    triggers = style_config.normalize_triggers(trigger_words)
    prefix = f"{', '.join(triggers)}, " if triggers else ""
    combined = f"{prefix}{pose_lead} {body.rstrip(' .。—-')}. {studio_tail}"
    return combined, warnings


def build_turnaround_caption_request(
    extra_notes: str = "",
    *,
    lora_active: bool = False,
) -> str:
    """Prompt local Qwen3-VL to inspect a reference character image and output a faithful English caption."""
    lines = [
        "Inspect the attached character reference image carefully.",
        "Describe ONLY the visible character in ONE concise, faithful English paragraph (35-65 words): "
        "build, face/expression, hair/helmet/hat, exact colors, upper garment/armor, collar/shoulder details, "
        "belt/waistband, trousers/skirt, and boots.",
        "Rules:",
        "1. Output 100% plain English ONLY. Zero Chinese, zero markdown, zero quotes.",
        "2. Preserve every exact color, emblem, trim, and proportion visible in the image so a 3-view turnaround stays 100% consistent.",
        "3. Do NOT mention background, camera angle, pose, or meta words like 'image', 'reference', 'LoRA', 'Krea', or 'illustration'.",
    ]
    if lora_active:
        lines.append("4. Keep proportions and shading wording clean and concise so the active style model controls the rendering look.")
    clean_notes = str(extra_notes or "").strip()
    if clean_notes:
        lines.append(f"Optional designer notes (translate if Chinese): {clean_notes}")
    lines.append("Character visual description:")
    return "\n".join(lines)


def assemble_turnaround_prompt(
    character_caption: str,
    *,
    style_profile: str = "generic_universal@v1",
    style_prompt: str = "",
    custom_style_prompt: str = "",
    trigger_words: tuple[str, ...] | list[str] = (),
    lora_active: bool = False,
    lora_skill: dict | None = None,
    stylized_chibi: bool = False,
) -> tuple[str, list[str]]:
    """Assemble a clean, non-hardcoded Krea 2 orthographic 3-view turnaround prompt."""
    body, warnings = sanitize_expanded_prompt(
        character_caption,
        trigger_words=(),
        fallback_prompt="stylized game hero character in fitted armor tunic, waist belt, tailored trousers, and sturdy boots",
        lora_skill=lora_skill,
        skill_section="character_skill",
    )
    triggers = style_config.normalize_triggers(trigger_words)
    prefix = f"{', '.join(triggers)}, " if triggers else ""
    style_clause = ""
    if str(custom_style_prompt or "").strip():
        style_clause = f" {custom_style_prompt.strip().rstrip('.。')}."
    elif not (lora_active and style_profile.startswith("generic_universal@")) and str(style_prompt or "").strip():
        style_clause = f" {style_prompt.strip().rstrip('.。')}."
    prop_clause = (
        "Keep the exact same compact chunky 3.5-head chibi-heroic proportions (big head, stout torso, short limbs, oversized boots) across all three views. "
        if stylized_chibi
        else ""
    )
    prompt = (
        f"{prefix}Orthographic three-view character turnaround model sheet of the exact same character "
        f"arranged in three equal well-separated side-by-side full-body panels on a plain uniform solid light neutral gray background, "
        f"with wide empty gray space separating the three figures so arms and shoulders never touch across panels. "
        f"From left to right: full-body front view facing straight forward, strict left-facing side profile view, "
        f"and full-body back view. {prop_clause}Standing naturally upright with arms resting cleanly down at the sides, identical scale "
        f"with hairline and boot soles horizontally aligned across all three views. "
        f"Preserve every exact feature and color: {body.rstrip(' .。')}.{style_clause} "
        f"Three complete isolated full-body figures from head to boot soles only, generous empty margins around every figure, flat even studio lighting, crisp silhouette."
    )
    return prompt, warnings


