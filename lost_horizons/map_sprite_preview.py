"""Read stationary NPC frames from the project's overworld sprite table."""
import re

from PIL import Image

from .graphics import read_sprite, walking_frames
from .in_context_preview import sprite_frames
from .map_palettes import DMG
from .source_io import incbin_labels, source_path


def sprite_paths(root):
    table = root / "data/sprites/sprites.asm"
    labels = incbin_labels(root, "gfx/sprites.asm")
    result, ambiguous = {}, set()
    for line in table.read_text().splitlines():
        match = re.match(r"^\s*overworld_sprite\s+(\w+)\s*,\s*\d+\s*;\s*(SPRITE_\w+)\b", line)
        if not match:
            continue
        label, symbol = match.groups()
        path = labels.get(label)
        if path is None:
            continue
        png = source_path(root, path.with_suffix(".png"))
        if symbol in result and result[symbol] != png:
            ambiguous.add(symbol)
        result[symbol] = png
    return {symbol: path for symbol, path in result.items()
            if symbol not in ambiguous and path.is_file()}


def npc_previews(source, entry, stage, events):
    paths = sprite_paths(source.root)
    kwargs = dict(selected=False, assigned=None, overworld_edits={},
                  overworld_colors={}, overworld_choices={})
    if callable(getattr(source.game, "gbc_overworld_choices", None)):
        try:
            kwargs["overworld_choices"] = source.game.gbc_overworld_choices(source.root)
        except (OSError, ValueError, KeyError):
            pass
    result, cache, fallback = {}, {}, 0
    total = sum(event.kind == "object_event" for event in events)
    for i, event in enumerate(events):
        if event.kind != "object_event":
            continue
        fields = [part.strip() for part in event.text.split(",")]
        path = paths.get(fields[0])
        if path is None:
            continue
        direction = fields[2].title() if len(fields) > 2 else "Down"
        if direction not in ("Up", "Down", "Left", "Right"):
            direction = "Down"
        key = (fields[0], path, direction)
        if key not in cache:
            try:
                w, h, pixels = read_sprite(path.read_bytes())
                frame = sprite_frames(w, h, pixels, direction, walking_frames)[0]
                try:
                    colors, _ = source.game.sprite_preview_colors(
                        source.root, path, entry.name, entry.tileset, stage, source.sgb,
                        sprite_symbol=fields[0], **kwargs)
                    if len(colors) != 4:
                        raise ValueError("Expected four sprite colours")
                    gray = False
                except (OSError, ValueError, KeyError, IndexError, TypeError, StopIteration):
                    colors, gray = DMG, True
                image = Image.new("RGBA", (16, 16))
                image.putdata([(0, 0, 0, 0) if p == 0 else (*colors[p], 255) for p in frame])
                cache[key] = image, gray
            except (OSError, ValueError, KeyError, IndexError, TypeError):
                cache[key] = None, False
        image, gray = cache[key]
        if image is not None:
            result[i] = image
            fallback += int(gray)
    note = f"{len(result)} of {total} NPC sprites resolved from source; stationary frames."
    if fallback:
        note += f" {fallback} use grayscale fallback."
    if len(result) < total:
        note += " Unresolved graphics retain event markers."
    return result, note
