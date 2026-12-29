"""Source formats of the 1997 Gold/Silver prototype."""
import re
from dataclasses import dataclass
from PIL import Image

from ...graphics import source_tiles, decode
from ...map_palettes import DMG
from ...source_io import asm_lines, incbin_labels, source_path


@dataclass(frozen=True)
class Tileset:
    name: str
    graphics: object
    blocks: object
    collision: object
    exterior: bool


def tilesets(root):
    symbols = [m[1] for line in asm_lines(root / "constants/tileset_constants.asm")
               if (m := re.fullmatch(r"const\s+(TILESET_\w+)", line))]
    names = [m[1] for line in asm_lines(root / "data/tilesets.asm")
             if (m := re.match(r"tileset\s+(\w+)\s*,", line))]
    if len(symbols) != len(names):
        raise ValueError("Tileset constants do not match the tileset table.")
    labels = incbin_labels(root, "gfx/tilesets.asm")
    collisions = dict(re.findall(r'(?m)^(\w+)_Coll::?\s*\n\s*INCLUDE\s+"([^"]+)"',
                                 (root / "gfx/tilesets.asm").read_text()))
    return {symbol: Tileset(name, labels[name + "_GFX"], labels[name + "_Meta"],
                            source_path(root, collisions[name]),
                            ".common." in labels[name + "_GFX"].name)
            for symbol, name in zip(symbols, names)
            if name + "_GFX" in labels and name + "_Meta" in labels and name in collisions}


def map_records(root):
    dims = {m[1]: (int(m[2]), int(m[3])) for line in asm_lines(root / "constants/map_constants.asm")
            if (m := re.fullmatch(r"map_const\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)", line))}
    layouts = incbin_labels(root, "maps.asm")
    result = {}
    for line in asm_lines(root / "data/maps/maps.asm"):
        match = re.fullmatch(r"map\s+(\w+)\s*,\s*(TILESET_\w+)\s*,\s*(\w+)\s*,\s*(\w+)", line)
        if not match:
            continue
        name, symbol, environment, landmark = match.groups()
        script = source_path(root, "maps/" + name + ".asm")
        if not script.is_file():
            continue
        attr = re.search(r"(?m)^\s*map_attributes\s+" + re.escape(name) + r"\s*,\s*(\w+)", script.read_text())
        path = layouts.get(name + "_Blocks")
        if not attr or attr[1] not in dims or path is None or not path.is_file():
            continue
        w, h = dims[attr[1]]
        if w > 0 and h > 0 and path.stat().st_size == w * h:
            result[name] = (path, w, h, symbol, script, attr[1], environment)
    return result


def read_graphics(path):
    png = path.with_suffix(".png")
    if png.is_file():
        return source_tiles(png)
    if path.is_file():
        return decode(path.read_bytes())
    raise ValueError("Missing graphics source: " + str(png))


def tiles(root, ts):
    local = read_graphics(ts.graphics)
    if ts.exterior:
        common = incbin_labels(root, "gfx/tilesets.asm")["CommonExteriorTilesGFX"]
        first = read_graphics(common)
        if len(first) < 32:
            raise ValueError("Common exterior sheet has fewer than 32 tiles.")
        return first[:32] + local[:64]
    return local[:96]


def block_bytes(ts):
    raw = ts.blocks.read_bytes()
    if not raw or len(raw) % 16 or len(raw) > 4096:
        raise ValueError("Invalid metatile table: " + str(ts.blocks))
    return raw


def tile_image(graphics, index, colors=DMG):
    if not 0 <= index < len(graphics):
        return Image.new("RGB", (8, 8), "#b03080")
    im = Image.new("RGB", (8, 8))
    im.putdata([colors[p] for p in graphics[index]])
    return im


def block_image(graphics, blocks, index, colors=DMG):
    image = Image.new("RGB", (32, 32), "#b03080")
    if 0 <= index < len(blocks) // 16:
        for i, tile in enumerate(blocks[index * 16:index * 16 + 16]):
            image.paste(tile_image(graphics, tile, colors), (i % 4 * 8, i // 4 * 8))
    return image


def render_map(graphics, blocks, layout, w, h, colors=DMG):
    image = Image.new("RGB", (w * 32, h * 32))
    cache = {b: block_image(graphics, blocks, b, colors) for b in set(layout)}
    for i, b in enumerate(layout):
        image.paste(cache[b], (i % w * 32, i // w * 32))
    return image


def context_catalog(root):
    return {name: row[:4] for name, row in map_records(root).items()}


def context_map(root, name, entry, profile, stage, **kwargs):
    path, w, h, symbol = entry
    ts = tilesets(root)[symbol]
    from .adapter import pokemon_palette_choices
    colors = pokemon_palette_choices(root).get(stage, DMG)
    return render_map(tiles(root, ts), block_bytes(ts), path.read_bytes(), w, h, colors)


def collision_rows(raw):
    return list(re.finditer(rb"(?m)^([ \t]*tilecoll[ \t]+)([^;\r\n]+)(.*)$", raw))


def replace_collision(raw, index, values):
    rows = collision_rows(raw)
    if len(values) != 4 or any(not re.fullmatch(r"[A-Z0-9_$%]+(?:\s*\|\s*[A-Z0-9_$%]+)*", v) for v in values):
        raise ValueError("Enter four collision expressions.")
    m = rows[index]
    return raw[:m.start(2)] + (", ".join(values) + " ").encode() + raw[m.end(2):]
