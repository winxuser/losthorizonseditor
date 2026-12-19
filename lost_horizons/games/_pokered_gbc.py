"""PokéRed-GBC graphics, palette tables, and simulated lighting."""

import re

from ..map_palettes import DMG, LABELS, palettes
from ..palette_data import RGBPaletteSource, rgb_sources
from ..source_io import asm_lines, write_resize
from ..sprite_assets import sprite_category, sprite_paths
from ..tilesets import NAMES
from .features import Features

FEATURES = Features(edit_overworld_sprites=True, edit_rgb=True, shared_tile_palettes=True,
                    town_map_extra_palette_tile=5)


def sprite_graphics_generation(root, path):
    parts = path.relative_to(root).parts
    if parts[:2] == ("gfx", "gstrainers"):
        return 2
    if parts[:2] == ("gfx", "trainers"):
        return 1
    if parts[:2] == ("gfx", "pokemon") and len(parts) >= 4:
        if parts[2] in ("gsfront", "gsback"):
            return 2
        if parts[2] in ("front", "back", "front_rg"):
            return 1
    return None


def active_sprite_graphics(root, path):
    generation = sprite_graphics_generation(root, path)
    gen2 = gbc_gen2(root)
    return generation is None or gen2 is None or generation == (2 if gen2 else 1)


TRAINER_ORDER = "HERO YOUNGSTER BUGCATCHER LASS SAILOR JR_TRAINER_M JR_TRAINER_F POKEMANIAC SUPERNERD HIKER BIKER BURGLAR ENGINEER JUGGLER FISHERMAN SWIMMER CUEBALL GAMBLER BEAUTY PSYCHIC ROCKER JUGGLER2 TAMER BIRDKEEPER BLACKBELT GARY1 OAK CHIEF SCIENTIST GIOVANNI ROCKET COOLTRAINER_M COOLTRAINER_F BRUNO BROCK MISTY LT_SURGE ERIKA KOGA BLAINE SABRINA GENTLEMAN GARY2 GARY3 LORELEI CHANNELER AGATHA LANCE"


def gbc_gen2(root):
    path = root / "includes.asm"
    if path.is_file():
        match = re.search(r"(?m)^\s*DEF\s+GEN_2_GRAPHICS\s+EQU\s+([01])\b", path.read_text())
        if match:
            return match[1] == "1"
    return None


def gbc_palette_choices(root):
    gen2 = gbc_gen2(root)
    if gen2 is None:
        return {}
    path = root / "data/sgb/sgb_palettes.asm"
    if not path.is_file():
        return {}
    result = {}
    active = [True]
    for line in path.read_text().splitlines():
        code, _, comment = line.partition(";")
        code = code.strip()
        if code.startswith("IF "):
            cond = code[3:].strip()
            active.append(active[-1] and {"GEN_2_GRAPHICS": gen2, "DEF(_RED)": True, "DEF(_BLUE)": False}.get(cond, False))
        elif code == "ELSE" and len(active) > 1:
            active[-1] = active[-2] and not active[-1]
        elif code == "ENDC" and len(active) > 1:
            active.pop()
        elif active[-1] and code.startswith("RGB "):
            name = re.search(r"\bPAL_\w+", comment)
            try:
                vals = [int(v.strip()) for v in code[4:].split(",")]
            except ValueError:
                continue
            if name and len(vals) == 12 and all(0 <= v <= 31 for v in vals):
                result[name[0]] = [tuple(v * 255 // 31 for v in vals[i:i+3]) for i in range(0,12,3)]
    constants = root / "constants/palette_constants.asm"
    if not constants.is_file():
        return {}
    names = set(re.findall(r"(?m)^\s*const\s+(PAL_\w+)", constants.read_text()))
    return {k:v for k,v in result.items() if k in names}


def gbc_battle_entry(root, sprite):
    path = root / "data/pokemon/palettes.asm"
    gen2 = gbc_gen2(root)
    if gen2 is None or not path.is_file():
        return None
    raw = path.read_bytes()
    match = re.search(rb"(?ms)^IF GEN_2_GRAPHICS[^\n]*\n(.*?)^ELSE[^\n]*\n(.*?)^ENDC\b", raw)
    if not match:
        return None
    pattern = rb"(?m)^[ \t]*db[ \t]+(PAL_\w+)[ \t]*(?:;[ \t]*([^\r\n]*))?"
    old = list(re.finditer(pattern, match[2]))
    new = list(re.finditer(pattern, match[1]))
    if len(old) != 152 or len(new) != 200:
        return None
    def key(value):
        return re.sub(r"[^a-z0-9]", "", value.lower())
    stem = key(sprite.stem)
    category = sprite_category(root, sprite)
    if category == "Trainers":
        if not gen2:
            return None  # Engine uses a fixed constant in this configuration.
        names = TRAINER_ORDER.split()
        aliases = {"fisher":"fisherman", "profoak":"oak", "rival1":"gary1", "rival2":"gary2", "rival3":"gary3"}
        stem = aliases.get(stem, stem)
        hits = [i for i,n in enumerate(names) if key(n)==stem]
        if stem == "juggler":
            return None  # Two trainer IDs share this sprite.
        if len(hits)!=1:
            return None
        index = 152 + hits[0]
        row, offset, name = new[index], match.start(1), names[hits[0]]
    elif category.startswith("Pokémon"):
        folder = sprite.parent.name
        suffix = "b" if category.endswith("back") else "f"
        candidates = [stem, stem[:-1]] if stem.endswith(suffix) else [stem]
        hits = []
        for candidate in candidates:
            hits = [i for i,r in enumerate(old) if r[2] and key(r[2].decode().strip())==candidate]
            if hits:
                break
        if len(hits)!=1:
            return None
        index = hits[0]
        row, offset = (new[index], match.start(1)) if gen2 else (old[index], match.start(2))
        name = old[index][2].decode().strip()
    else:
        return None
    a,b = row.span(1)
    return path,raw,(offset+a,offset+b),row[1].decode(),name


def gbc_overworld_choices(root):
    path = root / "color/data/spritepalettes.asm"
    if not path.is_file():
        return {}
    match = re.search(r"(?ms)^SpritePalettes::?[^\n]*\n(.*?)^SpritePalettesNite:", path.read_text())
    if not match:
        return {}
    colors = []
    for line in match[1].splitlines():
        row = re.fullmatch(r"\s*RGB\s+(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:;.*)?", line)
        if row:
            vals = [int(v) for v in row.groups()]
            if any(v>31 for v in vals):
                return {}
            colors.append(tuple(v*255//31 for v in vals))
    if len(colors)!=32:
        return {}
    names = "ORANGE BLUE GREEN BROWN PURPLE EMOJI TREE ROCK".split()
    # Only expose symbols actually present in source, not hypothetical constants.
    source = (root / "color/sprites.asm").read_text()
    defined = set(re.findall(r"\bSPR_PAL_\w+", source))
    choices = {"SPR_PAL_"+n:colors[i*4:i*4+4] for i,n in enumerate(names) if "SPR_PAL_"+n in defined}
    if "SPR_PAL_RANDOM" in defined:
        choices["SPR_PAL_RANDOM"] = colors[:4]
    return choices


def gbc_overworld_entry(root, sprite):
    path = root / "color/sprites.asm"
    table = root / "data/sprites/sprites.asm"
    graphics = root / "gfx/sprites.asm"
    if not all(p.is_file() for p in (path,table,graphics)):
        return None
    raw = path.read_bytes()
    start = re.search(rb"(?m)^SpritePaletteAssignments::?", raw)
    if not start:
        return None
    end = re.search(rb"(?m)^\s*assert_table_length\b", raw[start.end():])
    if not end:
        return None
    rows = list(re.finditer(rb"(?m)^[ \t]*db[ \t]+(SPR_PAL_\w+)\b", raw[start.end():start.end()+end.start()]))
    pointers = re.findall(r"(?m)^\s*overworld_sprite\s+(\w+)\s*,\s*\d+\s*;\s*(SPRITE_\w+)", table.read_text())
    relative = sprite.relative_to(root).with_suffix(".2bpp").as_posix()
    labels = set(re.findall(r'(?m)^(\w+)::?\s+INCBIN\s+"'+re.escape(relative)+r'"', graphics.read_text()))
    hits = [i for i,(label,_) in enumerate(pointers) if label in labels]
    if len(rows)!=len(pointers) or len(hits)!=1:
        return None
    i=hits[0]
    row=rows[i]
    a,b=row.span(1)
    return path,raw,(start.end()+a,start.end()+b),row[1].decode(),pointers[i][1]


def gbc_sprite_palette_table(root, count):
    path = root / "color/sprites.asm"
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Unsafe palette table path.")
    raw = path.read_bytes()
    block = re.search(rb"(?ms)^SpritePaletteAssignments::?[^\n]*\n(.*?)^[ \t]*assert_table_length NUM_SPRITES[ \t]*\r?$", raw)
    if block is None:
        raise ValueError("Could not locate the GBC sprite palette table.")
    # Match only the body, with absolute offsets for source edits.
    pattern = re.compile(rb"(?m)^[ \t]*db[ \t]+(SPR_PAL_\w+)[ \t]*(?:;[^\r\n]*)?\r?\n")
    rows = list(pattern.finditer(raw, block.start(1), block.end(1)))
    if len(rows) != count:
        raise ValueError("GBC palette table and sprite pointers have different lengths.")
    return path, raw, rows, block.end(1)


GBC_LIGHTING = {
    "Morning (preview)": (1.0, 0.90, 0.76),
    "Afternoon (preview)": (0.96, 0.78, 0.65),
    "Night (preview)": (0.48, 0.60, 0.87),
}


def simulated_lighting(colors, stage):
    factors = GBC_LIGHTING.get(stage)
    if factors is None:
        return [list(palette) for palette in colors]
    return [[tuple(max(0, min(255, round(channel * factor)))
                   for channel, factor in zip(rgb, factors))
             for rgb in palette] for palette in colors]


def legacy_palette_path(root, name):
    table = root / "color/data/map_palette_assignments.asm"
    if not table.exists():
        return root / "color/tilesets" / (name + ".asm"), [name]
    pointers = []
    pending = []
    includes = {}
    inside = False
    for line in asm_lines(table):
        if line.rstrip(":") == "MapPaletteAssignments":
            inside = True
            continue
        if inside:
            if line.startswith("dw "):
                pointers.extend(v.strip() for v in line[3:].split(","))
            elif line.startswith("assert_table_length"):
                inside = False
            continue
        m = re.fullmatch(r"(\w+)::?", line)
        if m:
            pending.append(m[1])
            continue
        m = re.fullmatch(r'INCLUDE\s+"([^"]+)"', line, re.I)
        if m:
            for label in pending:
                includes[label] = m[1]
            pending = []
        else:
            pending = []
    source = includes[pointers[NAMES.index(name)]]
    return root / source, sorted({NAMES[i] for i, label in enumerate(pointers) if i < len(NAMES) and includes.get(label) == source})


def legacy_palette_rows(path):
    names = {v.upper(): i for i, v in enumerate(LABELS)}
    rows = []
    for i, line in enumerate(path.read_text().splitlines(keepends=True)):
        code = line.split(";", 1)[0].strip()
        if not code.startswith("tilepal "):
            continue
        parts = [v.strip() for v in code.split(None, 1)[1].split(",")]
        if parts[0] not in ("0", "$0", "$00"):
            raise ValueError("Unsupported legacy graphics bank")
        vals = [names[v.upper().removeprefix("PAL_BG_")] for v in parts[1:]]
        rows.append((i, vals))
    if not rows:
        raise ValueError("No tilepal definitions")
    return rows


def legacy_tile_palettes(root, name):
    path, _ = legacy_palette_path(root, name)
    return [v for _, vals in legacy_palette_rows(path) for v in vals]


def change_legacy_palette(root, name, tile, palette):
    path, aliases = legacy_palette_path(root, name)
    raw = path.read_bytes()
    lines = raw.decode().splitlines(keepends=True)
    if not 0 <= palette < 8 or tile < 0:
        raise ValueError("Invalid tile or palette")
    for line_no, vals in legacy_palette_rows(path):
        if tile >= len(vals):
            tile -= len(vals)
            continue
        if vals[tile] == palette:
            return
        line = lines[line_no]
        body, sep, comment = line.rstrip("\r\n").partition(";")
        parts = body.split(",")
        old = parts[tile + 1]
        parts[tile + 1] = re.sub(r"\b(?:PAL_BG_)?[A-Za-z_]+\b", LABELS[palette].upper(), old, count=1)
        lines[line_no] = ",".join(parts) + (sep + comment if sep else "") + line[len(line.rstrip("\r\n")):]
        write_resize({path: (raw, "".join(lines).encode())})
        return
    raise ValueError("Tile has no explicit palette entry; no file changed")


def gbc_palette_documents(root):
    sources = [(root / "data/sgb/sgb_palettes.asm", "sgb"),
               (root / "color/data/spritepalettes.asm", "sprite")]
    sources.extend(rgb_sources(root, "gbc"))
    docs, errors = [], []
    for path, kind in sources:
        if not path.is_file():
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            continue
        try:
            doc = RGBPaletteSource(path, kind)
            # Distinguish repeated palette names, conditional Red/Blue rows
            # and separate sprite tables without changing their source order.
            labels = []
            for i, ids in enumerate(doc.groups):
                offset = doc.spans[ids[0]][0][0]
                prefix = doc.text[:offset]
                section = list(re.finditer(r"(?m)^(\w+)::?", prefix))
                section = section[-1][1] if section else ""
                conditions = []
                for line in prefix.splitlines():
                    code = line.split(";", 1)[0].strip()
                    if code.startswith("IF "):
                        conditions.append(code[3:])
                    elif code == "ELSE" and conditions:
                        conditions[-1] = "not (" + conditions[-1] + ")"
                    elif code == "ENDC" and conditions:
                        conditions.pop()
                name = doc.names[i] or f"Slot {i:02X}"
                labels.append(f"{i:02X} | {section} | {name}" +
                              (" [" + ", ".join(conditions) + "]" if conditions else ""))
            docs.append((doc, labels))
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(f"{path.name}: {exc}")
    return docs, errors


def gbc_palette_preview_index(root):
    """Index active PNGs by the same assignments used by the sprite editor."""
    battle, overworld = {}, {}
    for path in sprite_paths(root):
        if not active_sprite_graphics(root, path):
            continue
        category = sprite_category(root, path)
        if category in ("Pokémon front", "Pokémon back", "Trainers"):
            entry = gbc_battle_entry(root, path)
            if entry:
                battle.setdefault(entry[3], []).append(path)
            elif category == "Trainers":
                if gbc_gen2(root) is False:
                    table = (root / "data/pokemon/palettes.asm").read_text()
                    match = re.search(r"(?ms)^IF GEN_2_GRAPHICS[^\n]*\n.*?^ELSE[^\n]*\n(.*?)^ENDC", table)
                    if match:
                        first = re.search(r"(?m)^\s*db\s+(PAL_\w+)", match[1])
                        if first:
                            battle.setdefault(first[1], []).append(path)
                elif path.stem.lower() == "juggler":
                    table = (root / "data/pokemon/palettes.asm").read_text()
                    match = re.search(r"(?ms)^TrainerPalettes:[^\n]*\n(.*?)^ELSE", table)
                    if match:
                        rows = re.findall(r"(?m)^\s*db\s+(PAL_\w+)", match[1])
                        if len(rows) == len(TRAINER_ORDER.split()):
                            for slot in ("JUGGLER", "JUGGLER2"):
                                battle.setdefault(rows[TRAINER_ORDER.split().index(slot)], []).append(path)
        elif category == "Overworld":
            entry = gbc_overworld_entry(root, path)
            if entry:
                name = entry[3]
                if name == "SPR_PAL_RANDOM":
                    for slot in ("ORANGE", "BLUE", "GREEN", "BROWN"):
                        overworld.setdefault("SPR_PAL_"+slot, []).append(path)
                else:
                    overworld.setdefault(name, []).append(path)
    return battle, overworld


def gbc_preview_candidates(doc, group, indexes):
    battle, overworld = indexes
    name = doc.names[group]
    if doc.path.name == "sgb_palettes.asm":
        return battle.get(name, [])
    if doc.path.name == "spritepalettes.asm":
        offset = doc.spans[doc.groups[group][0]][0][0]
        sections = list(re.finditer(r"(?m)^(\w+)::?", doc.text[:offset]))
        section = sections[-1][1] if sections else ""
        if section not in ("SpritePalettes", "SpritePalettesNite", "SpritePalettesNight", "SpritePalettesPokecenter"):
            return []
        slot = name.removeprefix("PAL_OW_")
        if slot == "RED":
            slot = "ORANGE"
        # The Pokecenter healing machine replaces the purple slot; its
        # unlabeled row is not treated as a normal NPC palette.
        return overworld.get("SPR_PAL_"+slot, [])
    return []


def matches(root):
    return (root / "color").is_dir()


def map_stages(root, entries, *, context_preview=False):
    return ["Day", *GBC_LIGHTING]


def map_colors(root, tileset, stage, map_name=None, *, context_preview=False, entries=None):
    if stage in GBC_LIGHTING:
        colors, source = palettes(root, tileset, "Day", map_name, context_preview=True)
        return simulated_lighting(colors, stage), f"{stage} | simulated lighting, not saved to ROM | {source}"
    return palettes(root, tileset, stage, map_name, context_preview=context_preview)


def preview_map_colors(root, tileset, stage, map_name, entries):
    try:
        attrs = legacy_tile_palettes(root, tileset)
        colors, source = map_colors(root, tileset, stage, map_name)
    except (OSError, ValueError, KeyError, IndexError) as exc:
        colors = simulated_lighting([DMG] * 8, stage)
        return colors, "Legacy GBC grayscale fallback: " + str(exc), [0] * 256, False
    return colors, f"Legacy GBC | {source} | shared tile palettes ({len(attrs)} explicit entries)", attrs, True


def sprite_preview_colors(root, path, map_name, tileset, stage, entries, *,
                          selected, assigned, overworld_choices, **edits):
    assignment = gbc_overworld_entry(root, path)
    symbol = assignment[3] if assignment else None
    if selected and assigned in overworld_choices:
        symbol = assigned
    if not symbol and path.stem == "red":
        symbol = "SPR_PAL_ORANGE"
    return simulated_lighting([overworld_choices[symbol]], stage)[0], symbol


pokemon_palette_entry = gbc_battle_entry
palette_documents = gbc_palette_documents
palette_preview_index = gbc_palette_preview_index
preview_candidates = gbc_preview_candidates
