"""Read-only disassembly source validation."""

import re
from collections import Counter

from .graphics import source_tiles
from .map_data import (
    ConnectionHeader,
    OPPOSITE,
    blockset_name,
    map_ids,
    map_layouts,
    parse_events,
    resize_limits,
)
from .profiles import get_game
from .source_io import asm_lines
from .tilesets import TILESET_IDS


def validate_project(root, profile):
    """Read-only checks of literal source structures; not an RGBDS assembler."""
    game = get_game(profile)
    features = game.FEATURES
    issues = []
    maps = {}
    by_constant = {}
    events = {}
    blocksets = {}

    def add(level, where, detail):
        issues.append((level, str(where), detail))
    try:
        ids = map_ids(root)
        layouts = map_layouts(root)
        dims = {m[1]: (int(m[2]), int(m[3])) for l in asm_lines(root / "constants/map_constants.asm") if (m := re.match(r"map_const\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)\b", l))}
    except(OSError, ValueError) as exc:
        return [("Error", "Map constants", str(exc))], 0
    bank_check = getattr(game, "validate_bank_tables", None)
    if bank_check:
        try:
            bank_check(root)
        except (OSError, ValueError) as exc:
            add("Error", "Map bank tables", str(exc))
    weather_check = getattr(game, "validate_weather_sources", None)
    if weather_check:
        try:
            weather_check(root)
        except (OSError, ValueError) as exc:
            add("Error", "Weather source tables", str(exc))
    try:
        capacity, padding = resize_limits(root)
    except(OSError, ValueError):
        capacity = None
    for p in sorted((root / "gfx/blocksets").glob("*.bst")):
        try:
            data = p.read_bytes()
            blocksets[p.stem] = len(data) // 16
            if not data or len(data) % 16 or len(data) > 4096:
                add("Error", p.name, "Blockset must contain 1–256 complete 16-byte blocks.")
            if features.tile_attributes:
                attr = p.with_suffix(".attr")
                if not attr.exists():
                    add("Error", p.name, "Missing matching attribute file.")
                elif attr.stat().st_size != len(data):
                    add("Error", p.name, "BST / ATTR lengths do not match.")
            for bank in range(2 if features.tile_attributes else 1):
                png = root / "gfx/tilesets" / (p.stem + ("_bank1" if bank else "") + ".png")
                if not png.exists():
                    add("Warning", p.name, "Missing source PNG: " + png.name)
                else:
                    try:
                        source_tiles(png)
                    except(OSError, ValueError) as exc:
                        add("Error", png.name, str(exc))
        except OSError as exc:
            add("Error", p.name, str(exc))
    for path in sorted((root / "data/maps/headers").glob("*.asm")):
        try:
            raw = path.read_text()
            match = re.search(r"(?m)^[ \t]*map_header\s+(\w+)\s*,\s*(\w+)\s*,\s*(\w+)(?=\s*(?:,|;|$))", raw)
            if not match:
                add("Warning", path.name, "Unsupported header syntax; skipped.")
                continue
            name, constant, ts = match.groups()
            if constant not in dims or constant not in ids:
                add("Error", name, "Map constant or dimensions missing: " + constant)
                continue
            if name in maps or constant in by_constant:
                add("Error", name, "Duplicate map name or constant.")
                continue
            w, h = dims[constant]
            maps[name] = (constant, w, h, ts, path)
            by_constant[constant] = name
            if not w or not h:
                add("Warning", name, "Zero-sized map; skipped.")
                continue
            if capacity is not None and (w + 2 * padding) * (h + 2 * padding) > capacity:
                add("Error", name, "Padded dimensions exceed overworld buffer.")
            tsname = blockset_name(root, ts) if ts in TILESET_IDS else None
            count = blocksets.get(tsname)
            if count is None:
                add("Warning", name, "Tileset blockset not recognised: " + ts)
            blk = layouts.get(name, root / "maps" / (name + ".blk"))
            if not blk.exists():
                add("Warning", name, "No same-name .blk file; may use shared layout.")
            else:
                data = blk.read_bytes()
                if len(data) != w * h:
                    add("Error", name, f"Layout has {len(data)} bytes; expected {w*h}.")
                if count is not None:
                    bad = sorted(set(b for b in data if b >= count))
                    if bad:
                        add("Error", name, "Undefined block IDs: " + ", ".join(f"${b:02X}" for b in bad))
            obj = root / "data/maps/objects" / (name + ".asm")
            script = root / "scripts" / (name + ".asm")
            if not script.exists():
                add("Warning", name, "No same-name script; may use a shared script.")
            if not obj.exists():
                add("Warning", name, "No same-name object file; events not checked.")
                continue
            rawobj = obj.read_bytes()
            border = re.search(r"(?m)^" + re.escape(name) + r"_Object::?[ \t]*\n[ \t]*db[ \t]+(\$[0-9a-fA-F]+|\d+)\b", rawobj.decode())
            if border and count is not None and int(border[1].replace("$", "0x"), 0) >= count:
                add("Error", name, "Border block is undefined.")
            try:
                ev = parse_events(rawobj)
            except(ValueError, UnicodeError) as exc:
                add("Warning", name, "Event parsing skipped: " + str(exc))
                continue
            events[name] = ev
            counts = Counter(e[1] for e in ev)
            limits = {"warp_event": 32, "bg_event": 16, "object_event": 16}
            limitpath = root / "constants/map_data_constants.asm"
            if limitpath.exists():
                for k, symbol in zip(limits, ("MAX_WARP_EVENTS", "MAX_BG_EVENTS", "MAX_OBJECT_EVENTS")):
                    m = re.search(r"(?m)^\s*DEF " + symbol + r" EQU (\d+)\b", limitpath.read_text())
                    if m:
                        limits[k] = int(m[1])
            for kind, n in counts.items():
                if n > limits[kind]:
                    add("Error", name, f"{kind}: {n} exceeds limit {limits[kind]}.")
            for line, kind, n, args, x, y in ev:
                if not (0 <= x < w * 2 and 0 <= y < h * 2):
                    add("Error", name, f"{kind} #{n} outside map at ({x}, {y}).")
                if kind == "object_event" and args[3] not in ("WALK", "STAY"):
                    add("Warning", name, f"NPC #{n}: unusual movement {args[3]}.")
        except(OSError, ValueError, KeyError, UnicodeError) as exc:
            add("Warning", path.name, "Scan incomplete: " + str(exc))
    for name, ev in events.items():
        for _, kind, n, args, x, y in ev:
            if kind != "warp_event":
                continue
            dest = args[2]
            if dest in ("LAST_MAP", "-1", "$ff", "$FF", "255"):
                continue
            if dest not in ids:
                add(
                    "Warning" if re.fullmatch(r"\$[0-9a-fA-F]+|\d+", dest) else "Error",
                    name,
                    f"Warp #{n}: unknown or numeric destination {dest}."
                )
                continue
            group = args[4] if len(args) == 5 else ids[maps[name][0]][0]
            if ids[dest][0] != group:
                add("Error", name, f"Warp #{n}: destination {dest} is in a different map group.")
                continue
            target = by_constant.get(dest)
            if target not in events:
                add("Warning", name, f"Warp #{n}: destination events unavailable ({dest}).")
                continue
            try:
                idx = int(args[3].replace("$", "0x"), 0)
            except ValueError:
                add("Warning", name, f"Warp #{n}: symbolic warp index not checked.")
                continue
            if not 1 <= idx <= sum(e[1] == "warp_event" for e in events[target]):
                add("Error", name, f"Warp #{n}: destination warp {idx} absent in {target}.")
    headers = {}
    for name, (_, w, h, ts, path) in maps.items():
        try:
            headers[name] = ConnectionHeader(path)
        except(ValueError, OSError) as exc:
            add("Warning", name, "Connection syntax not checked: " + str(exc))
    for name, a in headers.items():
        for direction, (target, const, offset) in a.connections.items():
            if target not in headers:
                add("Warning", name, f"{direction}: destination header unavailable ({target}).")
                continue
            b = headers[target]
            if b.constant != const:
                add("Error", name, f"{direction}: destination constant does not match {target}.")
            if ids[a.constant][0] != ids[b.constant][0]:
                add("Error", name, f"{direction}: cross-group connection.")
            if a.tileset != b.tileset:
                add("Warning", name, f"{direction}: different tileset from {target}.")
            other = b.connections.get(OPPOSITE[direction])
            if other != (name, a.constant, - offset):
                add("Warning", name, f"{direction}: missing or asymmetric reciprocal connection.")
            axis = 1 if direction in ("north", "south") else 2
            al, bl = maps[name][axis], maps[target][axis]
            if min(al, offset + bl) <= max(0, offset):
                add("Error", name, f"{direction}: map edges do not overlap.")
    if not maps:
        add("Warning", "Project", "No supported map headers found.")
    return sorted(issues, key=lambda i: (i[0] != "Error", i[1], i[2])), len(maps)
