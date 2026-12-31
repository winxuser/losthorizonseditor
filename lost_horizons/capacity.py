"""Read-only engine capacity analysis.

A table's current size is not an engine limit. Unknown or conditional layouts
stay unknown; no reported candidate is permission to overwrite a source slot.
"""
from dataclasses import dataclass
from pathlib import Path
import re

from .profiles import detect_profile, get_game, initial_map_group


@dataclass(frozen=True)
class Capacity:
    category: str
    name: str
    used: int | None
    allocated: int | None = None
    limit: int | None = None
    candidates: tuple[int, ...] = ()
    reserved: tuple[int, ...] = ()
    basis: str = "Unverified"
    source: str = ""
    note: str = ""
    unit: str = "IDs"
    largest_free: int | None = None
    issue: str = ""

    @property
    def occupancy(self):
        return self.allocated if self.allocated is not None else self.used

    @property
    def headroom(self):
        if (self.limit is None or self.occupancy is None
                or (self.issue and self.category != "Metatiles")
                or self.basis in ("Existing table candidates", "Configured table width")):
            return None
        return self.limit - self.occupancy

    @property
    def utilization(self):
        if self.headroom is None or not self.limit:
            return None
        return self.occupancy * 100 / self.limit

    @property
    def state(self):
        if self.limit is not None and self.occupancy is not None and self.occupancy > self.limit:
            return "Over limit"
        if self.issue:
            return self.issue
        if self.basis == "Configured table width":
            return "Fixed width"
        if self.occupancy is None:
            return "Usage unknown" if self.limit is not None else "Unknown"
        if self.limit is None:
            return "Limit unknown"
        if self.basis == "Existing table candidates":
            return "Candidates available" if self.candidates else "No candidates"
        occupancy = self.occupancy
        if occupancy == self.limit:
            return "At limit"
        if occupancy * 10 >= self.limit * 9:
            return "Near limit"
        return "Within limit"


def capacity_details(row):
    parts = [f"{row.name} — {row.basis}", row.note]
    if row.limit is not None:
        parts.append(f"Ceiling: {row.limit:,} {row.unit}")
    if row.headroom is not None:
        parts.append(f"Distance to ceiling: {row.headroom:,} {row.unit} (not guaranteed expandable)")
    if row.largest_free is not None:
        parts.append(f"Largest contiguous reported gap: {row.largest_free:,} bytes")
    if row.source:
        parts.append("Source: " + row.source)
    if row.candidates:
        parts.append("Candidate IDs (not verified safe): " + ", ".join(f"${i:02X}" for i in row.candidates))
    if row.reserved:
        parts.append("Reserved/protected IDs: " + ", ".join(f"${i:02X}" for i in row.reserved))
    return "\n".join(part for part in parts if part)


def export_capacity(path, rows):
    import csv
    with Path(path).open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Area", "Resource", "Used", "Allocated", "Ceiling", "Room", "Unit", "Utilization (%)",
                         "Largest gap (bytes)", "Candidates", "Reserved", "Status", "Basis", "Source", "Notes"])
        for row in rows:
            writer.writerow([row.category,row.name,row.used,row.allocated,row.limit,row.headroom,row.unit,
                             round(row.utilization,1) if row.utilization is not None else None,
                             row.largest_free, " ".join(f"${i:02X}" for i in row.candidates),
                             " ".join(f"${i:02X}" for i in row.reserved),row.state,row.basis,row.source,row.note])


@dataclass(frozen=True)
class IndexTable:
    first: int
    end: int
    entries: dict[int, str]

    @property
    def holes(self):
        return tuple(i for i in range(self.first, self.end) if i not in self.entries)


def literal(token):
    token = token.strip()
    if re.fullmatch(r"\$[0-9a-fA-F]+", token):
        return int(token[1:], 16)
    if re.fullmatch(r"%[01]+", token):
        return int(token[1:], 2)
    if re.fullmatch(r"\d+", token):
        return int(token, 10)
    if re.fullmatch(r"0[xX][0-9a-fA-F]+", token):
        return int(token, 16)
    raise ValueError("Unsupported constant expression: " + token)


def lines(path):
    """Skip macro definitions, not their invocations."""
    macro = 0
    for raw in path.read_text().splitlines():
        code = raw.partition(";")[0].strip()
        if re.match(r"MACRO\??(?:\s|$)", code, re.I):
            macro += 1
        elif re.fullmatch(r"ENDM", code, re.I):
            macro -= 1
        elif not macro and code:
            yield code


def named_constant(path, name):
    found = [m[1] for code in lines(path) if (m := re.fullmatch(
        r"(?:DEF\s+)?" + re.escape(name) + r"\s+(?:EQU|=)\s+(.+)", code))]
    if len(found) != 1:
        raise ValueError("No unique literal " + name)
    return literal(found[0])


def variant_lines(path, defines):
    """Resolve only known literal IF symbol branches; retain unknown branches."""
    stack = []
    for code in lines(path):
        if match := re.fullmatch(r"IF\s+(!?)(\w+)", code, re.I):
            symbol = match[2]
            if symbol in defines and not any(frame[0] is None for frame in stack):
                stack.append((bool(defines[symbol]) != bool(match[1]), False))
                continue
        if re.match(r"(?i)^IF\b", code):
            stack.append((None, False))
        elif code.upper() == "ELSE" and stack:
            known, otherwise = stack[-1]
            if known is not None:
                if otherwise:
                    raise ValueError("Repeated ELSE")
                stack[-1] = (not known, True)
                continue
        elif re.match(r"(?i)^ELIF\b", code) and stack and stack[-1][0] is not None:
            raise ValueError("Unsupported conditional alternative")
        elif code.upper() == "ENDC" and stack:
            known, _ = stack.pop()
            if known is not None:
                continue
        if not any(frame[0] is False for frame in stack):
            yield code


def index_table(path, end_symbol=None, *, opcode="const", prefix=None, defines=None):
    """Read a sequential RGBDS const table, stopping at the requested marker."""
    active = False
    first = current = 0
    entries = {}
    conditional = 0
    uncertain = False
    found = False
    for code in variant_lines(path, defines or {}):
        if re.match(r"(?i)^(?:IF|IFDEF|IFNDEF)\b", code):
            conditional += 1
            continue
        if code.upper() == "ENDC":
            conditional -= 1
            continue
        if end_symbol and re.match(r"(?:DEF\s+)?" + re.escape(end_symbol) + r"\s+(?:EQU\b|=)", code):
            if active:
                found = True
                break
        m = re.fullmatch(r"const_def(?:\s+(.+))?", code, re.I)
        if m:
            if active and end_symbol is None:
                break
            first = current = literal(m[1]) if m[1] else 0
            entries = {}
            active = True
            uncertain = bool(conditional)
            continue
        if not active:
            continue
        command = r"(?:const|const_export)" if opcode == "const" else re.escape(opcode)
        m = re.fullmatch(command + r"\s+(\w+)", code, re.I)
        if m:
            if conditional:
                uncertain = True
            if prefix and not m[1].startswith(prefix):
                raise ValueError("Unexpected constant: " + m[1])
            if m[1] in entries.values():
                raise ValueError("Duplicate constant " + m[1])
            entries[current] = m[1]
            current += 1
            continue
        m = re.fullmatch(r"(const_skip|const_next)(?:\s+(.+))?", code, re.I)
        if m:
            if conditional:
                uncertain = True
            next_id = current + (literal(m[2]) if m[2] else 1) if m[1].lower() == "const_skip" else literal(m[2] or "")
            if next_id < current or next_id > 65536:
                raise ValueError("Nonsequential or excessive constant IDs")
            current = next_id
        elif re.match(r"(?i)^(?:const\b|const_export\b|const_skip\b|const_next\b|INCLUDE\b|REPT\b|FOR\b)", code):
            raise ValueError("Unsupported table directive: " + code)
    if not active or not entries or (end_symbol and not found):
        raise ValueError("Constant table boundary not found")
    if uncertain:
        raise ValueError("Conditional constants require a resolved build variant")
    return IndexTable(first, current, entries)


def pokemon_indexes(root):
    """Return an index inventory, cross-checking unused indexes with dex order."""
    constants = root / "constants/pokemon_constants.asm"
    dex = index_table(root / "constants/pokedex_constants.asm", "NUM_POKEMON", prefix="DEX_")
    table = index_table(constants, "NUM_POKEMON_INDEXES")
    # These indexes are 1-based; 0 is the no-monster marker.
    if table.first not in (0, 1) or table.end < 2 or (table.first == 0 and table.entries.get(0) not in ("NO_MON", "NONE", "MON_NONE")):
        raise ValueError("Unexpected Pokémon index origin")
    order = []
    path = root / "data/pokemon/dex_order.asm"
    inside = False
    for code in lines(path):
        if code.rstrip(":") == "PokedexOrder":
            inside = True
            continue
        if not inside:
            continue
        if re.match(r"assert_table_length\b", code):
            break
        if code.startswith("table_width "):
            continue
        m = re.fullmatch(r"db\s+(\w+|\$[0-9a-fA-F]+)", code, re.I)
        if not m:
            raise ValueError("Unsupported Pokédex order directive: " + code)
        order.append(m[1])
    if len(order) != table.end - 1:
        raise ValueError("Pokémon constants and Pokédex order have different lengths")
    dex_ids = set(dex.entries.values()) - {"DEX_NONE"}
    used, candidates, reserved = [], [], []
    for i, value in enumerate(order, 1):
        name = table.entries.get(i)
        if value in dex_ids:
            if name is None:
                raise ValueError("Registered species has no internal constant")
            used.append(value)
        elif value in ("0", "$00", "DEX_NONE"):
            if name is None:
                candidates.append(i)
            else:
                reserved.append(i)
        else:
            raise ValueError("Unknown Pokédex mapping " + value)
    if len(used) != len(set(used)) or set(used) != dex_ids:
        raise ValueError("Pokédex order does not map each species exactly once")
    return len(used), table.end - 1, tuple(candidates), tuple(reserved)


def map_groups(root, spaceworld=False):
    path = root / "constants/map_constants.asm"
    groups = {}
    group = None if spaceworld else initial_map_group(root)
    start = 1 if spaceworld else 0
    current = start
    for code in lines(path):
        if re.match(r"(?i)^(?:IF|ELSE|ELIF|ENDC)\b", code):
            raise ValueError("Conditional map registration requires a resolved build variant")
        if m := re.fullmatch(r"(?:new_map_group|newgroup)\s+(\w+)", code):
            group = m[1]
            current = start
            groups.setdefault(group, [])
        elif code == "endgroup" and spaceworld:
            group = None
        elif m := re.fullmatch(r"map_const\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)", code):
            if spaceworld and group is None:
                raise ValueError("Map outside a map group")
            groups.setdefault(group, []).append((current, m[1], int(m[2]), int(m[3])))
            current += 1
        elif re.match(r"map_const\b", code):
            raise ValueError("Unrecognised map registration")
        elif m := re.fullmatch(r"const_skip(?:\s+(\S+))?", code):
            amount = literal(m[1]) if m[1] else 1
            if amount > 256:
                raise ValueError("Excessive map skip")
            if spaceworld and group is None:
                raise ValueError("Map skip outside a map group")
            groups.setdefault(group, []).extend((i, None, 0, 0) for i in range(current, current + amount))
            current += amount
        elif m := re.fullmatch(r"const_next\s+(\S+)", code):
            target = literal(m[1])
            if target < current or target > 256 or (spaceworld and group is None):
                raise ValueError("Nonsequential map IDs")
            groups.setdefault(group, []).extend((i, None, 0, 0) for i in range(current, target))
            current = target
    if not groups:
        raise ValueError("No map registrations found")
    return groups


def configured_map_limit(root, group):
    path = root / "constants/map_constants.asm"
    marker = "NUM_REGION2_MAPS" if group == "MAPGROUP_REGION_2" else "NUM_MAPS"
    if not any(re.match(r"ASSERT\s+" + marker + r"\s*<=\s*LAST_MAP\b", code, re.I) for code in lines(path)):
        return None
    return named_constant(path, "LAST_MAP")


def asserted_ceiling(path, symbol):
    """Recognise direct upper-bound or exact-count assertions on a table."""
    if not symbol:
        return None
    values = []
    conditional = 0
    for code in lines(path):
        if re.match(r"(?i)^IF\b", code):
            conditional += 1
        elif code.upper() == "ENDC":
            conditional -= 1
        if conditional:
            continue
        m = re.match(r"(?i)^ASSERT\s+" + re.escape(symbol)
                     + r"\s*(<=|<|==)\s*(\$[\da-f]+|%[01]+|\d+|[A-Z_][A-Z_0-9]*)\s*(?:,|$)", code)
        if not m:
            continue
        try:
            value = literal(m[2])
        except ValueError:
            try:
                value = named_constant(path,m[2])
            except ValueError:
                continue
        values.append(value-int(m[1]=="<"))
    return min(values) if values else None


def tileset_loader_limit(root, spaceworld=False):
    """Recognise actual pointer arithmetic; do not assume a cap by profile."""
    path = root / ("home/tileset.asm" if spaceworld else "engine/overworld/tilesets.asm")
    code = "\n".join(lines(path))
    def sequence(*parts):
        return "\n".join(parts) in code
    if spaceworld and sequence("ld bc, wTilesetEnd - wTileset", "ld a, [wMapTileset]", "call AddNTimes"):
        return 256, "Byte index / 16-bit loader", path
    if sequence("ld d, 0", "ld a, [wCurMapTileset]", "add a", "add a", "ld b, a",
                "add a", "add b", "jr nc, .noCarry", "inc d", ".noCarry", "ld e, a", "ld hl, Tilesets"):
        # The carry from the multiply-by-eight step is discarded. The last
        # add is the only carry preserved, so index 32 already wraps.
        return 32, "12-byte header loader arithmetic", path
    if sequence("ld d, 0", "ld a, [wCurMapTileset]", "add a", "add a", "ld e, a",
                "ld hl, Tilesets", "add hl, de", "add hl, de", "add hl, de"):
        return 64, "Yellow header loader arithmetic", path
    if sequence("ld d, 0", "ld a, [wCurMapTileset]", "ld e, a", "ld h, d", "ld l, e",
                "add hl, hl", "add hl, de", "add hl, hl", "add hl, hl", "add hl, de",
                "ld de, Tilesets", "add hl, de"):
        return 256, "Byte index / 16-bit header loader", path
    return None, "Unverified", path


def table_metric(root, category, name, relative, boundary, *, opcode="const",
                 prefix=None, excluded=(), note="", limit=None, basis="Unverified", defines=None):
    table = index_table(root / relative, boundary, opcode=opcode, prefix=prefix, defines=defines)
    reserved = tuple(i for i,n in table.entries.items() if n in excluded)
    size = table.end - table.first
    return Capacity(category, name, len(table.entries)-len(reserved), size-len(reserved),
                    limit, table.holes, reserved, basis, relative,
                    note or "Declared IDs; unnamed gaps are not verified free slots.")


def graphics_count(path):
    from PIL import Image
    if path.suffix == ".png":
        with Image.open(path) as image:
            w,h = image.size
        if w % 8 or h % 8:
            raise ValueError("Graphics dimensions are not tile aligned")
        return w*h//64
    size = path.stat().st_size
    if size % 16:
        raise ValueError("Graphics are not tile aligned")
    return size//16


def block_metric(root, path):
    size = path.stat().st_size
    if not size or size % 16:
        raise ValueError("Not a complete 16-byte metatile table")
    return Capacity("Metatiles", path.stem, size//16, size//16, 256,
                    basis="Byte-sized block IDs", source=str(path.relative_to(root)),
                    note="Allocated blocks, not blocks used by maps. ROM bank space is separate.")


def memory_metrics(path):
    """Read RGBDS totals and individual banks, including reported empty spans."""
    from .capacity_memory import read_memory
    return read_memory(path)


def project_capacity(root, report=None):
    root = Path(root)
    profile = detect_profile(root)
    game = get_game(profile)
    custom = getattr(game, "capacity_report", None)
    if custom:
        return list(custom(root, report))
    sw = profile == "spaceworld_97"
    retail = profile in ("vanilla", "yellow", "gbc", "attributes", "kanto_refined")
    results = []

    def collect(category, name, fn):
        try:
            value=fn()
            results.extend(value if isinstance(value,list) else [value])
        except (OSError,ValueError,KeyError,IndexError) as exc:
            results.append(Capacity(category,name,None,note=str(exc)))

    if not (retail or sw):
        return [Capacity("Project", "Capacity",None,note="No capacity rules provided by this game module.")]

    if retail:
        def pokemon():
            used,total,candidates,reserved=pokemon_indexes(root)
            source="constants/pokemon_constants.asm + data/pokemon/dex_order.asm"
            return [
                Capacity("Pokémon","Species in existing internal table",used,used,used+len(candidates),
                         candidates,reserved,"Existing table candidates",source,
                         f"{total} internal indexes. Candidate IDs have no constant and a zero dex mapping; check all references and engine tables before reuse. This is possible table capacity, not a verified expandable engine limit."),
                Capacity("Pokémon","Internal Pokémon indexes",used+len(reserved),total,None,
                         candidates,reserved,"Current index table",source,
                         "Allocated includes unnamed gaps and reserved IDs. Maximum engine index expansion is not verified."),
            ]
        collect("Pokémon","Species in existing internal table",pokemon)
    else:
        collect("Pokémon","Pokédex species",lambda:table_metric(root,"Pokémon","Pokédex species",
            "constants/pokedex_constants.asm","NUM_POKEMON",prefix="DEX_",excluded=("DEX_NONE",),
            note="Prototype uses Pokédex IDs; do not reuse Gen I MissingNo indexes."))
        collect("Pokémon","Legacy cry index table",lambda:table_metric(root,"Pokémon","Legacy cry index table",
            "constants/pokemon_constants.asm",None,prefix="MON_",excluded=("MON_NONE",),
            note="Legacy internal indexes are not spare species slots."))

    def maps():
        rows=[]
        for group,entries in map_groups(root,sw).items():
            candidates=tuple(i for i,n,w,h in entries if n is None or (n.startswith("UNUSED_MAP") and w==h==0))
            reserved=tuple(i for i,n,w,h in entries if i not in candidates and (w==0 or h==0))
            used=len(entries)-len(candidates)-len(reserved)
            limit=255 if sw else configured_map_limit(root,group)
            rows.append(Capacity("Maps",group or "Map IDs (single table)",used,len(entries),limit,candidates,reserved,
                        "1-based byte ID ceiling" if sw else "LAST_MAP assertion" if limit is not None else "Unverified",
                        "constants/map_constants.asm",
                        "Allocated includes unused placeholders. Map creation also needs registration tables, ROM space and supported module writes."))
        return rows
    collect("Maps","Map registrations",maps)

    common=[
        ("Tilesets","Registered tileset IDs","tileset_constants.asm","NUM_TILESETS",()),
        ("Moves","Registered move IDs","move_constants.asm","NUM_ATTACKS",("NO_MOVE","MOVE_NONE")),
        ("Items","Base item IDs","item_constants.asm","NUM_ITEMS",("NO_ITEM","ITEM_NONE")),
        ("Types","Named type IDs","type_constants.asm","NUM_TYPES",()),
        ("Sprites","Overworld sprite IDs","sprite_constants.asm","NUM_OVERWORLD_SPRITES" if sw else "NUM_SPRITES",("SPRITE_NONE",)),
        ("Palettes","SGB palette IDs","palette_constants.asm",None if sw else "NUM_SGB_PALS",()),
    ]
    defines = {}
    if profile in ("gbc","attributes"):
        try:
            defines["GEN_2_GRAPHICS"] = named_constant(root/"includes.asm","GEN_2_GRAPHICS")
        except (OSError,ValueError):
            pass
        if defines.get("GEN_2_GRAPHICS") not in (0,1):
            defines.clear()
    for cat,name,file,end,excluded in common:
        def metric(cat=cat,name=name,file=file,end=end,excluded=excluded):
            # Explicit project-declared limits take precedence. A byte-sized
            # data field alone does not certify that the engine can grow.
            limit_names={"Tilesets":"MAX_TILESETS","Moves":"MAX_MOVES",
                         "Items":"MAX_ITEMS","Types":"MAX_TYPES","Sprites":"MAX_SPRITES",
                         "Palettes":"MAX_SGB_PALS"}
            relative="constants/"+file
            try:
                limit=named_constant(root/relative,limit_names[cat])
            except (OSError,ValueError):
                limit=None
            basis="Declared source maximum" if limit is not None else "Unverified"
            try:
                asserted = asserted_ceiling(root/relative,end)
                if asserted is not None and (limit is None or asserted < limit):
                    limit,basis = asserted,"Source count assertion"
            except OSError:
                pass
            note=""
            if cat=="Tilesets":
                try:
                    loader,bounds,path=tileset_loader_limit(root,sw)
                    if loader is not None:
                        if limit is None or loader<limit:
                            limit,basis=loader,bounds
                        note=f"Loader: {path.relative_to(root)}. Addressing ceiling only; other tables and ROM bank room also constrain safe expansion."
                except (OSError,ValueError):
                    pass
            return table_metric(root,cat,name,relative,end,excluded=excluded,defines=defines,
                                limit=limit,basis=basis,note=note)
        collect(cat,name,metric)
    if retail:
        def trainer_classes():
            path=root/"constants/trainer_constants.asm"
            limit=None
            if profile in ("vanilla","yellow","gbc","kanto_refined"):
                try:
                    offset=named_constant(path,"OPP_ID_OFFSET")
                    if 0<offset<255:
                        limit=255-offset
                except (OSError,ValueError):
                    pass
            return table_metric(root,"Trainers","Trainer classes","constants/trainer_constants.asm",
                "NUM_TRAINERS",opcode="trainer_const",excluded=("NOBODY",),limit=limit,
                basis="Opponent byte encoding ceiling" if limit is not None else "Unverified",
                note="Trainer opponent IDs are class + OPP_ID_OFFSET. This is an encoding ceiling, not permission to expand pointer tables.")
        collect("Trainers","Trainer classes",trainer_classes)
    else:
        def trainer():
            entries=[code for code in lines(root/"constants/trainer_constants.asm") if re.fullmatch(r"trainerclass\s+TRAINER_\w+",code)]
            if not entries or "trainerclass TRAINER_NONE" not in entries:
                raise ValueError("Prototype trainer class format not recognized")
            # Aliases conditional on the chosen version do not allocate trainer classes.
            return Capacity("Trainers","Trainer class declarations",len(entries)-1,note="Source declarations, not a resolved build variant.",source="constants/trainer_constants.asm")
        collect("Trainers","Trainer class declarations",trainer)

    for symbol, label in (("NUM_GRASSMON","Grass encounter slots"),) if sw else (("NUM_WILDMONS","Grass/water encounter slots"),):
        collect("Encounters",label,lambda symbol=symbol,label=label:Capacity("Encounters",label,
                n:=named_constant(root/"constants/pokemon_data_constants.asm",symbol),n,n,
                basis="Configured table width",source="constants/pokemon_data_constants.asm",
                note="Slots per active encounter table; not a project-wide encounter limit.",unit="slots"))

    from .capacity_assets import graphics_metrics, map_runtime_metrics
    collect("Graphics", "Graphics inventory", lambda: graphics_metrics(root, game.FEATURES, sw))
    collect("Map runtime", "Map runtime usage", lambda: map_runtime_metrics(root, sw))

    if profile in ("vanilla","gbc","kanto_refined") and game.FEATURES.edit_overworld_sprites:
        def sprite_registration():
            table=index_table(root/"constants/sprite_constants.asm","NUM_SPRITES")
            n=len(table.entries)-int("SPRITE_NONE" in table.entries.values())
            return Capacity("Sprites","Studio sprite registration guard",n,n,128,
                            basis="Editor write guard",source="constants/sprite_constants.asm",
                            note="This is the current editor's registration limit, not a promise of safe expansion. Runtime sprite sets and bank room are separate.")
        collect("Sprites","Studio sprite registration guard",sprite_registration)
    if profile == "kanto_refined":
        def refined_palettes():
            docs, errors = game.palette_documents(root)
            if errors:
                raise ValueError("; ".join(errors))
            used = sum(sum(v != "Blue" for v in doc.variants) for doc, _ in docs)
            limit = named_constant(root / "constants/palette_constants.asm", "SGB_PALETTE_COUNT")
            return Capacity("Palettes", "Native SGB palette library", used, limit, limit,
                            basis="SGB PAL_TRN fixed library", unit="palettes",
                            source="data/sgb/sgb_palette_library.asm",
                            note="Allocated library includes padding and fixed offsets; unfilled rows are not free allocation slots.")
        collect("Palettes", "Native SGB palette library", refined_palettes)
    if profile in ("gbc","attributes"):
        for name in ("BG palette slots","Object palette slots"):
            results.append(Capacity("Palettes",name,None,limit=8,basis="CGB hardware per context",
                note="Eight hardware slots; occupancy depends on map/sprite context. Source palette libraries are separate.",unit="slots"))
    if profile=="attributes":
        def map_palettes():
            from .games.lost_horizons.map_palettes import PaletteLibrary, map_stages
            library = PaletteLibrary(root)
            n = library.count
            relative = "color/data/map_palette_constants.asm"
            limit = asserted_ceiling(root/relative,"NUM_MAP_PALETTE_IDS")
            result = [Capacity("Palettes","Overworld source palette library",n,n,limit,
                       basis="Source count assertion" if limit is not None else "Unverified",source=relative,
                       note="Numbered source entries, not eight simultaneous hardware slots. The source assertion may require an exact count.",unit="palettes")]
            for stage in map_stages(root):
                try:
                    doc = library.document(stage)
                    result.append(Capacity("Palettes",f"{stage} map palette data",len(doc.groups),len(doc.groups),n,
                        basis="Configured table width",source=str(doc.path.relative_to(root)),
                        note="Each lighting stage must contain one palette per registered source ID.",unit="palettes"))
                except (OSError,ValueError,AttributeError) as exc:
                    result.append(Capacity("Palettes",f"{stage} map palette data",None,limit=n,
                        basis="Configured table width",note=str(exc),unit="palettes",issue="Scan incomplete"))
            return result
        collect("Palettes","Overworld source palette library",map_palettes)
    if report:
        collect("Build memory",Path(report).name,lambda:memory_metrics(Path(report)))
    return results
