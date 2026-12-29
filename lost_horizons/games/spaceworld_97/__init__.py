"""Optional Space World 1997 game adapter."""
from .adapter import (
    FEATURES, SUPPORTED_EDITORS, EXTRA_EDITORS, matches, validate_folder,
    context_catalog, context_map, map_stages, sprite_preview_colors,
    pokemon_palette_entry, pokemon_palette_choices, trainer_palette_entry,
    open_project_editor,
)


def native_map_source(root):
    from .native_maps import native_map_source as open_source
    return open_source(root)
