"""Source edits for the Space World '97 assembly tables."""

from dataclasses import dataclass
import re

from .map_data import resize_blocks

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


def rows(raw, widths):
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
    return rows(raw, {key: len(fields) for key, fields in EVENT_FIELDS.items()})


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
    dimension_rows = rows(dim_src, {"map_const": 3})
    row, = [row for row in dimension_rows if row.values[0] == entry.constant]
    updated = replace_row(dim_src, row, (entry.constant, str(width), str(height)))
    changes = {entry.layout: (raw, data), dim_path: (dim_src, updated)}

    for owner, owner_map in maps.items():
        path = map_script(root, owner)
        original = path.read_bytes()
        script = original
        for connection in rows(original, {"connection": 4}):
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
    for spawn in rows(original, {"spawn": 3}):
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
    connections = rows(raw, {"connection": 4})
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
    return [row for row in rows(raw, {"landmark": 2}) if row.label.startswith("LANDMARK_")]


def check_landmark(values):
    x, y = map(literal, values)
    if not (0 <= x < 160 and 0 <= y < 104):
        raise ValueError("Landmark position must be inside the 160 × 104 town map.")


def connection_changes(root, maps, owner, direction, target, offset):
    path = map_script(root, owner)
    raw = path.read_bytes()
    current = next((row for row in rows(raw, {"connection": 4}) if row.values[0] == direction), None)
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
        if any(row.values[:2] == (OPPOSITE[direction], owner) for row in rows(old_raw, {"connection": 4})):
            changes[old_path] = (old_raw, set_connection(old_raw, OPPOSITE[direction], "", "", 0))
    if target:
        target_path = map_script(root, target)
        target_raw = target_path.read_bytes()
        reciprocal = next((row for row in rows(target_raw, {"connection": 4})
                           if row.values[0] == OPPOSITE[direction]), None)
        if reciprocal and reciprocal.values[1] != owner:
            raise ValueError(f"{target} already connects {OPPOSITE[direction]} to {reciprocal.values[1]}.")
        changes[target_path] = (target_raw, set_connection(
            target_raw, OPPOSITE[direction], owner, maps[owner].constant, -offset))
    growth = {}
    for script, (before, after) in changes.items():
        size = 12 * (len(rows(after, {"connection": 4})) - len(rows(before, {"connection": 4})))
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
    from collections import Counter

    from PIL import Image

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
    listing = [row for row in rows(maps_src, {"map": 4}) if row.values[0] == name]
    dimension = [row for row in rows(constants_src, {"map_const": 3}) if row.values[0] == constant]
    if len(listing) != 1 or len(dimension) != 1:
        raise ValueError("Could not identify a single map-group entry.")
    map_line, const_line = listing[0].line, dimension[0].line
    map_end = next((i for i in range(map_line + 1, len(map_table))
                    if re.match(r"^MapGroup_\w+:", map_table[i])), len(map_table))
    const_end = next((i for i in range(const_line + 1, len(dimension_table))
                      if dimension_table[i].split(";", 1)[0].strip() == "endgroup"), None)
    if const_end is None:
        raise ValueError("Could not identify the end of the map constant group.")
    map_end = max(row.line for row in rows(maps_src, {"map": 4}) if map_line <= row.line < map_end) + 1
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
    from .graphics import sprite_png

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
    table_rows = rows(paths[1], {"overworld_sprite": 2})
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
    table = rows(old, {"map": 4})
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
