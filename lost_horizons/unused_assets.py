"""Audit saved map references and prepare cleanup without renumbering IDs."""

from dataclasses import dataclass
from fnmatch import fnmatchcase
import re
from pathlib import Path

from .graphics import read_sprite, sprite_png
from .map_data import blockset_name
from .source_io import asm_lines, incbin_labels, source_path
from .tilesets import Doc, TILESET_IDS

BLOCK_BYTES = 16
TILE_LIMIT = 96
REFERENCE_NUMBER = re.compile(r"(?<![\w$])(?:\$[0-9a-f]+|0x[0-9a-f]+|\d+)(?!\w)", re.I)
LAYOUT_INCBIN = re.compile(r'\bINCBIN\s+"([^"]+\.blk)"', re.I)
BLOCK_COMMAND = re.compile(r"\b(?:ReplaceTileBlock|wNewTileBlockID|change_?(?:map_?)?block|replace_?(?:map_?)?block)\b", re.I)


def number(value):
    return int(value[1:], 16) if value.startswith("$") else int(value, 16 if value.lower().startswith("0x") else 10)


def literal_ids(text):
    return {number(match[0]) for match in REFERENCE_NUMBER.finditer(text)}


def tileset_links(root):
    """Map engine tileset constants to their blockset and bank 0 sheet."""
    headers = root / "data/tilesets/tileset_headers.asm"
    if not headers.is_file():
        return {}, set(), {}
    labels = incbin_labels(root, "gfx/tilesets.asm")
    constants = root / "constants/tileset_constants.asm"
    names = [line.split()[1] for line in asm_lines(constants)
             if re.fullmatch(r"const\s+\w+", line)] if constants.is_file() else TILESET_IDS
    rows = [line.split(None, 1)[1].split(",") for line in asm_lines(headers)
            if line.startswith("tileset ")]
    if not constants.is_file() and len(rows) <= len(TILESET_IDS):
        names = TILESET_IDS[:len(rows)]
    header_tiles = {tile for row in rows for field in row[1:5]
                    if re.fullmatch(r"\s*(?:\$[\da-fA-F]+|\d+)\s*", field)
                    for tile in (number(field.strip()),)}
    if len(names) != len(rows):
        return {}, header_tiles, {}
    links = {}
    for constant, row in zip(names, rows):
        tileset = row[0].strip()
        blockset = labels.get(tileset + "_Block")
        graphics = labels.get(tileset + "_GFX")
        if blockset and blockset.suffix == ".bst" and graphics and graphics.suffix == ".2bpp":
            links[constant] = blockset, graphics.with_suffix(".png")
    return links, header_tiles, dict(zip(names, (row[0].strip() for row in rows)))


@dataclass
class MapUsage:
    used: dict[Path, set[int]]
    counts: dict[Path, int]
    uncertain: set[int]
    warnings: tuple[str, ...]
    issues: dict[Path, tuple[str, ...]]
    layout_count: int


def index_map_blocks(root, links, labels, layouts, declared_layouts=()):
    """Read each map layout once, then attribute IDs to every owning blockset."""
    used, counts, issues = {}, {}, {}
    referenced_layouts, shadowed_layouts = set(), set()
    missing, cache = [], {}
    constants = root / "constants/map_constants.asm"
    sizes = {}
    if constants.is_file():
        for line in asm_lines(constants):
            row = re.match(r"map_const\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)\b", line)
            if row:
                sizes[row[1]] = int(row[2]) * int(row[3])
    headers = sorted((root / "data/maps/headers").rglob("*.asm"))
    if not headers:
        raise ValueError("No map headers found. Open the root of a supported disassembly.")

    def read_ids(path):
        if path not in cache:
            cache[path] = set(path.read_bytes())
        return cache[path]

    for header in headers:
        for line in asm_lines(header):
            if not line.startswith("map_header "):
                continue
            fields = re.match(r"map_header\s+(\w+)\s*,\s*(\w+)\s*,\s*(\w+)(?=\s*(?:,|$))", line)
            if not fields:
                missing.append(f"Unsupported map header {header.name}")
                continue
            name, map_constant, constant = fields.groups()
            if constant in links:
                target = links[constant][0]
            elif constant in TILESET_IDS and not (root / "data/tilesets/tileset_headers.asm").is_file():
                target = root / "gfx/blocksets" / (blockset_name(root, constant) + ".bst")
            else:
                missing.append(f"{name}: unknown tileset {constant}")
                continue
            if not target.is_file():
                missing.append(f"{name}: blockset not found: {target.name}")
                continue
            direct = root / "maps" / (name + ".blk")
            layout = labels.get(name + "_Blocks", direct)
            if layout != direct:
                # A named file bypassed by an explicit assembly alias is not a live map.
                shadowed_layouts.add(direct)
            counts[target] = counts.get(target, 0) + 1
            ids = used.setdefault(target, set())
            errors = issues.setdefault(target, [])
            if layout.is_file():
                referenced_layouts.add(layout)
                ids.update(read_ids(layout))
                if map_constant in sizes and layout.stat().st_size != sizes[map_constant]:
                    errors.append(f"{name}: map layout length does not match its dimensions")
            else:
                errors.append(f"{name}: missing map layout")
            objects = root / "data/maps/objects" / (name + ".asm")
            lines = asm_lines(objects) if objects.is_file() else []
            border = next((lines[i + 1] for i, row in enumerate(lines[:-1])
                           if row.rstrip(":") == name + "_Object"), "")
            value = re.fullmatch(r"db\s+(\$[\da-fA-F]+|\d+)", border)
            if value:
                ids.add(number(value[1]))
            else:
                errors.append(f"{name}: border block could not be read")

    uncertain = set()
    for path in layouts - referenced_layouts - (shadowed_layouts - set(declared_layouts)):
        if path.is_file():
            # An unregistered layout could belong to any tileset.
            uncertain.update(read_ids(path))
    if not counts:
        missing.append("No supported map headers could be resolved.")
    return MapUsage(used, counts, uncertain, tuple(dict.fromkeys(missing)),
                    {path: tuple(dict.fromkeys(errors)) for path, errors in issues.items()},
                    len(cache))


def map_blocks(root, blockset, links, labels, layouts):
    usage = index_map_blocks(root, links, labels, layouts)
    return (usage.used.get(blockset, set()), usage.uncertain,
            usage.warnings + usage.issues.get(blockset, ()), usage.counts.get(blockset, 0))


def bank1_graphics(root, links):
    """Read the Lost Horizons far-pointer table; never guess shared bank 1 owners."""
    path = root / "data/tilesets/bank1_graphics.asm"
    if not path.is_file() or not links:
        return {}
    lines = asm_lines(path)
    try:
        start = lines.index("TilesetBank1GraphicsPointers::") + 1
        end = lines.index("TilesetBank1GraphicsPointersEnd::", start)
    except ValueError:
        return {}
    rows = [re.fullmatch(r"(?:mbc5_farptr|farptr|dba)\s+(\w+)", line)
            for line in lines[start:end]]
    # links preserves the order of the tileset constants, but may be incomplete.
    _, _, names = tileset_links(root)
    if len(rows) != len(names) or not all(rows):
        return {}
    labels = incbin_labels(root, "gfx/tilesets.asm")
    result = {}
    for constant, row in zip(names, rows):
        binary = labels.get(row[1])
        if binary and binary.suffix == ".2bpp" and constant in links:
            result[constant] = links[constant][0], binary.with_suffix(".png")
    return result


def scoped_tile_table(path, lines, names):
    """Resolve retail collision, door, and warp entries to their tileset constants."""
    if path.stem == "pair_collision_tile_ids":
        result = {}
        for line in lines:
            if line.startswith("db ") and line != "db -1":
                row = re.fullmatch(r"db\s+(\w+)\s*,\s*(\S+)\s*,\s*(\S+)", line)
                if not row or row[1] not in names or not all(
                    REFERENCE_NUMBER.fullmatch(field) for field in row.groups()[1:]
                ):
                    return None
                result.setdefault(row[1], set()).update(number(field) for field in row.groups()[1:])
        return result, set()

    labels = {}
    for i, line in enumerate(lines):
        if re.fullmatch(r"\.?\w+::?", line):
            label = line.rstrip(":")
            if label in labels:
                return None
            labels[label] = i
    if path.stem == "collision_tile_ids":
        targets = {constant: name + "_Coll" for constant, name in names.items()}
        command = "coll_tiles"
    elif path.stem == "door_tile_ids" and "DoorTileIDPointers" in labels:
        table = lines[labels["DoorTileIDPointers"] + 1:]
        end = table.index("db -1") if "db -1" in table else len(table)
        rows = [re.fullmatch(r"dbw\s+(\w+)\s*,\s*(\.\w+)", line) for line in table[:end]]
        if not rows or not all(row and row[1] in names for row in rows):
            return None
        targets = {row[1]: row[2] for row in rows}
        command = "door_tiles"
    elif path.stem == "warp_tile_ids" and "WarpTileIDPointers" in labels:
        table = lines[labels["WarpTileIDPointers"] + 1:]
        end = "assert_table_length NUM_TILESETS"
        if not table or table[0] != "table_width 2" or end not in table:
            return None
        rows = [re.fullmatch(r"dw\s+(\.\w+)", line)
                for line in table[1:table.index(end)]]
        if len(rows) != len(names) or not all(rows):
            return None
        targets = dict(zip(names, (row[1] for row in rows)))
        command = "warp_tiles"
    else:
        return None

    result, covered = {}, set()
    for constant, label in targets.items():
        if label not in labels:
            return None
        ids = set()
        for index in range(labels[label] + 1, len(lines)):
            line = lines[index]
            if line.rstrip(":") in labels:
                continue
            opcode, _, operands = line.partition(" ")
            if opcode not in ("db", command):
                return None
            fields = [field.strip() for field in operands.split(",")] if operands else []
            if not all(REFERENCE_NUMBER.fullmatch(field) for field in fields):
                return None
            ids.update(number(field) for field in fields)
            covered.add(index)
            if opcode == command:
                break
        else:
            return None
        result[constant] = ids
    unscoped = {tile for i, line in enumerate(lines)
                if i not in covered and line != "db -1" and line.startswith(("db ", command + " "))
                for tile in literal_ids(line)}
    return result, unscoped


def script_block_ids(lines):
    """Resolve simple literal block writes without mistaking coordinates for blocks.

    If a file uses indirect or ambiguous writes, retain its numeric literals
    conservatively. This is not a general assembly data-flow analyser.
    """
    matches = [(i, line) for i, line in enumerate(lines) if BLOCK_COMMAND.search(line)]
    if not matches:
        return set()
    values = set()
    for index, line in matches:
        if re.fullmatch(r"ld\s*\[wNewTileBlockID\]\s*,\s*a", line, re.I):
            previous = lines[index - 1] if index else ""
            literal = re.fullmatch(r"ld\s+a\s*,\s*(\$[\da-fA-F]+|0x[\da-fA-F]+|\d+)", previous, re.I)
            if not literal:
                return literal_ids("\n".join(lines))
            values.add(number(literal[1]))
        elif re.fullmatch(r"(?:call|farcall|predef|jp)\s+ReplaceTileBlock", line, re.I):
            continue
        else:
            # A macro, indirect access, or a branch target may supply another ID.
            return literal_ids("\n".join(lines))
    return values if values else literal_ids("\n".join(lines))


def protected_source_ids(root, names):
    """Keep literal script operands and tile IDs defined in common engine tables."""
    blocks = {0}
    tiles = {0}
    scoped_tiles = {}
    for folder in ("scripts", "data/maps", "engine", "home"):
        for path in (root / folder).rglob("*.asm"):
            # A routine can modify a map other than the one it lives in.
            blocks.update(script_block_ids(asm_lines(path)))
    for path in (root / "data/tilesets").glob("*.asm"):
        lines = asm_lines(path)
        scoped = scoped_tile_table(path, lines, names) if names else None
        if scoped is not None:
            by_constant, unscoped = scoped
            for constant, ids in by_constant.items():
                scoped_tiles.setdefault(constant, set()).update(ids)
            tiles.update(unscoped)
            continue
        for line in lines:
            if path.stem == "cut_tree_blocks" and line.startswith("db "):
                blocks.update(number(field) for raw in line[3:].split(",")
                              if REFERENCE_NUMBER.fullmatch(field := raw.strip()))
            if line.startswith(("coll_tiles ", "warp_tiles ", "door_tiles ")) or (
                any(kind in path.stem for kind in ("collision", "warp", "door")) and line.startswith("db ")
            ):
                tiles.update(literal_ids(line))
    for folder in ("home", "engine", "color"):
        for path in (root / folder).rglob("*.asm"):
            if "tile" in path.stem.lower() and "anim" in path.stem.lower():
                tiles.update(literal_ids("\n".join(asm_lines(path))))
    return blocks, tiles, scoped_tiles


def tile_ids(data, attrs, bank, has_attributes):
    if attrs is None:
        # Both banks are possible when a neighbouring set has unknown attributes.
        return set(data) if not bank or has_attributes else set()
    return {t for t, attr in zip(data, attrs) if (attr >> 3 & 1) == bank}


def tileset_build_rules(root):
    makefile = root / "Makefile"
    if not makefile.is_file():
        return ()
    rules = []
    for line in makefile.read_text().splitlines():
        match = re.fullmatch(r"([^:\s]+\.2bpp)\s*:\s*tools/gfx\s*\+=\s*(.*)",
                             line.split("#", 1)[0].strip())
        if match:
            rules.append((match[1].replace("%", "*"), match[2].split()))
    return tuple(rules)


def mark_unused_tiles(raw, protected, build_flags=()):
    width, height, original = read_sprite(raw)
    pixels = bytearray(original)
    marker = tuple(bytes(3 if x in (y, 7 - y) else 0 for x in range(8)) for y in range(8))
    starts_by_tile = [
        [(y + offset) * width + x for offset in range(8)]
        for y in range(0, height, 8) for x in range(0, width, 8)
    ]
    limit = min(TILE_LIMIT, len(starts_by_tile))
    compiled_count = len(starts_by_tile)
    if "--trim-whitespace" in build_flags:
        preserved = {tile for flag in build_flags if flag.startswith("--preserve=")
                     for tile in literal_ids(flag.split("=", 1)[1])}
        # Painting these blank PNG slots would make tools/gfx emit extra ROM data.
        while compiled_count > 1 and compiled_count - 1 not in preserved:
            if any(any(original[start:start + 8]) for start in starts_by_tile[compiled_count - 1]):
                break
            compiled_count -= 1
    padding = tuple(index for index in range(compiled_count, limit) if index not in protected)
    marked = []
    for index, starts in enumerate(starts_by_tile[:min(limit, compiled_count)]):
        if index in protected:
            continue
        rows = [pixels[start:start + 8] for start in starts]
        if all(row == marker_row for row, marker_row in zip(rows, marker)):
            continue
        marked.append(index)
        for start, marker_row in zip(starts, marker):
            pixels[start:start + 8] = marker_row
    return tuple(marked), padding, sprite_png(width, height, pixels) if marked else raw


@dataclass
class ProjectReferences:
    tileset_links: dict
    map_labels: dict
    layouts: set[Path]
    script_blocks: set[int]
    engine_tiles: set[int]
    scoped_tiles: dict[str, set[int]]
    build_rules: tuple
    usage: MapUsage | None = None
    bank1_links: dict | None = None


def scan_project_references(root):
    root = root.resolve()
    links, header_tiles, names = tileset_links(root)
    script_blocks, engine_tiles, scoped_tiles = protected_source_ids(root, names)
    labels = incbin_labels(root, "maps.asm")
    # Include every on-disk map, including nested folders and layouts not yet
    # registered by a header. Explicit assembly aliases identify stale copies.
    layouts = set((root / "maps").rglob("*.blk"))
    declared_layouts = set()
    for path in root.rglob("*.asm"):
        if any(part.startswith(".") for part in path.relative_to(root).parts):
            continue
        for line in asm_lines(path):
            match = LAYOUT_INCBIN.search(line)
            if match:
                declared_layouts.add(source_path(root, match[1]))
    layouts.update(declared_layouts)
    usage = index_map_blocks(root, links, labels, layouts, declared_layouts)
    return ProjectReferences(links, labels, layouts, script_blocks, engine_tiles | header_tiles,
                             scoped_tiles, tileset_build_rules(root), usage, bank1_graphics(root, links))


@dataclass
class CleanupPlan:
    changes: dict[Path, tuple[bytes, bytes]]
    map_count: int
    unused_blocks: tuple[int, ...]
    cleared_blocks: tuple[int, ...]
    trimmed_blocks: tuple[int, ...]
    marked_tiles: dict[Path, tuple[int, ...]]
    padding_tiles: dict[Path, tuple[int, ...]]
    warnings: tuple[str, ...]


def plan_cleanup(root, tileset, features, *, remove_blocks=True, remove_tiles=False,
                 keep_blocks=(), keep_tiles=(), references=None, block_changes=None):
    root = root.resolve()
    references = references if references is not None else scan_project_references(root)
    links = references.tileset_links
    paths = tuple(source_path(root, f"gfx/blocksets/{tileset}{ext}") for ext in features.blockset_extensions)
    doc = Doc(paths)
    original, original_attrs = doc.state()
    usage = references.usage or index_map_blocks(root, links, references.map_labels, references.layouts)
    used, uncertain = usage.used.get(paths[0], set()), usage.uncertain
    warnings = usage.warnings + usage.issues.get(paths[0], ())
    map_count = usage.counts.get(paths[0], 0)
    count = len(original) // BLOCK_BYTES
    if any(block >= count for block in used):
        warnings += ("A map or border refers to a block beyond the end of this blockset.",)
    protected = used | uncertain | references.script_blocks | set(keep_blocks)
    unused = tuple(block for block in range(count) if block not in protected)
    changes, cleared, trimmed, sheets, padding_sheets = {}, [], [], {}, {}
    data, attrs = bytearray(original), bytearray(original_attrs)
    if remove_blocks and not warnings:
        limit = count
        if features.resize_blocksets:
            while limit > 1 and limit - 1 not in protected:
                limit -= 1
            trimmed = list(range(limit, count))
            del data[limit * BLOCK_BYTES:]
            del attrs[limit * BLOCK_BYTES:]
        for block in unused:
            if block >= limit:
                break
            cells = slice(block * BLOCK_BYTES, (block + 1) * BLOCK_BYTES)
            if any(data[cells]) or any(attrs[cells]):
                data[cells] = attrs[cells] = bytes(BLOCK_BYTES)
                cleared.append(block)
        for path, old, new in zip(paths, doc.saved, (bytes(data), bytes(attrs))):
            if old != new:
                changes[path] = old, new

    if remove_tiles and not warnings:
        bank_links = (links, references.bank1_links or {})
        dependencies = [{}, {}]
        for bank, table in enumerate(bank_links):
            for blockset, sheet in table.values():
                dependencies[bank].setdefault(blockset, set()).add(sheet)
        blocksets = sorted((root / "gfx/blocksets").glob("*.bst"))
        engine_tiles = references.engine_tiles | set(keep_tiles)
        targets = [(0, sheet) for sheet in dependencies[0].get(
            paths[0], {root / "gfx/tilesets" / (tileset + ".png")})]
        if features.tile_attributes:
            targets += [(1, sheet) for sheet in dependencies[1].get(
                paths[0], {root / "gfx/tilesets" / (tileset + "_bank1.png")})]
        planned = block_changes or {}
        for bank, sheet in sorted(targets):
            sheet = source_path(root, sheet.relative_to(root))
            if not sheet.is_file():
                warnings += (f"Missing graphics sheet: {sheet.name}",)
                continue
            needed = engine_tiles | tile_ids(data, attrs, bank, features.tile_attributes)
            for constant, ids in references.scoped_tiles.items():
                link = bank_links[bank].get(constant)
                if link is None or link[1] == sheet:
                    needed.update(ids)
            # A shared flower frame is loaded separately from tile $03.
            # Protect the original slot and avoid modifying animation assets.
            if features.tile_attributes and not bank:
                needed.add(3)
            for other in blocksets:
                if other == paths[0]:
                    continue
                # Unknown graphics ownership remains conservative; known
                # banks only consider blocksets actually sharing this sheet.
                if other in dependencies[bank] and sheet not in dependencies[bank][other]:
                    continue
                other_data = planned[other][1] if other in planned else other.read_bytes()
                attr_path = other.with_suffix(".attr")
                other_attrs = None
                if features.tile_attributes and attr_path.is_file():
                    other_attrs = planned[attr_path][1] if attr_path in planned else attr_path.read_bytes()
                if other_attrs is not None and len(other_attrs) != len(other_data):
                    other_attrs = None
                needed.update(tile_ids(other_data, other_attrs, bank, features.tile_attributes))
            old = sheet.read_bytes()
            binary = sheet.relative_to(root).with_suffix(".2bpp").as_posix()
            build_flags = [flag for pattern, flags in references.build_rules if fnmatchcase(binary, pattern)
                           for flag in flags]
            try:
                marked, padding, new = mark_unused_tiles(old, needed, build_flags)
            except (OSError, ValueError) as exc:
                warnings += (f"{sheet.name}: {exc}",)
                continue
            if padding:
                padding_sheets[sheet] = padding
            if marked:
                changes[sheet] = old, new
                sheets[sheet] = marked
    return CleanupPlan(changes, map_count, unused, tuple(cleared), tuple(trimmed), sheets, padding_sheets, warnings)


@dataclass
class ProjectCleanupPlan:
    changes: dict[Path, tuple[bytes, bytes]]
    blocksets: dict[str, CleanupPlan]
    marked_tiles: dict[Path, tuple[int, ...]]
    padding_tiles: dict[Path, tuple[int, ...]]
    layout_count: int
    warnings: tuple[str, ...]


def plan_project_cleanup(root, names, features, *, remove_blocks=True, remove_tiles=False,
                         keep_blocks=(), keep_tiles=()):
    """Phase 1: plan every blockset; phase 2: trace surviving cells to shared sheets."""
    references = scan_project_references(root)
    plans, changes, marked, padding, warnings = {}, {}, {}, {}, []
    settings = dict(remove_blocks=remove_blocks, keep_blocks=keep_blocks, keep_tiles=keep_tiles,
                    references=references)

    for name in names:
        result = plan_cleanup(root, name, features, remove_tiles=False, **settings)
        plans[name] = result
        changes.update(result.changes)
        warnings.extend(f"{name}: {warning}" for warning in result.warnings)

    if remove_tiles:
        block_changes = dict(changes)
        for name in names:
            result = plan_cleanup(root, name, features, remove_tiles=True,
                                  block_changes=block_changes, **settings)
            plans[name] = result
            for path, change in result.changes.items():
                if path in changes and changes[path] != change:
                    raise ValueError(f"Conflicting cleanup plans for shared source {path.name}.")
                changes[path] = change
            marked.update(result.marked_tiles)
            padding.update(result.padding_tiles)
            warnings.extend(f"{name}: {warning}" for warning in result.warnings)

    return ProjectCleanupPlan(changes, plans, marked, padding, references.usage.layout_count,
                              tuple(dict.fromkeys(warnings)))
