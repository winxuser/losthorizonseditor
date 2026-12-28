"""Resolve shared flower graphics spliced into tileset bank 0 by RGBDS."""

import re

from ...graphics import source_tiles
from ...source_io import asm_lines, source_path


def shared_flower(root, tileset):
    path = root / "gfx/tilesets.asm"
    if not path.is_file():
        return None
    lines = asm_lines(path)
    binary = f"gfx/tilesets/{tileset}.2bpp"
    for a, b, c in zip(lines, lines[1:], lines[2:]):
        if (a == f'INCBIN "{binary}", 0, 3 tiles'
                and c == f'INCBIN "{binary}", 4 tiles'):
            match = re.fullmatch(r'INCBIN "(gfx/tilesets/flower/[^"]+\.2bpp)"', b)
            if match:
                return source_path(root, match[1]).with_suffix(".png")
    return None


def read_tileset_bank(root, tileset, bank):
    path = root / "gfx/tilesets" / (tileset + ("_bank1" if bank else "") + ".png")
    tiles = source_tiles(path) if path.is_file() else []
    flower = shared_flower(root, tileset) if not bank else None
    if flower and tiles:
        shared = source_tiles(flower)
        if len(shared) != 1 or len(tiles) <= 3:
            raise ValueError("Invalid shared flower tile source.")
        tiles[3] = shared[0]
    return tiles


def tile_source(root, tileset, bank, tile):
    flower = shared_flower(root, tileset) if not bank and tile == 3 else None
    if flower:
        return flower, 0
    return root / "gfx/tilesets" / (tileset + ("_bank1" if bank else "") + ".png"), tile
