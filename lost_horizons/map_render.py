"""Read-only rendering for map and sprite context previews."""

from PIL import Image

from .graphics import source_tiles
from .map_palettes import DMG, render
from .profiles import get_game
from .tilesets import Doc


def warp_preview(root, name, entry, profile, stage, *, context_preview=False):
    path, w, h, ts = entry
    base = root / "gfx/blocksets" / ts
    game = get_game(profile)
    doc = Doc(tuple(base.with_suffix(ext) for ext in game.FEATURES.blockset_extensions))
    tiles = [source_tiles(p) if p.exists() else [] for p in [root / "gfx/tilesets" / (ts + ".png"), root / "gfx/tilesets" / (ts + "_bank1.png")]]
    colors = [DMG] * 8
    attrs = []
    try:
        colors, _ = game.map_colors(root, ts, stage, name, context_preview=context_preview)
        if game.FEATURES.shared_tile_palettes:
            attrs = game.legacy_tile_palettes(root, ts)
    except (OSError, ValueError, KeyError, IndexError) as exc:
        if context_preview and game.FEATURES.edit_rgb:
            raise ValueError("Map palette unavailable: " + str(exc)) from exc
    im = Image.new("RGB", (w * 32, h * 32))
    cache = {}
    for i, b in enumerate(path.read_bytes()):
        if b not in cache:
            block = Image.new("RGB", (32, 32), "#b03080")
            if b < len(doc.t) // 16:
                for j in range(16):
                    k = b * 16 + j
                    t = doc.t[k]
                    a = doc.a[k] if game.FEATURES.tile_attributes else attrs[t] if t < len(attrs) else 0
                    block.paste(render(tiles, t, a, colors, 1), (j % 4 * 8, j // 4 * 8))
            cache[b] = block
        im.paste(cache[b], (i % w * 32, i // w * 32))
    return im
