"""Kanto Refined uses a retail map engine and an extended native SGB library."""

import re

from ... import retail
from ...features import Features
from ...map_palettes import DMG, DMG_GREEN
from ...palette_data import RGBPaletteSource
from ...profiles import matches_kanto_refined as matches
from ...source_io import asm_lines, incbin_labels
from ...sprite_assets import sprite_category, sprite_paths
from .style_palettes import PALETTE_PATH, load_styles, style_group

FEATURES = Features(edit_rgb=True, edit_overworld_sprites=True,
                    resize_blocksets=True, edit_sprite_sets=True, wild_encounters=True,
                    extra_sprite_folders=("gfx/player",))

TABLES = {
    "normal": "sgb_mon_palettes.asm",
    "shiny": "sgb_shiny_mon_palettes.asm",
    "trainer": "sgb_trainer_palettes.asm",
    "location": "sgb_location_palettes.asm",
    "base": "sgb_base_palettes.asm",
    "ui": "sgb_ui_palettes.asm",
}
GRAPHICS_SETS = ("All graphics", "Default", "Vanilla", "Green front", "Gold / Silver")
EXTRA_EDITORS = (
    ("map_palette_assignments", "SGB Map Palette Assignments"),
    ("move_categories", "Move Damage Categories"),
    ("move_priorities", "Move Priorities"),
    ("gender_ratios", "Pokémon Gender Ratios"),
)
EXTRA_EDITOR_GROUPS = {name: "Gameplay" for name, _ in EXTRA_EDITORS if name != "map_palette_assignments"}


class RefinedPaletteSource(RGBPaletteSource):
    """Each numeric row is one palette; retain its original comment and position."""

    def __init__(self, path, kind):
        super().__init__(path, "map")
        self.refined_kind = kind
        names, variants = [], []
        variant = ""
        for line in self.text.splitlines():
            code, _, comment = line.partition(";")
            code = code.strip()
            if code in ("IF DEF(_RED)", "IF DEF(_BLUE)"):
                variant = "Red" if "_RED" in code else "Blue"
            elif code == "ENDC":
                variant = ""
            if not re.match(r"RGB\b", code, re.I):
                continue
            if len(code.split(",")) != 12:
                raise ValueError("Expected one four-colour palette per RGB row")
            name = re.search(r"\b[A-Z][A-Z0-9_]*\b", comment)
            names.append(name[0] if name else "")
            variants.append(variant)
        if len(names) != len(self.groups):
            raise ValueError("RGB rows do not match palette groups")
        self.names, self.variants = names, variants

    def rgb(self, group):
        return [tuple(round(v * 255 / 31) for v in self.colors[i])
                for i in self.groups[group]]


def document(root, kind):
    return RefinedPaletteSource(root / "data/sgb" / TABLES[kind], kind)


def palette_documents(root):
    docs, errors = [], []
    for kind in TABLES:
        path = root / "data/sgb" / TABLES[kind]
        try:
            d = document(root, kind)
            labels = [f"{i:03d} | {name or 'Palette'}" + (f" ({d.variants[i]})" if d.variants[i] else "")
                      for i, name in enumerate(d.names)]
            docs.append((d, labels))
        except (OSError, ValueError) as exc:
            errors.append(f"{path.relative_to(root)}: {exc}")
    try:
        style, _, _ = load_styles(root)
        if style is not None:
            docs.append((style, [f"{i:03d} | {name}" for i, name in enumerate(style.names)]))
    except (OSError, ValueError) as exc:
        errors.append(f"{PALETTE_PATH}: {exc}")
    return docs, errors


def base_entries(root):
    doc = document(root, "base")
    return [(name, doc.rgb(i)) for i, name in enumerate(doc.names)
            if doc.variants[i] != "Blue"]


def pokemon_palette_choices(root):
    # These are the legacy fallback assignments, not individual native SGB ramps.
    names = {m[1] for line in asm_lines(root / "constants/palette_constants.asm")
             if (m := re.fullmatch(r"const\s+(PAL_\w+)", line))}
    return {name: rgb for name, rgb in base_entries(root) if name in names}


def pokemon_palette_entry(root, path):
    entry = retail.pokemon_palette_entry(root, path)
    if entry:
        return entry
    # Green's alternative front pictures may use the same conventional filename.
    if path.parent.name == "front_rg":
        return retail.pokemon_palette_entry(root, root / "gfx/pokemon/front" / path.name)
    return None


def key(name):
    return re.sub(r"[^a-z0-9]", "", name.casefold())


def sprite_name(root, path):
    category = sprite_category(root, path)
    if category.startswith("Pokémon"):
        entry = pokemon_palette_entry(root, path)
        return ("mon", key(entry[4])) if entry else ("", "")
    if category == "Trainers" or path.relative_to(root).parts[:2] == ("gfx", "player"):
        name = key(path.stem)
        if name in ("red", "redb"):
            return "trainer", "player"
        return "trainer", name
    return "", ""


def trainer_pictures(root):
    """Map palette rows to picture pointers, including shared trainer art."""
    doc = document(root, "trainer")
    labels = incbin_labels(root, "gfx/pics.asm")
    pointers = [m[1] for line in asm_lines(root / "data/trainers/pic_pointers_money.asm")
                if (m := re.fullmatch(r"pic_money\s+(\w+)\s*,\s*\d+", line))]
    if len(pointers) + 1 != len(doc.names) or doc.names[-1] != "PLAYER":
        raise ValueError("Trainer palette rows do not match trainer pointers")
    index = {}
    for name, pointer in zip(doc.names, pointers):
        path = labels.get(pointer)
        if path:
            index.setdefault(path.with_suffix(".png"), []).append(name)
    for path in (root / "gfx/player/red.png", root / "gfx/player/redb.png"):
        index[path] = ["PLAYER"]
    return index


def palette_preview_index(root):
    index = {}
    try:
        trainers = trainer_pictures(root)
    except (OSError, ValueError):
        trainers = {}
    try:
        styles = load_styles(root)
    except (OSError, ValueError):
        styles = None
    for path in sprite_paths(root, FEATURES.extra_sprite_folders):
        kind, name = sprite_name(root, path)
        if kind == "trainer":
            for trainer in trainers.get(path, []):
                index.setdefault((kind, key(trainer)), []).append(path)
        elif name:
            if kind == "mon" and styles is not None:
                group = style_group(root, path, name, styles)
                if group is None:
                    index.setdefault((kind, name), []).append(path)
                else:
                    for i in (group, group + 1):
                        index.setdefault(("style", styles[0].names[i]), []).append(path)
            entry = pokemon_palette_entry(root, path) if kind == "mon" else None
            if entry:
                index.setdefault(("base", entry[3]), []).append(path)
    return index


def preview_candidates(doc, group, index):
    kind = doc.refined_kind
    name = doc.names[group]
    if kind in ("normal", "shiny"):
        return index.get(("mon", key(name)), [])
    if kind == "style":
        return index.get(("style", name), [])
    if kind == "trainer":
        return index.get(("trainer", key(name)), [])
    if kind == "base":
        return index.get(("base", name), [])
    return []


def native_preview_sources(root, path):
    """Return exact editable documents and groups for each native preview."""
    kind, name = sprite_name(root, path)
    result = {}
    if kind == "mon":
        styles = load_styles(root)
        group = style_group(root, path, name, styles)
        if group is not None:
            doc = styles[0]
            return {f"Native SGB style | {doc.names[i]}": (doc, i)
                    for i in (group, group + 1)}
    if kind:
        names = {name} if kind == "mon" else {key(n) for n in trainer_pictures(root).get(path, [])}
        for table in (("normal", "shiny") if kind == "mon" else ("trainer",)):
            doc = document(root, table)
            order = sorted(range(len(doc.names)), key=lambda i: doc.names[i].startswith("UNUSED"))
            for i in order:
                label = doc.names[i]
                if key(label) in names:
                    title = f"Native SGB {table}" + (f" | {label}" if table == "trainer" else "")
                    result[title] = (doc, i)
    elif sprite_category(root, path) == "Overworld":
        base = document(root, "base")
        for i, label in enumerate(base.names):
            if label == "PAL_ROUTE" and base.variants[i] != "Blue":
                result["SGB map-dependent (route sample)"] = (base, i)
                break
        loc = document(root, "location")
        result.update({f"SGB location | {n}": (loc, i) for i, n in enumerate(loc.names) if n})
    return result


def sprite_palette_previews(root, path):
    return {label: doc.rgb(group) for label, (doc, group) in native_preview_sources(root, path).items()}


def sprite_colour_edits(root, path):
    from .sprite_colours import SpriteColourEdits
    sources = native_preview_sources(root, path)
    base = document(root, "base")
    choices = pokemon_palette_choices(root)
    for i, name in enumerate(base.names):
        if name in choices and base.variants[i] != "Blue":
            sources[name] = (base, i)
    return SpriteColourEdits(sources)


def graphics_set(root, path):
    parts = path.relative_to(root).parts
    if parts[:2] != ("gfx", "pokemon"):
        return "Default"
    if "vanilla" in parts:
        return "Vanilla"
    if "gold_silver" in parts:
        return "Gold / Silver"
    if "front_rg" in parts:
        return "Green front"
    return "Default"


def paired_picture(root, path, matches):
    style = graphics_set(root, path)
    preferred = "Default" if style == "Green front" else style
    exact = [p for p in matches if graphics_set(root, p) == preferred]
    return exact if exact else matches


def paired_preview_palette(root, path, selection, edits=None):
    """Resolve the opposite pose independently while keeping normal/shiny mode."""
    if not selection.startswith(("Native SGB normal", "Native SGB shiny", "Native SGB style | ")):
        return None
    shiny = selection == "Native SGB shiny" or selection.endswith("(shiny)")
    for label, (doc, group) in native_preview_sources(root, path).items():
        if (label == "Native SGB shiny" or label.endswith("(shiny)")) == shiny:
            return edits.rgb_for(doc, group) if edits else doc.rgb(group)
    return None


def town_map_palette(root):
    return dict(base_entries(root)).get("PAL_TOWNMAP", DMG)


def native_map_source(root):
    from ...map_workspace_data import RetailMapSource
    return RetailMapSource(root, "kanto_refined")


def map_overrides(root):
    path = root / "data/sgb/sgb_map_palettes.asm"
    return {m[1]: m[2] for line in asm_lines(path)
            if (m := re.fullmatch(r"sgb_map_palette\s+(\w+)\s*,\s*(\w+)", line))}


def map_stages(root, entries=None, *, context_preview=False):
    stages = ["SGB Auto", "DMG grayscale", "DMG green"]
    try:
        stages += ["SGB | " + n for n, _ in base_entries(root) if n]
        stages += ["SGB | " + n for n in document(root, "location").names if n]
    except (OSError, ValueError):
        pass
    return stages


def map_colors(root, tileset, stage, map_name=None, *, context_preview=False, entries=None):
    if stage in ("DMG grayscale", "DMG green"):
        return [DMG_GREEN if stage == "DMG green" else DMG] * 8, stage
    base = base_entries(root)
    loc = document(root, "location")
    colors = dict(base)
    colors.update({n: loc.rgb(i) for i, n in enumerate(loc.names) if n})
    if stage == "SGB Auto":
        constant = None
        if map_name:
            for line in asm_lines(root / "data/maps/headers" / f"{map_name}.asm"):
                m = re.match(r"map_header\s+\w+\s*,\s*(\w+)\s*,", line)
                if m:
                    constant = m[1]
                    break
        override = map_overrides(root).get(constant, "SGB_MAP_PALETTE_DEFAULT")
        if override != "SGB_MAP_PALETTE_DEFAULT":
            if override not in colors:
                raise ValueError(f"Unknown SGB palette {override}")
            return [colors[override]] * 8, "Native SGB | " + override
        if not map_name:
            return [colors["PAL_ROUTE"]] * 8, "Native SGB route sample"
        return retail.map_colors(root, tileset, "SGB Auto", map_name, entries=base)
    name = stage.removeprefix("SGB | ")
    if name not in colors:
        raise ValueError(f"Unknown preview palette {name}")
    return [colors[name]] * 8, stage


def preview_map_colors(root, tileset, stage, map_name, entries):
    try:
        colors, note = map_colors(root, tileset, stage, map_name)
    except (OSError, ValueError, KeyError, IndexError) as exc:
        colors, note = [DMG] * 8, f"SGB preview unavailable: {exc}"
    return colors, note, [], False


def sprite_preview_colors(root, path, map_name, tileset, stage, entries, **edits):
    colors, note, _, _ = preview_map_colors(root, tileset, stage, map_name, entries)
    return colors[0], note + " (shared map colours; approximate)"


def open_project_editor(selected, window, root):
    if selected in dict(EXTRA_EDITORS):
        from .map_assignments import MapPaletteEditor
        return MapPaletteEditor(window, root, selected)
    return None


def choose_artwork(editor):
    from .artwork_picker import show_artwork_picker
    show_artwork_picker(editor)
