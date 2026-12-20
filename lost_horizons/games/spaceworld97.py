"""Pokémon Gold and Silver Space World ’97 adapter and editors."""

from collections import Counter, deque
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path
import re
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from .. import theme
from ..graphics import source_tiles, sprite_png
from ..map_data import resize_blocks
from ..map_palettes import DMG
from ..palette_data import RGBPaletteSource
from ..source_io import asm_lines, incbin_labels, source_path, write_resize
from ..sprite_assets import sprite_paths
from ..theme import modal_grab
from ..unused_assets import mark_unused_tiles
from ._vanilla import pokemon_palette_entry
from .features import Features


FEATURES = Features(edit_overworld_sprites=True, edit_rgb=True, extra_sprite_folders=("gfx/trainer", "gfx/tilesets", "gfx/trainer_gear"))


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


def default_context_sprite(root):
    return root / "gfx/sprites/gold.png"


def sprite_registration_note(walking):
    return "" if walking else "The 16 × 16 image will be repeated across the prototype’s six walking poses."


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
    return SpaceWorldEditor(window, root, kind)


# Prototype assembly editing and ROM bank allocations.

EVENT_FIELDS = {
    "warp_event": ("X", "Y", "Destination map", "Destination warp", "Legacy offset"),
    "bg_event": ("X", "Y", "Text index"),
    "object_event": ("X", "Y", "Sprite", "Movement", "X radius", "Y radius",
                     "Start hour", "End hour / time mask", "Object function", "Byte 10",
                     "Byte 11", "Sight range", "Byte 13", "Byte 14"),
}
EVENT_HEADERS = {"warp_event": "def_warp_events", "bg_event": "def_bg_events",
                 "object_event": "def_object_events"}
DIRECTIONS = ("north", "south", "west", "east")
OPPOSITE = dict(zip(DIRECTIONS, ("south", "north", "east", "west")))
LITERAL = re.compile(r"-?(?:\d+|\$[\da-fA-F]+|%[01]+)")
SYMBOL = re.compile(r"[A-Z_][A-Z_0-9]*")


def literal(value):
    if not LITERAL.fullmatch(value):
        raise ValueError(f"Expected a numeric value, got {value!r}.")
    sign = -1 if value.startswith("-") else 1
    number = value.removeprefix("-")
    if number.startswith("$"):
        return sign * int(number[1:], 16)
    if number.startswith("%"):
        return sign * int(number[1:], 2)
    return sign * int(number)


@dataclass(frozen=True)
class Row:
    line: int
    command: str
    values: tuple[str, ...]
    label: str


def table_rows(raw, widths):
    result = []
    for i, line in enumerate(raw.decode().splitlines()):
        code, _, comment = line.partition(";")
        parts = code.strip().split(None, 1)
        if not parts or parts[0] not in widths:
            continue
        args = tuple(arg.strip() for arg in parts[1].rstrip(",").split(",")) if len(parts) == 2 else ()
        if len(args) != widths[parts[0]]:
            raise ValueError(f"Unexpected {parts[0]} field count on line {i + 1}.")
        result.append(Row(i, parts[0], args, comment.strip()))
    return result


def replace_row(raw, row, values):
    lines = raw.decode().splitlines(keepends=True)
    line = lines[row.line]
    start = len(line) - len(line.lstrip(" \t"))
    offset = start + len(row.command)
    end = line.find(";", offset)
    if end == -1:
        end = len(line.rstrip("\r\n"))
    original = line[offset:end]
    fields = original.split(",")
    trailer = ""
    if len(fields) > 1 and not fields[-1].strip():
        trailer = "," + fields.pop()
    if len(fields) != len(values):
        raise ValueError("Source row changed; reopen the table.")
    fields = [old if old.strip() == value else old[:len(old) - len(old.lstrip())] +
              value + old[len(old.rstrip()):] for old, value in zip(fields, values)]
    lines[row.line] = line[:offset] + ",".join(fields) + trailer + line[end:]
    return "".join(lines).encode()


def event_rows(raw):
    return table_rows(raw, {key: len(fields) for key, fields in EVENT_FIELDS.items()})


def event_limits(root):
    text = "\n".join((root / "constants" / name).read_text()
                     for name in ("map_data_constants.asm", "map_object_constants.asm"))
    symbols = ("MAX_NUM_WARP_EVENTS", "MAX_NUM_BG_EVENTS", "NUM_OBJECTS")
    return {key: int(re.search(r"(?m)^\s*DEF\s+" + symbol + r"\s+EQU\s+(\d+)\b", text)[1])
            for key, symbol in zip(EVENT_FIELDS, symbols)}


def validate_event(values, kind, entry, root, maps, raw, previous=None):
    if len(values) != len(EVENT_FIELDS[kind]):
        raise ValueError("Incorrect number of event fields.")
    x, y = map(literal, values[:2])
    if not (0 <= x < entry.width * 2 and 0 <= y < entry.height * 2) and (
        previous is None or tuple(values[:2]) != previous[:2]
    ):
        raise ValueError("Event coordinates are outside the map.")
    if kind == "warp_event":
        target = next((name for name, item in maps.items() if item.constant == values[2]), None)
        destination = literal(values[3])
        if not 0 <= literal(values[4]) <= 65535:
            raise ValueError("Legacy offset must fit a 16-bit word.")
        if previous is not None and tuple(values[2:4]) == previous[2:4]:
            return
        if target is None:
            raise ValueError("Choose a destination map from the project.")
        target_entry = maps[target]
        target_raw = raw if target_entry.constant == entry.constant else map_script(root, target).read_bytes()
        count = sum(row.command == "warp_event" for row in event_rows(target_raw))
        if not 1 <= destination <= count:
            raise ValueError(f"Destination warp must be between 1 and {count}.")
    elif kind == "bg_event":
        if not 1 <= literal(values[2]) <= 255:
            raise ValueError("Text index must reference an existing text pointer.")
    else:
        for i, filename, prefix in ((2, "sprite_constants.asm", "SPRITE_"),
                                    (3, "map_object_constants.asm", "SPRITEMOVEFN_")):
            value = values[i]
            if previous and value == previous[i]:
                continue
            if LITERAL.fullmatch(value) and 0 <= literal(value) <= 255:
                continue
            constants = (root / "constants" / filename).read_text()
            if not value.startswith(prefix) or not re.search(r"(?m)^\s*const\s+" + re.escape(value) + r"\b", constants):
                raise ValueError(f"Choose a defined {EVENT_FIELDS[kind][i].lower()} constant.")
        if any(not 0 <= literal(v) <= 15 for v in values[4:6]):
            raise ValueError("Movement radii must be 0–15.")
        for value in values[6:]:
            if LITERAL.fullmatch(value):
                if not -128 <= literal(value) <= 255:
                    raise ValueError("Object event value does not fit a byte.")
            elif not re.fullmatch(r"[A-Z_][A-Z_0-9]*(?:\s*\|\s*[A-Z_][A-Z_0-9]*)*", value):
                raise ValueError("Expected a byte value or a named constant.")


def map_script(root, name):
    return root / "maps" / (name + ".asm")


def append_event(raw, kind, values, maximum):
    same = [row for row in event_rows(raw) if row.command == kind]
    if len(same) >= maximum:
        raise ValueError(f"This map already has the maximum of {maximum} {kind} entries.")
    lines = raw.decode().splitlines(keepends=True)
    if same:
        line = same[-1].line + 1
    else:
        headers = [i for i, line in enumerate(lines) if line.split(";", 1)[0].strip() == EVENT_HEADERS[kind]]
        if len(headers) != 1:
            raise ValueError("This map does not contain a single editable event table.")
        line = headers[0] + 1
    lines.insert(line, "\t" + kind + " " + ", ".join(values) + "\n")
    return "".join(lines).encode()


def remove_event(root, maps, name, raw, row):
    if row.command == "warp_event":
        current = [event for event in event_rows(raw) if event.command == "warp_event"]
        if row != current[-1]:
            raise ValueError("Remove warps from the end of the table so destination numbers stay stable.")
        for other in maps:
            other_raw = raw if other == name else map_script(root, other).read_bytes()
            for event in event_rows(other_raw):
                if other == name and event == row:
                    continue
                if (event.command == "warp_event" and event.values[2] == maps[name].constant
                        and literal(event.values[3]) == len(current)):
                    raise ValueError(f"This warp is still a destination from {other}.")
    elif [event for event in event_rows(raw) if event.command == row.command][-1] != row:
        raise ValueError("Remove entries from the end so source event indices stay stable.")
    lines = raw.decode().splitlines(keepends=True)
    del lines[row.line]
    return "".join(lines).encode()


def resize_map(root, maps, name, west, east, north, south, fill):
    entry = maps[name]
    raw = entry.read()
    if len(raw) != entry.width * entry.height or any(
        other != name and m.layout == entry.layout for other, m in maps.items()
    ):
        raise ValueError("Give this map its own layout before resizing a shared layout.")
    cap = re.search(rb"(?m)^wOverworldMapBlocks::\s+ds\s+(\d+)\b",
                    (root / "ram/wram.asm").read_bytes())
    if cap is None:
        raise ValueError("Could not read the prototype's overworld map buffer size.")
    data, width, height = resize_blocks(raw, entry.width, entry.height, west, east, north, south,
                                        fill, capacity=int(cap[1]))
    dim_path = root / "constants/map_constants.asm"
    dim_src = dim_path.read_bytes()
    dimension_rows = table_rows(dim_src, {"map_const": 3})
    row, = [row for row in dimension_rows if row.values[0] == entry.constant]
    updated = replace_row(dim_src, row, (entry.constant, str(width), str(height)))
    changes = {entry.layout: (raw, data), dim_path: (dim_src, updated)}

    for owner, owner_map in maps.items():
        path = map_script(root, owner)
        original = path.read_bytes()
        script = original
        for connection in table_rows(original, {"connection": 4}):
            direction, target, _, offset = connection.values
            if owner != name and target != name:
                continue
            across = direction in ("north", "south")
            shift = west if across else north
            offset = literal(offset) + shift * (int(owner == name) - int(target == name))
            validate_connection(maps, owner, target, direction, offset, {name: (width, height)})
            script = replace_row(script, connection, (*connection.values[:3], str(offset)))
        if owner == name:
            for event in event_rows(script):
                x, y = (literal(event.values[0]) + west * 2, literal(event.values[1]) + north * 2)
                if not (0 <= x < width * 2 and 0 <= y < height * 2):
                    raise ValueError(f"Resize would crop a {event.command} at {event.values[0]}, {event.values[1]}.")
                script = replace_row(script, event, (str(x), str(y), *event.values[2:]))
        if script != original:
            changes[path] = (original, script)

    spawns = root / "data/maps/spawn_points.asm"
    original = updated = spawns.read_bytes()
    for spawn in table_rows(original, {"spawn": 3}):
        if spawn.values[0] == entry.constant:
            x, y = (literal(spawn.values[1]) + west * 2, literal(spawn.values[2]) + north * 2)
            if not (0 <= x < width * 2 and 0 <= y < height * 2):
                raise ValueError("Resize would crop a Fly or debug spawn point.")
            updated = replace_row(updated, spawn, (entry.constant, str(x), str(y)))
    if updated != original:
        changes[spawns] = (original, updated)
    changes = {path: change for path, change in changes.items() if change[0] != change[1]}
    return with_bank_growth(root, changes, {map_section(root, name): len(data) - len(raw)})


def validate_connection(maps, owner, target, direction, offset, sizes=None):
    if direction not in DIRECTIONS or target not in maps:
        raise ValueError("Select a direction and an existing map.")
    sizes = sizes or {}
    current = maps[owner]
    other = maps[target]
    source_w, source_h = sizes.get(owner, (current.width, current.height))
    target_w, target_h = sizes.get(target, (other.width, other.height))
    across = direction in ("north", "south")
    source_span, target_span, depth = (source_w, target_w, target_h) if across else (source_h, target_h, target_w)
    if depth < 3 or min(source_span + 3 - offset, target_span) <= max(0, -offset - 3):
        raise ValueError("The connection strips do not overlap or the destination is too small.")
    if not -63 <= offset <= 64:
        raise ValueError("The connection offset would overflow its signed coordinate byte.")


def set_connection(raw, direction, target, constant, offset):
    connections = table_rows(raw, {"connection": 4})
    existing = next((row for row in connections if row.values[0] == direction), None)
    if existing is not None and target:
        return replace_row(raw, existing, (direction, target, constant, str(offset)))
    lines = raw.decode().splitlines(keepends=True)
    if existing is not None:
        del lines[existing.line]
    elif target:
        pos = next((row.line for row in connections if DIRECTIONS.index(row.values[0]) > DIRECTIONS.index(direction)), None)
        if pos is None:
            header = next(i for i, line in enumerate(lines) if line.lstrip().startswith("map_attributes "))
            pos = connections[-1].line + 1 if connections else header + 1
        lines.insert(pos, f"\tconnection {direction}, {target}, {constant}, {offset}\n")
    return "".join(lines).encode()


def collision_path(tileset):
    return tileset.metatiles.with_name(tileset.metatiles.name.removesuffix("_metatiles.bin") + "_collision.asm")


def collision_choices(root):
    return sorted(set(re.findall(r"(?m)^\s*DEF\s+COLL_(\w+)\s+EQU\b",
                                 (root / "constants/collision_constants.asm").read_text())))


def landmark_rows(raw):
    return [row for row in table_rows(raw, {"landmark": 2}) if row.label.startswith("LANDMARK_")]


def check_landmark(values):
    x, y = map(literal, values)
    if not (0 <= x < 160 and 0 <= y < 104):
        raise ValueError("Landmark position must be inside the 160 × 104 town map.")


def connection_changes(root, maps, owner, direction, target, offset):
    path = map_script(root, owner)
    raw = path.read_bytes()
    current = next((row for row in table_rows(raw, {"connection": 4}) if row.values[0] == direction), None)
    if owner == target:
        raise ValueError("A map cannot connect to itself through this editor.")
    if target:
        validate_connection(maps, owner, target, direction, offset)
        validate_connection(maps, target, owner, OPPOSITE[direction], -offset)
    updated = set_connection(raw, direction, target, maps[target].constant if target else "", offset)
    changes = {path: (raw, updated)}
    if current and current.values[1] != target:
        old_target = current.values[1]
        old_path = map_script(root, old_target)
        old_raw = old_path.read_bytes()
        if any(row.values[:2] == (OPPOSITE[direction], owner) for row in table_rows(old_raw, {"connection": 4})):
            changes[old_path] = (old_raw, set_connection(old_raw, OPPOSITE[direction], "", "", 0))
    if target:
        target_path = map_script(root, target)
        target_raw = target_path.read_bytes()
        reciprocal = next((row for row in table_rows(target_raw, {"connection": 4})
                           if row.values[0] == OPPOSITE[direction]), None)
        if reciprocal and reciprocal.values[1] != owner:
            raise ValueError(f"{target} already connects {OPPOSITE[direction]} to {reciprocal.values[1]}.")
        changes[target_path] = (target_raw, set_connection(
            target_raw, OPPOSITE[direction], owner, maps[owner].constant, -offset))
    growth = {}
    for script, (before, after) in changes.items():
        size = 12 * (len(table_rows(after, {"connection": 4})) - len(table_rows(before, {"connection": 4})))
        if size:
            section = map_section(root, script.stem)
            growth[section] = growth.get(section, 0) + size
    return with_bank_growth(root, {p: change for p, change in changes.items() if change[0] != change[1]}, growth)


def separate_layout(root, maps, name):
    entry = maps[name]
    script = map_script(root, name)
    original = script.read_bytes()
    layout = root / "maps" / f"{name}.blk"
    if layout == entry.layout or layout.exists():
        layout = root / "maps" / f"{name}_Independent.blk"
    if layout.exists():
        raise ValueError(f"Destination already exists: {layout.name}")
    lines = original.decode().splitlines(keepends=True)
    label = name + "_Blocks"
    label_pattern = re.compile(r"^[ \t]*" + re.escape(label) + r"::?[ \t]*(.*)$")
    source_pattern = re.compile(r'^\s*INCBIN\s+"([^"]+\.blk)"\s*$')
    matched = [(i, m[1].strip()) for i, line in enumerate(lines)
               if (m := label_pattern.fullmatch(line.split(";", 1)[0].rstrip("\r\n")))]
    if len(matched) != 1:
        raise ValueError("Could not identify a single layout label in this map's source.")
    first, tail = matched[0]
    last = first
    if not tail:
        for last in range(first + 1, len(lines)):
            code = lines[last].split(";", 1)[0].strip()
            if source_pattern.fullmatch(code):
                tail = code
                break
            if code and not re.fullmatch(r"\w+::?", code):
                break
    m = source_pattern.fullmatch(tail)
    if not m or root / m[1] != entry.layout:
        raise ValueError("This map's layout reference could not be edited safely.")
    new_ref = f'{label}:: INCBIN "{layout.relative_to(root).as_posix()}"\n'
    previous = first - 1
    shared_label = previous >= 0 and re.fullmatch(r"\s*\w+::?\s*", lines[previous])
    other_label = any(re.fullmatch(r"\s*\w+::?\s*", line) for line in lines[first + 1:last])
    if shared_label or other_label:
        if last == first:
            lines[first] = '\t' + tail + "\n" + new_ref
        else:
            del lines[first]
            lines.insert(last, new_ref)
    else:
        lines[first:last+1] = [new_ref]
    data = entry.read()[:entry.width * entry.height]
    delta = len(data) if shared_label or other_label else len(data) - entry.layout.stat().st_size
    changes = {script: (original, "".join(lines).encode()), layout: (None, data)}
    return with_bank_growth(root, changes, {map_section(root, name): delta})


def sprite_set_rows(raw):
    lines = raw.decode().splitlines(keepends=True)
    groups, sets = {}, {}
    group_mode = False
    active = None
    for i, line in enumerate(lines):
        code, _, comment = line.partition(";")
        if code.strip().rstrip(":") == "MapGroupSpriteSets":
            group_mode = True
        if code.strip().rstrip(":") == "SpriteSets":
            group_mode = False
        match = re.fullmatch(r"\s*sprite set\s+(\$[\da-fA-F]+)\s*", comment)
        if match:
            active = literal(match[1])
            sets[active] = []
        item = re.fullmatch(r"\s*db\s+(\S+)\s*", code)
        if item and group_mode and comment.strip().startswith("MAPGROUP_"):
            groups[comment.strip()] = Row(i, "db", (item[1],), comment.strip())
        elif item and active is not None:
            sets[active].append(Row(i, "db", (item[1],), comment.strip()))
    if not groups or not sets or any(len(entries) != 10 for entries in sets.values()):
        raise ValueError("Expected ten sprite slots per Space World sprite set.")
    return groups, sets


def map_section(root, name):
    section = None
    include = f'INCLUDE "maps/{name}.asm"'
    for line in (root / "maps.asm").read_text().splitlines():
        code = line.split(";", 1)[0].strip()
        if match := re.match(r'SECTION\s+"([^"]+)"', code):
            section = match[1]
        if code == include and section:
            return section
    raise ValueError(f"Could not find the ROM section for {name}.")


def with_bank_growth(root, changes, section_growth):
    """Make room in the prototype's packed banks by shortening raw overdump tails."""
    positive = {section: size for section, size in section_growth.items() if size > 0}
    if not positive:
        return changes
    banks = Counter()
    bank = None
    seen = set()
    for line in (root / "layout.link").read_text().splitlines():
        code = line.split(";", 1)[0].strip()
        if match := re.fullmatch(r"ROMX\s+\$([0-9a-fA-F]+)", code):
            bank = match[1].lower().zfill(2)
        elif code.startswith(("ROM0", "WRAM", "SRAM", "HRAM", "VRAM", "OAM")):
            bank = None
        elif bank and (match := re.fullmatch(r'"([^"]+)"', code)) and match[1] in positive:
            banks[bank] += positive[match[1]]
            seen.add(match[1])
    if seen != positive.keys():
        raise ValueError("Could not locate a growing map section in layout.link.")

    path = root / "overdump/overdump.asm"
    old = path.read_bytes()
    updated = old.decode()
    for bank, growth in banks.items():
        section = re.compile(r'(?m)^SECTION "Bank ' + bank + r' Overdump", ROMX\s*\n(.*?)(?=^SECTION |\Z)', re.S)
        match = section.search(updated)
        if not match:
            raise ValueError(f"ROM bank ${bank} has no recognised overdump to make room for this edit.")
        blob = re.compile(
            r'(?mi)^([ \t]*INCBIN "(overdump/(?:debug/)?bank' + bank
            + r'_(?:gold|silver)\.2bpp)")([ \t]*,[ \t]*(\d+))?(?:[ \t]*,[ \t]*(\d+))?([ \t]*(?:;[^\r\n]*)?)$'
        )

        def shorten(line):
            offset = int(line[4] or "0")
            if line[5]:
                length = int(line[5])
            else:
                png = (root / line[2]).with_suffix(".png")
                with Image.open(png) as image:
                    width, height = image.size
                length = width * height // 4 - offset
            if length <= growth:
                raise ValueError(f"ROM bank ${bank} has fewer than {growth} bytes of raw overdump space.")
            return f"{line[1]}, {offset}, {length - growth}{line[6]}"

        body, count = blob.subn(shorten, match[1])
        if count != 4:
            raise ValueError(f"Could not identify all four raw overdumps for ROM bank ${bank}.")
        updated = updated[:match.start(1)] + body + updated[match.end(1):]
    return {**changes, path: (old, updated.encode())}


def event_growth(before, after):
    sizes = {"warp_event": 7, "bg_event": 4, "object_event": 13}
    return sum(sizes[row.command] for row in event_rows(after)) - sum(
        sizes[row.command] for row in event_rows(before))


def map_group_rows(maps_src, constants_src, name, constant):
    map_table = maps_src.decode().splitlines(keepends=True)
    dimension_table = constants_src.decode().splitlines(keepends=True)
    listing = [row for row in table_rows(maps_src, {"map": 4}) if row.values[0] == name]
    dimension = [row for row in table_rows(constants_src, {"map_const": 3}) if row.values[0] == constant]
    if len(listing) != 1 or len(dimension) != 1:
        raise ValueError("Could not identify a single map-group entry.")
    map_line, const_line = listing[0].line, dimension[0].line
    map_end = next((i for i in range(map_line + 1, len(map_table))
                    if re.match(r"^MapGroup_\w+:", map_table[i])), len(map_table))
    const_end = next((i for i in range(const_line + 1, len(dimension_table))
                      if dimension_table[i].split(";", 1)[0].strip() == "endgroup"), None)
    if const_end is None:
        raise ValueError("Could not identify the end of the map constant group.")
    map_end = max(row.line for row in table_rows(maps_src, {"map": 4}) if map_line <= row.line < map_end) + 1
    return map_table, dimension_table, listing[0], dimension[0], map_end, const_end


def include_row(raw, name):
    lines = raw.decode().splitlines(keepends=True)
    target = f'INCLUDE "maps/{name}.asm"'
    matches = [i for i, line in enumerate(lines) if line.split(";", 1)[0].strip() == target]
    if len(matches) != 1:
        raise ValueError("Could not identify a single map include.")
    return lines, matches[0]


def create_map(root, maps, base, name, constant, width, height, fill, copy_layout=False):
    if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", name) or not SYMBOL.fullmatch(constant) or not constant[0].isalpha():
        raise ValueError("Use an alphanumeric map name and an uppercase map constant.")
    entry = maps[base]
    map_path = root / "data/maps/maps.asm"
    dim_path = root / "constants/map_constants.asm"
    includes_path = root / "maps.asm"
    map_src, dim_src, includes_src = (path.read_bytes() for path in (map_path, dim_path, includes_path))
    if re.search(rb"\b" + constant.encode() + rb"\b", dim_src) or name in maps:
        raise ValueError("That map name or constant already exists.")
    files = (map_script(root, name), root / "maps" / f"{name}.blk")
    if any(path.exists() for path in files):
        raise ValueError("A source file already exists for that map name.")
    if copy_layout:
        width, height = entry.width, entry.height
        data = entry.read()[:width * height]
    else:
        if not 0 <= fill < len(entry.tileset.blocks()) // 16:
            raise ValueError("Fill metatile must exist in the selected map’s tileset.")
        cap = re.search(rb"(?m)^wOverworldMapBlocks::\s+ds\s+(\d+)\b", (root / "ram/wram.asm").read_bytes())
        if not cap:
            raise ValueError("Could not determine the overworld buffer size.")
        data, _, _ = resize_blocks(bytes([fill]), 1, 1, 0, width - 1, 0, height - 1, fill, capacity=int(cap[1]))
    map_lines, dim_lines, row, dim_row, map_end, dim_end = map_group_rows(map_src, dim_src, base, entry.constant)
    group_start = max(i for i, line in enumerate(dim_lines[:dim_row.line])
                      if line.lstrip().startswith("newgroup "))
    if sum(line.lstrip().startswith("map_const ") for line in dim_lines[group_start:dim_end]) >= 255:
        raise ValueError("This map group has no remaining byte-sized map IDs.")
    map_lines.insert(map_end, "\tmap " + ", ".join((name, *row.values[1:])) + "\n")
    dim_lines.insert(dim_end, f"\tmap_const {constant}, {width}, {height}\n")
    inc_lines, include = include_row(includes_src, base)
    inc_lines.insert(include+1, f'INCLUDE "maps/{name}.asm"\n')
    # Main header: 9 bytes. Event header and counts: 5. Dummy script and text pointers: 27.
    script = (
        f"\tmap_attributes {name}, {constant}\n\n"
        f"{name}_MapEvents::\n\tdw $4000\n\tdef_warp_events\n\tdef_bg_events\n\tdef_object_events\n\n"
        f'{name}_Blocks::\nINCBIN "maps/{name}.blk"\n\n\tmap_dummy_text_pointers\n'
    )
    changes = {map_path: (map_src, "".join(map_lines).encode()),
               dim_path: (dim_src, "".join(dim_lines).encode()),
               includes_path: (includes_src, "".join(inc_lines).encode()),
               files[0]: (None, script.encode()), files[1]: (None, data)}
    return with_bank_growth(root, changes, {"Maps": 8, map_section(root, base): 41 + len(data)})


def delete_map(root, maps, name):
    entry = maps[name]
    map_path = root / "data/maps/maps.asm"
    dim_path = root / "constants/map_constants.asm"
    includes_path = root / "maps.asm"
    script_path = map_script(root, name)
    map_src, dim_src, includes_src, script = (
        path.read_bytes() for path in (map_path, dim_path, includes_path, script_path))
    map_lines, dim_lines, map_row, dim_row, map_end, dim_end = map_group_rows(map_src, dim_src, name, entry.constant)
    if map_row.line != map_end - 1 or any(row.lstrip().startswith("map_const ")
                                         for row in dim_lines[dim_row.line + 1:dim_end]):
        raise ValueError("Only the last map in a group can be removed without changing existing map IDs.")
    allowed = {map_path, dim_path, includes_path, script_path}
    constant = re.escape(entry.constant)
    named = re.escape(name)
    pattern = re.compile(r"(?<![\w])(?:(?:MAP_|GROUP_)?" + constant + r"(?:_WIDTH|_HEIGHT)?|" +
                         named + r"(?:_[A-Za-z0-9_]+)?)(?![\w])")
    for path in root.rglob("*.asm"):
        if path in allowed or any(part.startswith(".") for part in path.relative_to(root).parts):
            continue
        for line in path.read_text().splitlines():
            if pattern.search(line.split(";", 1)[0]):
                raise ValueError(f"{name} is still referenced by {path.relative_to(root)}.")
    # Only remove source explicitly created for this map, and retain shared layouts.
    inc_lines, include = include_row(includes_src, name)
    del inc_lines[include]
    del map_lines[map_row.line]
    del dim_lines[dim_row.line]
    changes = {map_path: (map_src, "".join(map_lines).encode()),
               dim_path: (dim_src, "".join(dim_lines).encode()),
               includes_path: (includes_src, "".join(inc_lines).encode()),
               script_path: (script, None)}
    if entry.layout == root / "maps" / f"{name}.blk" and not any(
        other != name and item.layout == entry.layout for other, item in maps.items()
    ):
        changes[entry.layout] = (entry.read(), None)
    return changes


def sprite_sources(root):
    constants = root / "constants/sprite_constants.asm"
    pointers = root / "data/sprites/sprites.asm"
    graphics = root / "gfx/sprites.asm"
    return constants, pointers, graphics


def new_sprite(root, name, walking, pixels):
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        raise ValueError("Use lowercase letters, numbers and underscores for the sprite name.")
    symbol = "SPRITE_" + name.upper()
    label = "Studio" + "".join(part.capitalize() for part in name.split("_")) + "SpriteGFX"
    constants, pointers, graphics = sprite_sources(root)
    paths = constants.read_bytes(), pointers.read_bytes(), graphics.read_bytes()
    c, p, g = (raw.decode() for raw in paths)
    png = root / "gfx/sprites" / (name + ".png")
    if png.exists() or re.search(r"\b" + symbol + r"\b", c) or re.search(r"\b" + label + r"\b", g):
        raise ValueError("A sprite with that name already exists.")
    sprite_constants = re.findall(r"(?m)^\s*const\s+(SPRITE_\w+)", c)
    table_rows = table_rows(paths[1], {"overworld_sprite": 2})
    if len(sprite_constants) != len(table_rows) + 1 or len(sprite_constants) >= 256:
        raise ValueError("The prototype sprite IDs have no available append slot.")
    if not g.rstrip().splitlines()[-1].startswith("BoulderSpriteGFX::") and not re.search(
        r'(?m)^Studio\w+SpriteGFX:: INCBIN "gfx/sprites/\w+\.2bpp"\s*\Z', g
    ):
        raise ValueError("The last prototype sprite graphics section could not be identified.")
    c, count = re.subn(r"(?m)^(DEF NUM_OVERWORLD_SPRITES EQU const_value - 1)$",
                       f"\tconst {symbol}\n" + r"\1", c)
    if count != 1:
        raise ValueError("Could not identify the end of the prototype sprite constants.")
    p = p.rstrip() + f"\n\toverworld_sprite {label}, 12\n"
    g = g.rstrip() + f'\n{label}:: INCBIN "gfx/sprites/{name}.2bpp"\n'
    # The prototype identifies static sprites through a fixed ROM0 list.
    # Repeating both tile columns vertically supplies all six identical poses.
    if not walking:
        pixels = pixels * 6
    changes = dict(zip((constants, pointers, graphics),
                       ((old, new.encode()) for old, new in zip(paths, (c, p, g)))))
    changes[png] = (None, sprite_png(16, 96, pixels))
    return png, symbol, with_bank_growth(root, changes, {"Overworld Scenes": 4, "Sprites 2": 384})


def delete_sprite(root, png):
    constants, pointers, graphics = sprite_sources(root)
    paths = constants.read_bytes(), pointers.read_bytes(), graphics.read_bytes()
    c, p, g = (raw.decode() for raw in paths)
    graphic = re.search(r'(?m)^(Studio\w+SpriteGFX):: INCBIN "gfx/sprites/([^"/]+)\.2bpp"\s*\Z', g)
    if not graphic or png != root / "gfx/sprites" / (graphic[2] + ".png"):
        raise ValueError("Remove added sprites from the end of the prototype sprite table to keep existing IDs stable.")
    label = graphic[1]
    symbol = "SPRITE_" + graphic[2].upper()
    const = re.search(r"(?m)^\tconst " + symbol + r"\n(?=DEF NUM_OVERWORLD_SPRITES)", c)
    pointer = re.search(r"(?m)^\toverworld_sprite " + label + r", 12\s*\Z", p)
    if not const or not pointer:
        raise ValueError("This sprite's ID or pointer could not be matched.")
    ref = re.compile(r"\b(?:" + symbol + "|" + label + r")\b")
    for path in root.rglob("*.asm"):
        if path in (constants, pointers, graphics) or any(part.startswith(".") for part in path.relative_to(root).parts):
            continue
        if any(ref.search(line.split(";", 1)[0]) for line in path.read_text().splitlines()):
            raise ValueError(f"This sprite is still referenced in {path.relative_to(root)}.")
    return symbol, {constants: (paths[0], (c[:const.start()] + c[const.end():]).encode()),
                    pointers: (paths[1], p[:pointer.start()].encode()),
                    graphics: (paths[2], g[:graphic.start()].encode()),
                    png: (png.read_bytes(), None)}


def map_properties(root, maps, name, values, tilesets):
    path = root / "data/maps/maps.asm"
    old = path.read_bytes()
    table = table_rows(old, {"map": 4})
    row = next(row for row in table if row.values[0] == name)
    tileset, environment, landmark = values
    known_landmarks = set(re.findall(r"(?m)^\s*const\s+(LANDMARK_\w+)\b",
                                    (root / "constants/landmark_constants.asm").read_text()))
    if tileset not in tilesets or environment not in {item.values[2] for item in table} or landmark not in known_landmarks:
        raise ValueError("Choose a tileset, environment and landmark defined by this project.")
    target = tilesets[tileset]
    exterior = environment in ("TOWN", "ROUTE") or tileset == "TILESET_FOREST"
    available = len(target.tiles(exterior))
    entry = maps[name]
    data = entry.read()[:entry.width * entry.height]
    blocks = target.blocks()
    if any(block >= len(blocks) // 16 for block in data):
        raise ValueError("The map uses metatile IDs beyond this tileset.")
    if any(tile >= available for block in set(data) for tile in blocks[block * 16:(block + 1) * 16]):
        raise ValueError("The selected tileset cannot display one or more map tiles in that environment.")
    return {path: (old, replace_row(old, row, (name, *values)))}


# Unused map graphics.

def plan_cleanup(root, tileset, keep_blocks=(), keep_tiles=()):
    maps = map_catalog(root).values()
    matched = [entry for entry in maps if entry.tileset.metatiles == tileset.metatiles]
    if not matched:
        raise ValueError("No map layouts reference this tileset.")
    blocks = tileset.blocks()
    used = set()
    for entry in matched:
        # Shared layouts can be longer than one consumer's visible dimensions.
        used.update(entry.read())
    if any(index * 16 >= len(blocks) for index in used):
        raise ValueError("A map uses a block ID beyond this metatile table.")
    active = {entry.layout for entry in maps}
    for folder in ("maps", "overdump/maps"):
        for layout in (root / folder).rglob("*.blk"):
            if layout not in active:
                used.update(layout.read_bytes())
    # The engine uses these block constants for Cut even without map references.
    used.update(int(match[1], 16) for line in (root / "constants/map_data_constants.asm").read_text().splitlines()
                if (match := re.search(r"\bconst\s+BLOCK_\w+\s*;\s*\$([0-9a-fA-F]+)", line)))
    used.update(keep_blocks)
    used.add(0)
    changed = bytearray(blocks)
    cleared = []
    for block in range(len(blocks) // 16):
        start = block * 16
        if block not in used and any(changed[start:start+16]):
            changed[start:start+16] = bytes(16)
            cleared.append(block)
    changes = {tileset.metatiles: (blocks, bytes(changed))} if cleared else {}

    # Exterior IDs start at 20 in VRAM. The lower 32 IDs come from common.png.
    # Keep the common sheet intact and protect every set sharing the private PNG.
    protected = set(keep_tiles) | {0}
    animation_paths = (root / "data/tileset_anims.asm", root / "engine/tilesets/tileset_anims.asm")
    engine_ids = {int(match[1],16) for path in animation_paths for line in asm_lines(path)
                  for match in re.finditer(r"\bvTileset\s+tile\s+\$([0-9a-fA-F]+)", line)}
    for candidate in tileset_catalog(root).values():
        if candidate.graphics != tileset.graphics:
            continue
        consumers = [entry for entry in maps if entry.tileset.metatiles == candidate.metatiles]
        if not consumers:
            raise ValueError("A tileset sharing this graphics sheet has no recognised map consumers.")
        tile_ids = set(changed if candidate.metatiles == tileset.metatiles else candidate.blocks()) | engine_ids
        for exterior in {entry.exterior for entry in consumers}:
            start = 32 if exterior else 0
            protected.update(i - start for i in tile_ids if start <= i < 96)
    raw = tileset.graphics.read_bytes()
    expected = 64 if ".common" in tileset.graphics.stem else 96
    if len(source_tiles(tileset.graphics)) != expected:
        raise ValueError("Unexpected number of tiles in this Space World graphics sheet.")
    marked, _, updated = mark_unused_tiles(raw, protected)
    if marked:
        changes[tileset.graphics] = (raw, updated)
    return changes, tuple(cleared), marked


# Editor dialogs.

def form(parent, title, fields, apply, *, new_window=None):
    window = new_window or tk.Toplevel(parent)
    window.title(title)
    window.transient(parent)
    body = ttk.Frame(window, padding=12)
    body.pack(fill="both", expand=True)
    body.columnconfigure(1, weight=1)
    variables = []
    for index, (label, value, choices) in enumerate(fields):
        var = tk.StringVar(window, value=value)
        variables.append(var)
        ttk.Label(body, text=label).grid(row=index, column=0, sticky="w", padx=(0, 12), pady=2)
        field = (ttk.Combobox(body, textvariable=var, values=choices, width=34)
                 if choices else ttk.Entry(body, textvariable=var, width=36))
        field.grid(row=index, column=1, sticky="ew", pady=2)

    def save():
        try:
            apply([var.get().strip() for var in variables])
        except (OSError, ValueError, KeyError, StopIteration) as exc:
            messagebox.showerror(title, str(exc), parent=window)
            return
        window.destroy()

    ttk.Button(body, text="Save", command=save).grid(row=len(fields), column=1, sticky="e", pady=(10, 0))
    ttk.Button(body, text="Cancel", command=window.destroy).grid(row=len(fields), column=0, sticky="w", pady=(10, 0))
    modal_grab(window)
    return window


def show_resize(editor):
    entry = editor.maps[editor.loaded]
    if editor.shared:
        raise ValueError("This map shares its layout. Give it a separate layout before resizing.")
    title = f"Resize {editor.loaded}"
    fields = [(edge, "0", ()) for edge in ("West", "East", "North", "South")]
    fields += [("Fill metatile (hex)", f"{editor.brush:02X}", ())]

    def apply(values):
        fill = int(values[4], 16)
        if not 0 <= fill < editor.available:
            raise ValueError("Choose a metatile from this map’s tileset.")
        changes = resize_map(editor.root, editor.maps, editor.loaded, *map(literal, values[:4]), fill)
        write_resize(changes)
        editor.maps = editor.catalog = map_catalog(editor.root)
        editor.load()

    win = form(editor.w, title, fields, apply)
    ttk.Label(win, text=f"Current size {entry.width} × {entry.height}. Enter positive values to add blocks and negative values to crop.",
              padding=10, wraplength=390).pack()


def show_connections(editor):
    root, name = editor.root, editor.loaded
    window = tk.Toplevel(editor.w)
    window.title(f"Connections | {name}")
    window.transient(editor.w)
    body = ttk.Frame(window, padding=12)
    body.pack(fill="both", expand=True)
    targets = sorted(editor.maps)

    def redraw():
        for widget in body.winfo_children():
            widget.destroy()
        raw = map_script(root, name).read_bytes()
        current = {row.values[0]: row.values for row in table_rows(raw, {"connection": 4})}
        for i, direction in enumerate(DIRECTIONS):
            fields = current.get(direction, (direction, "", "", "0"))
            target, offset = fields[1], fields[3]
            ttk.Label(body, text=direction.title()).grid(row=i, column=0, sticky="w", padx=8, pady=3)
            ttk.Label(body, text=f"{target} ({offset})" if target else "—").grid(row=i, column=1, sticky="w")
            ttk.Button(body, text="Edit…", command=lambda d=direction,t=target,o=offset: edit(d,t,o)).grid(row=i, column=2, padx=8)
            if target:
                ttk.Button(body, text="Remove", command=lambda d=direction: remove(d)).grid(row=i, column=3)
        ttk.Button(body, text="Close", command=window.destroy).grid(row=4, column=3, pady=(8, 0))

    def edit(direction, target, offset):
        def apply(values):
            write_resize(connection_changes(root, editor.maps, name, direction, values[0], literal(values[1])))
            redraw()
        form(window, f"{direction.title()} connection",
             [("Destination map", target, targets), ("Relative offset (blocks)", offset, ())], apply)

    def remove(direction):
        try:
            write_resize(connection_changes(root, editor.maps, name, direction, "", 0))
            redraw()
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror("Remove connection", str(exc), parent=window)

    redraw()


def show_events(editor, focus=None, position=None):
    root, name = editor.root, editor.loaded
    path = map_script(root, name)
    limits = event_limits(root)
    window = tk.Toplevel(editor.w)
    window.title(f"Map events | {name}")
    window.transient(editor.w)
    window.geometry("790x460")
    items = ttk.Treeview(window, columns=("type", "x", "y", "properties"), show="headings", selectmode="browse")
    for column, label, width in (("type", "Type", 100), ("x", "X", 48), ("y", "Y", 48), ("properties", "Properties", 540)):
        items.heading(column, text=label)
        items.column(column, width=width)
    items.pack(fill="both", expand=True, padx=10, pady=8)
    buttons = ttk.Frame(window, padding=8)
    buttons.pack(fill="x")
    raw = b""
    entries = []

    def refresh():
        nonlocal raw, entries
        raw = path.read_bytes()
        entries = event_rows(raw)
        items.delete(*items.get_children())
        for i, row in enumerate(entries):
            items.insert("", "end", iid=str(i), values=(row.command.removesuffix("_event"),
                                                        *row.values[:2], ", ".join(row.values[2:])))
        editor.load_annotations()
        editor.draw_annotations()

    def edit(kind=None):
        selected = items.selection()
        row = entries[int(selected[0])] if selected and kind is None else None
        if row is None and kind is None:
            return
        if row:
            kind = row.command
            values = row.values
        elif kind == "warp_event":
            values = ("0", "0", editor.maps[name].constant, "1", "0")
        elif kind == "bg_event":
            values = ("0", "0", "1")
        else:
            values = ("0", "0", "SPRITE_YOUNGSTER", "SPRITEMOVEFN_TURN_DOWN",
                      "0", "0", "-1", "-1", "0", "0", "0", "0", "0", "0")
        if row is None and position is not None:
            values = (*map(str, position), *values[2:])
        choices = {}
        if kind == "warp_event":
            choices[2] = sorted(item.constant for item in editor.maps.values())
        elif kind == "object_event":
            constants = (root / "constants/sprite_constants.asm").read_text()
            movement = (root / "constants/map_object_constants.asm").read_text()
            choices[2] = sorted(set(re.findall(r"\bSPRITE_[A-Z0-9_]+\b", constants)))
            choices[3] = sorted(set(re.findall(r"\bSPRITEMOVEFN_[A-Z0-9_]+\b", movement)))
        fields = [(label, value, choices.get(i, ()))
                  for i, (label, value) in enumerate(zip(EVENT_FIELDS[kind], values))]
        original = raw

        def apply(new):
            validate_event(new, kind, editor.maps[name], root, editor.maps, original, row.values if row else None)
            updated = replace_row(original, row, new) if row else append_event(original, kind, new, limits[kind])
            changes = with_bank_growth(root, {path: (original, updated)},
                                           {map_section(root, name): event_growth(original, updated)})
            write_resize(changes)
            refresh()

        form(window, kind.replace("_", " ").title(), fields, apply)

    def remove():
        selected = items.selection()
        if not selected:
            return
        row = entries[int(selected[0])]
        if not messagebox.askyesno("Remove event", f"Remove this {row.command}?", parent=window):
            return
        try:
            updated = remove_event(root, editor.maps, name, raw, row)
            write_resize({path: (raw, updated)})
            refresh()
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror("Remove event", str(exc), parent=window)

    refresh()
    if focus is not None and focus < len(entries):
        items.selection_set(str(focus))
        items.see(str(focus))
    items.bind("<Double-1>", lambda _: edit())
    for title, action in (("Edit…", edit), ("Add warp…", lambda: edit("warp_event")),
                          ("Add sign…", lambda: edit("bg_event")), ("Add object…", lambda: edit("object_event")),
                          ("Remove", remove), ("Close", window.destroy)):
        ttk.Button(buttons, text=title, command=action).pack(side="left", padx=3)


def show_collision(editor):
    tileset = editor.tilesets[editor.loaded]
    path = collision_path(tileset)
    raw = path.read_bytes()
    rows = table_rows(raw, {"tilecoll": 4})
    index = int(editor.block.get(), 16)
    if index >= len(rows):
        raise ValueError("This metatile has no collision table entry.")
    row = rows[index]
    options = collision_choices(editor.root)

    def apply(values):
        for value in values:
            parts = [part.strip() for part in value.split("|")]
            if parts[0] not in options or parts[1:] not in ([], ["COLLFLAG_ENCOUNTER"]):
                raise ValueError("Choose a collision constant, optionally with COLLFLAG_ENCOUNTER.")
        write_resize({path: (raw, replace_row(raw, row, values))})
        editor.update_status()

    form(editor.w, f"Collision | {tileset.name} {index:02X}",
         list(zip(("Top left", "Top right", "Bottom left", "Bottom right"),
                  row.values, [options] * 4)), apply)


def show_locations(editor, spawn=False):
    window = tk.Toplevel(editor.w)
    title = "Fly and debug spawn points" if spawn else "Town-map landmark positions"
    window.title(title)
    window.transient(editor.w)
    body = ttk.Frame(window, padding=10)
    body.pack(fill="both", expand=True)
    book = ttk.Treeview(body, columns=("name", "x", "y"), show="headings", selectmode="browse", height=14)
    for column, heading, width in (("name", "Location", 240), ("x", "X", 60), ("y", "Y", 60)):
        book.heading(column, text=heading)
        book.column(column, width=width)
    scroll = ttk.Scrollbar(body, command=book.yview)
    book.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    book.pack(fill="both", expand=True)
    path = editor.root / "data/maps" / ("spawn_points.asm" if spawn else "landmarks.asm")
    raw = b""
    entries = []
    maps = {entry.constant: entry for entry in map_catalog(editor.root).values()} if spawn else {}

    def refresh():
        nonlocal raw, entries
        raw = path.read_bytes()
        entries = ([row for row in table_rows(raw, {"spawn": 3}) if row.values[0] in maps] if spawn
                   else [row for row in landmark_rows(raw) if row.label != "LANDMARK_NONE"])
        book.delete(*book.get_children())
        for index, row in enumerate(entries):
            name = row.values[0] if spawn else row.label.removeprefix("LANDMARK_")
            book.insert("", "end", iid=str(index), values=(name, *row.values[-2:]))

    def edit():
        selected = book.selection()
        if not selected:
            return
        row = entries[int(selected[0])]
        original = raw

        def apply(coords):
            if spawn:
                x, y = map(literal, coords)
                entry = maps[row.values[0]]
                if not (0 <= x < entry.width * 2 and 0 <= y < entry.height * 2):
                    raise ValueError("The spawn coordinates must be inside the destination map.")
                coords = [row.values[0], *coords]
            else:
                check_landmark(coords)
            write_resize({path: (original, replace_row(original, row, coords))})
            refresh()
            if not spawn:
                editor.draw_landmarks()

        form(window, row.values[0] if spawn else row.label,
             [("X", row.values[-2], ()), ("Y", row.values[-1], ())], apply)

    refresh()
    book.bind("<Double-1>", lambda _: edit())
    ttk.Button(window, text="Edit coordinates…", command=edit).pack(side="left", padx=10, pady=6)
    ttk.Button(window, text="Close", command=window.destroy).pack(side="right", padx=10, pady=6)


def show_independent_layout(editor):
    entry = editor.maps[editor.loaded]
    if not editor.shared and len(entry.read()) == entry.width * entry.height:
        messagebox.showinfo("Map layout", "This map already has an independent layout.", parent=editor.w)
        return
    if messagebox.askyesno("Independent layout", "Give this map its own copy of the layout?", parent=editor.w):
        write_resize(separate_layout(editor.root, editor.maps, editor.loaded))
        editor.maps = editor.catalog = map_catalog(editor.root)
        editor.load()


def show_sprite_sets(parent, root):
    path = root / "data/maps/sprite_sets.asm"
    window = tk.Toplevel(parent)
    window.title("Space World ’97 | Outdoor Sprite Sets")
    window.transient(parent)
    toolbar = ttk.Frame(window, padding=12)
    toolbar.pack(fill="x")
    raw = path.read_bytes()
    groups, sets = sprite_set_rows(raw)
    group = tk.StringVar(window, value=next(iter(groups)))
    selected = tk.StringVar(window)
    group_select = ttk.Combobox(toolbar, textvariable=group, values=list(groups), state="readonly", width=26)
    group_select.pack(side="left")
    choices = tuple(f"${i:02X}" for i in sets)
    set_select = ttk.Combobox(toolbar, textvariable=selected, values=choices, state="readonly", width=7)
    set_select.pack(side="left", padx=8)
    sprite_options = sorted(set(re.findall(r"\bSPRITE_[A-Z0-9_]+\b", (root / "constants/sprite_constants.asm").read_text())))
    slots = [tk.StringVar(window) for _ in range(10)]
    table = ttk.Frame(window, padding=(12, 0, 12, 8))
    table.pack(fill="both", expand=True)
    for i, slot in enumerate(slots):
        ttk.Label(table, text=f"{i+1:02d}").grid(row=i, column=0, padx=6)
        ttk.Combobox(table, textvariable=slot, values=sprite_options, width=34).grid(row=i, column=1, sticky="ew")

    def refresh_slots(*_):
        for widget, row in zip(slots, sets[literal(selected.get())]):
            widget.set(row.values[0])

    def select_group(*_):
        selected.set(f"${literal(groups[group.get()].values[0]):02X}")
        refresh_slots()

    def save():
        nonlocal raw, groups, sets
        try:
            names = [slot.get() for slot in slots]
            if any(name not in sprite_options for name in names):
                raise ValueError("Choose a sprite constant for every slot.")
            set_id = literal(selected.get())
            updated = replace_row(raw, groups[group.get()], (selected.get(),))
            originals = sets[set_id]
            for row, value in zip(originals, names):
                updated = replace_row(updated, row, (value,))
            if updated != raw:
                write_resize({path: (raw, updated)})
                raw = updated
                groups, sets = sprite_set_rows(raw)
            status.set("Saved. Every map group using this set shares its sprite slots.")
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror("Sprite sets", str(exc), parent=window)

    status = tk.StringVar(window, value="Sprite slots are shared by every map group assigned to the set.")
    ttk.Label(window, textvariable=status, padding=8, wraplength=420).pack(fill="x")
    ttk.Button(toolbar, text="Save", command=save).pack(side="left", padx=4)
    ttk.Button(toolbar, text="Close", command=window.destroy).pack(side="left")
    group_select.bind("<<ComboboxSelected>>", select_group)
    set_select.bind("<<ComboboxSelected>>", refresh_slots)
    select_group()


def show_new_map(editor, duplicate=False):
    entry = editor.maps[editor.loaded]
    fields = [("Map name", "", ()), ("Map constant", "", ())]
    if not duplicate:
        fields += [("Width (blocks)", str(entry.width), ()),
                   ("Height (blocks)", str(entry.height), ()),
                   ("Fill metatile (hex)", f"{editor.brush:02X}", ())]

    def apply(values):
        name, constant = values[:2]
        if duplicate:
            width, height, fill = entry.width, entry.height, editor.brush
        else:
            width, height, fill = literal(values[2]), literal(values[3]), int(values[4], 16)
        write_resize(create_map(editor.root, editor.maps, editor.loaded, name, constant,
                                   width, height, fill, copy_layout=duplicate))
        editor.maps = editor.catalog = map_catalog(editor.root)
        editor.map_picker.configure(values=sorted(editor.maps))
        editor.selection.set(name)
        editor.load()

    title = "Duplicate map layout" if duplicate else "New map"
    win = form(editor.w, title, fields, apply)
    ttk.Label(win, text="Appends the map to the selected map’s group. The new map starts with empty event tables.",
              padding=10, wraplength=390).pack()


def show_copy_map(editor):
    show_new_map(editor, duplicate=True)


def show_delete_map(editor):
    name = editor.loaded
    if not messagebox.askyesno("Remove map", f"Remove {name} from the project? Source backups will be created.",
                               parent=editor.w):
        return
    write_resize(delete_map(editor.root, editor.maps, name))
    editor.maps = editor.catalog = map_catalog(editor.root)
    editor.map_picker.configure(values=sorted(editor.maps))
    editor.selection.set(next(iter(editor.maps)))
    editor.load()


def show_unused_assets(editor):
    from ..unused_assets_dialog import format_ids, parse_keep_ids

    window = tk.Toplevel(editor.w)
    window.title(f"Unused assets | {editor.loaded}")
    window.transient(editor.w)
    body = ttk.Frame(window, padding=12)
    body.pack(fill="both", expand=True)
    keep_blocks, keep_tiles = tk.StringVar(window), tk.StringVar(window)
    for i, (label, var) in enumerate((("Keep metatiles (hex)", keep_blocks),
                                     ("Keep PNG tiles (hex)", keep_tiles))):
        ttk.Label(body, text=label).grid(row=i, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(body, textvariable=var, width=45).grid(row=i, column=1, columnspan=2, sticky="ew")
    report = tk.StringVar(window)
    ttk.Label(body, textvariable=report, wraplength=540, justify="left").grid(row=2, column=0, columnspan=3, pady=8)
    previous = None

    def invalidate(*_):
        nonlocal previous
        previous = None
        apply_button.configure(state="disabled")

    def make_plan():
        return plan_cleanup(editor.root, editor.tilesets[editor.loaded],
                            parse_keep_ids(keep_blocks.get()), parse_keep_ids(keep_tiles.get()))

    def preview():
        nonlocal previous
        invalidate()
        try:
            previous = make_plan()
        except (OSError, ValueError) as exc:
            report.set(str(exc))
            return
        changes, blocks, tiles = previous
        report.set(f"Metatiles to clear: {format_ids(blocks)}\nPNG tiles to mark: {format_ids(tiles)}"
                   "\nTile IDs here are positions in the source PNG. Common exterior tiles are kept.")
        if changes:
            apply_button.configure(state="normal")

    def apply():
        try:
            if not previous or make_plan() != previous:
                raise ValueError("Source changed. Preview cleanup again.")
            if not messagebox.askyesno("Unused assets", "Apply cleanup and create source backups?", parent=window):
                return
            write_resize(previous[0])
            editor.load()
            window.destroy()
        except (OSError, ValueError) as exc:
            report.set(str(exc))

    ttk.Button(body, text="Preview cleanup", command=preview).grid(row=3, column=0, sticky="w")
    apply_button = ttk.Button(body, text="Apply cleanup", command=apply, state="disabled")
    apply_button.grid(row=3, column=1)
    ttk.Button(body, text="Close", command=window.destroy).grid(row=3, column=2, sticky="e")
    keep_blocks.trace_add("write", invalidate)
    keep_tiles.trace_add("write", invalidate)
    preview()


def show_landmark_names(editor):
    path = editor.root / "data/maps/landmark_names.asm"
    raw = path.read_bytes()
    text = raw.decode()
    name_pattern = re.compile(r'(?m)^([ \t]*db[ \t]+")([^"\n]+)@("[ \t]*;[ \t]*)(\w+)')
    entries = list(name_pattern.finditer(text))
    labels = [match[4] for match in entries]
    if not entries or len(set(labels)) != len(labels):
        raise ValueError("Could not read the prototype’s location-name table.")
    charmap = (editor.root / "constants/charmap.asm").read_text()
    chars = sorted(set(re.findall(r'(?m)^\s*charmap\s+"([^"\n]+)"\s*,', charmap)), key=len, reverse=True)
    tokens = re.compile("|".join(map(re.escape, chars)))

    def length(value):
        if any(c in value for c in ('"', '@', '\\', '\n')) or not value:
            raise ValueError("Enter a nonempty name without quotes, @, or escapes.")
        n = offset = 0
        while offset < len(value):
            match = tokens.match(value, offset)
            if not match:
                raise ValueError(f"Character not in the prototype's charmap: {value[offset]!r}.")
            offset = match.end()
            n += 1
        return n

    selector = tk.Toplevel(editor.w)
    selector.title("Location names")
    selector.transient(editor.w)
    body = ttk.Frame(selector, padding=12)
    body.pack(fill="both", expand=True)
    select = ttk.Combobox(body, values=labels, state="readonly", width=35)
    select.pack(side="left", padx=4)
    select.current(0)

    def edit():
        current = path.read_bytes()
        value = current.decode()
        row = next(m for m in name_pattern.finditer(value) if m[4] == select.get())

        def apply(values):
            replacement = values[0]
            delta = length(replacement) - length(row[2])
            updated = value[:row.start(2)] + replacement + value[row.end(2):]
            changes = with_bank_growth(editor.root, {path: (current, updated.encode())}, {"Debug": delta})
            write_resize(changes)

        form(selector, row[4], [("Location name", row[2], ())], apply)

    ttk.Button(body, text="Edit…", command=edit).pack(side="left")
    ttk.Button(body, text="Close", command=selector.destroy).pack(side="left", padx=4)


def show_map_properties(editor):
    path = editor.root / "data/maps/maps.asm"
    table = table_rows(path.read_bytes(), {"map": 4})
    row = next(row for row in table if row.values[0] == editor.loaded)
    tilesets = tileset_catalog(editor.root)
    landmarks = sorted(set(re.findall(r"(?m)^\s*const\s+(LANDMARK_\w+)\b",
                                     (editor.root / "constants/landmark_constants.asm").read_text())))
    environments = sorted({r.values[2] for r in table})

    def apply(values):
        write_resize(map_properties(editor.root, editor.maps, editor.loaded, values, tilesets))
        editor.maps = editor.catalog = map_catalog(editor.root)
        editor.load()

    form(editor.w, f"Map properties | {editor.loaded}",
         list(zip(("Tileset", "Environment", "Landmark"), row.values[1:],
                  (tuple(tilesets), environments, landmarks))), apply)


def show_validate_map(editor):
    name, root = editor.loaded, editor.root
    entry = editor.maps[name]
    raw = entry.read()
    blocks = entry.tileset.blocks()
    tiles = entry.tileset.tiles(entry.exterior)
    issues = []
    for block in sorted(set(raw[:entry.width * entry.height])):
        if block >= len(blocks) // 16:
            issues.append(f"Metatile {block:02X} is outside the tileset.")
        elif any(tile >= len(tiles) for tile in blocks[block*16:(block+1)*16]):
            issues.append(f"Metatile {block:02X} uses a tile outside the graphics loaded for this map.")
    events = map_script(root, name).read_bytes()
    for row in event_rows(events):
        try:
            validate_event(row.values, row.command, entry, root, editor.maps, events)
        except (ValueError, OSError) as exc:
            issues.append(f"Line {row.line + 1}: {exc}")
    for row in table_rows(events, {"connection": 4}):
        try:
            direction, target, constant, offset = row.values
            validate_connection(editor.maps, name, target, direction, literal(offset))
            if editor.maps[target].constant != constant:
                issues.append(f"Line {row.line + 1}: connection names a different destination constant.")
        except (ValueError, KeyError) as exc:
            issues.append(f"Line {row.line + 1}: {exc}")
    messagebox.showinfo(f"Validate {name}", "\n".join(issues) if issues else (
        "Layout, metatiles, events and connections passed the source checks."), parent=editor.w)


# Prototype map, metatile, and town-map workspace.

class SpaceWorldEditor:
    def __init__(self, window, root, kind):
        self.w, self.root, self.kind = window, root, kind
        self.undo = []
        self.redo = []
        self.loaded = self.path = None
        self.brush = 0
        self.status = tk.StringVar(window)
        self.selection = tk.StringVar(window)
        self.search = tk.StringVar(window)
        self.mode = tk.StringVar(window, value="Paint")
        self.zoom = tk.StringVar(window, value="100%")
        self.grid = tk.BooleanVar(window)
        self.event_overlay = tk.BooleanVar(window, value=kind == "map")
        self.collision_overlay = tk.BooleanVar(window)
        self.brush_text = tk.StringVar(window, value="00")
        self.inspect = tk.StringVar(window)
        self.annotation_error = ""
        self.area = self.anchor = self.clip = self.stroke = self.last = None
        self.block = tk.StringVar(window, value="00")
        self.maps = map_catalog(root) if kind == "map" else {}
        self.tilesets = {entry.name: entry for entry in tileset_catalog(root).values()} if kind == "tileset" else {}
        self.catalog = self.maps or self.tilesets
        mode = {"map": "Map Editor", "tileset": "Tileset Editor", "town": "Town Map Editor"}[kind]
        window.title(f"Space World ’97 | {mode}")
        window.geometry("1000x720")
        window.minsize(700, 450)
        theme.settings_menu(window)

        toolbar = theme.WrappingToolbar(window)
        toolbar.pack(fill="x")
        for label, command in (("Editors", self.close), ("Save", self.save),
                               ("Undo", lambda: self.history(False)), ("Redo", lambda: self.history(True))):
            ttk.Button(toolbar, text=label, command=command)
        if self.catalog:
            picker = ttk.Combobox(toolbar, textvariable=self.selection,
                                  values=sorted(self.catalog), state="readonly", width=25)
            self.map_picker = picker
            picker.bind("<<ComboboxSelected>>", lambda _: self.switch())
        if kind == "map":
            ttk.Label(toolbar, text="Find map")
            search = ttk.Entry(toolbar, textvariable=self.search, width=16)
            search.bind("<Return>", self.open_matching_map)
            self.search.trace_add("write", self.filter_maps)
        if kind == "tileset":
            ttk.Label(toolbar, text="Metatile")
            self.block_picker = ttk.Combobox(toolbar, textvariable=self.block, width=5, state="readonly")
            self.block_picker.bind("<<ComboboxSelected>>", lambda _: self.draw_grid())
        options = theme.WrappingToolbar(window)
        options.pack(fill="x")
        actions = {
            "map": (("Events…", show_events), ("Connections…", show_connections),
                    ("Resize…", show_resize), ("Separate layout…", show_independent_layout),
                    ("New map…", show_new_map),
                    ("Copy layout…", show_copy_map),
                    ("Delete map…", show_delete_map), ("Properties…", show_map_properties),
                    ("Validate", show_validate_map), ("Open tileset…", SpaceWorldEditor.open_tileset)),
            "tileset": (("Collision…", show_collision), ("Unused Assets…", show_unused_assets),
                        ("Edit graphics PNG…", SpaceWorldEditor.open_graphics)),
            "town": (("Landmark positions…", show_locations), ("Location names…", show_landmark_names),
                     ("Fly and debug spawns…", lambda editor: show_locations(editor, spawn=True)),
                     ("Edit graphics PNG…", SpaceWorldEditor.open_graphics)),
        }[kind]
        for label, action in actions:
            ttk.Button(options, text=label, command=lambda fn=action: self.open_dialog(fn))
        self.landmark_overlay = tk.BooleanVar(window, value=kind == "town")
        if kind == "town":
            ttk.Checkbutton(options, text="Show landmarks", variable=self.landmark_overlay,
                            command=self.draw_landmarks)
        if kind == "map":
            if not self.maps:
                raise ValueError("No supported Space World map layouts were found.")
            drawing = theme.WrappingToolbar(window)
            drawing.pack(fill="x")
            ttk.Label(drawing, text="Tool")
            ttk.Combobox(drawing, textvariable=self.mode, width=8, state="readonly",
                         values=("Paint", "Fill", "Select", "Stamp", "Events"))
            ttk.Button(drawing, text="Copy area", command=self.copy_area)
            ttk.Button(drawing, text="Paste area", command=self.arm_stamp)
            ttk.Label(drawing, text="Metatile")
            brush = ttk.Entry(drawing, textvariable=self.brush_text, width=4)
            brush.bind("<Return>", self.pick_brush_id)
            ttk.Label(drawing, text="Zoom")
            zoom = ttk.Combobox(drawing, textvariable=self.zoom, width=6, state="readonly",
                                values=("50%", "75%", "100%", "150%", "200%", "300%"))
            zoom.bind("<<ComboboxSelected>>", self.change_zoom)
            ttk.Checkbutton(drawing, text="Grid", variable=self.grid, command=self.draw_annotations)
            ttk.Checkbutton(drawing, text="Event markers", variable=self.event_overlay, command=self.draw_annotations)
            ttk.Checkbutton(drawing, text="Wall markers", variable=self.collision_overlay, command=self.draw_annotations)
            self.mode.trace_add("write", self.mode_changed)

        panes = ttk.Panedwindow(window, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=8)
        palette_title = "Metatiles" if kind == "map" else "Tiles"
        self.palette = self.make_canvas(panes, 315, palette_title)
        self.canvas = self.make_canvas(panes, 650, mode.replace(" Editor", ""))
        self.palette.bind("<Button-1>", self.pick_brush)
        self.canvas.bind("<Button-1>", self.paint)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<Button-3>", self.sample)
        ttk.Label(window, textvariable=self.status, padding=8).pack(fill="x")
        if kind == "map":
            self.canvas.bind("<Motion>", self.describe_cell)
            self.canvas.bind("<Leave>", lambda _: self.inspect.set(""))
            ttk.Label(window, textvariable=self.inspect, padding=(8, 0, 8, 6)).pack(fill="x")
            window.bind("<Control-c>", lambda _: self.copy_area())
            window.bind("<Control-v>", lambda _: self.arm_stamp())

        window.protocol("WM_DELETE_WINDOW", self.close)
        for key, action in (("<Control-s>", self.save), ("<Control-z>", lambda: self.history(False)),
                            ("<Control-y>", lambda: self.history(True))):
            window.bind(key, lambda _, action=action: action())
        self.selection.set("SilentHill" if "SilentHill" in self.catalog else next(iter(self.catalog), "Town map"))
        self.load()

    def make_canvas(self, panes, width, label):
        panel = ttk.Frame(panes)
        panes.add(panel, weight=1 if width == 315 else 3)
        ttk.Label(panel, text=label, padding=(4, 2)).pack(anchor="w")
        canvas = tk.Canvas(panel, width=width, bg=theme.BG, highlightthickness=0)
        vertical = ttk.Scrollbar(panel, orient="vertical", command=canvas.yview)
        horizontal = ttk.Scrollbar(panel, orient="horizontal", command=canvas.xview)
        canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        vertical.pack(side="right", fill="y")
        horizontal.pack(side="bottom", fill="x")
        canvas.pack(fill="both", expand=True)
        canvas.bind("<MouseWheel>", lambda event: canvas.yview_scroll(-1 if event.delta > 0 else 1, "units"))
        canvas.bind("<Button-4>", lambda _: canvas.yview_scroll(-1, "units"))
        canvas.bind("<Button-5>", lambda _: canvas.yview_scroll(1, "units"))
        canvas.bind("<Shift-MouseWheel>", lambda event: canvas.xview_scroll(-1 if event.delta > 0 else 1, "units"))
        canvas.bind("<Shift-Button-4>", lambda _: canvas.xview_scroll(-1, "units"))
        canvas.bind("<Shift-Button-5>", lambda _: canvas.xview_scroll(1, "units"))
        return canvas

    def filter_maps(self, *_):
        query = self.search.get().strip().casefold()
        self.map_picker.configure(values=[name for name in sorted(self.maps)
                                          if query in name.casefold() or query in self.maps[name].constant.casefold()])

    def open_matching_map(self, event=None):
        matches = self.map_picker.cget("values")
        if matches:
            self.selection.set(matches[0])
            self.switch()
        return "break"

    def graphics_images(self, name):
        if self.kind == "map":
            entry = self.maps[name]
            return metatile_images(entry.tileset.blocks(), entry.tileset.tiles(entry.exterior))
        if self.kind == "tileset":
            tileset = self.tilesets[name]
            return [tile_image(tile) for tile in tileset.tiles(".common" in tileset.graphics.stem)]
        path = self.root / "gfx/trainer_gear/town_map.png"
        colors = pokemon_palette_choices(self.root)["PAL_TOWN_MAP"]
        return [tile_image(tile, colors) for tile in source_tiles(path)]

    def load(self):
        name = self.selection.get()
        images = self.graphics_images(name)
        self.shared = False
        if self.kind == "map":
            entry = self.maps[name]
            path, raw = entry.layout, entry.read()
            width, height, cell_size = entry.width, entry.height, self.map_cell_size()
            self.shared = sum(item.layout == path for item in self.maps.values()) > 1
        elif self.kind == "tileset":
            tileset = self.tilesets[name]
            path, raw = tileset.metatiles, tileset.blocks()
            width = height = 4
            cell_size = 48
        else:
            path = self.root / "gfx/trainer_gear/town_map.tilemap.rle"
            raw = path.read_bytes()
            width, height, cell_size = 20, 13, 24
        self.data = town_layout(raw) if self.kind == "town" else bytearray(raw)
        self.path, self.raw, self.saved = path, raw, bytes(self.data)
        self.loaded = name
        self.width, self.height, self.cell_size = width, height, cell_size
        self.first_id = int(self.kind == "town")
        self.available = len(images)
        self.brush = (next((i for i in self.data[:width * height] if 0 < i < len(images)), 0)
                      if self.kind == "map" else self.first_id)
        self.brush_text.set(f"{self.brush:02X}")
        self.area = self.anchor = self.stroke = self.last = None
        self.inspect.set("")
        self.undo.clear()
        self.redo.clear()
        if self.kind == "tileset":
            self.block_picker.configure(values=[f"{i:02X}" for i in range(len(raw) // 16)])
            self.block.set("00")
        self.palette_size = 43 if self.kind == "map" else 35
        self.palette_columns = 6 if self.kind == "map" else 8
        self.images = images
        self.photos = self.make_photos(images, self.cell_size)
        self.brush_photos = self.make_photos(images, self.palette_size - 9)
        if self.kind == "map":
            self.load_annotations()
        self.draw_palette()
        self.draw_grid()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.palette.yview_moveto(0)

    def make_photos(self, images, size):
        return [ImageTk.PhotoImage(image.resize((size, size), Image.Resampling.NEAREST), master=self.w)
                for image in [*images, Image.new("RGB", (8, 8), "#b03080")]]

    def draw_palette(self):
        canvas = self.palette
        canvas.delete("all")
        size, columns = self.palette_size, self.palette_columns
        for index in range(self.first_id, self.available):
            x, y = index % columns * size, index // columns * (size + 7)
            canvas.create_image(x + 4, y + 2, image=self.brush_photos[index], anchor="nw")
            canvas.create_text(x + size // 2, y + size, text=f"{index:02X}", fill=theme.INK)
            if index == self.brush:
                canvas.create_rectangle(x + 1, y, x + size - 2, y + size - 6, outline=theme.ACCENT, width=2)
        canvas.configure(scrollregion=(0, 0, columns * size, ((self.available + columns - 1) // columns) * (size + 7)))

    def offset(self):
        return int(self.block.get(), 16) * 16 if self.kind == "tileset" else 0

    def draw_grid(self):
        self.canvas.delete("all")
        self.cells = [self.canvas.create_image(i % self.width * self.cell_size, i // self.width * self.cell_size,
                                              image=self.photos[-1], anchor="nw")
                      for i in range(self.width * self.height)]
        self.canvas.configure(scrollregion=(0, 0, self.width * self.cell_size, self.height * self.cell_size))
        self.refresh_grid()
        if self.kind == "town":
            self.draw_landmarks()
        elif self.kind == "map":
            self.draw_annotations()

    def map_cell_size(self):
        return 32 * int(self.zoom.get().removesuffix("%")) // 100

    def change_zoom(self, event=None):
        left, top = self.canvas.xview()[0], self.canvas.yview()[0]
        self.cell_size = self.map_cell_size()
        self.photos = self.make_photos(self.images, self.cell_size)
        self.draw_grid()
        self.canvas.xview_moveto(left)
        self.canvas.yview_moveto(top)

    def load_annotations(self):
        self.events = []
        self.collisions = []
        self.annotation_error = ""
        try:
            self.events = event_rows(map_script(self.root, self.loaded).read_bytes())
            path = collision_path(self.maps[self.loaded].tileset)
            self.collisions = table_rows(path.read_bytes(), {"tilecoll": 4})
        except (OSError, ValueError) as exc:
            self.annotation_error = str(exc)

    def draw_annotations(self):
        if self.kind != "map" or not self.loaded:
            return
        c, size = self.canvas, self.cell_size
        c.delete("annotation")
        if self.collision_overlay.get():
            for index, block in enumerate(self.data[:self.width * self.height]):
                if block >= len(self.collisions):
                    continue
                x, y = (index % self.width) * size, (index // self.width) * size
                for i, collision in enumerate(self.collisions[block].values):
                    if "WALL" not in collision:
                        continue
                    left, top = x + (i % 2) * size // 2, y + (i // 2) * size // 2
                    c.create_rectangle(left, top, left + size // 2, top + size // 2,
                                       fill="#bd5368", outline="", stipple="gray50", tags="annotation")
        if self.grid.get():
            for x in range(self.width + 1):
                c.create_line(x*size, 0, x*size, self.height*size, fill="#777777", tags="annotation")
            for y in range(self.height + 1):
                c.create_line(0, y*size, self.width*size, y*size, fill="#777777", tags="annotation")
        if self.event_overlay.get() or self.mode.get() == "Events":
            styles = {"warp_event": ("W", "#8bbdff"), "bg_event": ("S", "#ffce72"),
                      "object_event": ("O", "#82e3aa")}
            for row in self.events:
                x, y = map(literal, row.values[:2])
                if not (0 <= x < self.width * 2 and 0 <= y < self.height * 2):
                    continue
                letter, color = styles[row.command]
                cx, cy = (2*x+1) * size / 4, (2*y+1) * size / 4
                radius = max(3, size / 5)
                c.create_oval(cx-radius, cy-radius, cx+radius, cy+radius,
                              fill=color, outline="#101820", tags="annotation")
                if size >= 24:
                    c.create_text(cx, cy, text=letter, fill="#101820", tags="annotation")
        self.draw_area()

    def draw_area(self):
        self.canvas.delete("area")
        if self.area:
            x1, y1, x2, y2 = self.area
            s = self.cell_size
            self.canvas.create_rectangle(x1*s, y1*s, (x2+1)*s, (y2+1)*s,
                                         outline=theme.ACCENT, width=2, tags=("area", "theme_accent"))

    def mode_changed(self, *_):
        self.release()
        self.draw_annotations()

    def describe_cell(self, event):
        index = self.cell_at(event)
        if index is None:
            self.inspect.set("")
            return
        x = int(self.canvas.canvasx(event.x) // (self.cell_size / 2))
        y = int(self.canvas.canvasy(event.y) // (self.cell_size / 2))
        block = self.data[index]
        collision = (self.collisions[block].values[(y % 2) * 2 + x % 2]
                     if block < len(self.collisions) else "Unavailable")
        self.inspect.set(f"Block {index % self.width}, {index // self.width} · Tile {x}, {y} · "
                         f"Metatile {block:02X} · Collision {collision}")

    def draw_landmarks(self):
        self.canvas.delete("landmark")
        if not self.landmark_overlay.get():
            return
        path = self.root / "data/maps/landmarks.asm"
        try:
            entries = landmark_rows(path.read_bytes())
            for row in entries:
                x, y = (literal(value) * self.cell_size / 8 for value in row.values)
                self.canvas.create_oval(x-3, y-3, x+3, y+3, fill=theme.ACCENT, outline="black", tags="landmark")
        except (OSError, ValueError) as exc:
            self.status.set(str(exc))

    def edit_in_child(self, create):
        self.release()
        window = tk.Toplevel(self.w)
        window.transient(self.w)
        try:
            create(window)
            self.w.wait_window(window)
        finally:
            if window.winfo_exists():
                window.destroy()
        self.images = self.graphics_images(self.loaded)
        self.available = len(self.images)
        if self.brush >= self.available:
            self.brush = self.first_id
            self.brush_text.set(f"{self.brush:02X}")
        self.photos = self.make_photos(self.images, self.cell_size)
        self.brush_photos = self.make_photos(self.images, self.palette_size - 9)
        if self.kind == "map":
            self.load_annotations()
        self.draw_palette()
        self.refresh_grid()
        if self.kind == "map":
            self.draw_annotations()

    def open_tileset(self):
        name = self.maps[self.loaded].tileset.name

        def create(window):
            editor = SpaceWorldEditor(window, self.root, "tileset")
            editor.selection.set(name)
            editor.load()
            metatiles = editor.block_picker.cget("values")
            if self.brush < len(metatiles):
                editor.block.set(f"{self.brush:02X}")
                editor.draw_grid()

        self.edit_in_child(create)

    def open_graphics(self):
        from ..sprite_editor import SpriteEditor

        if self.kind == "town":
            path = self.path.with_name("town_map.png")
        else:
            path = self.tilesets[self.loaded].graphics
            if ".common" in path.stem and self.brush < 32:
                path = path.with_name("common.png")
        self.edit_in_child(lambda window: SpriteEditor(window, self.root).focus_source(path))

    def open_dialog(self, action):
        if action in (show_resize, show_independent_layout, show_delete_map, show_map_properties,
                      show_unused_assets, show_new_map, show_copy_map) and bytes(self.data) != self.saved:
            if not messagebox.askyesno("Save pending edits", "Save the current grid before opening this tool?",
                                       parent=self.w) or not self.save():
                return
        try:
            action(self)
        except (OSError, ValueError, KeyError, StopIteration) as exc:
            messagebox.showerror("Open source editor", str(exc), parent=self.w)

    def refresh_grid(self):
        start = self.offset()
        for index, cell in enumerate(self.cells):
            item = self.data[start + index]
            self.canvas.itemconfigure(cell, image=self.photos[item] if item < self.available else self.photos[-1])
        self.update_status()

    def update_status(self):
        saved = "Saved" if bytes(self.data) == self.saved else "Unsaved"
        shared = " | Shared layout" if self.shared else ""
        self.status.set(f"{self.path.relative_to(self.root)} | {self.width} × {self.height} | "
                        f"Brush {self.brush:02X} | {saved}{shared}")
        if self.annotation_error and self.kind == "map" and not self.inspect.get():
            self.inspect.set(self.annotation_error)

    def cell_at(self, event):
        x = int(self.canvas.canvasx(event.x) // self.cell_size)
        y = int(self.canvas.canvasy(event.y) // self.cell_size)
        if 0 <= x < self.width and 0 <= y < self.height:
            return y * self.width + x
        return None

    def set_brush(self, index):
        if self.first_id <= index < self.available:
            self.brush = index
            self.brush_text.set(f"{index:02X}")
            self.draw_palette()
            self.update_status()

    def pick_brush_id(self, event=None):
        try:
            index = int(self.brush_text.get().strip(), 16)
            if not 0 <= index < self.available:
                raise ValueError
        except ValueError:
            self.brush_text.set(f"{self.brush:02X}")
            self.inspect.set("Choose the hexadecimal ID of a metatile in this map’s tileset.")
            return "break"
        self.set_brush(index)
        return "break"

    def pick_brush(self, event):
        x = int(self.palette.canvasx(event.x) // self.palette_size)
        y = int(self.palette.canvasy(event.y) // (self.palette_size + 7))
        if 0 <= x < self.palette_columns:
            self.set_brush(y * self.palette_columns + x)

    def sample(self, event):
        cell = self.cell_at(event)
        if cell is not None:
            self.set_brush(self.data[self.offset() + cell])

    def snapshot(self):
        return bytes(self.data), self.block.get()

    def remember(self, before):
        if before[0] != bytes(self.data):
            self.undo.append(before)
            self.redo.clear()

    def paint_cell(self, cell):
        index = self.offset() + cell
        if self.data[index] != self.brush:
            self.data[index] = self.brush
            self.canvas.itemconfigure(self.cells[cell], image=self.photos[self.brush])

    def paint(self, event):
        cell = self.cell_at(event)
        if cell is None:
            return
        self.release()
        mode = self.mode.get()
        if mode == "Select":
            self.anchor = cell % self.width, cell // self.width
            self.select_to(cell)
        elif mode == "Fill":
            self.fill_at(cell)
        elif mode == "Stamp":
            self.stamp_at(cell)
        elif mode == "Events":
            x = int(self.canvas.canvasx(event.x) // (self.cell_size / 2))
            y = int(self.canvas.canvasy(event.y) // (self.cell_size / 2))
            focus = next((i for i, row in enumerate(self.events)
                          if tuple(map(literal, row.values[:2])) == (x, y)), None)
            try:
                show_events(self, focus, (x, y))
            except (OSError, ValueError, KeyError) as exc:
                messagebox.showerror("Map events", str(exc), parent=self.w)
        else:
            self.area = None
            self.draw_area()
            self.stroke, self.last = self.snapshot(), cell
            self.paint_cell(cell)
            self.update_status()

    def drag(self, event):
        cell = self.cell_at(event)
        if cell is None:
            return
        if self.anchor is not None:
            self.select_to(cell)
        elif self.stroke is not None:
            x, y = self.last % self.width, self.last // self.width
            end_x, end_y = cell % self.width, cell // self.width
            steps = max(abs(end_x-x), abs(end_y-y), 1)
            for i in range(steps+1):
                xx = round(x + (end_x-x)*i/steps)
                yy = round(y + (end_y-y)*i/steps)
                self.paint_cell(yy*self.width+xx)
            self.last = cell
            self.update_status()

    def release(self, event=None):
        self.anchor = None
        if self.stroke is not None:
            self.remember(self.stroke)
            self.stroke = self.last = None
            self.draw_annotations()

    def fill_at(self, cell):
        original = self.data[cell]
        if original == self.brush:
            return
        before = self.snapshot()
        pending = deque([cell])
        self.data[cell] = self.brush
        while pending:
            point = pending.popleft()
            x, y = point % self.width, point // self.width
            for nx, ny in ((x-1,y), (x+1,y), (x,y-1), (x,y+1)):
                neighbor = ny*self.width+nx
                if 0 <= nx < self.width and 0 <= ny < self.height and self.data[neighbor] == original:
                    self.data[neighbor] = self.brush
                    pending.append(neighbor)
        self.remember(before)
        self.refresh_grid()
        self.draw_annotations()

    def select_to(self, cell):
        x, y = cell % self.width, cell // self.width
        ax, ay = self.anchor
        self.area = min(x, ax), min(y, ay), max(x, ax), max(y, ay)
        self.draw_area()

    def copy_area(self):
        if not self.area:
            self.inspect.set("Choose Select and drag over the metatiles to copy.")
            return "break"
        x1, y1, x2, y2 = self.area
        content = tuple(bytes(self.data[y*self.width+x1:y*self.width+x2+1]) for y in range(y1, y2+1))
        self.clip = self.maps[self.loaded].tileset.metatiles, content
        self.inspect.set(f"Copied {x2-x1+1} × {y2-y1+1} metatiles.")
        return "break"

    def arm_stamp(self):
        if self.clip:
            self.mode.set("Stamp")
            self.inspect.set("Click the top-left metatile where you want to paste.")
        else:
            self.inspect.set("Copy a map area first.")
        return "break"

    def stamp_at(self, cell):
        if not self.clip:
            self.arm_stamp()
            return
        tileset, content = self.clip
        if tileset != self.maps[self.loaded].tileset.metatiles or any(i >= self.available for row in content for i in row):
            self.inspect.set("The copied metatiles belong to a different tileset or are unavailable.")
            return
        x, y = cell % self.width, cell // self.width
        width, height = len(content[0]), len(content)
        if x+width > self.width or y+height > self.height:
            self.inspect.set("The copied area would extend beyond the map.")
            return
        before = self.snapshot()
        for dy, row in enumerate(content):
            offset = (y+dy)*self.width+x
            self.data[offset:offset+width] = row
        self.area = x, y, x+width-1, y+height-1
        self.remember(before)
        self.refresh_grid()
        self.draw_annotations()

    def history(self, redo):
        self.release()
        pending, target = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if not pending:
            return
        target.append(self.snapshot())
        data, block = pending.pop()
        self.data[:] = data
        self.block.set(block)
        self.refresh_grid()
        self.draw_annotations()

    def save(self):
        self.release()
        data = bytes(self.data)
        if data == self.saved:
            return True
        try:
            path = source_path(self.root, self.path.relative_to(self.root))
            updated = encode_town_layout(data, len(self.raw)) if self.kind == "town" else data
            write_resize({path: (self.raw, updated)})
        except (OSError, ValueError) as exc:
            messagebox.showerror("Save failed", str(exc), parent=self.w)
            return False
        self.raw, self.saved = updated, data
        self.update_status()
        return True

    def allow(self):
        if bytes(self.data) == self.saved:
            return True
        choice = messagebox.askyesnocancel("Unsaved edits", "Save edits before leaving?", parent=self.w)
        return choice is not None and (not choice or self.save())

    def switch(self):
        if self.allow():
            try:
                self.load()
                return
            except (OSError, ValueError, KeyError) as exc:
                messagebox.showerror("Open failed", str(exc), parent=self.w)
        self.selection.set(self.loaded)

    def close(self):
        if self.allow():
            self.w.destroy()
