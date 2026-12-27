"""Spine region attachments and the uncompressed 8-bit RGBA subset of PSD v1."""

import math
import struct
from io import BytesIO

from PIL import Image


def _local(point, origin, angle):
    x, y = point[0]-origin[0], point[1]-origin[1]
    c, s = math.cos(angle), math.sin(angle)
    return round(x*c+y*s, 6), round(-x*s+y*c, 6)


def spine_json(size, axes, parts):
    """Convert top-left pixel coordinates to bottom-centred, y-up Spine coordinates."""
    w, h = size

    def world(p):
        return p[0]-w/2, h-p[1]

    bones = [dict(name="root")]
    transforms = {"root": ((0, 0), 0.)}

    def add(name, parent, start, end=None):
        pos = world(start)
        origin, parent_angle = transforms[parent]
        x, y = _local(pos, origin, parent_angle)
        if end is None:
            angle, length = 0., 0.
        else:
            tip = world(end)
            angle = math.atan2(tip[1]-pos[1], tip[0]-pos[0])
            length = math.dist(pos, tip)
        transforms[name] = pos, angle
        rotation = (math.degrees(angle-parent_angle)+180) % 360-180
        bones.append(dict(name=name, parent=parent, x=x, y=y, rotation=round(rotation, 6),
                          length=round(length, 6)))

    hip, neck = axes["torso"]
    add("hip", "root", hip)
    add("torso", "hip", hip, neck)
    add("head", "torso", *axes["head"])
    for suffix in ("_l", "_r"):
        add("shoulder"+suffix, "torso", neck, axes["upper_arm"+suffix][0])
        for bone, parent in (("upper_arm", "shoulder"), ("lower_arm", "upper_arm"),
                             ("thigh", "hip"), ("calf", "thigh")):
            add(bone+suffix, parent+suffix if parent != "hip" else parent, *axes[bone+suffix])

        if "foot"+suffix in axes:
            add("foot"+suffix, "calf"+suffix, *axes["foot"+suffix])

    slots, attachments = [], {}
    for name, part in parts.items():
        origin, angle = transforms[part.bone]
        width, height = part.image.size
        center = world((part.x+width/2, part.y+height/2))
        x, y = _local(center, origin, angle)
        slots.append(dict(name=name, bone=part.bone, attachment=name))
        attachments[name] = {name: dict(type="region", path=name, width=width, height=height,
                                        x=x, y=y, rotation=round(-math.degrees(angle), 6))}
    return dict(skeleton=dict(spine="4.2.00", images="./parts/", x=-w/2, y=0, width=w, height=h),
                bones=bones, slots=slots, skins=[dict(name="default", attachments=attachments)],
                animations={})


def _pack(fmt, *values):
    return struct.pack(">"+fmt, *values)


def _block(data):
    return _pack("I", len(data))+data


def layered_psd(size, parts):
    """RGB PSD, four raw planes per layer, negative count for merged transparency."""
    w, h = size
    composite = Image.new("RGBA", size)
    records, planes = [], []
    for part in parts.values():
        im, x, y = part.image, part.x, part.y
        composite.alpha_composite(im, dest=(x, y))
        name = part.name.encode("ascii")
        pascal = bytes([len(name)]) + name
        extra = bytes(8) + pascal + bytes(-len(pascal) % 4)
        rect = _pack("4iH", y, x, y+im.height, x+im.width, 4)
        channels = []
        for band, code in zip("ARGB", (-1, 0, 1, 2)):
            plane = bytes(2)+im.getchannel(band).tobytes()
            channels.append(_pack("hI", code, len(plane)))
            planes.append(plane)
        flags = b"8BIMnorm" + bytes([255, 0, 8, 0])
        records.append(rect + b"".join(channels) + flags + _block(extra))
    header = _pack("4sH6xHIIHH", b"8BPS", 1, 4, h, w, 8, 3)
    layers = _pack("h", -len(records)) + b"".join(records+planes)
    masks = _block(layers+bytes(len(layers) % 2)) + bytes(4)
    # PSD composite RGB is stored over white, with transparency in a separate
    # plane. Layer RGB above stays straight to preserve editable edge colors.
    alpha = composite.getchannel("A")
    preview = Image.new("RGB", size, "white")
    preview.paste(composite, mask=alpha)
    merged = b"".join(band.tobytes() for band in preview.split()) + alpha.tobytes()
    return header + bytes(8) + _block(masks) + bytes(2) + merged


def read_psd_layers(content: bytes) -> list[tuple]:
    """Read back this writer's raw layer offsets, names and pixels, in draw order."""
    stream = BytesIO(content)

    def take(fmt):
        size = struct.calcsize(">"+fmt)
        raw = stream.read(size)
        if len(raw) != size:
            raise ValueError("truncated PSD")
        return struct.unpack(">"+fmt, raw)

    if take("4sH6xH") != (b"8BPS", 1, 4):
        raise ValueError("invalid PSD header")
    h, w, depth, color, mode_len, resource_len = take("IIHHII")
    if (depth, color, mode_len, resource_len) != (8, 3, 0, 0):
        raise ValueError("unsupported PSD format")
    masks, layers, count = take("IIh")
    if count >= 0 or masks != layers+8 or len(content) != 40+masks+4*w*h:
        raise ValueError("invalid PSD section size")
    records = []
    for _ in range(-count):
        y, x, bottom, right, n = take("4iH")
        if n != 4 or not (0 <= x < right <= w and 0 <= y < bottom <= h):
            raise ValueError("invalid layer rectangle")
        channels = [take("hI") for _ in range(n)]
        blend, opacity, extra = take("8sB3xI")
        if blend != b"8BIMnorm" or opacity != 255:
            raise ValueError("invalid layer mode")
        start = stream.tell()
        length, = take("8xB")
        name = stream.read(length).decode("ascii")
        stream.seek(start+extra)
        records.append((name, x, y, right-x, bottom-y, channels))
    result = []
    for name, x, y, width, height, channels in records:
        bands = {}
        for channel, length in channels:
            if length != width*height+2 or take("H") != (0,):
                raise ValueError("invalid raw plane")
            bands[channel] = Image.frombytes("L", (width, height), stream.read(length-2))
        result.append((name, x, y, Image.merge("RGBA", [bands[c] for c in (0, 1, 2, -1)])))
    return result
