"""Selectable game profile. Shared format code lives in _lost_horizons.py."""

from ._lost_horizons import (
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
)


EXTRA_EDITORS = (("party_icons", "Party Icon Editor"),)


def open_project_editor(name, window, root):
    if name == "party_icons":
        from ._lh_party_icons import PartyIconEditor

        return PartyIconEditor(window, root)
