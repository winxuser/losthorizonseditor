"""Vanilla Pokémon Red and Blue disassembly rules."""

from ...features import Features
from ...profiles import matches_vanilla as matches
from ...retail import (
    map_colors,
    map_stages,
    pokemon_palette_choices,
    pokemon_palette_entry,
    preview_map_colors,
    sgb_map_palette,
    sprite_preview_colors,
    trainer_palette_entry,
)

FEATURES = Features(wild_encounters=True, edit_overworld_sprites=True, resize_blocksets=True, edit_sprite_sets=True)
