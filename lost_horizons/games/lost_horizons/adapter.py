"""Lost Horizons palettes, tile attributes, VRAM bank 1, and town map rules."""

import re
from pathlib import Path

from ...map_data import (
    append_event,
    blockset_name,
    map_catalog,
    map_ids,
    map_music_choices,
    map_source_settings,
    parse_events,
    resize_limits,
)
from .map_tables import map_tables, bank_table_width, validate_bank_tables
from .map_palettes import (
    map_colors, map_stages, map_slot_labels, edit_map_palette_slots,
    palette_documents as map_palette_documents, stage_label, tileset_constant,
)
from ...palette_data import RGBPaletteSource, gbc_preview_candidates
from ...profiles import grouped_map_engine, implicit_connection_flags, require_map_creation
from ...source_io import asm_lines
from ...sprite_assets import sprite_category, sprite_paths
from ...tilesets import TILESET_IDS
from ...features import Features
from ...profiles import matches_attributes as matches

FEATURES = Features(wild_encounters=True, blockset_extensions=(".bst", ".attr"), edit_rgb=True,
                    resize_blocksets=True, create_maps=True, raw_town_map=True,
                    town_map_extra_palette_tile=0x65)


def lh_rgb(code):
    if not code.startswith("RGB "):
        return None
    try:
        values = tuple(int(v.strip(), 10) for v in code[4:].split(","))
    except ValueError:
        return None
    return values if len(values) == 12 and all(0 <= v <= 31 for v in values) else None


def lh_presets(root):
    path = root / "macros/pokemon_palettes.asm"
    result = {}
    if not path.is_file():
        return result
    macro = name = None
    for line in path.read_text().splitlines():
        code = line.split(";", 1)[0].strip()
        if code.startswith("MACRO "):
            macro = code.split()[1]
            name = None
        elif code == "ENDM":
            macro = name = None
        elif macro in ("vanilla_palette", "vanilla_shiny_palette"):
            match = re.fullmatch(r"(?:IF|ELIF)\s+\\1\s*==\s*(PAL_\w+)", code)
            if match:
                name = match[1]
            elif name and lh_rgb(code):
                result[(macro, name)] = lh_rgb(code)
                name = None
    return result


def lh_picture_index(root):
    """Read the actual picture labels and paths from the ROM source."""
    path = root / "gfx/pics.asm"
    if not path.is_file():
        return {}
    result = {}
    aliases = []
    for line in path.read_text().splitlines():
        code, _, comment = line.partition(";")
        code = code.strip()
        empty_label = re.fullmatch(r"(\w+)::?", code)
        if empty_label:
            aliases.append(empty_label[1])
            continue
        match = re.fullmatch(r'(\w+)::?\s+INCBIN\s+"([^"]+\.pic)"(?:\s*,\s*[^,]+(?:,\s*[^,]+)?)?', code, re.I)
        if match and not re.search(r"\bunused\b", comment, re.I):
            for label in aliases + [match[1]]:
                result[label] = root / Path(match[2]).with_suffix(".png")
        if code:
            aliases.clear()
    return result


def lh_dex_pictures(root, pictures):
    """Map both frames through the base-stat picture pointers to a Dex ID."""
    result = {}
    table = root / "data/pokemon/base_stats.asm"
    constants = root / "constants/pokedex_constants.asm"
    if not table.is_file() or not constants.is_file():
        return result
    dex = {}
    for match in re.finditer(r"(?m)^\s*const\s+(DEX_\w+)\s*;\s*(\d+)\b", constants.read_text()):
        dex[match[1]] = int(match[2])
    for match in re.finditer(r'(?m)^\s*INCLUDE\s+"([^"]+)"', table.read_text()):
        path = root / match[1]
        if not path.is_file():
            continue
        code = "\n".join(line.split(";", 1)[0] for line in path.read_text().splitlines())
        number = re.search(r"(?m)^\s*db\s+(DEX_\w+)\b", code)
        if not number or number[1] not in dex:
            continue
        for pair in re.finditer(r"(?m)^\s*dw\s+(\w+)\s*,\s*(\w+)\s*$", code):
            if pair[1] in pictures and pair[2] in pictures:
                for label in pair.groups():
                    result.setdefault(pictures[label], set()).add(dex[number[1]])
    return {path: next(iter(ids)) for path, ids in result.items() if len(ids) == 1}


def lh_trainer_pictures(root, pictures):
    constants = root / "constants/trainer_constants.asm"
    table = root / "data/trainers/pic_pointers_money.asm"
    if not constants.is_file() or not table.is_file():
        return {}
    classes = [(int(m[2], 16), m[1]) for m in re.finditer(
        r"(?m)^\s*trainer_const\s+(\w+)\s*;\s*\$([0-9A-Fa-f]+)\b", constants.read_text())]
    if not classes or [i for i, _ in classes] != list(range(len(classes))):
        return {}
    pointers = re.findall(r"(?m)^\s*pic_money\s+(\w+)\s*,", table.read_text())
    if len(pointers) != len(classes) - 1:
        return {}
    result = {}
    for (index, name), label in zip(classes[1:], pointers):
        if label in pictures:
            result.setdefault(pictures[label], []).append((index, name))
    return result


def lh_indexed_palette_rows(raw, presets):
    # RGBDS emits entries in physical source order. Comments do not set IDs.
    rows = []
    offset = 0
    for line in raw.splitlines(keepends=True):
        body, _, comment = line.partition(b";")
        code = body.strip()
        if code:
            tokens = code.decode("ascii").split()
            colors = lh_rgb(code.decode("ascii")) or presets.get(tuple(tokens))
            if colors is not None:
                start = offset + len(body) - len(body.lstrip())
                rows.append(((start, start + len(code)), colors,
                             comment.decode("ascii", errors="replace").strip()))
            elif tokens[0] in ("RGB", "vanilla_palette", "vanilla_shiny_palette"):
                raise ValueError("Unsupported palette row: " + code.decode("ascii"))
        offset += len(line)
    if len(rows) != 256:
        raise ValueError(f"Expected 256 palette entries, found {len(rows)}")
    return rows


def lh_dex_palette_row(raw, index, presets):
    try:
        rows = lh_indexed_palette_rows(raw, presets)
    except (ValueError, UnicodeError):
        return None
    if not 0 <= index < len(rows):
        return None
    span, colors, _ = rows[index]
    return span, colors


def lh_palette_names(root, trainer=False):
    path = root / "constants" / ("trainer_constants.asm" if trainer else "pokedex_constants.asm")
    if not path.is_file():
        return {}
    pattern = (r"(?m)^\s*trainer_const\s+(\w+)\s*;\s*\$([0-9a-fA-F]+)\b" if trainer
               else r"(?m)^\s*const\s+DEX_(\w+)\s*;\s*(\d+)\b")
    names = {int(m[2], 16 if trainer else 10): m[1]
             for m in re.finditer(pattern, path.read_text())}
    return names


def lh_overworld_data(root, sprite):
    source = root / "color/sprites.asm"
    table = root / "data/sprites/sprites.asm"
    graphics = root / "gfx/sprites.asm"
    palette = root / "color/data/spritepalettes.asm"
    if not all(p.is_file() for p in (source, table, graphics, palette)):
        return {}, {}, {}
    raw = source.read_bytes()
    symbols = {m[1].decode(): int(m[2]) for m in re.finditer(
        rb"(?m)^\s*DEF\s+((?:SPR|ATK)_PAL_\w+)\s+EQU\s+(\d+)\b", raw)}
    start = re.search(rb"(?m)^SpritePaletteAssignments::?", raw)
    end = re.search(rb"(?m)^\s*assert_table_length\s+NUM_SPRITES\b", raw[start.end():]) if start else None
    if not end:
        return {}, {}, {}
    rows = list(re.finditer(rb"(?m)^[ \t]*db[ \t]+((?:SPR|ATK)_PAL_\w+)\b",
                           raw[start.end():start.end()+end.start()]))
    pointers = re.findall(r"(?m)^\s*overworld_sprite\s+(\w+)\s*,\s*\d+\s*;\s*(SPRITE_\w+)", table.read_text())
    relative = sprite.relative_to(root).with_suffix(".2bpp").as_posix()
    labels = set(re.findall(r'(?m)^(\w+)::?\s+INCBIN\s+"'+re.escape(relative)+r'"', graphics.read_text()))
    assignments = {}
    if len(rows) == len(pointers):
        for i, (label, name) in enumerate(pointers):
            if label in labels and rows[i][1].decode() in symbols:
                a,b = rows[i].span(1)
                assignments[name] = (source, raw, (start.end()+a,start.end()+b), rows[i][1].decode())
    # The player bypasses the NPC assignment table in ColorOverworldSprite.
    player = {"RedSprite", "RedBikeSprite", "RedSkateboardSprite"} & labels
    female = {"GreenSprite", "GreenBikeSprite", "GreenSkateboardSprite"} & labels
    if player or female:
        assignments = {"Player (gender)": (None, None, None, "SPR_PAL_BLUE" if female else "SPR_PAL_ORANGE")}
    data = palette.read_bytes()
    entries = {}
    for context, label in (("Normal", "SpritePalettes"), ("Cavern / Night", "SpritePalettesNight"),
                           ("Pokémon Center", "SpritePalettesPokecenter")):
        head = re.search(rb"(?m)^"+label.encode()+rb"::?[^\r\n]*\r?\n", data)
        if not head:
            continue
        tail = re.search(rb"(?m)^\w+::?", data[head.end():])
        body = data[head.end():head.end()+tail.start()] if tail else data[head.end():]
        rgb = list(re.finditer(rb"(?m)^[ \t]*RGB[ \t]+(\d+)[ \t]*,[ \t]*(\d+)[ \t]*,[ \t]*(\d+)[ \t]*(?=;|\r?$)", body))
        if len(rgb) != 32:
            continue
        for slot in range(8):
            group = rgb[slot*4:slot*4+4]
            values = tuple(int(v) for row in group for v in row.groups())
            if all(0 <= v <= 31 for v in values):
                entries[(context,slot)] = (palette,data,(head.end()+group[0].start(),head.end()+group[-1].end()),values)
    return assignments, symbols, entries


def lh_overworld_changes(assignments, edits, entries, colors):
    changes = {}
    for name, value in edits.items():
        path, raw, (a,b), old = assignments[name] if assignments[name][0] is not None else (None,None,(0,0),value)
        if path and old != value:
            changes.setdefault(path,(raw,[]))[1].append((a,b,value.encode()))
    for key, rgb in colors.items():
        path, raw, (a,b), old = entries[key]
        if rgb != old:
            # Keep the original four RGB lines, indentation, and comments.
            segment = raw[a:b]
            values = iter(rgb)
            segment = re.sub(rb"(?m)(^[ \t]*RGB[ \t]+)\d+[ \t]*,[ \t]*\d+[ \t]*,[ \t]*\d+",
                             lambda m: m[1]+(",".join(f"{next(values):02d}" for _ in range(3))).encode(), segment)
            changes.setdefault(path,(raw,[]))[1].append((a,b,segment))
    result = {}
    for path,(raw,spans) in changes.items():
        updated = raw
        for a,b,value in sorted(spans,reverse=True):
            updated = updated[:a]+value+updated[b:]
        result[path] = (raw,updated)
    return result


def lh_palette_entries(root, sprite, dex_pictures=None, trainer_pictures=None):
    parts = sprite.relative_to(root).parts
    stem = re.sub(r"[^a-z0-9]", "", sprite.stem.lower())
    targets = []
    if len(parts) == 4 and parts[:2] == ("gfx", "pokemon") and stem in ("front", "back"):
        if dex_pictures is None:
            dex_pictures = lh_dex_pictures(root, lh_picture_index(root))
        species = dex_pictures.get(sprite)
        if species is None:
            return {}
        targets = [("Normal", "data/pokemon/normal_palettes.asm", species),
                   ("Shiny", "data/pokemon/shiny_palettes.asm", species)]
    elif parts[:2] == ("gfx", "gstrainers"):
        if stem in ("red", "redb", "kris", "krisback"):
            targets = [("Player", "data/sgb/sgb_palettes.asm",
                        "PAL_HERO" if stem.startswith("red") else "PAL_HERO_FEMALE")]
        else:
            if trainer_pictures is None:
                trainer_pictures = lh_trainer_pictures(root, lh_picture_index(root))
            targets = [(f"{name} ({index})", "data/trainers/palettes.asm", index)
                       for index, name in trainer_pictures.get(sprite, [])]
            targets.sort(key=lambda item: item[0].startswith("UNUSED_"))
    presets = lh_presets(root)
    entries = {}
    for mode, relative, key in targets:
        path = root / relative
        if not path.is_file():
            continue
        raw = path.read_bytes()
        if isinstance(key, int):
            row = lh_dex_palette_row(raw, key, presets)
            if row:
                entries[mode] = (path, raw, row[0], row[1])
            continue
        matches = []
        for match in re.finditer(rb"(?m)^([ \t]*)([^;\r\n]+?)([ \t]*);([^\r\n]*)", raw):
            comment = match[4].decode("ascii", errors="replace").strip()
            if mode == "Player":
                valid = comment.split()[:1] == [key]
            else:
                label = re.match(r"\d+\s+(\w+)", comment)
                valid = bool(label and re.sub(r"[^a-z0-9]", "", label[1].lower()) == key)
            if not valid:
                continue
            code = match[2].decode("ascii").strip()
            colors = lh_rgb(code)
            if colors is None:
                tokens = code.split()
                if len(tokens) == 2:
                    colors = presets.get(tuple(tokens))
            if colors is not None:
                matches.append((path, raw, match.span(2), colors))
        if len(matches) == 1:
            entries[mode] = matches[0]
    return entries


def lh_palette_changes(entries, edits):
    pending = {}
    for mode, colors in edits.items():
        path, raw, (start, end), original = entries[mode]
        if colors == original:
            continue
        code = "RGB " + ", ".join(",".join(f"{v:02d}" for v in colors[i:i+3])
                                  for i in range(0, 12, 3))
        pending.setdefault(path, (raw, []))[1].append((start, end, code.encode("ascii")))
    changes = {}
    for path, (raw, replacements) in pending.items():
        updated = raw
        for start, end, code in sorted(replacements, reverse=True):
            updated = updated[:start] + code + updated[end:]
        changes[path] = (raw, updated)
    return changes


class LHPortraitPaletteSource:
    """A row may be a literal RGB palette or a shared preset invocation."""
    def __init__(self, path, presets, sgb=False, names=None):
        self.path = path
        self.raw = path.read_bytes()
        self.groups, self.colors, self.names, self.rows = [], [], [], []
        names = names or {}
        if not sgb:
            for index, (span, rgb, comment) in enumerate(lh_indexed_palette_rows(self.raw, presets)):
                label = re.match(r"(\d+)\s+(\w+)", comment)
                # Prefer the actual constant. A stale comment must never
                # change which species receives an edited palette.
                name = names.get(index)
                if name is None:
                    name = label[2] if label and int(label[1]) == index else f"Entry {index:03d}"
                self.add_row(span, rgb, name)
        else:
            for match in re.finditer(rb"(?m)^([ \t]*)([^;\r\n]+?)([ \t]*);([^\r\n]*)", self.raw):
                code = match[2].decode("ascii").strip()
                comment = match[4].decode("ascii", errors="replace").strip()
                name = re.match(r"(PAL_\w+)\b", comment)
                rgb = lh_rgb(code) or presets.get(tuple(code.split()))
                if name and rgb is not None:
                    self.add_row(match.span(2), rgb, name[1])
        if not self.groups:
            raise ValueError("Expected a complete palette table")
        self.original = self.colors[:]

    def add_row(self, span, rgb, name):
        self.names.append(name)
        self.rows.append(span)
        start = len(self.colors)
        self.groups.append(list(range(start, start+4)))
        self.colors.extend(tuple(rgb[i:i+3]) for i in range(0,12,3))

    def replacement(self):
        raw = self.raw
        for ids,(a,b) in reversed(list(zip(self.groups,self.rows))):
            if all(self.colors[i]==self.original[i] for i in ids):
                continue
            code = "RGB " + ", ".join(",".join(f"{v:02d}" for v in self.colors[i]) for i in ids)
            raw = raw[:a]+code.encode("ascii")+raw[b:]
        return raw


def lh_palette_documents(root):
    docs, errors = [], []
    presets = lh_presets(root)
    for relative, title in (
        ("data/pokemon/normal_palettes.asm", "Normal"),
        ("data/pokemon/shiny_palettes.asm", "Shiny"),
        ("data/trainers/palettes.asm", "Trainer"),
        ("data/sgb/sgb_palettes.asm", "System / player"),
    ):
        path = root / relative
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            continue
        try:
            doc = LHPortraitPaletteSource(path, presets, title=="System / player",
                                           lh_palette_names(root, title=="Trainer") if title!="System / player" else None)
            labels = [f"{i:03d} | {title} | {name}" for i,name in enumerate(doc.names)]
            docs.append((doc, labels))
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(f"{relative}: {exc}")
    # Reuse the numeric parser for overworld palettes only; map bank palettes
    # have a different layout and remain in the map editor.
    path = root / "color/data/spritepalettes.asm"
    if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root.resolve()):
        try:
            doc = RGBPaletteSource(path, "sprite")
            labels = []
            for i,ids in enumerate(doc.groups):
                offset = doc.spans[ids[0]][0][0]
                sections = list(re.finditer(r"(?m)^(\w+)::?", doc.text[:offset]))
                section = sections[-1][1] if sections else ""
                labels.append(f"{i:02X} | {section} | {doc.names[i] or 'Slot '+str(i)}")
            docs.append((doc, labels))
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(f"{path.name}: {exc}")
    try:
        map_docs, map_errors = map_palette_documents(root)
        docs.extend(map_docs)
        errors.extend(map_errors)
    except (OSError, ValueError) as exc:
        errors.append("Map palette library: " + str(exc))
    return docs, errors


def lh_palette_preview_index(root):
    pictures = lh_picture_index(root)
    dex, trainers, players, overworld = {}, {}, {}, {}
    available = set(sprite_paths(root))
    for path, index in lh_dex_pictures(root,pictures).items():
        if path in available:
            dex.setdefault(index, []).append(path)
    for path, rows in lh_trainer_pictures(root,pictures).items():
        if path in available:
            for index,_ in rows:
                trainers.setdefault(index, []).append(path)
    for path in sorted(available):
        if path.relative_to(root).parts[:2]==("gfx","gstrainers"):
            stem = re.sub(r"[^a-z0-9]", "", path.stem.lower())
            if stem in ("red","redb","kris","krisback"):
                key = "PAL_HERO" if stem.startswith("red") else "PAL_HERO_FEMALE"
                players.setdefault(key, []).append(path)
        if sprite_category(root,path)=="Overworld":
            assignments,_,_ = lh_overworld_data(root,path)
            for _,_,_,name in assignments.values():
                slots = ("SPR_PAL_ORANGE","SPR_PAL_BLUE","SPR_PAL_GREEN","SPR_PAL_BROWN") if name=="SPR_PAL_RANDOM" else (name,)
                for slot in slots:
                    if path not in overworld.setdefault(slot,[]):
                        overworld[slot].append(path)
    return dex,trainers,players,overworld


def lh_preview_candidates(doc,group,indexes):
    dex,trainers,players,overworld = indexes
    name = doc.path.name
    if name in ("normal_palettes.asm","shiny_palettes.asm"):
        return sorted(dex.get(group,[]))
    if name=="palettes.asm":
        return sorted(trainers.get(group,[]))
    if name=="sgb_palettes.asm":
        return players.get(doc.names[group],[])
    return gbc_preview_candidates(doc,group,({},overworld))


def preview_map_colors(root, tileset, stage, map_name, entries):
    colors, source = map_colors(root, tileset, stage, map_name)
    return colors, source, [], False


def sprite_preview_colors(root, path, map_name, tileset, stage, entries, *,
                          selected, overworld_edits, overworld_colors, **edits):
    assignments, symbols, rows = lh_overworld_data(root, path)
    sprite_symbol = edits.get("sprite_symbol")
    symbol = assignments[sprite_symbol][3] if sprite_symbol else next(iter(assignments.values()))[3]
    if selected and overworld_edits:
        symbol = next(iter(overworld_edits.values()))
    context = "Normal"
    constant = tileset_constant(root, tileset, map_name)
    # Weather and time-of-day tint BG palettes only. The OBJ loader has
    # separate palettes for caverns, Centers, and Nihon's Plateau lobby.
    if constant == "CAVERN":
        context = "Cavern / Night"
    elif constant == "POKECENTER":
        context = "Pokémon Center"
    else:
        header = root / "data/maps/headers" / (map_name + ".asm")
        if header.is_file() and any(re.match(
            r"map_header\s+\w+\s*,\s*INDIGO_PLATEAU_LOBBY\s*,", line
        ) for line in asm_lines(header)):
            if map_ids(root).get("INDIGO_PLATEAU_LOBBY", (None,))[0] == "MAPGROUP_NIHON":
                context = "Pokémon Center"
    random_palette = symbol == "SPR_PAL_RANDOM"
    if random_palette:
        # Runtime chooses one of the first four palettes per sprite.
        symbol = "SPR_PAL_ORANGE"
    key = context, symbols[symbol]
    values = overworld_colors.get(key) if selected else None
    if values is None:
        values = rows[key][3]
    colors = [tuple(v * 255 // 31 for v in values[i:i+3]) for i in range(0, 12, 3)]
    return colors, f"{symbol} | {context}" + (" (random assignment sample)" if random_palette else "")


palette_documents = lh_palette_documents
palette_preview_index = lh_palette_preview_index
preview_candidates = lh_preview_candidates


def indoor_locations(root):
    path = root / "data/maps/town_map_entries.asm"
    raw = path.read_text()
    m = re.search(r"(?ms)^InternalMapEntries::?\s*\n(.*?)^\s*assert_table_length\s+NUM_INDOOR_MAP_GROUPS\b", raw)
    if not m:
        raise ValueError("Unsupported indoor town map table.")
    return dict((a, (b, c, d)) for a, b, c, d in re.findall(r"(?m)^\s*indoor_map\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\w+)\s*(?:;[^\n]*)?$", m[1]))


def create_map_plan(root, name, constant, width, height, tileset, fill, border, music, location):
    require_map_creation(root)
    if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", name) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", constant):
        raise ValueError("Use a CamelCase map name and an UPPER_CASE constant.")
    if tileset not in TILESET_IDS:
        raise ValueError("Unknown tileset.")
    capacity, padding = resize_limits(root)
    if not (1 <= width <= 127 and 1 <= height <= 127 and (width + 2 * padding) * (height + 2 * padding) <= capacity):
        raise ValueError("Map dimensions exceed the engine's padded map buffer.")
    blockset = root / "gfx/blocksets" / (blockset_name(root, tileset) + ".bst")
    size = blockset.stat().st_size
    if size % 16 or not all(0 <= v < min(256, size // 16) for v in (fill, border)):
        raise ValueError("Fill or border block is outside the tileset.")
    ids = map_ids(root)
    if constant in ids or name in map_catalog(root):
        raise ValueError("Map already exists.")
    cp = root / "constants/map_constants.asm"
    raw = cp.read_text()
    if re.search(r"\b" + re.escape(constant) + r"\b", raw):
        raise ValueError("Constant already present in source.")
    main = [i for g, i in ids.values() if g == "MAPGROUP_NIHON"]
    if not main or main != list(range(len(main))) or len(main) >= 255:
        raise ValueError("Unsupported map numbering or no free map IDs.")
    if not re.search(r"(?m)^\s*end_indoor_group\s+\w+\s*(?:;[^\n]*)?\n\s*DEF NUM_MAPS EQU const_value", raw):
        raise ValueError("Cannot safely append an indoor map.")
    loc = indoor_locations(root)
    if location not in loc:
        raise ValueError("Select an existing town map location.")
    if music not in map_music_choices(root):
        raise ValueError("Select existing map music.")
    changes = {}

    def insert(path, pattern, addition):
        old = path.read_bytes()
        s = old.decode("utf-8")
        matches = list(re.finditer(pattern, s, re.M))
        if len(matches) != 1:
            raise ValueError("Cannot locate unique insertion point: " + str(path))
        at = matches[0].start()
        changes[path] = (old, (s[:at] + addition + s[at:]).encode("utf-8"))
    insert(
        cp,
        r"^DEF NUM_MAPS EQU const_value\b",
        f"\tmap_const {constant}, {width}, {height}\n\tend_indoor_group {constant}\n"
    )
    tables, bank_opcode = map_tables(root, len(main))
    for f, entry in [
        ("data/maps/map_header_banks.asm", f"{bank_opcode} BANK({name}_h)"),
        ("data/maps/map_header_pointers.asm", f"dw {name}_h"),
        ("data/maps/songs.asm", f"db {music}"),
        ("data/wild/grass_water.asm", "dw NothingWildMons")]:
        changes[root / f] = tables[f].append(entry, constant)
    x, y, label = loc[location]
    insert(
        root / "data/maps/town_map_entries.asm",
        r"^[ \t]*assert_table_length[ \t]+NUM_INDOOR_MAP_GROUPS\b",
        f"\tindoor_map {constant}, {x}, {y}, {label}\n"
    )
    includes = f'\nSECTION "Editor Map {name}", ROMX\n\nINCLUDE "data/maps/headers/{name}.asm"\nINCLUDE "scripts/{name}.asm"\nINCLUDE "data/maps/objects/{name}.asm"\n{name}_Blocks: INCBIN "maps/{name}.blk"\n\n'
    mp = root / "maps.asm"
    if re.search(r'(?m)^PUSHS\s*\nSECTION FRAGMENT "Cross Region Warp Entries"', mp.read_text()):
        insert(mp, r'^PUSHS[ \t]*\nSECTION FRAGMENT "Cross Region Warp Entries"', includes)
    else:
        old = mp.read_bytes()
        changes[mp] = (old, old + includes.encode())
    for filename, data in {
        f"data/maps/headers/{name}.asm": f"\tmap_header {name}, {constant}, {tileset}" + ("" if implicit_connection_flags(root) else ", 0") + "\n\tend_map_header\n",
        f"scripts/{name}.asm": f"{name}_Script:\n\tjp EnableAutoTextBoxDrawing\n\n{name}_TextPointers:\n\tdef_text_pointers\n",
        f"data/maps/objects/{name}.asm": f"\tobject_const_def\n\n{name}_Object:\n\tdb ${border:02x} ; border block\n\tdef_warp_events\n\tdef_bg_events\n\tdef_object_events\n\tdef_warps_to {constant}\n",
        f"maps/{name}.blk": bytes([fill]) * (width * height)
        }.items():
        path = root / filename
        if path.exists():
            raise ValueError("File already exists: " + filename)
        changes[path] = (None, data.encode() if isinstance(data, str) else data)
    return len(main), changes


def region2_outdoor_count(root):
    path = root / "constants/map_constants.asm"
    raw = path.read_text()
    m = re.search(r"(?ms)^[ \t]*new_map_group[ \t]+MAPGROUP_REGION_2[ \t]*\n(.*?)^DEF FIRST_REGION2_INDOOR_MAP EQU const_value\b", raw)
    if not m:
        raise ValueError("This project does not have a supported Region 2 map group.")
    lines = [l.split(";", 1)[0].strip() for l in m[1].splitlines()]
    count = sum(bool(re.fullmatch(r"map_const\s+\w+\s*,\s*\d+\s*,\s*\d+", l)) for l in lines)
    if any(l and not re.fullmatch(r"map_const\s+\w+\s*,\s*\d+\s*,\s*\d+", l) for l in lines):
        raise ValueError("Unsupported Region 2 outdoor constants.")
    ids = [i for g, i in map_ids(root).values() if g == "MAPGROUP_REGION_2"]
    if ids != list(range(count)):
        raise ValueError("Cannot add outdoor maps after Region 2 interiors without renumbering them.")
    # Older engines doubled the map ID in an eight-bit register. The
    # upgraded loader carries the full offset into DE, but $ff is LAST_MAP.
    loader = root / "color/loadpalettes.asm"
    code = "\n".join(asm_lines(loader)) if loader.is_file() else ""
    roof = code.partition("LoadTownPalette:")[2]
    full_offset = re.search(r"(?m)^ld e, c\nld d, 0\nsla e\nrl d\nadd hl, de$", roof)
    limit = 255 if full_offset else 128
    if count >= limit:
        raise ValueError(f"Region 2 roof palette indexing permits at most {limit} outdoor maps.")
    return count


def outdoor_sprite_sets(root):
    return sorted(set(re.findall(r"(?m)^[ \t]*db[ \t]+(SPRITESET_\w+)[ \t]*(?:;[^\n]*)?$", (root / "data/maps/sprite_sets.asm").read_text())))


def region2_outdoor_plan(
    root,
    name,
    constant,
    width,
    height,
    tileset,
    fill,
    border,
    music,
    display,
    x,
    y,
    sprites
):
    require_map_creation(root)
    count = region2_outdoor_count(root)
    if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", name) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", constant):
        raise ValueError("Use a CamelCase map name and UPPER_CASE constant.")
    if not re.fullmatch(r"[A-Z0-9 .!?'-]{1,18}", display):
        raise ValueError("Use a town name of 1–18 uppercase characters.")
    if not (0 <= x <= 15 and 0 <= y <= 15):
        raise ValueError("Town map coordinates must be 0–15.")
    if tileset not in TILESET_IDS:
        raise ValueError("Unknown tileset.")
    capacity, padding = resize_limits(root)
    if not (1 <= width <= 127 and 1 <= height <= 127 and (width + 2 * padding) * (height + 2 * padding) <= capacity):
        raise ValueError("Map dimensions exceed the padded map buffer.")
    size = (root / "gfx/blocksets" / (blockset_name(root, tileset) + ".bst")).stat().st_size
    if size % 16 or not all(0 <= v < min(256, size // 16) for v in (fill, border)):
        raise ValueError("Invalid fill or border block.")
    cp = root / "constants/map_constants.asm"
    if constant in map_ids(root) or re.search(r"\b" + re.escape(constant) + r"\b", cp.read_text()):
        raise ValueError("Map constant already exists.")
    if music not in map_music_choices(root) or sprites not in outdoor_sprite_sets(root):
        raise ValueError("Select existing music and sprite set.")
    changes = {}

    def insert(path, pattern, addition):
        old = path.read_bytes()
        s = old.decode()
        matches = list(re.finditer(pattern, s, re.M))
        if len(matches) != 1:
            raise ValueError("Cannot find unique insertion point in " + str(path))
        at = matches[0].start()
        changes[path] = (old, (s[:at] + addition + s[at:]).encode())

    def table(file, label, directive, entry, ending=None):
        path = root / file
        old = path.read_bytes()
        s = old.decode()
        start = list(re.finditer(r"^" + re.escape(label) + r"::?[ \t]*\r?\n", s, re.M))
        if len(start) != 1:
            raise ValueError("Missing unique table " + label)
        tail = s[start[0].end():]
        if ending:
            ends = list(re.finditer(ending, tail, re.M))
            if len(ends) != 1:
                raise ValueError("Missing table boundary " + label)
            body = tail[:ends[0].start()]
            pos = start[0].end() + ends[0].start()
        else:
            # Header tables end immediately before the lookup function/documentation.
            body = ""
            pos = start[0].end()
            for line in tail.splitlines(keepends=True):
                code = line.split(";", 1)[0].strip()
                if not code or re.match(r"^(?:table_width|" + directive + r")\s+", code):
                    body += line
                    if code:
                        pos = start[0].end() + len(body)
                else:
                    break
            if not re.match(r"\s*(?:;[^\n]*\n\s*)*\w+::?", s[pos:]):
                raise ValueError("Unexpected header table layout " + label)
        rows = [l.split(";", 1)[0].strip() for l in body.splitlines()]
        rows = [l for l in rows if l and not l.startswith("table_width ")]
        if len(rows) != count or any(not re.match(r"^" + directive + r"\s+", l) for l in rows):
            raise ValueError("Table length mismatch: " + label)
        changes[path] = (old, (s[:pos] + "\t" + entry + " ; " + constant + "\n" + s[pos:]).encode())
    insert(
        cp,
        r"^DEF FIRST_REGION2_INDOOR_MAP EQU const_value\b",
        f"\tmap_const {constant}, {width}, {height}\n"
    )
    outdoor_end = r"^[ \t]*assert_table_length[ \t]+FIRST_REGION2_INDOOR_MAP\b"
    tables, bank_opcode = map_tables(root, 0, count)
    for f, entry in [
        ("data/maps/map_header_banks.asm", f"{bank_opcode} BANK({name}_h)"),
        ("data/maps/map_header_pointers.asm", f"dw {name}_h"),
        ("data/maps/songs.asm", "db " + music),
        ("data/wild/grass_water.asm", "dw NothingWildMons")]:
        changes[root / f] = tables[f].append(entry, constant)
    table("data/maps/sprite_sets.asm", "Region2MapSpriteSets", "db", "db " + sprites, outdoor_end)
    table(
        "data/maps/town_map_entries.asm",
        "Region2ExternalMapEntries",
        "outdoor_map",
        f"outdoor_map {x}, {y}, {name}Name",
        outdoor_end
    )
    names = root / "data/maps/names.asm"
    old = names.read_bytes()
    if re.search(rb"\b" + name.encode() + rb"Name\b", old):
        raise ValueError("Town name label already exists.")
    changes[names] = (old, old.rstrip(b"\r\n") + f'\n{name}Name: db "{display}@"\n'.encode())
    roof_files = sorted((root / "color/data").glob("roofpalettes*.asm"))
    if not roof_files:
        raise ValueError("Region 2 roof tables are missing.")
    for path in roof_files:
        suffix = path.stem.removeprefix("roofpalettes")
        stage = stage_label(suffix[1:].replace("_", " ").title()) if suffix else ""
        label = "Region2RoofPalettes" + stage
        roof = "PalletRoof" + ("_" + stage if stage else "")
        if not re.search(r"(?m)^" + roof + r"::?\s*$", path.read_text()):
            raise ValueError("Missing default roof palette: " + roof)
        table(
            str(path.relative_to(root)),
            label,
            "dw",
            "dw " + roof,
            r"^[ \t]*ASSERT\s+\(@\s*-\s*" + label + r"\)\s*/\s*2\s*==\s*FIRST_REGION2_INDOOR_MAP\b"
        )
    includes = f'\nSECTION "Editor Map {name}", ROMX\n\nINCLUDE "data/maps/headers/{name}.asm"\nINCLUDE "scripts/{name}.asm"\nINCLUDE "data/maps/objects/{name}.asm"\n{name}_Blocks: INCBIN "maps/{name}.blk"\n\n'
    insert(root / "maps.asm", r'^PUSHS[ \t]*\nSECTION FRAGMENT "Cross Region Warp Entries"', includes)
    for filename, data in {
        f"data/maps/headers/{name}.asm": f"\tmap_header {name}, {constant}, {tileset}" + ("" if implicit_connection_flags(root) else ", 0") + "\n\tend_map_header\n",
        f"scripts/{name}.asm": f"{name}_Script:\n\tjp EnableAutoTextBoxDrawing\n\n{name}_TextPointers:\n\tdef_text_pointers\n",
        f"data/maps/objects/{name}.asm": f"\tobject_const_def\n\n{name}_Object:\n\tdb ${border:02x} ; border block\n\tdef_warp_events\n\tdef_bg_events\n\tdef_object_events\n\tdef_warps_to {constant}\n",
        f"maps/{name}.blk": bytes([fill]) * (width * height)
        }.items():
        path = root / filename
        if path.exists():
            raise ValueError("File already exists: " + filename)
        changes[path] = (None, data.encode() if isinstance(data, str) else data)
    return count, changes


def duplicate_map_plan(
    root,
    source,
    name,
    constant,
    location,
    copy_events=False,
    display=None,
    x=None,
    y=None,
    sprites=None
):
    require_map_creation(root)
    src = map_source_settings(root, source)
    w, h = src["width"], src["height"]
    common = (root, name, constant, w, h, src["tileset"], src["data"][0], src["border"], src["music"])
    if src["outdoor"]:
        if not grouped_map_engine(root):
            raise ValueError("Outdoor duplication is not supported for this map engine yet.")
        index, changes = region2_outdoor_plan(* common, display, x, y, sprites)
    else:
        index, changes = create_map_plan(* common, location)
    path = root / "maps" / (name + ".blk")
    changes[path] = (None, src["data"])
    if copy_events:
        op = root / "data/maps/objects" / (name + ".asm")
        sp = root / "scripts" / (name + ".asm")
        raw = changes[op][1]
        script = changes[sp][1]
        for _, kind, _, args, ex, ey in parse_events(src["objects"]):
            if kind == "warp_event" or (kind == "object_event" and len(args) != 6):
                continue
            lines, pos, newargs, script = append_event(
                raw,
                script,
                name,
                kind,
                ex,
                ey,
                w,
                h,
                "NPC" if kind == "object_event" else "Sign"
            )
            if kind == "object_event":
                # Keep visual sprite and valid movement; no original text or trainer IDs.
                if args[3] not in ("STAY", "WALK") or args[4] not in (
                    "NONE",
                    "ANY_DIR",
                    "UP",
                    "DOWN",
                    "LEFT",
                    "RIGHT",
                    "UP_DOWN",
                    "LEFT_RIGHT"
                ):
                    raise ValueError("Unsupported NPC movement; duplicate layout only.")
                if src["outdoor"] and sprites != src["sprites"]:
                    raise ValueError("Use the original sprite set to copy NPCs.")
                newargs = newargs[:2] + args[2:5] + newargs[5:]
            lines.insert(pos, "\t" + kind + " " + ", ".join(newargs) + "\n")
            raw = "".join(lines).encode()
        changes[op] = (None, raw)
        changes[sp] = (None, script)
    return index, changes


def delete_map_plan(root, name):
    src = map_source_settings(root, name)
    constant = src["constant"]
    group = src["group"]
    ids = map_ids(root)
    index = ids[constant][1]
    group_ids = [i for g, i in ids.values() if g == group]
    if index != max(group_ids):
        raise ValueError("Only the final map in its region can be removed without renumbering other maps.")
    if (group == "MAPGROUP_REGION_2") != src["outdoor"]:
        raise ValueError("Unsupported deletion layout.")
    validate_bank_tables(root)
    changes = {}

    def remove(path, pattern):
        old = path.read_bytes()
        s = old.decode()
        new, n = re.subn(pattern, "", s, flags=re.M)
        if n != 1:
            raise ValueError("Expected exactly one generated entry in " + str(path))
        changes[path] = (old, new.encode())
    c = re.escape(constant)
    n = re.escape(name)
    cp = root / "constants/map_constants.asm"
    suffix = "" if src["outdoor"] else r"^[ \t]*end_indoor_group[ \t]+" + c + r"[ \t]*(?:;[^\n]*)?\n"
    remove(cp, r"^[ \t]*map_const[ \t]+" + c + r"[ \t]*,[^\n]*\n" + suffix)
    mp = root / "maps.asm"
    remove(mp, r'^SECTION "Editor Map ' + n + r'", ROMX[ \t]*\n(?:[ \t]*\n)*INCLUDE "data/maps/headers/' + n + r'\.asm"\nINCLUDE "scripts/' + n + r'\.asm"\nINCLUDE "data/maps/objects/' + n + r'\.asm"\n' + n + r'_Blocks: INCBIN "maps/' + n + r'\.blk"\n')
    for f, opcode in [
        ("data/maps/map_header_banks.asm", "dw" if bank_table_width(root) == 2 else "db"),
        ("data/maps/map_header_pointers.asm", "dw"),
        ("data/maps/songs.asm", "db"),
        ("data/wild/grass_water.asm", "dw")
    ]:
        remove(root / f, r"^[ \t]*" + opcode + r"[ \t]+[^;\n]+;[ \t]*" + c + r"[ \t]*\n")
    if src["outdoor"]:
        remove(root / "data/maps/sprite_sets.asm", r"^[ \t]*db[ \t]+[^;\n]+;[ \t]*" + c + r"[ \t]*\n")
        remove(root / "data/maps/town_map_entries.asm", r"^[ \t]*outdoor_map[ \t]+[^;\n]+;[ \t]*" + c + r"[ \t]*\n")
        remove(root / "data/maps/names.asm", r"^" + n + r'Name:[ \t]*db[ \t]+"[^"\n]*"[ \t]*\n')
        for p in (root / "color/data").glob("roofpalettes*.asm"):
            remove(p, r"^[ \t]*dw[ \t]+[^;\n]+;[ \t]*" + c + r"[ \t]*\n")
    else:
        remove(root / "data/maps/town_map_entries.asm", r"^[ \t]*indoor_map[ \t]+" + c + r"[ \t]*,[^\n]*\n")
    for p in (
        root / "data/maps/headers" / (name + ".asm"),
        root / "data/maps/objects" / (name + ".asm"),
        root / "scripts" / (name + ".asm"),
        root / "maps" / (name + ".blk")
    ):
        changes[p] = (p.read_bytes(), None)
    # Check all remaining source, including generated object/text symbols and labels.
    symbols = {
        constant,
        name,
        name + "Name",
        name + "_h",
        name + "_Blocks",
        name + "_Object",
        name + "_Script",
        name + "_TextPointers"
    }
    for p, (old, new) in changes.items():
        if new is None and p.suffix == ".asm":
            for line in old.decode().splitlines():
                m = re.match(r"^[ \t]*(?:const_export|dw_const\s+[^,]+,)\s+(\w+)", line)
                if m:
                    symbols.add(m[1])
                m = re.match(r"^(\w+)::?", line)
                if m and line.startswith(name):
                    symbols.add(m[1])
    pat = re.compile(r"\b(?:" + "|".join(re.escape(s) for s in symbols) + r"|(?:GROUP_|MAP_|INDOORGROUP_)" + c + r"|" + c + r"_(?:WIDTH|HEIGHT))\b")
    refs = []
    for p in root.rglob("*.asm"):
        if ".git" in p.parts:
            continue
        data = changes[p][1] if p in changes else p.read_bytes()
        if data is None:
            continue
        for num, line in enumerate(data.decode(errors="replace").splitlines(), 1):
            if pat.search(line.split(";", 1)[0]):
                refs.append(f"{p.relative_to(root)}:{num}")
    if refs:
        raise ValueError("Map still has source references. Remove or redirect them first:\n" + "\n".join(refs[:20]))
    return changes
