"""Pokémon Yellow disassembly rules."""

from ...features import Features
from ...palette_data import sgb_palette_entries
from ...profiles import matches_yellow as matches
from ...retail import (
    map_colors,
    map_stages,
    pokemon_palette_entry,
    preview_map_colors,
    sprite_preview_colors,
    trainer_palette_entry,
)
from ...retail import pokemon_palette_choices as retail_palette_choices

FEATURES = Features(wild_encounters=True, edit_sprite_sets=True, expand_blocksets=True, extra_sprite_folders=("gfx/pikachu", "gfx/surfing_pikachu", "gfx/player"))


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


def pokemon_palette_choices(root):
    return retail_palette_choices(root, "CGBBasePalettes")


def town_map_palette(root):
    cgb = dict(sgb_palette_entries(root, "CGBBasePalettes"))
    if "PAL_TOWNMAP" in cgb:
        return cgb["PAL_TOWNMAP"]
    return dict(sgb_palette_entries(root)).get("PAL_TOWNMAP")
