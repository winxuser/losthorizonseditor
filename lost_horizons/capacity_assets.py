"""Read-only usage of map layouts, blocksets, tiles and per-map runtime tables."""

from collections import defaultdict
from pathlib import Path
import re

from .capacity import Capacity, graphics_count, literal, map_groups, named_constant
from .source_io import asm_lines, incbin_labels


def graphics_metrics(root, features, spaceworld):
    rows = []
    root = Path(root).resolve()
    owners = defaultdict(list)
    limits = {}
    used_blocks = {}
    protected = {}
    warnings = {}
    global_warnings = []
    map_counts = {}

    if spaceworld:
        from .games.spaceworld_97.source import map_records, tilesets
        sets = tilesets(root)
        blocks = sorted({ts.blocks for ts in sets.values()})
        common = incbin_labels(root, "gfx/tilesets.asm").get("CommonExteriorTilesGFX")
        for ts in sets.values():
            offset = 32 if ts.exterior else 0
            limits[ts.graphics] = 96-offset
            owners[ts.graphics].append((ts.blocks, 0, offset, 96-offset))
            if ts.exterior and common:
                limits[common] = 32
                owners[common].append((ts.blocks, 0, 0, 32))
        records = map_records(root)
        registered = [m for line in asm_lines(root/"data/maps/maps.asm")
                      if (m := re.match(r"map\s+\w+\s*,\s*(TILESET_\w+)\s*,", line))]
        if not registered or len(records)!=len(registered):
            global_warnings.append("Some prototype map records are missing or unsupported.")
        for record in records.values():
            ts = sets.get(record[3])
            if ts is None:
                global_warnings.append("Unresolved prototype tileset.")
                continue
            used_blocks.setdefault(ts.blocks,set()).update(record[0].read_bytes())
            map_counts[ts.blocks] = map_counts.get(ts.blocks,0)+1
    else:
        from .unused_assets import scan_project_references
        blocks = sorted((root/"gfx/blocksets").glob("*.bst"))
        for sheet in sorted((root/"gfx/tilesets").glob("*.png")):
            symbol = "MAP_TILESET_BANK1_SIZE" if sheet.stem.endswith("_bank1") else "MAP_TILESET_SIZE"
            try:
                limits[sheet] = named_constant(root/"constants/tileset_constants.asm",symbol)
            except (OSError,ValueError):
                limits[sheet] = None
        try:
            ref = scan_project_references(root)
            used_blocks = ref.usage.used
            map_counts = ref.usage.counts
            global_warnings.extend(ref.usage.warnings)
            warnings = ref.usage.issues
            if ref.usage.uncertain:
                global_warnings.append("Layouts with unknown tileset ownership were found.")
            for path in blocks:
                protected[path] = ref.script_blocks | ref.usage.uncertain
            for bank, links in enumerate((ref.tileset_links, ref.bank1_links or {})):
                for block,sheet in links.values():
                    if not sheet.is_file() and sheet.with_suffix(".2bpp").is_file():
                        sheet = sheet.with_suffix(".2bpp")
                    limit = limits.get(sheet)
                    owners[sheet].append((block, bank, 0, limit if limit is not None else 96))
                    limits.setdefault(sheet,limit)
            # Unresolved ownership must never be interpreted as unused graphics.
            registered = {block for block,_ in ref.tileset_links.values()}
            if set(map_counts)-registered:
                global_warnings.append("Some active blocksets have unresolved graphics ownership.")
            if features.tile_attributes:
                missing = set(ref.tileset_links) - set(ref.bank1_links or {})
                if missing:
                    global_warnings.append("Some bank 1 graphics pointers could not be resolved.")
        except (OSError,ValueError,KeyError) as exc:
            global_warnings.append(str(exc))

    # A blockset can have several registered owners; each physical sheet is counted once.
    data = {}
    attrs = {}
    incomplete = {}
    for path in blocks:
        try:
            raw = path.read_bytes()
            if not raw or len(raw)%16:
                raise ValueError("Not a complete 16-byte metatile table")
            data[path] = raw
            count = len(raw)//16
            seen = used_blocks.get(path,set())
            invalid = sorted(i for i in seen if i>=count)
            problems = [*global_warnings,*warnings.get(path,())]
            if not map_counts.get(path):
                problems.append("No resolved map references for this blockset.")
            if invalid:
                problems.append("Out-of-range referenced block IDs: " + ", ".join(f"${i:02X}" for i in invalid))
            if features.tile_attributes:
                attr = path.with_suffix(".attr")
                if attr.is_file() and attr.stat().st_size==len(raw):
                    attrs[path] = attr.read_bytes()
                else:
                    problems.append("Missing or mismatched attribute table.")
            incomplete[path] = bool(problems)
            # Candidate IDs are conservative scan results, not a guarantee.
            candidates = tuple(sorted(set(range(count))-seen-protected.get(path,set()))) if not problems and not spaceworld else ()
            reserved = tuple(sorted((protected.get(path,set())-seen)&set(range(count))))
            note = f"{map_counts.get(path,0)} resolved maps; {len(seen)} unique map/border references. Allocated blocks include unreferenced entries."
            if spaceworld:
                note += " Prototype usage counts layout references only; scripts and borders are not checked."
            if problems:
                note += " Scan incomplete: " + " ".join(dict.fromkeys(problems))
            rows.append(Capacity("Metatiles",path.stem,None if problems else len(seen),count,256,
                       candidates,reserved,"Byte-sized block IDs",str(path.relative_to(root)),note,
                       issue="Invalid references" if invalid else "Scan incomplete" if problems else ""))
        except (OSError,ValueError) as exc:
            incomplete[path] = True
            rows.append(Capacity("Metatiles",path.stem,None,limit=256,source=str(path.relative_to(root)),note=str(exc),issue="Scan incomplete"))

    def referenced(raw, attr, selected, bank, offset, length):
        result = set()
        for block in selected:
            if block >= len(raw)//16:
                continue
            for pos in range(block*16,block*16+16):
                if attr is not None and (attr[pos]>>3&1)!=bank:
                    continue
                tile = raw[pos]-offset
                if 0<=tile<length:
                    result.add(tile)
        return result

    for sheet,max_tiles in sorted(limits.items()):
        actual = sheet.with_suffix(".png") if sheet.with_suffix(".png").is_file() else sheet
        try:
            count = graphics_count(actual)
            mapped, allocated = set(),set()
            dependencies = set(owners.get(sheet,()))
            complete = bool(dependencies)
            for block,bank,offset,length in dependencies:
                raw = data.get(block)
                attr = attrs.get(block)
                if raw is None or (features.tile_attributes and attr is None):
                    complete = False
                    continue
                complete &= not incomplete.get(block,True)
                mapped.update(referenced(raw,attr,used_blocks.get(block,set()),bank,offset,length))
                allocated.update(referenced(raw,attr,range(len(raw)//16),bank,offset,length))
            note = (f"{len(mapped)} unique sheet tile IDs reached through resolved map blocks; "
                    f"{len(allocated)} referenced by all allocated blocks in {len({d[0] for d in dependencies})} resolved shared blockset(s). "
                    "Stored PNG slots include padding; scripts, animation and collision tables can also use graphics.")
            if not complete:
                note += " Map or graphics ownership incomplete; usage is unknown."
            if any(i>=count for i in allocated):
                note += " Some references fall outside the stored sheet; check engine-loaded tiles and graphics padding."
            rows.append(Capacity("Tile graphics",actual.stem,len(mapped & set(range(count))) if complete else None,
                        count,max_tiles,basis="Source tile load slots" if max_tiles is not None else "Unverified",
                        source=str(actual.relative_to(root)),note=note,unit="tiles"))
        except (OSError,ValueError) as exc:
            rows.append(Capacity("Tile graphics",actual.stem,None,limit=max_tiles,
                        source=str(actual.relative_to(root)),note=str(exc),unit="tiles",issue="Scan incomplete"))
    return rows


def map_runtime_metrics(root, spaceworld=False):
    """Find the largest registered map buffer and busiest literal event tables."""
    root = Path(root)
    rows = []
    groups = map_groups(root, spaceworld)
    dims = {name:(w,h) for entries in groups.values() for _,name,w,h in entries if name and w>0 and h>0}
    if not dims:
        return []
    constants = root/"constants/map_data_constants.asm"
    try:
        if spaceworld:
            loader = "\n".join(asm_lines(root/"home/map.asm"))
            pattern = ("ld hl, wOverworldMapBlocks\nld a, [wMapWidth]\nldh [hConnectedMapWidth], a\n"
                       "add a, 6\nldh [hConnectionStripLength], a\nld c, a\nld b, 0\n"
                       "add hl, bc\nadd hl, bc\nadd hl, bc\nld c, 3\nadd hl, bc")
            if pattern not in loader:
                raise ValueError("Unrecognised prototype map padding arithmetic")
            raw = (root/"ram/wram.asm").read_text()
            m = re.search(r"(?m)^\s*wOverworldMapBlocks::\s+ds\s+(\S+)\s*(?:;[^\n]*)?$",raw)
            if not m:
                raise ValueError("Map buffer declaration not found")
            limit,border = literal(m[1]),3
            basis = "wOverworldMapBlocks allocation + loader padding"
            source = "ram/wram.asm + home/map.asm + constants/map_constants.asm"
        else:
            from .map_data import resize_limits
            limit,border = resize_limits(root)
            basis = "wOverworldMap allocation + MAP_BORDER"
            source = "ram/wram.asm + constants/map_constants.asm + constants/map_data_constants.asm"
        values = sorted(((w+2*border)*(h+2*border),name) for name,(w,h) in dims.items())
        used,name = values[-1]
        over = [n for usage,n in values if usage>limit]
        rows.append(Capacity("Map runtime","Largest padded map buffer",used,used,limit,
                     basis=basis,source=source,
                     unit="bytes",note=f"{name}: {dims[name][0]} × {dims[name][1]} blocks, {border}-block border on each side. "
                     f"{len(dims)} registered non-empty maps. {len(over)} exceed buffer: "+(", ".join(over) or "none")+"."))
    except (OSError,ValueError) as exc:
        rows.append(Capacity("Map runtime","Largest padded map buffer",None,note=str(exc),unit="bytes"))

    # Match every positive-dimension registration to its object file via its header.
    headers = {}
    objects = {}
    if spaceworld:
        # Map attributes name the constant used by each registered script.
        table = root/"data/maps/maps.asm"
        for line in asm_lines(table) if table.is_file() else ():
            match = re.match(r"map\s+(\w+)\s*,\s*TILESET_\w+\s*,",line)
            if not match:
                continue
            name = match[1]
            path = root/"maps"/(name+".asm")
            if path.is_file():
                attr = re.search(r"(?m)^\s*map_attributes\s+"+re.escape(name)+r"\s*,\s*(\w+)",path.read_text())
                if attr:
                    headers[attr[1]],objects[attr[1]] = name,path
    else:
        for path in (root/"data/maps/headers").rglob("*.asm"):
            for line in asm_lines(path):
                m = re.match(r"map_header\s+(\w+)\s*,\s*(\w+)\s*,",line)
                if m:
                    headers[m[2]] = m[1]
                    objects[m[2]] = root/"data/maps/objects"/(m[1]+".asm")
    values = [[],[],[]]
    missing = []
    markers = ("def_warp_events","def_bg_events","def_object_events","def_warps_to")
    commands = ("warp_event","bg_event","object_event")
    for constant in dims:
        name = headers.get(constant)
        path = objects.get(constant)
        if not name or path is None or not path.is_file():
            missing.append(constant)
            continue
        code = asm_lines(path)
        try:
            positions = [next(i for i,line in enumerate(code) if line.split()[0]==marker)
                         for marker in (markers[:3] if spaceworld else markers)]
            if spaceworld:
                # The last event table ends at the next label or script boundary.
                positions.append(next((i for i in range(positions[-1]+1,len(code))
                                       if re.fullmatch(r"\w+::?",code[i])),len(code)))
            if positions != sorted(set(positions)):
                raise ValueError("event table order")
            counts = []
            for i, command in enumerate(commands):
                section = code[positions[i]+1:positions[i+1]]
                if any(not re.match(command+r"\s+",line) for line in section):
                    raise ValueError("nonliteral event table")
                counts.append(len(section))
            for table,count in zip(values,counts):
                table.append((count,name))
        except (StopIteration,ValueError):
            missing.append(constant)
    symbols = ("MAX_NUM_WARP_EVENTS","MAX_NUM_BG_EVENTS","MAX_NUM_OBJECT_EVENTS") if spaceworld else ("MAX_WARP_EVENTS","MAX_BG_EVENTS","MAX_OBJECT_EVENTS")
    for data,symbol,label in zip(values,symbols,
                                  ("Warps","Background events","Object events")):
        try:
            ceiling = named_constant(constants,symbol)
        except (OSError,ValueError):
            ceiling = None
        count,name = max(data,default=(None,"No map inspected"))
        over = [n for c,n in data if ceiling is not None and c>ceiling]
        note = f"Busiest inspected map: {name}. {len(data)}/{len(dims)} registered maps have literal event tables."
        if over:
            note += " Over limit: "+", ".join(over)+"."
        if missing:
            note += f" {len(missing)} missing/unsupported maps; maximum is only a lower bound."
        rows.append(Capacity("Map runtime",label+" per map",count,count,ceiling,
                    basis="Declared event-table limit" if ceiling is not None else "Unverified",
                    source=str(constants.relative_to(root)),note=note,unit="events",
                    issue="Over limit" if over else "Scan incomplete" if missing else ""))
    return rows
