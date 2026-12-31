"""Read the optional SGB artwork palette selector and adjacent RGB pairs."""

import re

from ...palette_data import RGBPaletteSource
from ...source_io import asm_lines
from ...sprite_assets import sprite_category

PALETTE_PATH = "data/sgb/sgb_mon_palette_variants.asm"
SELECTOR_PATH = "engine/gfx/sgb_mon_palette_styles.asm"


class StylePaletteSource(RGBPaletteSource):
    def __init__(self, path):
        super().__init__(path, "map")
        self.refined_kind = "style"
        self.names = []
        self.labels = {}
        self.variants = [""] * len(self.groups)
        label = None
        count = 0
        for line in self.text.splitlines():
            code = line.partition(";")[0].strip()
            if match := re.fullmatch(r"(\w+)::?", code):
                if label is not None and count != 2:
                    raise ValueError(f"{label}: expected adjacent normal and shiny palettes")
                label = match[1]
                if label in self.labels:
                    raise ValueError(f"Duplicate style palette label {label}")
                self.labels[label] = len(self.names)
                count = 0
            elif re.match(r"RGB\b", code, re.I):
                if label is None or count >= 2 or len(code.split(",")) != 12:
                    raise ValueError("Expected exactly two four-colour RGB rows per style label")
                self.names.append(f"{label} ({'normal' if count == 0 else 'shiny'})")
                count += 1
        if not label or count != 2 or len(self.names) != len(self.groups):
            raise ValueError("Incomplete style palette pairs")

    def rgb(self, group):
        return [tuple(round(v * 255 / 31) for v in self.colors[i])
                for i in self.groups[group]]


def load_styles(root):
    """Both files are optional on older revisions; a partial update is not."""
    path, selector = root / PALETTE_PATH, root / SELECTOR_PATH
    if not path.exists() and not selector.exists():
        return None, {}, {}
    doc = StylePaletteSource(path)
    masks = {}
    rules = {}
    in_table = False

    def mask(expr):
        result = 0
        for term in expr.split("|"):
            term = term.strip()
            if term in masks:
                result |= masks[term]
            elif m := re.fullmatch(r"1\s*<<\s*([0-6])", term):
                result |= 1 << int(m[1])
            else:
                raise ValueError(f"Unsupported style mask {term}")
        return result

    for line in asm_lines(selector):
        if m := re.fullmatch(r"DEF\s+(SGB_STYLE_\w+)\s+EQU\s+(.+)", line):
            masks[m[1]] = mask(m[2])
        elif line.rstrip(":") == "SGBMonStyleVariants":
            in_table = True
        elif in_table and re.fullmatch(r"db\s+0", line):
            in_table = False
            break
        elif in_table:
            m = re.fullmatch(r"sgb_style_variant\s+DEX_(\w+)\s*,\s*(.+?)\s*,\s*(\w+)", line)
            if not m:
                raise ValueError(f"Unsupported artwork selector row: {line}")
            species = re.sub(r"[^a-z0-9]", "", m[1].casefold())
            if species in rules or m[3] not in doc.labels:
                raise ValueError(f"Invalid or duplicate artwork selector for {m[1]}")
            rules[species] = mask(m[2]), doc.labels[m[3]]
    if in_table or not rules:
        raise ValueError("Missing or unterminated SGBMonStyleVariants table")
    needed = {"SGB_STYLE_" + name for name in
              ("SW_FRONT", "SW_BACK", "RB_FRONT", "RB_BACK", "GREEN_FRONT", "GS_FRONT", "GS_BACK")}
    if not needed.issubset(masks):
        raise ValueError("Missing artwork style mask definitions")
    return doc, masks, rules


def style_group(root, path, species, styles):
    """Respect the separate front and back style masks used by the game."""
    doc, masks, rules = styles
    if doc is None or species not in rules:
        return None
    parts = path.relative_to(root).parts
    pose = {"Pokémon front": "FRONT", "Pokémon back": "BACK"}.get(sprite_category(root, path))
    if not pose:
        return None
    if "vanilla" in parts:
        symbol = "RB_" + pose
    elif "gold_silver" in parts:
        symbol = "GS_" + pose
    elif "front_rg" in parts:
        symbol = "GREEN_FRONT"
    else:
        symbol = "SW_" + pose
    selected = masks.get("SGB_STYLE_" + symbol)
    if selected is None:
        raise ValueError(f"Missing mask for {symbol}")
    applicable, group = rules[species]
    return group if selected & applicable else None
