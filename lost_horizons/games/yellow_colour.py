"""Palette editing for the native GBC colour branch of Pokémon Yellow."""

import re

from ..map_data import map_ids
from ..map_palettes import DMG
from ..palette_data import RGBPaletteSource, rgb_sources
from ..source_io import asm_lines
from . import pokemon_yellow
from .features import Features
from .pokered_gbc import (
    change_legacy_palette,
    legacy_palette_path,
    legacy_tile_palettes,
)

PROFILE_ID = "yellow-colour"
PROFILE_NAME = "Pokémon Yellow (GBC Colour)"
MAP_PALETTE_LABELS = ("Base", "Red", "Green", "Water", "Yellow", "Brown", "Roof", "Gray/Text")
FEATURES = Features(
    edit_rgb=True,
    shared_tile_palettes=True,
    extra_sprite_folders=pokemon_yellow.FEATURES.extra_sprite_folders,
)
pokemon_palette_entry = pokemon_yellow.pokemon_palette_entry
pokemon_palette_choices = pokemon_yellow.pokemon_palette_choices
trainer_palette_entry = pokemon_yellow.trainer_palette_entry


def matches(root):
    return pokemon_yellow.matches(root) and (root / "color/data/yellow_map_palettes.asm").is_file()


def map_stages(root, entries, *, context_preview=False):
    return ["Day"]


def _palette_document(root):
    return RGBPaletteSource(root / "color/data/yellow_map_palettes.asm", "map")


def _palette_ids(root):
    tables = {}
    for line in asm_lines(root / "color/data/yellow_map_sets.asm"):
        if line.endswith(":"):
            table = tables.setdefault(line[:-1], [])
        elif line.startswith("db "):
            table.extend(value.strip() for value in line[3:].split(","))
    return tables


def _roof_palette(root, tileset, map_name, roofs):
    if tileset == "forest":
        return "PAL_ROOF_GREEN"
    if tileset == "cemetery":
        return "PAL_ROOF_VIOLET"
    if tileset not in ("overworld", "plateau"):
        return "PAL_ROOF_TEAL"
    if map_name:
        for line in asm_lines(root / "data/maps/headers" / (map_name + ".asm")):
            match = re.match(r"map_header\s+\w+\s*,\s*(\w+)\s*,", line)
            if match:
                _, index = map_ids(root)[match[1]]
                if index < len(roofs):
                    return roofs[index]
                break
    return "PAL_OUTDOOR_ROOF"


def map_colors(root, tileset, stage, map_name=None, *, context_preview=False, entries=None):
    doc = _palette_document(root)
    rgb = {
        name: [tuple(channel * 255 // 31 for channel in doc.colors[index]) for index in group]
        for name, group in zip(doc.names, doc.groups)
    }
    tables = _palette_ids(root)
    base = "PAL_OUTDOOR_PATH" if tileset in ("overworld", "plateau") else "PAL_MAP_INDOOR"
    ids = [base, *tables["MapAccentPalettes"]]
    if len(ids) != 8:
        raise ValueError("Expected eight Yellow map palette slots")
    ids[6] = _roof_palette(root, tileset, map_name, tables["TownRoofPaletteIDs"])
    return [rgb[name] for name in ids], "Yellow native GBC palettes"


def preview_map_colors(root, tileset, stage, map_name, entries):
    try:
        attrs = legacy_tile_palettes(root, tileset)
        if len(attrs) != 96:
            raise ValueError("Expected palette assignments for all 96 tiles")
        colors, source = map_colors(root, tileset, stage, map_name)
    except (OSError, ValueError, KeyError, IndexError) as exc:
        return [DMG] * 8, f"Palette source unavailable: {exc}", [0] * 96, False
    return colors, source, attrs, True


SPRITE_PALETTES = {
    "OVERWORLD_OBJ_DEFAULT": "PAL_MAP_INDOOR",
    "OVERWORLD_OBJ_RED": "PAL_OVERWORLD_RED",
    "OVERWORLD_OBJ_BLUE": "PAL_OVERWORLD_BLUE",
    "OVERWORLD_OBJ_GOLD": "PAL_OVERWORLD_GOLD",
    "OVERWORLD_OBJ_GREEN": "PAL_OVERWORLD_GREEN",
    "OVERWORLD_OBJ_VIOLET": "PAL_OVERWORLD_VIOLET",
    "OVERWORLD_OBJ_BROWN": "PAL_OVERWORLD_BROWN",
}


def overworld_palette_choices(root):
    docs = [_palette_document(root)]
    for name in ("yellow_overworld_sprite_palettes.asm", "yellow_individual_sprite_palettes.asm"):
        extra = root / "color/data" / name
        if extra.is_file():
            docs.append(RGBPaletteSource(extra, "map"))
    colors = {
        name: [tuple(channel * 255 // 31 for channel in doc.colors[i]) for i in group]
        for doc in docs
        for name, group in zip(doc.names, doc.groups)
    }
    table = root / "data/sprites/overworld_palettes.asm"
    if table.is_file() and re.search(r"(?m)^\s*dw\s+", table.read_text()):
        return {
            "OVERWORLD_PAL_MAP_DEFAULT": colors["PAL_MAP_INDOOR"],
            **pokemon_palette_choices(root),
            **colors,
        }
    return {name: colors[symbol] for name, symbol in SPRITE_PALETTES.items() if symbol in colors}


def overworld_palette_entry(root, sprite):
    relative = sprite.relative_to(root).with_suffix(".2bpp").as_posix()
    if relative == "gfx/sprites/red_bike.2bpp":
        relative = "gfx/sprites/red.2bpp"
    graphics = (root / "gfx/sprites.asm").read_text()
    labels = set(re.findall(r'^([\w]+)::?\s+INCBIN\s+"' + re.escape(relative) + '"', graphics, re.M))
    if not labels:
        return None
    pointers = (root / "data/sprites/sprites.asm").read_text()
    symbols = [symbol for label, symbol in re.findall(
        r"^\s*overworld_sprite\s+(\w+)\s*,\s*\d+\s*;\s*(SPRITE_\w+)", pointers, re.M
    ) if label in labels and not symbol.startswith("SPRITE_UNUSED_")]
    if len(symbols) != 1:
        return None
    path = root / "data/sprites/overworld_palettes.asm"
    raw = path.read_bytes()
    row = re.search(rb"^[ \t]*(?:db[ \t]+(OVERWORLD_OBJ_\w+)|dw[ \t]+((?:PAL_\w+|OVERWORLD_PAL_MAP_DEFAULT)))[ \t]*;[ \t]*"
                    + symbols[0].encode() + rb"[ \t]*\r?$", raw, re.M)
    if not row:
        return None
    group = 1 if row[1] else 2
    return path, raw, row.span(group), row[group].decode(), symbols[0]


def palette_documents(root):
    docs, errors = [], []
    for path, kind in rgb_sources(root, PROFILE_ID):
        try:
            doc = RGBPaletteSource(path, kind)
            docs.append((doc, doc.names))
        except (OSError, ValueError) as exc:
            errors.append(f"{path.name}: {exc}")
    return docs, errors


def palette_preview_index(root):
    index = {}
    for folder in ("gfx/sprites", "gfx/pokemon/front", "gfx/pokemon/back", "gfx/trainers"):
        for path in sorted((root / folder).glob("*.png")):
            assignment = (overworld_palette_entry(root, path) if folder == "gfx/sprites"
                          else pokemon_palette_entry(root, path))
            if assignment:
                name = SPRITE_PALETTES.get(assignment[3], assignment[3])
                index.setdefault(name, []).append(path)
    return index


def preview_candidates(doc, group, indexes):
    return indexes.get(doc.names[group], [])


def sprite_preview_colors(root, path, map_name, tileset, stage, entries, **options):
    assigned = options.get("assigned") if options.get("selected") else None
    if path.parent == root / "gfx/sprites":
        entry = overworld_palette_entry(root, path)
        choices = overworld_palette_choices(root)
        symbol = assigned if assigned in choices else entry[3] if entry else None
        if symbol in (None, "OVERWORLD_OBJ_DEFAULT", "OVERWORLD_PAL_MAP_DEFAULT"):
            return map_colors(root, tileset, stage, map_name)[0][0], "Map palette"
        return choices.get(symbol, DMG), symbol
    fixed = pokemon_yellow.yellow_fixed_sprite_palette(root, path)
    choices = pokemon_palette_choices(root)
    entry = pokemon_palette_entry(root, path)
    symbol = assigned or (fixed[0] if fixed else entry[3] if entry else None)
    if symbol in choices:
        return choices[symbol], symbol
    return DMG, "DMG grayscale"
