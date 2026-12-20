"""Map preview and palette rules shared by retail Red, Blue and Yellow."""

import re

from .map_data import map_ids
from .map_palettes import DMG, DMG_GREEN
from .palette_data import sgb_palette_entries
from .source_io import asm_lines


def pokemon_palette_entry(root, sprite):
    """Resolve the species from its source picture, never from sprite order."""
    relative = sprite.relative_to(root)
    parts = relative.parts
    if len(parts) < 3 or parts[:2] != ("gfx", "pokemon"):
        return None

    def key(name):
        return re.sub(r"[^a-z0-9]", "", name.lower())

    stem = sprite.stem.lower()
    if stem in ("front", "back") and len(parts) >= 4:
        species = parts[-2]
    elif len(parts) >= 4 and parts[-2].lower() in ("front", "back"):
        species = stem
    else:
        species = re.sub(r"[_-]?(front|back)$", "", stem)
    table = root / "data/pokemon/palettes.asm"
    if not table.is_file():
        return None
    raw = table.read_bytes()
    candidates = [key(species)]
    # Retail pokered uses e.g. pikachub.png in gfx/pokemon/back.
    # Try the frame suffix only when the containing directory agrees.
    if len(parts) >= 4:
        suffix = {"back": "b", "front": "f"}.get(parts[-2].lower())
        if suffix and stem.endswith(suffix) and len(stem) > 1:
            candidates.append(key(stem[:-1]))
    matches = []
    pattern = rb"(?m)^[ \t]*db[ \t]+(PAL_[A-Z0-9_]+)[ \t]*;[ \t]*([A-Z0-9_]+)[ \t]*\r?$"
    rows = list(re.finditer(pattern, raw))
    for candidate in candidates:
        matches = [match for match in rows if key(match[2].decode()) == candidate]
        if matches:
            break
    if not matches:
        entry = indexed_pokemon_palette(root, raw, candidates)
        if entry:
            match, species = entry
            return table, raw, match.span(1), match[1].decode(), species
    if len(matches) != 1:
        return None
    match = matches[0]
    return table, raw, match.span(1), match[1].decode(), match[2].decode()


def indexed_pokemon_palette(root, raw, candidates):
    """Resolve uncommented MonsterPalettes rows by their Pokédex index."""
    constants = root / "constants/pokedex_constants.asm"
    if not constants.is_file():
        return None
    lines = asm_lines(constants)
    if not lines or lines[0] != "const_def 1":
        return None
    species = []
    for line in lines[1:]:
        match = re.fullmatch(r"const\s+DEX_(\w+)", line)
        if not match:
            break
        species.append(match[1])

    table = re.search(
        rb"(?m)^MonsterPalettes::?[ \t]*\r?\n"
        rb"(?P<rows>(?:[^\n]*\n)*?)"
        rb"^[ \t]*assert_table_length[ \t]+NUM_POKEMON[ \t]*\+[ \t]*1\b",
        raw,
    )
    if not table:
        return None
    pattern = re.compile(rb"(?m)^[ \t]*db[ \t]+(PAL_[A-Z0-9_]+)[ \t]*(?:;[^\r\n]*)?\r?$")
    rows = list(pattern.finditer(raw, *table.span("rows")))
    if len(rows) != len(species) + 1:
        return None
    names = [re.sub(r"[^a-z0-9]", "", name.lower()) for name in species]
    for candidate in candidates:
        if names.count(candidate) == 1:
            index = names.index(candidate)
            return rows[index + 1], species[index]
    return None


def trainer_palette_entry(root):
    table = root / "data/pokemon/palettes.asm"
    if not table.is_file():
        return None
    raw = table.read_bytes()
    match = re.search(rb"(?m)^MonsterPalettes::?[ \t]*(?:;[^\r\n]*)?\r?\n"
                      rb"(?:[ \t]*(?:;[^\r\n]*)?\r?\n|[ \t]*table_width[^\r\n]*\r?\n)*"
                      rb"[ \t]*db[ \t]+(PAL_[A-Z0-9_]+)\b", raw)
    if match is None:
        return None
    return table, raw, match.span(1), match[1].decode(), "Shared trainer palette"


def pokemon_palette_choices(root, table="SuperPalettes"):
    constants = root / "constants/palette_constants.asm"
    if not constants.is_file():
        return {}
    names = set(re.findall(r"(?m)^\s*const\s+(PAL_[A-Z0-9_]+)\b", constants.read_text()))
    entries = sgb_palette_entries(root, table)
    return {name: colors for name, colors in entries if name in names}


def sgb_map_palette(root, tileset, map_name, entries):
    by_name = {name: i for i, (name, _) in enumerate(entries) if name}
    # Palette constants are authoritative even if RGB comments are absent.
    index = 0
    for line in asm_lines(root / "constants/palette_constants.asm"):
        if line == "const_def":
            index = 0
        elif (m := re.fullmatch(r"const\s+(\w+)", line)):
            if m[1].startswith("PAL_"):
                by_name[m[1]] = index
            index += 1

    def named(name, reason):
        return by_name[name], reason
    if tileset == "cemetery":
        return named("PAL_GRAYMON", "cemetery")
    if tileset == "cavern":
        return named("PAL_CAVE", "cavern")
    if not map_name:
        return named("PAL_ROUTE", "base tileset; choose a map")
    ids = {k: v[1] for k, v in map_ids(root).items()}
    headers = {}
    for path in (root / "data/maps/headers").glob("*.asm"):
        for line in asm_lines(path):
            m = re.match(r"map_header\s+(\w+)\s*,\s*(\w+)\s*,", line)
            if m:
                headers[m[1]] = m[2]
                break
    constant = headers[map_name]
    mid = ids[constant]
    # Retail constants place routes directly after cities, and interiors after routes.
    # Resolve boundary aliases from source when present; otherwise use canonical first maps.
    boundaries = {}
    count = 0
    for line in asm_lines(root / "constants/map_constants.asm"):
        m = re.match(r"map_const\s+(\w+)\s*,", line)
        if m and m[1] in ids:
            count = ids[m[1]] + 1
        m = re.match(r"(?:DEF\s+)?(NUM_CITY_MAPS|FIRST_INDOOR_MAP)\s+EQU\s+(\w+)", line)
        if m:
            val = m[2]
            if val == "const_value":
                boundaries[m[1]] = count
            elif val in ids:
                boundaries[m[1]] = ids[val]
            elif val.isdecimal():
                boundaries[m[1]] = int(val)
    cities = boundaries.get("NUM_CITY_MAPS", ids.get("ROUTE_1"))
    indoor = boundaries.get("FIRST_INDOOR_MAP", ids.get("REDS_HOUSE_1F"))
    if cities is None or indoor is None:
        raise ValueError("Unknown city/indoor boundaries")
    if mid < indoor:
        return (mid + 1, "town map ID + 1") if mid < cities else named("PAL_ROUTE", "route")
    if constant == "LORELEIS_ROOM":
        return 1, "Lorelei room"
    if constant == "BRUNOS_ROOM" or (ids.get("CERULEAN_CAVE_2F", 256) <= mid <= ids.get("CERULEAN_CAVE_1F", - 1)):
        return named("PAL_CAVE", "cave or Bruno")
    # Reverse warp graph approximates wLastMap using possible outdoor entrances.
    incoming = {}
    for name, src in headers.items():
        path = root / "data/maps/objects" / (name + ".asm")
        if not path.exists():
            continue
        for line in asm_lines(path):
            m = re.match(r"warp_event\s+[^,]+,\s*[^,]+,\s*(\w+)\s*,", line)
            if m and m[1] in ids:
                incoming.setdefault(m[1], set()).add(src)
    pending = [constant]
    seen = set()
    origins = set()
    while pending:
        node = pending.pop()
        if node in seen:
            continue
        seen.add(node)
        if node in ids and ids[node] < indoor:
            origins.add(ids[node])
            continue
        pending.extend(incoming.get(node, ()))
    choices = {v + 1 if v < cities else by_name["PAL_ROUTE"] for v in origins}
    if len(choices) == 1:
        return choices.pop(), "inherited outdoor palette (warp inference)"
    return named("PAL_ROUTE", "interior origin ambiguous; select palette manually")


def map_stages(root, entries, *, context_preview=False):
    stages = (["SGB Auto"] if entries else []) + ["DMG grayscale", "DMG green"]
    for i, (name, _) in enumerate(entries):
        label = f"SGB palette {i:02X}"
        if name or context_preview:
            label += f" | {name or 'Palette'}"
        stages.append(label)
    return stages


def map_colors(root, tileset, stage, map_name=None, *, context_preview=False, entries=None):
    if entries is None:
        entries = sgb_palette_entries(root)
    if stage == "SGB Auto":
        index, reason = sgb_map_palette(root, tileset, map_name, entries)
        if not 0 <= index < len(entries):
            raise ValueError("Palette index outside source table")
        name, colors = entries[index]
        return [colors] * 8, f"SGB Auto | {name or f'{index:02X}'} | {reason}"
    if stage.startswith("SGB palette "):
        colors = entries[int(stage.split()[2], 16)][1]
        return [colors] * 8, stage + " | single-palette preview, not SGB screen regions"
    return [DMG_GREEN if stage == "DMG green" else DMG] * 8, stage


def preview_map_colors(root, tileset, stage, map_name, entries):
    try:
        colors, source = map_colors(root, tileset, stage, map_name, entries=entries)
    except (OSError, ValueError, KeyError, IndexError) as exc:
        if stage != "SGB Auto":
            raise
        colors, source = [DMG] * 8, "SGB Auto unavailable: " + str(exc)
    return colors, source, [], False


def sprite_preview_colors(root, path, map_name, tileset, stage, entries, **edits):
    colors, _ = map_colors(root, tileset, stage, map_name, entries=entries)
    if stage == "SGB Auto":
        return colors[0], "Map-dependent SGB preview (approximate)"
    if stage.startswith("SGB palette "):
        return colors[0], "Single SGB palette preview"
    return colors[0], stage
