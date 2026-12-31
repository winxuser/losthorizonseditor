"""Independent front/back source artwork selection for Kanto Refined."""

from ...sprite_assets import sprite_category
from .adapter import graphics_set, pokemon_palette_entry, native_preview_sources

POSES = ("Front", "Back")
SET_LABELS = {
    "Default": "Space World / default",
    "Vanilla": "Vanilla Red / Blue",
    "Green front": "Green",
    "Gold / Silver": "Gold / Silver",
}


def artwork_catalog(root, paths):
    """Group real, recognised source pictures by species and independent pose."""
    catalog = {}
    for path in sorted(set(paths)):
        category = sprite_category(root, path)
        pose = {"Pokémon front": "Front", "Pokémon back": "Back"}.get(category)
        if not pose or not path.is_file() or path.is_symlink():
            continue
        if not path.resolve().is_relative_to(root.resolve()):
            continue
        entry = pokemon_palette_entry(root, path)
        if not entry:
            continue
        style = graphics_set(root, path)
        if style == "Green front" and pose == "Back":
            continue
        label = SET_LABELS[style]
        pictures = catalog.setdefault(entry[4], {}).setdefault(pose, {})
        pictures.setdefault(label, []).append(path)

    result = {}
    for species, poses in sorted(catalog.items()):
        result[species] = {}
        for pose in POSES:
            choices = {}
            for label in SET_LABELS.values():
                options = poses.get(pose, {}).get(label, [])
                for path in options:
                    name = label if len(options) == 1 else f"{label} | {path.relative_to(root)}"
                    choices[name] = path
            result[species][pose] = choices
    return result


def artwork_palette(root, path, shiny=False, edits=None):
    """Resolve selected artwork's actual native SGB palette for previews."""
    for name, (doc, group) in native_preview_sources(root, path).items():
        if (name == "Native SGB shiny" or name.endswith("(shiny)")) == shiny:
            return name, edits.rgb_for(doc, group) if edits else doc.rgb(group)
    raise ValueError("No native SGB palette found for this artwork")
