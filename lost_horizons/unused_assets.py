"""Audit saved map references and prepare cleanup without renumbering IDs."""

from dataclasses import dataclass
from fnmatch import fnmatchcase
import re
from pathlib import Path

from .graphics import read_sprite, sprite_png
from .map_data import blockset_name
from .source_io import asm_lines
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


def source_path(root, relative):
    path = root / relative
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError(f"Unsafe source path: {relative}")
    return path


def incbin_labels(root, start):
    """Match labels on INCBIN lines and consecutive aliases above them."""
    result, aliases, visited = {}, {}, set()

    def read(path):
        if path in visited or not path.is_file():
            return
        visited.add(path)
        labels = []
        for line in asm_lines(path):
            include = re.fullmatch(r'INCLUDE\s+"([^"]+\.asm)"', line, re.I)
            if include:
                read(source_path(root, include[1]))
                labels.clear()
                continue
            constant = re.fullmatch(r"(?:DEF\s+)?(\w+)\s+(?:EQU|EQUS)\s+(\w+)", line, re.I)
            if constant:
                aliases[constant[1]] = constant[2]
            label = re.match(r"^(\w+)::?\s*(.*)$", line)
            if label:
                labels.append(label[1])
                line = label[2]
            if not line:
                continue
            binary = re.match(r'INCBIN\s+"([^"]+)"', line, re.I)
            if binary:
                relative = source_path(root, binary[1])
                for name in labels:
                    if name in result and result[name] != relative:
                        raise ValueError(f"Conflicting INCBIN definitions for {name}.")
                    result[name] = relative
            labels.clear()

    read(source_path(root, start))
    for label, target in aliases.items():
        visited_aliases = {label}
        while target in aliases and target not in visited_aliases:
            visited_aliases.add(target)
            target = aliases[target]
        if target in result:
            result.setdefault(label, result[target])
    return result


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


def map_blocks(root, blockset, links, labels, layouts):
    used, unknown_layouts, missing = set(), set(), []
    referenced_layouts = set()
    headers = sorted((root / "data/maps/headers").rglob("*.asm"))
    if not headers:
        raise ValueError("No map headers found. Open the root of a supported disassembly.")
    mapped = 0
    for header in headers:
        for line in asm_lines(header):
            if not line.startswith("map_header "):
                continue
            fields = re.match(r"map_header\s+(\w+)\s*,\s*\w+\s*,\s*(\w+)(?=\s*(?:,|$))", line)
            if not fields:
                missing.append(f"Unsupported map header {header.name}")
                continue
            name, constant = fields.groups()
            if constant in links:
                target = links[constant][0]
            elif constant in TILESET_IDS:
                target = root / "gfx/blocksets" / (blockset_name(root, constant) + ".bst")
            else:
                missing.append(f"{name}: unknown tileset {constant}")
                continue
            layout = labels.get(name + "_Blocks", root / "maps" / (name + ".blk"))
            if layout.is_file():
                referenced_layouts.add(layout)
            if target != blockset:
                continue
            mapped += 1
            if layout.is_file():
                used.update(layout.read_bytes())
            else:
                missing.append(f"{name}: missing map layout")
            objects = root / "data/maps/objects" / (name + ".asm")
            lines = asm_lines(objects) if objects.is_file() else []
            border = next((lines[i + 1] for i, row in enumerate(lines[:-1])
                           if row.rstrip(":") == name + "_Object"), "")
            value = re.fullmatch(r"db\s+(\$[\da-fA-F]+|\d+)", border)
            if value:
                used.add(number(value[1]))
            else:
                missing.append(f"{name}: border block could not be read")
    for path in layouts - referenced_layouts:
        if path.is_file():
            unknown_layouts.update(path.read_bytes())
    return used, unknown_layouts, tuple(dict.fromkeys(missing)), mapped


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


def protected_source_ids(root, names):
    """Keep literal script operands and tile IDs defined in common engine tables."""
    blocks = {0}
    tiles = {0}
    scoped_tiles = {}
    for folder in ("scripts", "data/maps", "engine"):
        for path in (root / folder).rglob("*.asm"):
            lines = asm_lines(path)
            if any(BLOCK_COMMAND.search(line) for line in lines):
                # A routine can modify a map other than the one it lives in.
                blocks.update(literal_ids("\n".join(lines)))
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
    for folder in ("home", "engine"):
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


def scan_project_references(root):
    root = root.resolve()
    links, header_tiles, names = tileset_links(root)
    script_blocks, engine_tiles, scoped_tiles = protected_source_ids(root, names)
    labels = incbin_labels(root, "maps.asm")
    if any(label.endswith("_Blocks") and path.suffix == ".blk" for label, path in labels.items()):
        # Retail sources leave duplicate .blk files on disk for some maps
        # that load a different file through an assembly label alias.
        layouts = set()
        for path in root.rglob("*.asm"):
            if any(part.startswith(".") for part in path.relative_to(root).parts):
                continue
            for line in asm_lines(path):
                match = LAYOUT_INCBIN.search(line)
                if match:
                    layouts.add(source_path(root, match[1]))
    else:
        layouts = set((root / "maps").rglob("*.blk"))
    return ProjectReferences(links, labels, layouts, script_blocks, engine_tiles | header_tiles,
                             scoped_tiles, tileset_build_rules(root))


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
                 keep_blocks=(), keep_tiles=(), references=None):
    root = root.resolve()
    references = references if references is not None else scan_project_references(root)
    links = references.tileset_links
    paths = tuple(source_path(root, f"gfx/blocksets/{tileset}{ext}") for ext in features.blockset_extensions)
    doc = Doc(paths)
    original, original_attrs = doc.state()
    used, uncertain, warnings, map_count = map_blocks(root, paths[0], links, references.map_labels, references.layouts)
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
        dependencies = {}
        for blockset, sheet in links.values():
            dependencies.setdefault(blockset, set()).add(sheet)
        blocksets = sorted((root / "gfx/blocksets").glob("*.bst"))
        engine_tiles = references.engine_tiles | set(keep_tiles)
        targets = dependencies.get(paths[0], {root / "gfx/tilesets" / (tileset + ".png")})
        if features.tile_attributes:
            targets = targets | {root / "gfx/tilesets" / (tileset + "_bank1.png")}
        for sheet in sorted(targets):
            bank = int(sheet.stem.endswith("_bank1"))
            sheet = source_path(root, sheet.relative_to(root))
            if not sheet.is_file():
                continue
            needed = engine_tiles | tile_ids(data, attrs, bank, features.tile_attributes)
            for constant, ids in references.scoped_tiles.items():
                link = links.get(constant)
                if link is None or link[1] == sheet or features.tile_attributes or features.shared_tile_palettes:
                    needed.update(ids)
            for other in blocksets:
                if other == paths[0]:
                    continue
                # Without an exact link, or for bank 1, protect all IDs that
                # neighbouring blocksets could read from this sheet.
                if not bank and other in dependencies and sheet not in dependencies[other]:
                    continue
                other_data = other.read_bytes()
                attr_path = other.with_suffix(".attr")
                other_attrs = attr_path.read_bytes() if features.tile_attributes and attr_path.is_file() else None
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
