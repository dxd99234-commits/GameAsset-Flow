"""Character deliverables in dependency order. An override is a ceiling, not an upgrade."""

LEVELS = ("R", "SR", "SSR")
STEPS = {
    "group": ("group_reference",),
    "R": ("front",),
    "SR": ("full_body", "three_views"),
    "SSR": ("portrait", "full_body", "three_views", "expressions", "outfit", "contact_sheet"),
}


def character_plan(tier: str, group_flag=False, max_spec_override: str = "") -> tuple[str, tuple]:
    if isinstance(group_flag, str) and group_flag.lower() in ("true", "false"):
        group_flag = group_flag.lower() == "true"
    if type(group_flag) is not bool or tier not in STEPS:
        raise ValueError("expected SSR, SR, R or group and a boolean group_flag")
    if max_spec_override and max_spec_override not in LEVELS:
        raise ValueError("max_spec_override must be SSR, SR or R")
    if group_flag or tier == "group":
        tier = "group"
    elif max_spec_override:
        tier = min(tier, max_spec_override, key=LEVELS.index)
    return tier, STEPS[tier]
