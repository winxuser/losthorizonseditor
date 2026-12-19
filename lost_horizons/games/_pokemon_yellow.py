"""Pokémon Yellow disassembly rules."""

import re

from .features import Features
from ._vanilla import (
    map_colors,
    map_stages,
    pokemon_palette_entry,
    preview_map_colors,
    sprite_preview_colors,
    trainer_palette_entry,
)
from ._vanilla import pokemon_palette_choices as retail_palette_choices

FEATURES = Features(extra_sprite_folders=("gfx/pikachu", "gfx/surfing_pikachu", "gfx/player"))


def yellow_fixed_sprite_palette(root, sprite):
    """Preview fixed palette uses without inventing a writable assignment."""
    parts = sprite.relative_to(root).parts
    if parts[:2] == ("gfx", "pikachu"):
        return "PAL_PIKACHU_PORTRAIT", "Pikachu expression portrait palette (fixed by engine)"
    if parts[:2] == ("gfx", "player"):
        if sprite.stem == "redb":
            entry = trainer_palette_entry(root)
            if entry:
                return entry[3], "Player battle portrait (shared battle palette)"
        if sprite.stem in ("red", "redb", "shrink1", "shrink2"):
            return "PAL_MEWMON", "Player portrait (generic / trainer card palette)"
    return None


def matches(root):
    makefile = root / "Makefile"
    return (root / "gfx/pikachu.asm").is_file() or (
        makefile.is_file()
        and bool(re.search(r"(?m)\bpokeyellow\.gbc\b", makefile.read_text(errors="replace")))
    )


def pokemon_palette_choices(root):
    return retail_palette_choices(root, "CGBBasePalettes")
