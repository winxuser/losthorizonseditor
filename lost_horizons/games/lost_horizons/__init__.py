"""Selectable game profile. Implementation lives in adapter.py."""

from .adapter import (
    FEATURES,
    LHPortraitPaletteSource,
    create_map_plan,
    delete_map_plan,
    duplicate_map_plan,
    indoor_locations,
    lh_dex_palette_row,
    lh_dex_pictures,
    lh_indexed_palette_rows,
    lh_overworld_changes,
    lh_overworld_data,
    lh_palette_changes,
    lh_palette_documents,
    lh_palette_entries,
    lh_palette_names,
    lh_palette_preview_index,
    lh_picture_index,
    lh_presets,
    lh_preview_candidates,
    lh_rgb,
    lh_trainer_pictures,
    map_colors,
    map_slot_labels,
    edit_map_palette_slots,
    map_stages,
    matches,
    outdoor_sprite_sets,
    palette_documents,
    palette_preview_index,
    preview_candidates,
    preview_map_colors,
    region2_outdoor_count,
    region2_outdoor_plan,
    sprite_preview_colors,
    validate_bank_tables,
)


EXTRA_EDITORS = (("party_icons", "Party Icon Editor"),)


def open_project_editor(name, window, root):
    if name == "party_icons":
        from .party_icons import PartyIconEditor

        return PartyIconEditor(window, root)

from .map_palettes import map_palette_document

from .weather import (weather_choices, weather_colors, weather_transition_steps,
                      resolve_weather, validate_weather_sources)
from .tile_graphics import read_tileset_bank, tile_source
