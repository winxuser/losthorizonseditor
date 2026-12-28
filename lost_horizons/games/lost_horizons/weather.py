"""Preview the ROM's RGB555 terrain weather transforms without editing source."""

import re

from ...source_io import asm_lines
from ...map_palettes import OUTDOOR


def weather_tables(root):
    constants = root / "constants/weather_constants.asm"
    path = root / "data/weather/palette_tints.asm"
    if not constants.is_file() or not path.is_file():
        return {}
    names = [line.split()[1].removeprefix("WEATHER_").replace("_", " ").title()
             for line in asm_lines(constants) if re.fullmatch(r"const WEATHER_\w+", line)]
    if not names or names[0] != "Clear":
        raise ValueError("Unsupported weather constant order.")
    sections = {}
    label = None
    for line in asm_lines(path):
        if re.fullmatch(r"\w+::?", line):
            label = line.rstrip(":")
            sections[label] = []
        elif line.startswith("dw ") and label:
            sections[label].extend(v.strip() for v in line[3:].split(","))
    pointers = sections.get("WeatherTintPointers", [])
    if len(pointers) != len(names) - 1:
        raise ValueError("Weather tint pointers do not match weather constants.")
    result = {"Clear": None}
    for name, pointer in zip(names[1:], pointers):
        values = [int(v[1:], 16) if v.startswith("$") else int(v)
                  for v in sections.get(pointer, ())]
        if len(values) != 96 or any(
            v < 0 or v & ~(31 << (i // 32 * 5)) for i, v in enumerate(values)
        ):
            raise ValueError(f"Invalid RGB555 weather tint table: {pointer}")
        result[name] = values
    return result


def weather_choices(root):
    return list(weather_tables(root))


def weather_colors(root, tileset, colors, weather):
    if not weather or weather == "Clear":
        return colors, ""
    if tileset not in OUTDOOR:
        return colors, "Weather inactive on this tileset"
    table = weather_tables(root).get(weather)
    if table is None:
        raise ValueError(f"Weather tint unavailable: {weather}")
    result = [list(palette) for palette in colors]
    # The ROM applies weather after the roof overlay to BG slots 0–6.
    # Slot 7 (text) and the sprite palettes are left unchanged.
    for i, palette in enumerate(result[:7]):
        for j, rgb in enumerate(palette):
            channels = [(v * 31 + 127) // 255 for v in rgb]
            packed = table[channels[0]] | table[32 + channels[1]] | table[64 + channels[2]]
            result[i][j] = tuple(((packed >> shift) & 31) * 255 // 31
                                 for shift in (0, 5, 10))
    return result, weather
