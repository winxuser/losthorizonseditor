"""Map catalog, source changes, connections, and events."""

import re

from .profiles import grouped_map_engine, initial_map_group
from .source_io import asm_lines, incbin_labels
from .tilesets import NAMES, TILESET_IDS


def map_ids(root):
    ids = {}
    group = initial_map_group(root)
    index = 0
    macro = False
    for line in asm_lines(root / "constants/map_constants.asm"):
        if line.startswith("MACRO "):
            macro = True
            continue
        if line == "ENDM":
            macro = False
            continue
        if macro:
            continue
        m = re.fullmatch(r"new_map_group\s+(\w+)", line)
        if m:
            group = m[1]
            index = 0
            continue
        m = re.match(r"map_const\s+(\w+)\s*,", line)
        if m:
            ids[m[1]] = (group, index)
            index += 1
            continue
        m = re.fullmatch(r"const_skip(?:\s+(.+))?", line)
        if m:
            index += int(m[1].replace("$", "0x"), 0) if m[1] else 1
            continue
        m = re.fullmatch(r"(?:const_def|const_next)\s+(.+)", line)
        if m:
            index = int(m[1].replace("$", "0x"), 0)
            continue
        if line == "const_def":
            index = 0
    return ids


def blockset_name(root, ts):
    if ts == "MART" and not (root / "gfx/blocksets/mart.bst").exists() and (root / "gfx/blocksets/pokecenter.bst").exists():
        return "pokecenter"
    return NAMES[TILESET_IDS.index(ts)]


def map_layouts(root):
    return {label.removesuffix("_Blocks"): path for label, path in incbin_labels(root, "maps.asm").items()
            if label.endswith("_Blocks") and path.suffix == ".blk"}


def map_catalog(root):
    layouts = map_layouts(root)
    dims = {}
    for line in asm_lines(root / "constants/map_constants.asm"):
        m = re.match(r"map_const\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)\b", line)
        if m:
            dims[m[1]] = int(m[2]), int(m[3])
    result = {}
    for h in sorted((root / "data/maps/headers").glob("*.asm")):
        for line in asm_lines(h):
            m = re.match(r"map_header\s+(\w+)\s*,\s*(\w+)\s*,\s*(\w+)(?=\s*(?:,|;|$))", line)
            if not m:
                continue
            name, constant, ts = m.groups()
            if ts not in TILESET_IDS or constant not in dims:
                continue
            path = layouts.get(name, root / "maps" / (name + ".blk"))
            w, hgt = dims[constant]
            if path.is_file() and w > 0 and hgt > 0 and path.stat().st_size == w * hgt:
                result[name] = (path, w, hgt, blockset_name(root, ts))
    return result


def map_source_settings(root, name):
    catalog = map_catalog(root)
    path, w, h, ts = catalog[name]
    header = ConnectionHeader(root / "data/maps/headers" / (name + ".asm"))
    group, index = map_ids(root)[header.constant]

    def rows(file, label, opcode):
        data = (root / file).read_text()
        m = re.search(r"(?m)^" + label + r"::?[ \t]*\n", data)
        if not m:
            raise ValueError("Missing table " + label)
        result = []
        for line in data[m.end():].splitlines():
            code = line.split(";", 1)[0].strip()
            if not code or code.startswith("table_width "):
                continue
            if not code.startswith(opcode + " "):
                break
            result.append(code[len(opcode) + 1:].strip())
        return result
    prefix = "Region2" if group == "MAPGROUP_REGION_2" else ""
    music = rows("data/maps/songs.asm", prefix + "MapSongBanks", "db")[index]
    obj = (root / "data/maps/objects" / (name + ".asm")).read_bytes()
    m = re.search(r"(?m)^" + re.escape(name) + r"_Object::?[ \t]*\n[ \t]*db[ \t]+(\$[0-9a-fA-F]+|\d+)\b", obj.decode())
    if not m:
        raise ValueError("Cannot identify border block.")
    border = int(m[1].replace("$", "0x"), 0)
    outdoor = rows("data/maps/town_map_entries.asm", prefix + "ExternalMapEntries", "outdoor_map")
    settings = {
        "width": w,
        "height": h,
        "tileset": header.tileset,
        "music": music,
        "border": border,
        "group": group,
        "outdoor": index < len(outdoor),
        "constant": header.constant,
        "data": path.read_bytes(),
        "objects": obj
    }
    if not grouped_map_engine(root):
        boundary = map_ids(root).get("REDS_HOUSE_1F")
        if boundary is not None:
            settings["outdoor"] = index < boundary[1]
    if settings["outdoor"]:
        x, y, label = [v.strip() for v in outdoor[index].split(",")]
        settings.update(
            x=int(x),
            y=int(y),
            sprites=rows("data/maps/sprite_sets.asm", prefix + "MapSpriteSets", "db")[index]
        )
    return settings


def map_music_choices(root):
    return sorted(set(re.findall(r"(?m)^\s*db\s+(MUSIC_\w+\s*,\s*(?:BANK\(\w+\)|\w+|\$[0-9a-fA-F]+))\s*(?:;[^\n]*)?$", (root / "data/maps/songs.asm").read_text())))


def resize_blocks(data, w, h, west, east, north, south, fill, capacity=1300, border=3):
    nw = w + west + east
    nh = h + north + south
    if min(nw, nh) < 1 or max(nw, nh) > 127 or (nw + 2 * border) * (nh + 2 * border) > capacity:
        raise ValueError("New dimensions exceed map buffer or coordinate limits.")
    if len(data) != w * h or not 0 <= fill < 256:
        raise ValueError("Invalid map or fill block.")
    if max(0, - west) + max(0, - east) >= w or max(0, - north) + max(0, - south) >= h:
        raise ValueError("Resize must retain part of the original map.")
    out = bytearray([fill]) * (nw * nh)
    for y in range(h):
        for x in range(w):
            if 0 <= x + west < nw and 0 <= y + north < nh:
                out[(y + north) * nw + x + west] = data[y * w + x]
    return bytes(out), nw, nh


def resize_limits(root):
    wram = (root / "ram/wram.asm").read_text()
    const = (root / "constants/map_data_constants.asm").read_text()
    a = re.search(r"(?m)^\s*wOverworldMap::\s+ds\s+(\d+)\b", wram)
    b = re.search(r"(?m)^\s*DEF MAP_BORDER EQU (\d+)\b", const)
    if not a or not b:
        raise ValueError("Cannot determine map capacity from source.")
    return int(a[1]), int(b[1])


def resize_plan(root, name, w, h, nw, nh, west, north):
    """Return path -> (original, replacement), preserving unrelated source."""
    layouts = map_layouts(root)
    layout = layouts.get(name, root / "maps" / (name + ".blk"))
    if any(other != name and path == layout for other, path in layouts.items()):
        raise ValueError("This layout is shared by multiple maps. Give this map its own layout before resizing.")
    changes = {}
    warnings = []

    def read(p):
        return p.read_bytes().decode()

    def change(p, old, new):
        if old != new:
            changes[p] = (old.encode(), new.encode())
    header = root / "data/maps/headers" / (name + ".asm")
    old = read(header)
    m = re.search(r"(?m)^\s*map_header\s+" + re.escape(name) + r"\s*,\s*(\w+)\s*,", old)
    if not m:
        raise ValueError("Cannot identify map constant.")
    constant = m[1]
    p = root / "constants/map_constants.asm"
    a = read(p)
    pat = r"(?m)^([ \t]*map_const[ \t]+" + re.escape(constant) + r"[ \t]*,[ \t]*)(\d+)([ \t]*,[ \t]*)(\d+)(?=[ \t]*(?:;|$))"
    matches = list(re.finditer(pat, a))
    if len(matches) != 1 or tuple(map(int, (matches[0][2], matches[0][4]))) != (w, h):
        raise ValueError("Map dimension source does not match open map.")
    change(p, a, re.sub(pat, lambda m: m[1] + str(nw) + m[3] + str(nh), a))
    p = root / "data/maps/objects" / (name + ".asm")
    a = read(p)
    event = r"(?m)^([ \t]*(?:warp_event|bg_event|object_event)[ \t]+)(-?\d+)([ \t]*,[ \t]*)(-?\d+)([ \t]*,)"
    if len(re.findall(event, a)) != len(re.findall(r"(?m)^\s*(?:warp_event|bg_event|object_event)\b", a)):
        raise ValueError("Unrecognised event coordinates; resize refused.")

    def shift(m):
        x = int(m[2]) + 2 * west
        y = int(m[4]) + 2 * north
        if not (0 <= x < nw * 2 and 0 <= y < nh * 2):
            raise ValueError("Resize would crop an NPC, sign or warp: " + m[0])
        return m[1] + str(x) + m[3] + str(y) + m[5]
    change(p, a, re.sub(event, shift, a))
    dims = {m[1]: (int(m[2]), int(m[3])) for m in re.finditer(r"(?m)^\s*map_const\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)", read(root / "constants/map_constants.asm"))}
    dirs = {"north": "south", "south": "north", "west": "east", "east": "west"}
    conn = r"(?m)^([ \t]*connection[ \t]+)(north|south|west|east)([ \t]*,[ \t]*)(\w+)([ \t]*,[ \t]*)(\w+)([ \t]*,[ \t]*)(-?\d+)(?=[ \t]*(?:;|$))"
    outgoing = {}
    incoming = set()
    for p in sorted(header.parent.glob("*.asm")):
        a = read(p)
        if p != header and not re.search(r"\b" + re.escape(name) + r"\s*,\s*" + re.escape(constant) + r"\b", a):
            continue
        owner = re.search(r"(?m)^\s*map_header\s+(\w+)\s*,\s*(\w+)\s*,", a)
        if not owner:
            raise ValueError("Unrecognised connected header: " + p.name)
        if len(re.findall(conn, a)) != len(re.findall(r"(?m)^\s*connection\b", a)):
            raise ValueError("Unsupported connection syntax.")

        def adjust(m):
            direction, target, tc = m[2], m[4], m[6]
            offset = int(m[8])
            if p != header and target != name:
                return m[0]
            horizontal = direction in ("north", "south")
            delta = west if horizontal else north
            if p == header:
                outgoing[(direction, target)] = offset
                current = (nw, nh)
                other = dims[tc]
                new = offset + delta
                # Added/cropped depth shifts the actual crossing location.
                depth = {
                    "north": north,
                    "south": nh - h - north,
                    "west": west,
                    "east": nw - w - west
                }[direction]
                if depth:
                    warnings.append("Review " + direction + " crossing: boundary moved " + str(depth) + " blocks.")
            else:
                if tc != constant:
                    raise ValueError("Connection target constant mismatch.")
                incoming.add((dirs[direction], owner[1], - offset))
                current = dims[owner[2]]
                other = (nw, nh)
                new = offset - delta
            length = current[0 if horizontal else 1]
            target_len = other[0 if horizontal else 1]
            if other[1 if horizontal else 0] < 3:
                raise ValueError("Connected map must retain a three-block connection strip.")
            src = max(0, - (new + 3)) if new + 3 < 2 else 0
            span = min(length + 3 - new, target_len) - src
            if not - 63 <= new <= 63 or span <= 0 or min(length, new + target_len) <= max(0, new):
                raise ValueError("Resize invalidates connection in " + p.name)
            return "".join(m[i] for i in range(1, 8)) + str(new) if new != offset else m[0]
        new = re.sub(conn, adjust, a)
        change(p, a, new)
    for (direction, target), off in outgoing.items():
        if (direction, target, off) not in incoming:
            raise ValueError("Missing or mismatched reciprocal connection: " + target)
    if any((direction, target) not in outgoing for direction, target, off in incoming):
        raise ValueError("Unmatched incoming connection.")
    warnings.append("Review scripts/" + name + ".asm, external map references, spawn coordinates and scripted movements. No script coordinates are rewritten.")
    return changes, warnings


DIRECTIONS = ("north", "south", "west", "east")


OPPOSITE = dict(zip(DIRECTIONS, ("south", "north", "east", "west")))


class ConnectionHeader:

    def __init__(self, path):
        self.path = path
        self.raw = path.read_bytes()
        self.lines = self.raw.decode().splitlines(keepends=True)
        self.connections = {}
        self.indices = {}
        matches = []
        for i, line in enumerate(self.lines):
            code = line.split(";", 1)[0].strip()
            m = re.fullmatch(r"map_header\s+(\w+)\s*,\s*(\w+)\s*,\s*(\w+)(?:\s*,\s*(.+))?", code)
            if m:
                matches.append((i, m.groups()))
            if code.startswith("connection "):
                m = re.fullmatch(r"connection\s+(north|south|west|east)\s*,\s*(\w+)\s*,\s*(\w+)\s*,\s*(-?\d+)", code)
                if not m or m[1] in self.connections:
                    raise ValueError("Unsupported or duplicate connection: " + path.name)
                self.connections[m[1]] = (m[2], m[3], int(m[4]))
                self.indices[m[1]] = i
        if len(matches) != 1:
            raise ValueError("Unsupported map_header: " + path.name)
        self.index, (self.name, self.constant, self.tileset, flags) = matches[0]
        expected = set(self.connections)
        self.implicit_flags = flags is None
        found = expected if self.implicit_flags else set() if flags == "0" else {v.strip().lower() for v in flags.split("|")}
        if found != expected:
            raise ValueError("Header flags do not match connections: " + path.name)
        if list(self.connections) != [d for d in DIRECTIONS if d in self.connections]:
            raise ValueError("Noncanonical connection order: " + path.name)

    def replacement(self, connections):
        if connections == self.connections:
            return self.raw
        line = self.lines[self.index]
        body, sep, comment = line.rstrip("\r\n").partition(";")
        parts = body.split(",")
        trailing = re.search(r"\s*$", parts[- 1])[0]
        if not self.implicit_flags:
            parts[- 1] = " " + (" | ".join(d.upper() for d in DIRECTIONS if d in connections) or "0") + trailing
        end = line[len(line.rstrip("\r\n")):] or "\n"
        new = ",".join(parts) + (sep + comment if sep else "") + end
        indent = re.match(r"\s*", line)[0]
        # Preserve untouched connection lines and comments.
        for d in DIRECTIONS:
            if d not in connections:
                continue
            if d in self.indices:
                original = self.lines[self.indices[d]]
                if connections[d] == self.connections[d]:
                    new += original
                    continue
                t, c, o = connections[d]
                body, sep, comment = original.rstrip("\r\n").partition(";")
                new += indent + f"connection {d}, {t}, {c}, {o}" + (" " + sep + comment if sep else "") + end
            else:
                t, c, o = connections[d]
                new += indent + f"connection {d}, {t}, {c}, {o}" + end
        return "".join(new if i == self.index else l for i, l in enumerate(self.lines) if i not in self.indices.values()).encode()


def connection_plan(root, source, direction, target, offset, remove=False):
    catalog = map_catalog(root)
    ids = map_ids(root)
    if source not in catalog or target not in catalog or source == target:
        raise ValueError("Select two different recognised maps.")
    a = ConnectionHeader(root / "data/maps/headers" / (source + ".asm"))
    b = ConnectionHeader(root / "data/maps/headers" / (target + ".asm"))
    opposite = OPPOSITE[direction]
    ac = dict(a.connections)
    bc = dict(b.connections)
    old = ac.get(direction)
    other = bc.get(opposite)
    if old and old[:2] != (target, b.constant):
        raise ValueError("This edge is occupied. Remove its existing connection first.")
    if other and other[:2] != (source, a.constant):
        raise ValueError("Neighbour edge is occupied.")
    if bool(old) != bool(other) or (old and old[2] != - other[2]):
        raise ValueError("Existing connection is not reciprocal; repair manually first.")
    if remove:
        if not old:
            raise ValueError("No matching connection to remove.")
        del ac[direction]
        del bc[opposite]
    else:
        if ids[a.constant][0] != ids[b.constant][0]:
            raise ValueError("Cross-group connections are not supported.")
        if a.tileset != b.tileset:
            raise ValueError("Maps must use the same tileset ID for seamless connections.")
        aw, ah = catalog[source][1:3]
        bw, bh = catalog[target][1:3]
        horizontal = direction in ("north", "south")
        al, bl = (aw, bw) if horizontal else (ah, bh)
        if min(ah, bh) < 3 and horizontal or min(aw, bw) < 3 and not horizontal:
            raise ValueError("Both maps need a three-block border strip.")
        if not - 63 <= offset <= 63 or min(al, offset + bl) <= max(0, offset):
            raise ValueError("Offset must leave overlapping map edges.")
        for length, target_len, new in ((al, bl, offset), (bl, al, - offset)):
            src = max(0, - (new + 3)) if new + 3 < 2 else 0
            if min(length + 3 - new, target_len) - src <= 0:
                raise ValueError("Invalid connection strip.")
        ac[direction] = (target, b.constant, offset)
        bc[opposite] = (source, a.constant, - offset)
    return {h.path: (h.raw, new) for h, conns in ((a, ac), (b, bc)) if (new := h.replacement(conns)) != h.raw}


EVENT_FIELDS = {
    "warp_event": ("X", "Y", "Destination map", "Destination warp", "Destination group"),
    "bg_event": ("X", "Y", "Text ID"),
    "object_event": (
        "X",
        "Y",
        "Sprite",
        "Movement",
        "Facing",
        "Text ID",
        "Item / trainer class",
        "Trainer number"
    )
    }


def parse_events(raw):
    events = []
    counts = {}
    for i, line in enumerate(raw.decode().splitlines(keepends=True)):
        m = re.match(r"^([ \t]*)(warp_event|bg_event|object_event)[ \t]+([^;\r\n]+)", line)
        if not m:
            continue
        kind = m[2]
        args = tuple(v.strip() for v in m[3].split(","))
        if len(args) not in {"warp_event": (4, 5), "bg_event": (3,), "object_event": (6, 7, 8)}[kind]:
            raise ValueError("Unsupported event on line " + str(i + 1))
        try:
            x, y = (int(v.replace("$", "0x"), 0) for v in args[:2])
        except ValueError:
            raise ValueError("Nonliteral event coordinates on line " + str(i + 1))
        counts[kind] = counts.get(kind, 0) + 1
        events.append((i, kind, counts[kind], args, x, y))
    return events


def event_symbols(root, prefix):
    names = set()
    for path in (root / "constants").glob("*.asm"):
        for line in asm_lines(path):
            m = re.match(r"(?:const|const_export|DEF|REDEF)\s+(" + prefix + r"\w+)\b", line)
            if m:
                if not m[1].startswith("SPRITE_UNUSED_STUDIO_"):
                    names.add(m[1])
    return sorted(names)


def outdoor_sprite_choices(root, name):
    """Return safe shared sprite IDs, or None for indoor maps."""
    header = root / "data/maps/headers" / (name + ".asm")
    m = re.search(r"(?m)^\s*map_header\s+\w+\s*,\s*(\w+)", header.read_text())
    if not m:
        raise ValueError("Map header not recognised.")
    group, index = map_ids(root)[m[1]]
    table = "Region2MapSpriteSets" if group == "MAPGROUP_REGION_2" else "MapSpriteSets"
    path = root / "data/maps/sprite_sets.asm"
    if not path.exists():
        raise ValueError("Sprite set table unavailable.")
    rows = []
    sets = {}
    splits = {}
    section = None
    current = None
    for line in path.read_text().splitlines():
        code, _, comment = line.partition(";")
        code = code.strip()
        comment = comment.strip()
        if re.fullmatch(r"\w+::?", code):
            section = code.rstrip(":")
            current = None
            continue
        if section == "SpriteSets" and not code and re.fullmatch(r"SPRITESET_\w+", comment):
            current = comment
            sets[current] = []
            continue
        if not code.startswith("db "):
            continue
        vals = [v.strip() for v in code[3:].split(",")]
        if section == table:
            rows.extend(vals)
        elif section == "SplitMapSpriteSets" and len(vals) == 4:
            key = comment.split()[0] if comment else ""
            splits[key] = vals[2:]
        elif section == "SpriteSets" and current:
            sets[current].extend(vals)
    if index >= len(rows):
        # A complete table normally ends at FIRST_INDOOR_MAP; distinguish an
        # unsupported/empty table from a verified indoor map where possible.
        constants = root / "constants/map_constants.asm"
        boundary = "FIRST_REGION2_INDOOR_MAP" if group == "MAPGROUP_REGION_2" else "FIRST_INDOOR_MAP"
        group_now = initial_map_group(root)
        count = 0
        for line in asm_lines(constants):
            m = re.fullmatch(r"new_map_group\s+(\w+)", line)
            if m:
                group_now = m[1]
                count = 0
                continue
            if group_now != group:
                continue
            if re.match(r"map_const\s+\w+\s*,", line):
                count += 1
            if re.match(r"DEF\s+" + boundary + r"\b", line):
                if index < count:
                    raise ValueError("Outdoor map has no sprite set entry.")
                return None
        if not rows:
            raise ValueError("Empty sprite set table.")
        return None
    key = rows[index]
    if key in sets:
        return sorted(set(sets[key]))
    if key in splits:
        return sorted(set(sets[splits[key][0]]) & set(sets[splits[key][1]]))
    raise ValueError("Unrecognised outdoor sprite set " + key)


def event_choices(root, name, kind, args):
    if kind == "object_event":
        sprites = outdoor_sprite_choices(root, name)
        if sprites is None:
            sprites = event_symbols(root, "SPRITE_")
        facing = ["NONE", "ANY_DIR", "UP", "DOWN", "LEFT", "RIGHT", "UP_DOWN", "LEFT_RIGHT"]
        constants = root / "constants/map_object_constants.asm"
        if constants.exists():
            defined = {m[1] for line in asm_lines(constants) if (m := re.match(r"DEF\s+(\w+)\s+EQU\b", line))}
            facing = [v for v in facing if v in defined]
        choices = {2: sprites, 3: ["STAY", "WALK"], 4: facing}
        if len(args) == 7:
            path = root / "constants/item_constants.asm"
            if path.exists():
                choices[6] = sorted(set(m[1] for line in asm_lines(path) if (m := re.match(r"(?:const|const_export)\s+([A-Z][A-Z0-9_]*)\b", line))))
            else:
                choices[6] = []
        if len(args) == 8:
            choices[6] = event_symbols(root, "OPP_")
        return choices
    if kind == "warp_event":
        ids = map_ids(root)
        choices = {2: sorted(ids) + ["LAST_MAP", "-1"]}
        groups = sorted({g for g, _ in ids.values() if g is not None})
        if groups:
            choices[4] = groups
        return choices
    return {}


def validate_event_choices(args, previous, choices):
    for i, allowed in choices.items():
        if i < len(args) and args[i] != previous[i] and args[i] not in allowed:
            raise ValueError("Invalid event property: " + args[i])


def edit_event(raw, line_index, args, width, height):
    old = next((e for e in parse_events(raw) if e[0] == line_index), None)
    if old is None:
        raise ValueError("Event not found.")
    _, kind, _, previous, _, _ = old
    args = tuple(v.strip() for v in args)
    if len(args) != len(previous):
        raise ValueError("Cannot change event type or argument count.")
    for a in args:
        if not re.fullmatch(r"(?:[A-Za-z_][A-Za-z0-9_]*|-?\d+|\$[0-9a-fA-F]+)", a):
            raise ValueError("Use a numeric value or assembly constant.")
    x, y = (int(v.replace("$", "0x"), 0) for v in args[:2])
    if not (0 <= x < width * 2 and 0 <= y < height * 2 and x <= 251 and y <= 251):
        raise ValueError("Event outside map bounds.")
    if kind == "bg_event" and args[2] != previous[2] or kind == "object_event" and args[5] != previous[5]:
        raise ValueError("Text IDs must remain unchanged to preserve script indexing.")
    if kind == "object_event":
        if args[3] not in ("STAY", "WALK") and args[3] != previous[3]:
            raise ValueError("Movement must be STAY or WALK.")
        if args[4] not in (
            "NONE",
            "ANY_DIR",
            "UP",
            "DOWN",
            "LEFT",
            "RIGHT",
            "UP_DOWN",
            "LEFT_RIGHT"
        ) and args[4] != previous[4]:
            raise ValueError("Invalid facing direction.")
    if kind == "warp_event":
        warp = int(args[3].replace("$", "0x"), 0)
        if not 1 <= warp <= 255:
            raise ValueError("Destination warp must be 1–255.")
    if args == previous:
        return raw
    lines = raw.decode().splitlines(keepends=True)
    line = lines[line_index]
    m = re.match(r"^([ \t]*\w+[ \t]+)([^;\r\n]+)", line)
    # Preserve spacing and comments; replace only argument spans.
    pieces = re.split(r"(,)", m[2])
    for i, a in enumerate(args):
        oldarg = pieces[i * 2]
        pieces[i * 2] = re.sub(r"\S(?:.*?\S)?(?=\s*$)", lambda _: a, oldarg, count=1)
    lines[line_index] = m[1] + "".join(pieces) + line[m.end():]
    return "".join(lines).encode()


def append_event(raw, script, map_name, kind, x, y, width, height, template="NPC"):
    """Append without renumbering existing warp or object indices."""
    if not (0 <= x < width * 2 and 0 <= y < height * 2 and x <= 251 and y <= 251):
        raise ValueError("Event outside supported map coordinates.")
    events = parse_events(raw)
    same = [e for e in events if e[1] == kind]
    if len(same) >= {"warp_event": 32, "bg_event": 16, "object_event": 16}[kind]:
        raise ValueError("Event limit reached.")
    lines = raw.decode().splitlines(keepends=True)

    def locate(data, pattern):
        matches = [i for i, l in enumerate(data) if re.match(pattern, l)]
        if len(matches) != 1:
            raise ValueError("Expected one " + pattern + " declaration.")
        return matches[0]
    marker = {
        "warp_event": "def_warp_events",
        "bg_event": "def_bg_events",
        "object_event": "def_object_events"
    }[kind]
    start = locate(lines, r"^\s*" + marker + r"\s*(?:;.*)?$")
    pos = same[- 1][0] + 1 if same else start + 1
    if kind == "warp_event":
        # A self-targeting warp is valid source but must be configured before gameplay.
        args = (str(x), str(y), None, str(len(same) + 1))
        return lines, pos, args, script
    if script is None:
        raise ValueError("Map script is unavailable.")
    sl = script.decode().splitlines(keepends=True)
    head = locate(sl, r"^" + re.escape(map_name) + r"_TextPointers::?\s*(?:;.*)?$")
    if head + 1 >= len(sl) or not re.match(r"^\s*def_text_pointers\s*(?:;.*)?$", sl[head + 1]):
        raise ValueError("Unsupported text pointer table.")
    pointers = []
    for i in range(head + 2, len(sl)):
        m = re.match(r"^\s*dw_const\s+[^,]+,\s*(\w+)\s*(?:;.*)?$", sl[i])
        if m:
            pointers.append((i, m[1]))
        elif sl[i].strip() and not sl[i].lstrip().startswith(";"):
            break
    objects = [e for e in events if e[1] == "object_event"]
    signs = [e for e in events if e[1] == "bg_event"]
    if len(pointers) < len(objects) + len(signs):
        raise ValueError("Text pointer table is incomplete.")
    if any(e[3][5] != pointers[i][1] for i, e in enumerate(objects)):
        raise ValueError("Object text IDs do not follow pointer order; manual editing required.")
    if any(e[3][2] not in [p[1] for p in pointers[len(objects):]] for e in signs):
        raise ValueError("Sign text IDs are not symbolic table entries.")
    prefix = map_name.upper() + "_EDITOR_" + template.upper()
    n = 1
    while prefix + str(n) in raw.decode() or prefix + str(n) in script.decode():
        n += 1
    symbol = prefix + str(n)
    textid = "TEXT_" + symbol
    label = map_name + "Editor" + template.title() + str(n) + "Text"
    insert_index = len(objects) if kind == "object_event" else len(pointers)
    p = pointers[insert_index][0] if insert_index < len(pointers) else pointers[- 1][0] + 1 if pointers else head + 2
    sl.insert(p, f"\tdw_const {label}, {textid}\n")
    sl.extend(["\n", f"{label}:\n", "\ttext_asm\n", "\trst TextScriptEnd\n"])
    if kind == "object_event":
        sprites = {"NPC": "SPRITE_GIRL", "Trainer": "SPRITE_HIKER", "Item": "SPRITE_POKE_BALL"}
        args = (str(x), str(y), sprites[template], "STAY", "NONE", textid)
        const = locate(lines, r"^\s*object_const_def\s*(?:;.*)?$")
        exports = [i for i, l in enumerate(lines) if re.match(r"^\s*const_export\s+", l)]
        if len(exports) != len(objects) or any(i <= const or i >= start for i in exports):
            raise ValueError("Object constant declarations do not match existing objects.")
        at = exports[- 1] + 1 if exports else const + 1
        lines.insert(at, f"\tconst_export {symbol}\n")
        if at <= pos:
            pos += 1
    else:
        args = (str(x), str(y), textid)
    return lines, pos, args, "".join(sl).encode()


def warp_endpoints(root, name, position, catalog):
    if name not in catalog:
        raise ValueError("Unknown map.")
    _, w, h, _ = catalog[name]
    x, y = position
    if not (0 <= x < min(w * 2, 252) and 0 <= y < min(h * 2, 252)):
        raise ValueError("Warp outside map.")
    header = root / "data/maps/headers" / (name + ".asm")
    m = re.search(r"(?m)^[ \t]*map_header\s+\w+\s*,\s*(\w+)\s*,", header.read_text())
    if not m:
        raise ValueError("Unrecognised map header.")
    constant = m[1]
    group, _ = map_ids(root)[constant]
    path = root / "data/maps/objects" / (name + ".asm")
    raw = path.read_bytes()
    events = parse_events(raw)
    lines = raw.decode().splitlines(keepends=True)
    markers = []
    for marker in ("def_warp_events", "def_bg_events"):
        found = [i for i, line in enumerate(lines) if line.split(";", 1)[0].strip() == marker]
        if len(found) != 1:
            raise ValueError("Unsupported event table in " + name)
        markers.append(found[0])
    start, end = markers
    if start >= end:
        raise ValueError("Invalid warp table order.")
    warps = [e for e in events if e[1] == "warp_event"]
    # Do not guess counts for macros, includes, or conditional warp tables.
    if any(line.split(";", 1)[0].strip() and not re.match(r"^[ \t]*warp_event\s+", line) for line in lines[start + 1:end]) or any(not start < e[0] < end for e in warps):
        raise ValueError("Nonliteral warp table in " + name)
    if any(e[4:] == position for e in events):
        raise ValueError("An event already occupies that square in " + name)
    limits = root / "constants/map_data_constants.asm"
    limit = 32
    if limits.exists():
        match = re.search(r"(?m)^\s*DEF MAX_WARP_EVENTS EQU (\d+)\b", limits.read_text())
        if match:
            limit = min(255, int(match[1]))
    if len(warps) >= limit:
        raise ValueError("Warp limit reached in " + name)
    return path, raw, lines, warps[- 1][0] + 1 if warps else start + 1, len(warps) + 1, constant, group


def reciprocal_warp_plan(root, source, source_xy, target, target_xy):
    if source == target:
        raise ValueError("Choose a different destination map.")
    catalog = map_catalog(root)
    a = warp_endpoints(root, source, source_xy, catalog)
    b = warp_endpoints(root, target, target_xy, catalog)
    cross = a[6] != b[6]
    if cross:
        macros = (root / "macros/scripts/maps.asm").read_text()
        if not re.search(r"(?m)^\s*ASSERT\s+_NARG\s*==\s*4\s*\|\|\s*_NARG\s*==\s*5", macros) or "Cross Region Warp Entries" not in macros:
            raise ValueError("Cross-region warp metadata is not supported by this project.")
    changes = {}
    for own, other, xy in ((a, b, source_xy), (b, a, target_xy)):
        path, raw, lines, pos, num, constant, group = own
        args = [str(xy[0]), str(xy[1]), other[5], str(other[4])]
        if cross:
            args.append(other[6])
        lines.insert(pos, "\twarp_event " + ", ".join(args) + "\n")
        changes[path] = (raw, "".join(lines).encode())
    return changes, a[4], b[4]
