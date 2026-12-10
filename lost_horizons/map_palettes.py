"""Shared map colour tables, roof colours, and tile rendering."""

import re

from PIL import Image

from .map_data import map_ids
from .source_io import asm_lines
from .tilesets import NAMES


STAGES = {
    "Day": "MapPalettes",
    "Morning": "MapPalettesMorning",
    "Afternoon": "MapPalettesAfternoon",
    "Night": "MapPalettesNight"
}


LABELS = "Gray Red Green Water Yellow Brown Roof Text".split()


DEFAULT = [
    "f4f0dc b8b5aa 626575 292832",
    "ffecd7 eaa182 ad4048 362a32",
    "f4f0dc a2db75 408d45 203b32",
    "f4f0dc 85c9ee 3067bc 22355e",
    "fff1cd e9ca64 b08036 513a28",
    "ffefd0 d7a060 965331 412c27",
    "ffecd7 e5bc65 a06c37 44342c",
    "ffffff b8b8b8 606060 101010"
]


DMG = [(255, 255, 255), (170, 170, 170), (85, 85, 85), (0, 0, 0)]


DMG_GREEN = [(155, 188, 15), (139, 172, 15), (48, 98, 48), (15, 56, 15)]


OUTDOOR = {
    "overworld",
    "plateau",
    "old_city",
    "west_city_ts",
    "birdon_ts",
    "font_ts",
    "hightech_ts",
    "kanto_ts",
    "north_city_ts",
    "south_city_ts"
}


def palettes(root, name, stage, map_name=None, *, context_preview=False, entries=None):
    folder = root / "color/data"
    constants = {}
    value = 0
    for line in asm_lines(folder / "map_palette_constants.asm"):
        m = re.fullmatch(r"const_def(?:\s+(.+))?", line)
        if m:
            value = int(m[1].replace("$", "0x"), 0) if m[1] else 0
        elif line.startswith("const "):
            constants[line.split()[1]] = value
            value += 1
    lines = asm_lines(folder / "map_palette_sets.asm")
    table = []
    labels = {}
    current = []
    offset = 0
    inside = False
    for line in lines:
        if line.rstrip(":") == "MapPaletteSets":
            inside = True
            continue
        if inside:
            if line.startswith("dw "):
                table.extend(v.strip() for v in line[3:].split(","))
            elif line.startswith("assert_table_length"):
                inside = False
            continue
        if line.endswith(":"):
            labels[line.rstrip(":")] = offset
        elif line.startswith("db "):
            vals = [v.strip() for v in line[3:].split(",")]
            current.extend(vals)
            offset += len(vals)
    index = NAMES.index(name)
    start = labels[table[index]]
    ids = [constants[v] if v in constants else int(v.replace("$", "0x"), 0) for v in current[start:start + 8]]
    if len(ids) != 8:
        raise ValueError("Palette set does not contain eight entries")
    actual = "Night" if name == "forest" else stage if name in OUTDOOR else "Day"
    if context_preview and stage in STAGES:
        actual = stage
    if actual != "Day" and not (folder / ("map_palettes_" + actual.lower() + ".asm")).exists():
        actual = "Day"
    suffix = "" if actual == "Day" else "_" + actual.lower()
    data = []
    for line in asm_lines(folder / ("map_palettes" + suffix + ".asm")):
        if line.upper().startswith("RGB "):
            row = tuple(int(v.strip().replace("$", "0x"), 0) for v in line[4:].split(","))
            if len(row) != 3 or any(not 0 <= v <= 31 for v in row):
                raise ValueError("Invalid RGB palette")
            data.append(tuple(v * 255 // 31 for v in row))
    result = [data[i * 4:i * 4 + 4] for i in ids]
    if any(len(p) != 4 for p in result):
        raise ValueError("Palette source is incomplete")
    source = actual + " source palettes"
    if map_name and name in OUTDOOR:
        try:
            roof, label = roof_colors(root, map_name, actual)
            result[6][1:3] = roof
            source += " | " + map_name + " roof: " + label
        except(OSError, ValueError, KeyError, IndexError) as e:
            source += " | Roof unavailable: " + str(e)
    return result, source


def render(tiles, t, a, p, scale):
    im = Image.new("RGB", (8, 8))
    bank = (a >> 3) & 1
    if t >= 96 or t >= len(tiles[bank]):
        im.putdata([(220, 80, 150) if (x + y) % 2 else (40, 30, 50) for y in range(8) for x in range(8)])
    else:
        pix = tiles[bank][t]
        im.putdata([p[a & 7][pix[(7 - y if a & 64 else y) * 8 + (7 - x if a & 32 else x)]] for y in range(8) for x in range(8)])
    return im.resize((8 * scale, 8 * scale), Image.Resampling.NEAREST)


def roof_colors(root, map_name, stage):
    header = root / "data/maps/headers" / (map_name + ".asm")
    constant = None
    for line in asm_lines(header):
        m = re.match(r"map_header\s+(" + re.escape(map_name) + r")\s*,\s*(\w+)\s*,", line)
        if m:
            constant = m[2]
            break
    if constant is None:
        raise ValueError("Map header not recognised")
    group, index = map_ids(root)[constant]
    if not 0 <= index < 128:
        raise ValueError("Map outside roof table range")
    suffix = "" if stage == "Day" else "_" + stage.lower()
    table = ("Region2" if group == "MAPGROUP_REGION_2" else "") + "RoofPalettes" + ("" if stage == "Day" else stage)
    entries = {}
    current = None
    for line in asm_lines(root / "color/data" / ("roofpalettes" + suffix + ".asm")):
        m = re.fullmatch(r"(\w+)::?", line)
        if m:
            current = m[1]
            entries[current] = []
            continue
        if current and line.lower().startswith(("dw ", "rgb ")):
            entries[current].append(line)
    pointers = [v.strip() for line in entries[table] if line.lower().startswith("dw ") for v in line[3:].split(",")]
    if index >= len(pointers):
        raise ValueError("Map outside roof table")
    label = pointers[index]
    colors = []
    for line in entries[label]:
        if line.upper().startswith("RGB "):
            rgb = tuple(int(v.strip().replace("$", "0x"), 0) for v in line[4:].split(","))
            if len(rgb) != 3 or any(not 0 <= v <= 31 for v in rgb):
                raise ValueError("Invalid roof RGB")
            colors.append(tuple(v * 255 // 31 for v in rgb))
    if len(colors) != 2:
        raise ValueError("Expected two roof colours")
    return colors, label
