"""Game Boy tile and sprite graphics codecs."""

from PIL import Image


def decode(raw):
    if len(raw) % 16:
        raise ValueError("Invalid 2bpp length")
    return [tuple(((raw[i + y * 2] >> (7 - x)) & 1) | (((raw[i + y * 2 + 1] >> (7 - x)) & 1) << 1) for y in range(8) for x in range(8)) for i in range(0, len(raw), 16)]


def source_tiles(path):
    # RGBDS graphics use lightest to darkest colour indices.
    # Preserve absolute grayscale levels, even in single-colour sheets.
    with Image.open(path) as src:
        im = src.convert("RGB")
    w, h = im.size
    if w % 8 or h % 8:
        raise ValueError(f"{path.name}: dimensions must be multiples of 8")
    colors = im.getcolors(4)
    if colors is None:
        raise ValueError(f"{path.name}: more than four colours")
    rgb = [c for _, c in colors]
    if all(r == g == b for r, g, b in rgb):
        levels = {c: round((255 - c[0]) * 3 / 255) for c in rgb}
        if len(set(levels.values())) != len(rgb):
            levels = {c: i for i, c in enumerate(sorted(rgb, reverse=True))}
    else:
        levels = {c: i for i, c in enumerate(sorted(
            rgb,
            key=lambda c: 299 * c[0] + 587 * c[1] + 114 * c[2],
            reverse=True
        ))}
    return [tuple(levels[im.getpixel((x + dx, y + dy))] for dy in range(8) for dx in range(8))
        for y in range(0, h, 8) for x in range(0, w, 8)][:96]


def read_sprite(raw):
    from io import BytesIO

    with Image.open(BytesIO(raw)) as source:
        image = source.convert("RGBA")
        width, height = image.size
        if not width or not height or width % 8 or height % 8:
            raise ValueError("Sprite dimensions must be multiples of 8.")
        if width * height > 65536:
            raise ValueError("This image is too large for the sprite editor.")
        pixels = []
        for r, g, b, a in (image.get_flattened_data() if hasattr(image, "get_flattened_data") else image.getdata()):
            if a != 255 or r != g or g != b or r not in (0, 85, 170, 255):
                raise ValueError("Expected four-level grayscale Game Boy source graphics.")
            pixels.append((255 - r) // 85)
        return width, height, bytes(pixels)


def sprite_png(width, height, pixels):
    import struct
    import zlib

    if len(pixels) != width * height or any(p > 3 for p in pixels):
        raise ValueError("Invalid sprite pixels.")
    if width <= 0 or height <= 0 or width % 8 or height % 8:
        raise ValueError("Invalid sprite dimensions.")

    def chunk(name, data):
        return (struct.pack(">I", len(data)) + name + data
                + struct.pack(">I", zlib.crc32(name + data) & 0xffffffff))

    # PNG grayscale samples run black to white, inverse to GB colour indices.
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(0, width, 4):
            start = y * width + x
            value = 0
            for pixel in pixels[start:start + 4]:
                value = (value << 2) | (3 - pixel)
            rows.append(value)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 2, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows))
            + chunk(b"IEND", b""))


def flip_sprite(width, height, pixels, horizontal):
    rows = [pixels[y * width:(y + 1) * width] for y in range(height)]
    return b"".join(row[::-1] for row in rows) if horizontal else b"".join(rows[::-1])


def walking_frames(width, height, pixels, direction):
    if (width, height) != (16, 96):
        raise ValueError("Walking preview requires a 16 × 96 six-frame sheet.")
    index = {"Down": 0, "Up": 1, "Left": 2, "Right": 2}[direction]
    size = 16 * 16
    stand = bytes(pixels[index * size:(index + 1) * size])
    walk = bytes(pixels[(index + 3) * size:(index + 4) * size])
    if direction == "Right":
        stand = flip_sprite(16, 16, stand, True)
        walk = flip_sprite(16, 16, walk, True)
    alternate = flip_sprite(16, 16, walk, True) if direction in ("Down", "Up") else walk
    return stand, walk, stand, alternate
