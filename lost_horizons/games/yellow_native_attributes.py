"""Yellow source projects with native CGB metatile attributes."""

from dataclasses import replace

from . import yellow_colour
from .yellow_colour import (
    MAP_PALETTE_LABELS,
    map_colors,
    map_stages,
    overworld_palette_choices,
    overworld_palette_entry,
    palette_documents,
    palette_preview_index,
    pokemon_palette_choices,
    pokemon_palette_entry,
    preview_candidates,
    sprite_preview_colors,
    trainer_palette_entry,
)

PROFILE_ID = "yellow-attributes"
PROFILE_NAME = "Pokémon Yellow (GBC Tile Attributes)"
FEATURES = replace(
    yellow_colour.FEATURES,
    blockset_extensions=(".bst", ".attr"),
    shared_tile_palettes=False,
    resize_blocksets=True,
)


def matches(root):
    return (root / "data/tilesets/map_attribute_sources.asm").is_file() and yellow_colour.matches(root)


def preview_map_colors(root, tileset, stage, map_name, entries):
    colors, source = map_colors(root, tileset, stage, map_name, entries=entries)
    return colors, source, [], False
