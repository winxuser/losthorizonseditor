"""Shared sprite discovery, palette assignments, and source edits."""

import re

from .games import _vanilla as vanilla
from .graphics import sprite_png
from .profiles import detect_profile, get_game
from .sprite_assets import SPRITE_CATEGORIES, filter_sprites, sprite_category
from .sprite_assets import sprite_paths as discover_sprite_paths


def pokemon_palette_change(entry, palette, choices):
    path, raw, (start, end), original, species = entry
    if palette not in choices:
        raise ValueError("Select a defined palette.")
    if raw[start:end] != original.encode():
        raise ValueError("Invalid palette entry.")
    return path, (raw, raw[:start] + palette.encode() + raw[end:])


def new_overworld_sprite(root, name, walking, pixels, palette=None):
    game = get_game(detect_profile(root))
    if not game.FEATURES.edit_overworld_sprites:
        raise ValueError("Sprite creation is supported for vanilla and PokéRed GBC.")
    name = name.strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
        raise ValueError("Use a name containing letters, digits and underscores.")
    symbol = "SPRITE_" + name.upper()
    label = "Studio" + "".join(part.capitalize() for part in name.split("_")) + "Sprite"
    constants = root / "constants/sprite_constants.asm"
    table = root / "data/sprites/sprites.asm"
    graphics = root / "gfx/sprites.asm"
    engine = root / "engine/overworld/map_sprites.asm"
    png = root / "gfx/sprites" / (name + ".png")
    for path in (constants, table, graphics, engine, png):
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("Unsafe source path: " + str(path))
    if png.exists() or png.with_suffix(".2bpp").exists():
        raise ValueError("Sprite graphics already exist.")
    c, t, g, e = (path.read_bytes() for path in (constants, table, graphics, engine))
    if any(re.search(rb"\b" + symbol.encode() + rb"\b", raw) for raw in (c, t)):
        raise ValueError("Sprite constant already exists.")
    if re.search(rb"\b" + label.encode() + rb"\b", g + t):
        raise ValueError("Sprite graphics label already exists.")
    # Require a sequential vanilla table; do not guess at modified layouts.
    names = re.findall(rb"(?m)^[ \t]*const[ \t]+(SPRITE_\w+)\b", c)
    rows = re.findall(rb"(?m)^[ \t]*overworld_sprite[ \t]+\w+,[ \t]*(4|12)[ \t]*;[ \t]*(SPRITE_\w+)[ \t]*\r?$", t)
    if not names or names[0] != b"SPRITE_NONE" or [row[1] for row in rows] != names[1:]:
        raise ValueError("Sprite constants and pointer table do not match.")
    if len(names) > 128:
        raise ValueError("Vanilla sprite pointer arithmetic supports at most 128 IDs.")
    def insert(raw, pattern, line):
        matches = list(re.finditer(pattern, raw, re.M))
        if len(matches) != 1:
            raise ValueError("Could not locate a unique sprite table boundary.")
        pos = matches[0].start()
        return raw[:pos] + line + raw[pos:]
    cn = insert(c, rb"^DEF NUM_SPRITES EQU const_value - 1[ \t]*\r?$",
                f"\tconst {symbol} ; ${len(names):02x}\n".encode())
    tn = insert(t, rb"^[ \t]*assert_table_length NUM_SPRITES[ \t]*\r?$",
                f"\toverworld_sprite {label}, {12 if walking else 4} ; {symbol}\n".encode())
    gn = g.rstrip(b"\r\n") + (f'\n\nSECTION "Studio NPC {name}", ROMX\n\n'
                                  f'{label}:: INCBIN "gfx/sprites/{name}.2bpp"\n').encode()
    # Look up the registered byte count, preserving registers and the saved VRAM slot.
    old = rb"(?m)^[ \t]*cp FIRST_STILL_SPRITE[^\r\n]*\r?\n[ \t]*jr c, \.notFourTileSprite[ \t]*\r?\n"
    replacement = b"""\tpush hl
\tpush de
\tdec a
\tadd a
\tadd a
\tld e, a
\tld d, 0
\trl d
\tld hl, SpriteSheetPointerTable + 2
\tadd hl, de
\tld a, [hl]
\tpop de
\tpop hl
\tcp 4 tiles
\tjr nz, .notFourTileSprite
"""
    en = e
    if walking:
        if replacement not in e:
            en, count = re.subn(old, lambda _: replacement, e)
            if count != 1:
                raise ValueError("Unsupported sprite loader; no changes made.")
    height = 96 if walking else 16
    if len(pixels) != 16 * height:
        raise ValueError("Sprite dimensions do not match the chosen type.")
    changes = {constants: (c, cn), table: (t, tn), graphics: (g, gn),
               png: (None, sprite_png(16, height, pixels))}
    if en != e:
        changes[engine] = (e, en)
    if game.FEATURES.shared_tile_palettes:
        path, raw, entries, end = game.gbc_sprite_palette_table(root, len(rows))
        if palette not in game.gbc_overworld_choices(root):
            raise ValueError("Choose a supported GBC sprite palette.")
        line = f"\t; 0x{len(names):02x}: {symbol}\n\tdb {palette}\n\n".encode()
        changes[path] = (raw, raw[:end] + line + raw[end:])
    return png, symbol, changes


def delete_overworld_sprite(root, png):
    game = get_game(detect_profile(root))
    if not game.FEATURES.edit_overworld_sprites or png.parent != root / "gfx/sprites":
        raise ValueError("Only custom vanilla or GBC overworld sprites can be deleted.")
    name = png.stem
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
        raise ValueError("Unrecognised sprite name.")
    symbol = ("SPRITE_" + name.upper()).encode()
    label = ("Studio" + "".join(part.capitalize() for part in name.split("_")) + "Sprite").encode()
    constants = root / "constants/sprite_constants.asm"
    table = root / "data/sprites/sprites.asm"
    graphics = root / "gfx/sprites.asm"
    binary = png.with_suffix(".2bpp")
    for path in (constants, table, graphics, png, binary):
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("Unsafe source path: " + str(path))
    c, t, g = (path.read_bytes() for path in (constants, table, graphics))
    rows = list(re.finditer(rb"(?m)^[ \t]*overworld_sprite[ \t]+(\w+),[ \t]*(4|12)[ \t]*;[ \t]*(SPRITE_\w+)[ \t]*\r?\n", t))
    names = list(re.finditer(rb"(?m)^[ \t]*const[ \t]+(SPRITE_\w+)\b[^\r\n]*\r?\n", c))
    if not names or names[0][1] != b"SPRITE_NONE" or [r[3] for r in rows] != [n[1] for n in names[1:]]:
        raise ValueError("Sprite constants and pointer table do not match.")
    match = [r for r in rows if r[1] == label and r[3] == symbol]
    section = list(re.finditer(rb'(?m)^SECTION "Studio NPC ' + re.escape(name.encode()) +
        rb'", ROMX[ \t]*\r?\n\r?\n' + re.escape(label) +
        rb'::[ \t]+INCBIN "gfx/sprites/' + re.escape(name.encode()) + rb'\.2bpp"[ \t]*\r?\n', g))
    if len(match) != 1 or len(section) != 1:
        raise ValueError("Only sprites created by Studio can be deleted; original graphics are protected.")
    row = match[0]
    index = rows.index(row) + 1
    const = names[index]
    def remove(raw, m, replacement=b""):
        return raw[:m.start()] + replacement + raw[m.end():]
    # Check every assembly file for references, excluding only the three registration records.
    references = []
    token = re.compile(rb"\b(?:" + re.escape(symbol) + rb"|" + re.escape(label) + rb")\b|gfx/sprites/" + re.escape(name.encode()) + rb"\.(?:png|2bpp)\b")
    for path in root.rglob("*.asm"):
        if not path.is_file() or path.is_symlink():
            continue
        raw = path.read_bytes()
        if path == constants:
            raw = remove(raw, const)
        elif path == table:
            raw = remove(raw, row)
        elif path == graphics:
            raw = remove(raw, section[0])
        for line in raw.splitlines():
            if token.search(line.split(b";", 1)[0]):
                references.append(str(path.relative_to(root)))
                break
    if references:
        raise ValueError("Sprite is still referenced. Remove or replace it in:\n" + "\n".join(references[:15]))
    if index == len(rows):
        cn, tn = remove(c, const), remove(t, row)
    else:
        # Preserve every later ID. A reserved entry points at an existing same-size sheet.
        reserved = f"SPRITE_UNUSED_STUDIO_{index:02X}".encode()
        if any(n[1] == reserved for n in names):
            raise ValueError("Reserved sprite ID already exists.")
        fallback = next((r[1] for r in rows if r[2] == row[2] and r[1] != label
                         and not r[1].startswith(b"Studio")), None)
        if fallback is None:
            raise ValueError("No safe fallback for this reserved sprite ID.")
        cn = remove(c, const, b"\tconst " + reserved + f" ; ${index:02x}\n".encode())
        tn = remove(t, row, b"\toverworld_sprite " + fallback + b", " + row[2] + b" ; " + reserved + b"\n")
    changes = {constants: (c, cn), table: (t, tn), graphics: (g, remove(g, section[0])),
               png: (png.read_bytes(), None)}
    if binary.exists():
        changes[binary] = (binary.read_bytes(), None)
    if game.FEATURES.shared_tile_palettes:
        path, raw, entries, end = game.gbc_sprite_palette_table(root, len(rows))
        entry = entries[index - 1]
        # Studio registration includes a unique preceding ID comment.
        prefix = re.search(rb"(?m)^[ \t]*; 0x[0-9a-fA-F]+: " + re.escape(symbol) + rb"[ \t]*\r?\n$", raw[:entry.start()])
        if prefix is None or prefix.end() != entry.start():
            raise ValueError("Could not verify the custom palette registration.")
        if index == len(rows):
            updated = raw[:prefix.start()] + raw[entry.end():]
        else:
            updated = raw[:prefix.start()] + f"\t; 0x{index:02x}: ".encode() + reserved + b"\n\tdb SPR_PAL_BROWN\n" + raw[entry.end():]
        changes[path] = (raw, updated)
    return symbol.decode(), changes


def sprite_paths(root):
    return discover_sprite_paths(root, get_game(detect_profile(root)).FEATURES.extra_sprite_folders)


def pokemon_palette_entry(root, sprite):
    game = get_game(detect_profile(root))
    return getattr(game, "pokemon_palette_entry", vanilla.pokemon_palette_entry)(root, sprite)


def pokemon_palette_choices(root):
    game = get_game(detect_profile(root))
    return getattr(game, "pokemon_palette_choices", vanilla.pokemon_palette_choices)(root)
