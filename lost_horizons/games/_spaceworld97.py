"""Source formats for pret's Pokémon Gold / Silver Space World 1997 demo."""

from dataclasses import dataclass
from itertools import groupby
from pathlib import Path
import re

from PIL import Image

from ..graphics import source_tiles
from ..map_palettes import DMG
from ..palette_data import RGBPaletteSource
from ..source_io import asm_lines, incbin_labels
from ..sprite_assets import sprite_paths
from ._vanilla import pokemon_palette_entry
from .features import Features

FEATURES = Features(edit_rgb=True, extra_sprite_folders=("gfx/trainer", "gfx/tilesets", "gfx/trainer_gear"))


def matches(root):
    return all((root / path).is_file() for path in (
        "data/maps/maps.asm", "data/tilesets.asm", "gfx/tilesets/common.png", "macros/scripts/maps.asm"
    )) and "MACRO old_map_header" in (root / "macros/scripts/maps.asm").read_text()


def validate_folder(root):
    if not any((root / "maps").glob("*.blk")) or not any((root / "gfx/pokemon").glob("*/front.png")):
        raise ValueError("Choose the Space World '97 source folder containing maps and source graphics.")


@dataclass(frozen=True)
class Tileset:
    name: str
    metatiles: Path
    graphics: Path

    def blocks(self):
        raw = self.metatiles.read_bytes()
        if not raw or len(raw) % 16 or len(raw) > 4096:
            raise ValueError(f"Invalid metatile table: {self.metatiles.name}")
        return raw

    def tiles(self, exterior):
        tiles = source_tiles(self.graphics)
        if exterior:
            shared = source_tiles(self.graphics.with_name("common.png"))
            if len(shared) != 32 or len(tiles) < 64:
                raise ValueError(f"Incomplete exterior graphics: {self.graphics.name}")
            return shared + tiles[:64]
        return tiles


@dataclass(frozen=True)
class Map:
    layout: Path
    width: int
    height: int
    tileset: Tileset
    exterior: bool
    constant: str

    def read(self):
        raw = self.layout.read_bytes()
        if len(raw) < self.width * self.height:
            raise ValueError(f"Layout is shorter than the map dimensions: {self.layout.name}")
        return raw


def tileset_catalog(root):
    constants = [line.split()[1] for line in asm_lines(root / "constants/tileset_constants.asm")
                 if re.fullmatch(r"const\s+TILESET_\w+", line)]
    names = [m[1] for line in asm_lines(root / "data/tilesets.asm")
             if (m := re.match(r"tileset\s+(\w+)\s*,", line))]
    if not constants or len(constants) != len(names):
        raise ValueError("Tileset constants and graphics table do not match.")
    labels = incbin_labels(root, "gfx/tilesets.asm")
    return {constant: Tileset(name, labels[name + "_Meta"], labels[name + "_GFX"].with_suffix(".png"))
            for constant, name in zip(constants, names)}


def map_catalog(root):
    dimensions = {m[1]: (int(m[2]), int(m[3])) for line in asm_lines(root / "constants/map_constants.asm")
                  if (m := re.fullmatch(r"map_const\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)", line))}
    constants = {}
    for path in (root / "maps").glob("*.asm"):
        for line in asm_lines(path):
            m = re.match(r"map_attributes\s+(\w+)\s*,\s*(\w+)$", line)
            if m:
                constants[m[1]] = m[2]
    layouts = incbin_labels(root, "maps.asm")
    tilesets = tileset_catalog(root)
    maps = {}
    for line in asm_lines(root / "data/maps/maps.asm"):
        m = re.match(r"map\s+(\w+)\s*,\s*(\w+)\s*,\s*(\w+)\s*,", line)
        if m:
            name, tileset, environment = m.groups()
            layout = layouts.get(name + "_Blocks")
            if layout is None or layout.suffix != ".blk" or name not in constants:
                continue
            width, height = dimensions[constants[name]]
            maps[name] = Map(layout, width, height, tilesets[tileset],
                             environment in ("TOWN", "ROUTE") or tileset == "TILESET_FOREST",
                             constants[name])
    return maps


def tile_image(pixels, colors=DMG):
    image = Image.new("RGB", (8, 8))
    image.putdata([colors[index] for index in pixels])
    return image


def metatile_images(raw, tiles):
    missing = Image.new("RGB", (8, 8), "#b03080")
    images = [tile_image(tile) for tile in tiles]
    result = []
    for start in range(0, len(raw), 16):
        image = Image.new("RGB", (32, 32))
        for index, tile in enumerate(raw[start:start + 16]):
            image.paste(images[tile] if tile < len(images) else missing, (index % 4 * 8, index // 4 * 8))
        result.append(image)
    return result


def context_catalog(root):
    return {name: (entry.layout, entry.width, entry.height, entry)
            for name, entry in map_catalog(root).items()}


def context_map(root, name, entry, profile, stage):
    source = entry[3]
    images = metatile_images(source.tileset.blocks(), source.tileset.tiles(source.exterior))
    result = Image.new("RGB", (source.width * 32, source.height * 32), "#b03080")
    for index, block in enumerate(source.read()[:source.width * source.height]):
        if block < len(images):
            result.paste(images[block], (index % source.width * 32, index // source.width * 32))
    return result


def sgb_document(root):
    doc = RGBPaletteSource(root / "data/sgb/super_palettes.asm", "sgb")
    # Rows can be conditional on Gold/Silver. Keep both source rows and their names.
    for index, group in enumerate(doc.groups):
        offset = doc.spans[group[0]][0][0]
        comment = doc.text[offset:].splitlines()[0].partition(";")[2].strip()
        if re.fullmatch(r"[A-Z0-9_]+", comment):
            doc.names[index] = "PAL_" + comment
    return doc


def palette_documents(root):
    try:
        doc = sgb_document(root)
    except (OSError, ValueError) as exc:
        return [], [str(exc)]
    return [(doc, [f"{i:02X} | {name or 'Palette'}" for i, name in enumerate(doc.names)])], []


def pokemon_palette_choices(root):
    doc = sgb_document(root)
    return {name: [tuple(round(v * 255 / 31) for v in doc.colors[i]) for i in group]
            for name, group in zip(doc.names, doc.groups) if name}


def palette_preview_index(root):
    result = {}
    palette_names = pokemon_palette_choices(root)
    for path in sprite_paths(root):
        entry = pokemon_palette_entry(root, path)
        if entry:
            normal = entry[3]
            result.setdefault(normal, []).append(path)
            shiny = "PAL_SHINY_" + normal.removeprefix("PAL_")
            if shiny in palette_names:
                result.setdefault(shiny, []).append(path)
    return result


def preview_candidates(doc, group, indexes):
    return indexes.get(doc.names[group], [])


def map_stages(root, entries, *, context_preview=False):
    return ["DMG grayscale"]


def sprite_preview_colors(root, path, map_name, tileset, stage, entries, **kwargs):
    return DMG, "DMG grayscale"


def town_layout(raw):
    # Each pair is a tile ID and run length. A zero tile ID terminates the map.
    if not raw or raw[-1] != 0 or len(raw) % 2 != 1:
        raise ValueError("Invalid prototype town-map stream.")
    out = bytearray()
    for tile, count in zip(raw[:-1:2], raw[1:-1:2]):
        if not tile or not count:
            raise ValueError("Invalid prototype town-map run.")
        out.extend(bytes([tile]) * count)
    if len(out) != 20 * 13:
        raise ValueError("Expected a 20 × 13 prototype town map.")
    return out


def encode_town_layout(tiles, size):
    if len(tiles) != 20 * 13 or any(not 1 <= tile <= 31 for tile in tiles):
        raise ValueError("Prototype town-map tiles must be in the range 01–1F.")
    raw = bytearray()
    for tile, run in groupby(tiles):
        count = sum(1 for _ in run)
        while count > 255:
            raw.extend((tile, 255))
            count -= 255
        raw.extend((tile, count))
    # Keep the ROM table's byte budget. Repeated adjacent runs are valid.
    remaining = (size - 1 - len(raw)) // 2
    if remaining < 0:
        raise ValueError("This layout needs more RLE runs than the original town-map table can hold.")
    fixed = bytearray()
    for tile, count in zip(raw[::2], raw[1::2]):
        splits = min(count - 1, remaining)
        fixed.extend((tile, 1) * splits)
        fixed.extend((tile, count - splits))
        remaining -= splits
    fixed.append(0)
    return bytes(fixed)


def open_project_editor(kind, window, root):
    if kind not in ("map", "tileset", "town"):
        return None
    from ..spaceworld_editor import SpaceWorldEditor
    return SpaceWorldEditor(window, root, kind)
