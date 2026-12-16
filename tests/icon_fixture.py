"""A deterministic RGBA silhouette with transparent margins for integration tests."""

from PIL import Image, ImageDraw


def tide_bell() -> Image.Image:
    image = Image.new("RGBA", (720, 680))
    draw = ImageDraw.Draw(image)
    ink, sea, teal, clay, gold, cream = (
        "#15344A", "#16646A", "#48B1A1", "#BE522D", "#F39B47", "#FFE3A1"
    )
    # Off-center handle and clapper exercise recentering and internal holes.
    draw.ellipse((203, 78, 339, 223), fill=ink)
    draw.ellipse((216, 90, 326, 212), fill=gold)
    draw.ellipse((238, 112, 304, 195), fill=ink)
    draw.ellipse((247, 121, 295, 186), fill=(0, 0, 0, 0))
    draw.ellipse((216, 444, 326, 554), fill=ink)
    draw.ellipse((228, 456, 314, 542), fill=clay)
    draw.ellipse((239, 458, 305, 529), fill=gold)
    draw.ellipse((246, 477, 270, 500), fill=cream)
    for pad, color in [(0, ink), (13, clay), (25, gold)]:
        draw.pieslice((97+pad, 161+pad, 445-pad, 525-pad), 180, 360, fill=color)
        draw.polygon([(97+pad, 342), (445-pad, 342), (490-pad, 476-pad),
                      (52+pad, 476-pad)], fill=color)
    draw.pieslice((145, 196, 424, 504), 188, 295, fill=cream)
    draw.polygon([(150, 315), (228, 220), (204, 378), (134, 393)], fill=cream)
    draw.polygon([(358, 234), (406, 278), (448, 423), (334, 423), (376, 336)], fill=clay)
    draw.polygon([(103, 348), (442, 348), (459, 404), (85, 404)], fill=ink)
    draw.polygon([(112, 358), (433, 358), (445, 394), (99, 394)], fill=sea)
    for x in (135, 203, 271, 339, 407):
        draw.polygon([(x-20, 376), (x, 361), (x+20, 376), (x, 391)], fill=teal)
    draw.polygon([(271, 302), (321, 374), (271, 442), (221, 374)], fill=ink)
    draw.polygon([(271, 322), (306, 374), (271, 426), (236, 374)], fill=teal)
    draw.polygon([(271, 322), (271, 375), (236, 374)], fill=cream)
    draw.polygon([(306, 374), (271, 426), (271, 375)], fill=sea)
    draw.rounded_rectangle((37, 437, 505, 500), 26, fill=ink)
    draw.rounded_rectangle((51, 449, 491, 487), 15, fill=clay)
    draw.rounded_rectangle((57, 449, 485, 473), 12, fill=gold)
    draw.rounded_rectangle((76, 451, 228, 465), 7, fill=cream)
    return image
