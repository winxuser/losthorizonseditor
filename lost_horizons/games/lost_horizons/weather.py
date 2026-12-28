"""Read and preview Lost Horizons' RGB555 weather and regional climates."""

import re

from ...map_data import map_ids
from ...map_palettes import OUTDOOR
from ...source_io import asm_lines


REGIONAL = "Regional: "


def display(symbol, prefix="WEATHER_"):
    return symbol.removeprefix(prefix).replace("_", " ").title()


def enum_values(root, end, prefix):
    """Read only the enum immediately preceding its count definition."""
    path = root / "constants/weather_constants.asm"
    if not path.is_file():
        return []
    values = []
    for line in asm_lines(path):
        if line == "const_def":
            values = []
        elif re.fullmatch(r"const " + prefix + r"\w+", line):
            values.append(line.split()[1])
        elif line == f"DEF {end} EQU const_value":
            if not values:
                raise ValueError(f"Empty {end} enum.")
            return values
    return []


def number(value):
    return int(value[1:], 16) if value.startswith("$") else int(value)


def tables(path, opcode):
    sections = {}
    label = None
    for line in asm_lines(path):
        if re.fullmatch(r"\w+::?", line):
            label = line.rstrip(":")
            sections[label] = []
        elif line.startswith(opcode + " ") and label:
            sections[label].extend(v.strip() for v in line.split(None, 1)[1].split(","))
    return sections


def weather_symbols(root):
    values = enum_values(root, "NUM_WEATHER_TYPES", "WEATHER_")
    if not values or values[0] != "WEATHER_CLEAR":
        raise ValueError("Unsupported weather constant order.")
    return values


def weather_tables(root):
    constants = root / "constants/weather_constants.asm"
    path = root / "data/weather/palette_tints.asm"
    if not constants.is_file() or not path.is_file():
        return {}
    names = [display(symbol) for symbol in weather_symbols(root)]
    sections = tables(path, "dw")
    pointers = sections.get("WeatherTintPointers", [])
    if len(pointers) != len(names) - 1:
        raise ValueError("Weather tint pointers do not match weather constants.")
    result = {"Clear": None}
    for name, pointer in zip(names[1:], pointers):
        values = [number(v) for v in sections.get(pointer, ())]
        if len(values) != 96 or any(
            v < 0 or v & ~(31 << (i // 32 * 5)) for i, v in enumerate(values)
        ):
            raise ValueError(f"Invalid RGB555 weather tint table: {pointer}")
        result[name] = values
    return result


def climate_tables(root):
    path = root / "data/weather/climate_zones.asm"
    if not path.is_file():
        return {}, {}
    climates = enum_values(root, "NUM_WEATHER_CLIMATES", "WEATHER_CLIMATE_")
    weather = weather_symbols(root)
    pointers = tables(path, "dw").get("WeatherClimatePointers", [])
    data = tables(path, "db")
    if not climates or len(pointers) != len(climates):
        raise ValueError("Climate pointers do not match climate constants.")
    mapping = {}
    for climate, pointer in zip(climates, pointers):
        row = data.get(pointer, [])
        if len(row) != len(weather) or any(symbol not in weather for symbol in row):
            raise ValueError(f"Invalid weather climate row: {pointer}")
        mapping[climate] = dict(zip(weather, row))
    overrides = data.get("WeatherClimateOverrides", [])
    if not overrides or overrides[-1].lower() != "$ff" or (len(overrides) - 1) % 3:
        raise ValueError("Invalid climate override table.")
    ids = map_ids(root)
    result = {}
    for group, name, climate in zip(overrides[:-1:3], overrides[1:-1:3], overrides[2:-1:3]):
        if name not in ids or climate not in mapping:
            raise ValueError(f"Unknown map or climate in override: {name}, {climate}")
        actual_group, index = ids[name]
        if group not in ("GROUP_" + name, actual_group):
            raise ValueError(f"Climate override group does not match {name}.")
        key = actual_group, index
        if key in result:
            raise ValueError(f"Duplicate climate override: {name}")
        result[key] = climate
    if not {"WEATHER_CLIMATE_TEMPERATE", "WEATHER_CLIMATE_TROPICAL"} <= mapping.keys():
        raise ValueError("Missing default regional climates.")
    return mapping, result


def regional_fronts(root):
    path = root / "data/weather/front_progression.asm"
    if not path.is_file():
        return []
    # WEATHER_FRONT_TYPES currently equals WEATHER_FOG + 1. Read its
    # symbolic endpoint, rather than accidentally including local snow/dust.
    match = next((m for line in asm_lines(root / "constants/weather_constants.asm")
                  if (m := re.fullmatch(r"DEF WEATHER_FRONT_TYPES EQU (WEATHER_\w+)\s*\+\s*1", line))), None)
    symbols = weather_symbols(root)
    if not match or match[1] not in symbols:
        raise ValueError("Unsupported natural weather front count.")
    fronts = symbols[:symbols.index(match[1]) + 1]
    matrix = tables(path, "db").get("WeatherFrontProgression", [])
    if len(matrix) != len(fronts) ** 2 or any(v not in fronts for v in matrix):
        raise ValueError("Invalid natural weather front progression table.")
    return fronts


def weather_choices(root):
    choices = list(weather_tables(root))
    if choices and (root / "data/weather/climate_zones.asm").is_file():
        climate_tables(root)
        choices += [REGIONAL + display(symbol) for symbol in regional_fronts(root)]
    return choices


def map_climate(root, map_name, overrides):
    group = "MAPGROUP_NIHON"
    index = None
    if map_name:
        lines = asm_lines(root / "data/maps/headers" / (map_name + ".asm"))
        constant = next((m[1] for line in lines
                         if (m := re.match(r"map_header\s+\w+\s*,\s*(\w+)\s*,", line))), None)
        ids = map_ids(root)
        if constant not in ids:
            raise ValueError(f"Unknown map climate: {map_name}")
        group, index = ids[constant]
    default = "WEATHER_CLIMATE_TROPICAL" if group == "MAPGROUP_REGION_2" else "WEATHER_CLIMATE_TEMPERATE"
    return overrides.get((group, index), default)


def resolve_weather(root, weather, map_name=None):
    """Manual selections match debug-forced weather; regional ones translate."""
    if not weather or weather == "Clear":
        return "Clear", ""
    if not weather.startswith(REGIONAL):
        return weather, weather
    mapping, overrides = climate_tables(root)
    front = next((symbol for symbol in regional_fronts(root)
                  if display(symbol) == weather[len(REGIONAL):]), None)
    if not front or not mapping:
        raise ValueError(f"Unknown regional weather: {weather}")
    climate = map_climate(root, map_name, overrides)
    local = display(mapping[climate][front])
    label = display(climate, "WEATHER_CLIMATE_")
    if not map_name:
        label += " default"
    return local, f"{weather} → {local} ({label})"


def weather_transition_steps(root):
    path = root / "constants/weather_constants.asm"
    if not path.is_file() or not (root / "engine/overworld/weather_transition.asm").is_file():
        return 0
    match = next((m for line in asm_lines(path)
                  if (m := re.fullmatch(r"DEF WEATHER_TRANSITION_STEPS EQU (\d+)", line))), None)
    count = int(match[1]) if match else 0
    if not 16 <= count <= 255:
        raise ValueError("Unsupported weather transition step count.")
    return count


def tint(colors, table):
    if table is None:
        return colors
    result = [list(palette) for palette in colors]
    # Weather runs after the roof overlay, only over BG slots 0–6.
    for i, palette in enumerate(result[:7]):
        for j, rgb in enumerate(palette):
            channels = [(v * 31 + 127) // 255 for v in rgb]
            packed = table[channels[0]] | table[32 + channels[1]] | table[64 + channels[2]]
            result[i][j] = tuple(((packed >> shift) & 31) * 255 // 31
                                 for shift in (0, 5, 10))
    return result


def blend_weather(start, target, step):
    """Match WeatherStepChannel: move at most two 5-bit levels per step."""
    result = [list(palette) for palette in target]
    for i, palette in enumerate(result[:7]):
        for j, end in enumerate(palette):
            rgb = []
            for a, b in zip(start[i][j], end):
                a, b = (a * 31 + 127) // 255, (b * 31 + 127) // 255
                value = a + max(-2 * step, min(2 * step, b - a))
                rgb.append(value * 255 // 31)
            result[i][j] = tuple(rgb)
    return result


def weather_colors(root, tileset, colors, weather, *, map_name=None,
                   weather_from=None, weather_step=None):
    if not weather_from and (not weather or weather == "Clear"):
        return colors, ""
    if tileset not in OUTDOOR:
        return colors, "Weather inactive on this tileset"
    tints = weather_tables(root)
    local, label = resolve_weather(root, weather, map_name)
    if local not in tints:
        raise ValueError(f"Weather tint unavailable: {local}")
    target = tint(colors, tints[local])
    if weather_from is None or weather_step is None:
        return target, label
    steps = weather_transition_steps(root)
    if not steps or not 0 <= weather_step <= steps:
        raise ValueError("Invalid weather transition step.")
    previous, old_label = resolve_weather(root, weather_from, map_name)
    if previous not in tints:
        raise ValueError(f"Weather tint unavailable: {previous}")
    start = tint(colors, tints[previous])
    return blend_weather(start, target, weather_step), f"{old_label or previous} → {label or local} | step {weather_step}/{steps}"


def validate_weather_sources(root):
    if not weather_tables(root):
        return
    climate_tables(root)
    fronts = regional_fronts(root)
    if fronts:
        pools = tables(root / "data/weather/regional_climates.asm", "db")
        size = next((int(m[1]) for line in asm_lines(root / "constants/weather_constants.asm")
                     if (m := re.fullmatch(r"DEF WEATHER_TABLE_SIZE EQU (\d+)", line))), None)
        for label in ("WeatherNihonDay", "WeatherNihonNight", "WeatherRyukaDay", "WeatherRyukaNight"):
            pool = pools.get(label, [])
            if len(pool) != size or any(value not in fronts for value in pool):
                raise ValueError(f"Invalid regional weather pool: {label}")
    weather_transition_steps(root)
