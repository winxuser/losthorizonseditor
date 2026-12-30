"""Read-only inventory of tile slots, including shared VRAM graphics."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from .graphics import read_sprite
from .unused_assets import (
    TILE_LIMIT, literal_ids, plan_cleanup, scan_project_references,
)


@dataclass(frozen=True)
class TileSlot:
    id: int
    cells: int
    remaining: int
    possible: int
    status: str
    duplicates: tuple[int, ...]


@dataclass(frozen=True)
class SheetUsage:
    path: Path
    banks: tuple[int, ...]
    owners: tuple[str, ...]
    slots: tuple[TileSlot, ...]
    warnings: tuple[str, ...]


def sheet_tiles(raw, build_flags):
    width, height, pixels = read_sprite(raw)
    tiles = [
        b"".join(pixels[(y + dy) * width + x:(y + dy) * width + x + 8]
                 for dy in range(8))
        for y in range(0, height, 8) for x in range(0, width, 8)
    ]
    compiled = len(tiles)
    if "--trim-whitespace" in build_flags:
        preserved = {tile for flag in build_flags if flag.startswith("--preserve=")
                     for tile in literal_ids(flag.split("=", 1)[1])}
        while compiled > 1 and compiled - 1 not in preserved and not any(tiles[compiled - 1]):
            compiled -= 1
    return tiles[:TILE_LIMIT], compiled


def inspect_tiles(root, tileset, features, *, remove_blocks=True, keep_blocks=(), keep_tiles=()):
    """Count saved cells and projected surviving cells; never modify source files.

    Unknown owners and attribute banks are counted as possible references,
    not silently treated as unused. Identical pixels are hints, not merge rules.
    """
    root = root.resolve()
    refs = scan_project_references(root)
    blocksets = sorted((root / "gfx/blocksets").glob("*.bst"))
    selected = root / "gfx/blocksets" / (tileset + ".bst")
    if selected not in blocksets:
        raise ValueError("Selected blockset does not exist.")
    banks = (refs.tileset_links, refs.bank1_links or {}) if features.tile_attributes else (refs.tileset_links,)
    owners = [defaultdict(set) for _ in banks]
    targets = defaultdict(set)
    for bank, links in enumerate(banks):
        for blockset, sheet in links.values():
            owners[bank][blockset].add(sheet)
        sheets = owners[bank].get(selected)
        if not sheets:
            suffix = "_bank1" if bank else ""
            sheets = {root / "gfx/tilesets" / (tileset + suffix + ".png")}
        for sheet in sheets:
            targets[sheet].add(bank)

    saved, projected = {}, {}
    warnings = list(refs.usage.warnings)
    for path in blocksets:
        data = path.read_bytes()
        attr_path = path.with_suffix(".attr")
        attrs = attr_path.read_bytes() if features.tile_attributes and attr_path.is_file() else None
        if not features.tile_attributes:
            attrs = bytes(len(data))
        if attrs is not None and len(attrs) != len(data):
            attrs = None
        saved[path] = data, attrs
        projected[path] = data, attrs
        if not data or len(data) % 16 or len(data) > 4096:
            warnings.append(f"{path.name}: invalid blockset length")
            continue
        if attrs is None:
            warnings.append(f"{path.name}: missing or invalid attributes")
            continue
        if remove_blocks:
            plan = plan_cleanup(root, path.stem, features, remove_blocks=True,
                                references=refs, keep_blocks=keep_blocks)
            warnings.extend(f"{path.name}: {warning}" for warning in plan.warnings)
            projected[path] = (plan.changes.get(path, (data, data))[1],
                               plan.changes.get(attr_path, (attrs, attrs))[1])

    reports = []
    marker = bytes(3 if x in (y, 7 - y) else 0 for y in range(8) for x in range(8))
    for sheet, target_banks in sorted(targets.items()):
        if not sheet.is_file():
            reports.append(SheetUsage(sheet, tuple(sorted(target_banks)), (), (),
                                      (f"Missing graphics sheet: {sheet.name}",)))
            continue
        # A PNG shared by two banks must be safe in both, even if the selected
        # tileset only uses it in one.
        target_banks |= {bank for bank, mapping in enumerate(owners)
                         if any(sheet in paths for paths in mapping.values())}
        definite, remaining, possible = Counter(), Counter(), Counter()
        named_owners = set()
        notes = list(warnings)
        protected = refs.engine_tiles | set(keep_tiles)
        if features.tile_attributes and 0 in target_banks:
            protected.add(3)
        for bank in target_banks:
            for constant, ids in refs.scoped_tiles.items():
                link = banks[bank].get(constant)
                if link is None or link[1] == sheet:
                    protected.update(ids)
        for path in blocksets:
            for bank in target_banks:
                known = owners[bank].get(path)
                if known and sheet not in known:
                    continue
                if known:
                    named_owners.add(path.stem)
                else:
                    notes.append(f"{path.name}: bank {bank} graphics ownership unresolved")
                for target, values in ((definite, saved[path]), (remaining, projected[path])):
                    data, attrs = values
                    if attrs is None or not known:
                        if target is remaining:
                            possible.update(tile for i, tile in enumerate(data)
                                            if attrs is None or (attrs[i] >> 3 & 1) == bank)
                    else:
                        target.update(tile for tile, attr in zip(data, attrs)
                                      if (attr >> 3 & 1) == bank)

        binary = sheet.relative_to(root).with_suffix(".2bpp").as_posix()
        flags = [flag for pattern, values in refs.build_rules if fnmatchcase(binary, pattern)
                 for flag in values]
        pixels, compiled = sheet_tiles(sheet.read_bytes(), flags)
        duplicates = defaultdict(list)
        for i, tile in enumerate(pixels):
            if i < compiled and tile != marker:
                duplicates[tile].append(i)
        slots = []
        for i, tile in enumerate(pixels):
            if i >= compiled:
                status = "Padding" if not (remaining[i] or possible[i] or i in protected) else "Padding / review"
            elif i in protected:
                status = "Protected"
            elif remaining[i]:
                status = "Referenced"
            elif possible[i] or notes:
                status = "Review"
            elif definite[i]:
                status = "After cleanup"
            else:
                status = "Marked X" if tile == marker else "Candidate"
            matches = tuple(j for j in duplicates[tile] if i != j) if i < compiled else ()
            slots.append(TileSlot(i, definite[i], remaining[i], possible[i], status, matches))
        reports.append(SheetUsage(sheet, tuple(sorted(target_banks)), tuple(sorted(named_owners)),
                                  tuple(slots), tuple(dict.fromkeys(notes))))
    return tuple(reports)
