"""Space World 1997 is a separate engine, not a retail Generation I project."""
import re
from ...features import Features
from ...retail import pokemon_palette_entry
from ...map_palettes import DMG
from ...profiles import matches_spaceworld97 as matches
from ...source_io import asm_lines
from .source import context_catalog, context_map

FEATURES = Features(wild_encounters=True, edit_rgb=True, expand_blocksets=True, blockset_extensions=(".bin",), extra_sprite_folders=(
    "gfx/trainer", "gfx/icons", "gfx/player", "gfx/trainer_gear", "gfx/tilesets"))
SUPPORTED_EDITORS = {"map", "tileset", "sprites", "palette", "town", "encounters"}
EXTRA_EDITORS = ()


def validate_folder(root):
    for relative in ("data/maps/maps.asm", "data/tilesets.asm", "gfx/tilesets.asm", "maps.asm"):
        if not (root / relative).is_file():
            raise ValueError("Missing Space World source: " + relative)


def palette_rows(root):
    path = root / "data/sgb/super_palettes.asm"
    raw = path.read_bytes()
    rows = []
    for m in re.finditer(rb"(?m)^\s*RGB[ \t]+([0-9, \t]+)[ \t]*;[ \t]*(\w+)", raw):
        vals = [int(v) for v in m[1].split(b",")]
        if len(vals) == 12 and all(0 <= v <= 31 for v in vals):
            rows.append((m[2].decode(), m.span(1), vals))
    return path, raw, rows


def pokemon_palette_choices(root):
    names = {m[1] for line in asm_lines(root / "constants/palette_constants.asm")
             if (m := re.fullmatch(r"const\s+(PAL_\w+)", line))}
    _, _, rows = palette_rows(root)
    result = {}
    for name, _, vals in rows:
        symbol = "PAL_" + name
        if symbol in names:
            result.setdefault(symbol, [tuple(v * 255 // 31 for v in vals[i:i+3]) for i in range(0, 12, 3)])
    return result


def trainer_palette_entry(root):
    return None


def map_stages(root, entries, **kwargs):
    return ["DMG grayscale", *pokemon_palette_choices(root)]


def sprite_preview_colors(root, path, map_name, tileset, stage, entries, **kwargs):
    choices = pokemon_palette_choices(root)
    selected = kwargs.get("assigned") if kwargs.get("selected") else None
    name = selected if selected in choices else stage
    return choices.get(name, DMG), name


def open_project_editor(name, window, root):
    if name in ("map", "tileset"):
        from .map_editor import SpaceWorldEditor
        return SpaceWorldEditor(window, root, name)
    if name in ("palette", "town"):
        from .tables_editor import PaletteWindow, TownWindow
        return (PaletteWindow if name == "palette" else TownWindow)(window, root)
    if name == "encounters":
        from ...encounters import EncounterEditor
        return EncounterEditor(window, root)
    return None
