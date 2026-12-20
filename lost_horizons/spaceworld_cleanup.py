"""Unused asset checks for Space World '97's split exterior tilesheets."""

import re

from .games import _spaceworld97 as game
from .graphics import source_tiles
from .source_io import asm_lines
from .unused_assets import mark_unused_tiles


def plan_cleanup(root, tileset, keep_blocks=(), keep_tiles=()):
    maps = game.map_catalog(root).values()
    matched = [entry for entry in maps if entry.tileset.metatiles == tileset.metatiles]
    if not matched:
        raise ValueError("No map layouts reference this tileset.")
    blocks = tileset.blocks()
    used = set()
    for entry in matched:
        # Shared layouts can be longer than one consumer's visible dimensions.
        used.update(entry.read())
    if any(index * 16 >= len(blocks) for index in used):
        raise ValueError("A map uses a block ID beyond this metatile table.")
    active = {entry.layout for entry in maps}
    for folder in ("maps", "overdump/maps"):
        for layout in (root / folder).rglob("*.blk"):
            if layout not in active:
                used.update(layout.read_bytes())
    # The engine uses these block constants for Cut even without map references.
    used.update(int(match[1], 16) for line in (root / "constants/map_data_constants.asm").read_text().splitlines()
                if (match := re.search(r"\bconst\s+BLOCK_\w+\s*;\s*\$([0-9a-fA-F]+)", line)))
    used.update(keep_blocks)
    used.add(0)
    changed = bytearray(blocks)
    cleared = []
    for block in range(len(blocks) // 16):
        start = block * 16
        if block not in used and any(changed[start:start+16]):
            changed[start:start+16] = bytes(16)
            cleared.append(block)
    changes = {tileset.metatiles: (blocks, bytes(changed))} if cleared else {}

    # Exterior IDs start at 20 in VRAM. The lower 32 IDs come from common.png.
    # Keep the common sheet intact and protect every set sharing the private PNG.
    protected = set(keep_tiles) | {0}
    animation_paths = (root / "data/tileset_anims.asm", root / "engine/tilesets/tileset_anims.asm")
    engine_ids = {int(match[1],16) for path in animation_paths for line in asm_lines(path)
                  for match in re.finditer(r"\bvTileset\s+tile\s+\$([0-9a-fA-F]+)", line)}
    for candidate in game.tileset_catalog(root).values():
        if candidate.graphics != tileset.graphics:
            continue
        consumers = [entry for entry in maps if entry.tileset.metatiles == candidate.metatiles]
        if not consumers:
            raise ValueError("A tileset sharing this graphics sheet has no recognised map consumers.")
        tile_ids = set(changed if candidate.metatiles == tileset.metatiles else candidate.blocks()) | engine_ids
        for exterior in {entry.exterior for entry in consumers}:
            start = 32 if exterior else 0
            protected.update(i - start for i in tile_ids if start <= i < 96)
    raw = tileset.graphics.read_bytes()
    expected = 64 if ".common" in tileset.graphics.stem else 96
    if len(source_tiles(tileset.graphics)) != expected:
        raise ValueError("Unexpected number of tiles in this Space World graphics sheet.")
    marked, _, updated = mark_unused_tiles(raw, protected)
    if marked:
        changes[tileset.graphics] = (raw, updated)
    return changes, tuple(cleared), marked
