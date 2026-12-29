"""Validated source plans used by the native map editor.

Plans do not write files. The workspace confirms and applies them together.
"""
import re
from dataclasses import replace
from types import SimpleNamespace

from .map_data import (
    ConnectionHeader, append_event, blockset_name, edit_event, event_choices,
    event_symbols, map_ids, map_music_choices, outdoor_sprite_choices,
    parse_events, resize_blocks, resize_limits, resize_plan, validate_event_choices,
)
from .map_workspace_data import RetailMapSource
from .source_io import source_path
from .tilesets import TILESET_IDS
from .source_io import asm_lines


def literal_table(raw):
    # Conditional/included event lists cannot be safely renumbered.
    if re.search(rb"(?mi)^\s*(?:IF|ELIF|ELSE|ENDC|INCLUDE|REPT|ENDR)\b", raw):
        raise ValueError("Conditional or included events need manual source editing.")
    return parse_events(raw)


def event_rows(source, entry, raw):
    if isinstance(source, RetailMapSource):
        return literal_table(raw)
    # Prototype argument lists differ; only literal coordinates are editable.
    result = []
    for i, line in enumerate(raw.decode().splitlines()):
        m = re.match(r"^\s*(warp_event|bg_event|object_event)\s+(\$[0-9a-fA-F]+|\d+)\s*,\s*(\$[0-9a-fA-F]+|\d+)\s*,\s*([^;]+)", line)
        if m:
            result.append((i,m[1],len(result)+1,(m[2],m[3],m[4].strip()),
                           *(int(v[1:],16) if v.startswith("$") else int(v) for v in m.groups()[1:3])))
    return result


def event_edit_plan(source, entry, raw, line, args):
    row = next((r for r in event_rows(source,entry,raw) if r[0]==line),None)
    if row is None:
        raise ValueError("Event not found.")
    if isinstance(source,RetailMapSource):
        choices = safe_choices(source,entry,row)
        validate_event_choices(args,row[3],choices)
        new = edit_event(raw,line,args,entry.width,entry.height)
        if row[1]=="warp_event" and tuple(args[2:])!=row[3][2:]:
            validate_warp(source,entry,args)
    else:
        x,y = map(int,args[:2])
        if not 0<=x<entry.width*2 or not 0<=y<entry.height*2:
            raise ValueError("Event outside map.")
        lines = raw.decode().splitlines(keepends=True)
        lines[line] = re.sub(r"^(\s*(?:warp_event|bg_event|object_event)\s+)(?:\$[0-9a-fA-F]+|\d+)(\s*,\s*)(?:\$[0-9a-fA-F]+|\d+)(?=\s*,)",
                             lambda m:m[1]+str(x)+m[2]+str(y),lines[line],count=1)
        new = "".join(lines).encode()
    return {entry.events:(raw,new)} if raw!=new else {}



def move_event_plan(source,entry,raw,index,position):
    """Change coordinate spans only; never renumber events or alter their arguments."""
    if re.search(rb"(?mi)^\s*(?:IF|ELIF|ELSE|ENDC|INCLUDE|REPT|ENDR)\b",raw):
        raise ValueError("Conditional or included events need manual source editing.")
    rows=event_rows(source,entry,raw)
    literal_count=len(re.findall(rb"(?m)^\s*(?:warp_event|bg_event|object_event)\b",raw))
    if len(rows)!=literal_count or not 0<=index<len(rows):
        raise ValueError("Not all event rows are recognised.")
    x,y=position
    if not (0<=x<entry.width*2 and 0<=y<entry.height*2):
        raise ValueError("Destination is outside the map.")
    if isinstance(source,RetailMapSource) and (x>251 or y>251):
        raise ValueError("Destination exceeds the retail event-coordinate limit.")
    if rows[index][4:]==position:
        return {}
    if any(row[4:]==position for i,row in enumerate(rows) if i!=index):
        raise ValueError("That event tile is already occupied.")
    lines=raw.splitlines(keepends=True)
    line=rows[index][0]
    pattern=rb"^([ \t]*(?:warp_event|bg_event|object_event)[ \t]+)(?:\$[0-9a-fA-F]+|\d+)([ \t]*,[ \t]*)(?:\$[0-9a-fA-F]+|\d+)(?=[ \t]*,)"
    lines[line],count=re.subn(pattern,lambda m:m[1]+str(x).encode()+m[2]+str(y).encode(),lines[line],count=1)
    if count!=1:
        raise ValueError("Could not identify literal event coordinates.")
    updated=b"".join(lines)
    after=event_rows(source,entry,updated)
    if len(after)!=len(rows) or after[index][4:]!=position or after[index][3][2:]!=rows[index][3][2:]:
        raise ValueError("Relocation changed the event table unexpectedly.")
    return {entry.events:(raw,updated)}

def safe_choices(source,entry,row):
    _,kind,_,args,_,_ = row
    try:
        return event_choices(source.root,entry.name,kind,args)
    except (OSError,ValueError,KeyError,IndexError):
        # Existing values stay selectable; an unverified sprite set is locked.
        if kind=="object_event":
            return {2:[args[2]],3:["STAY","WALK"],4:[args[4]],**({6:[args[6]]} if len(args)>6 else {})}
        return {i:[args[i]] for i in (2,4) if i<len(args)} if kind=="warp_event" else {}


def validate_warp(source,entry,args,additional=0):
    if args[2] in ("LAST_MAP","-1"):
        return
    group = args[4] if len(args)==5 else entry.group
    targets = [e for e in source.entries.values() if e.constant==args[2] and e.group==group]
    if len(targets)!=1:
        raise ValueError("Destination map/group is not recognised.")
    target = targets[0]
    warps = [r for r in literal_table(target.events.read_bytes()) if r[1]=="warp_event"]
    extra = additional if target.name==entry.name else 0
    n = int(args[3].replace("$","0x"),0)
    if not 1<=n<=len(warps)+extra:
        raise ValueError(f"Destination map has {len(warps)+extra} recognised warps.")


def add_event_plan(source,entry,template,x,y,destination=None,warp=None):
    root = source.root
    raw = entry.events.read_bytes()
    rows = literal_table(raw)
    kind = {"Sign":"bg_event","Warp":"warp_event"}.get(template,"object_event")
    if any(r[4:]==(x,y) for r in rows):
        raise ValueError("That event tile is already occupied.")
    from .capacity import named_constant
    symbol = {"warp_event":"MAX_WARP_EVENTS","bg_event":"MAX_BG_EVENTS","object_event":"MAX_OBJECT_EVENTS"}[kind]
    try:
        limit = named_constant(root/"constants/map_data_constants.asm",symbol)
    except (OSError,ValueError):
        limit = {"warp_event":32,"bg_event":16,"object_event":16}[kind]
    if sum(r[1]==kind for r in rows)>=limit:
        raise ValueError("Event limit reached.")
    path = root/"scripts"/(entry.name+".asm")
    script = path.read_bytes() if kind!="warp_event" else None
    if script is not None and re.search(rb"(?mi)^\s*(?:IF|ELIF|ELSE|ENDC|INCLUDE|REPT|ENDR)\b",script):
        raise ValueError("Conditional or included script requires manual editing.")
    lines,pos,args,new_script = append_event(raw,script,entry.name,kind,x,y,entry.width,entry.height,template)
    if kind=="warp_event":
        if destination not in source.entries:
            raise ValueError("Choose an existing destination map.")
        target = source.entries[destination]
        if target.group!=entry.group:
            raise ValueError("Use Link warps for cross-region connections.")
        args = (str(x),str(y),target.constant,str(warp))
        validate_warp(source,entry,args,additional=1)
    elif kind=="object_event":
        allowed = outdoor_sprite_choices(root,entry.name)
        if allowed is None:
            allowed = event_symbols(root,"SPRITE_")
        if args[2] not in allowed:
            candidates = [v for v in allowed if v.startswith("SPRITE_") and v not in ("SPRITE_POKE_BALL","SPRITE_SNORLAX","SPRITE_FOSSIL") and "ASLEEP" not in v and "UNUSED" not in v]
            if not candidates or template=="Item":
                raise ValueError("No compatible placeholder sprite in the current sprite set.")
            args = args[:2]+(candidates[0],)+args[3:]
    lines.insert(pos,"\t"+kind+" "+", ".join(args)+"\n")
    new = "".join(lines).encode()
    literal_table(new)
    changes = {entry.events:(raw,new)}
    if script!=new_script:
        changes[path]=(script,new_script)
    return changes


def map_resize_plan(source,entry,layout,west,east,north,south,fill):
    path = entry.path.resolve()
    refs = {**source.layouts,**{e.name:e.path for e in source.entries.values()}}
    if any(name!=entry.name and other.resolve()==path for name,other in refs.items()):
        raise ValueError("Shared layouts cannot be resized.")
    if not 0<=fill<source.block_count(entry):
        raise ValueError("Fill block not allocated.")
    events=literal_table(entry.events.read_bytes())
    if any(not (0<=r[4]+west*2<=251 and 0<=r[5]+north*2<=251) for r in events):
        raise ValueError("Resize would move an event beyond supported coordinates.")
    capacity,border=resize_limits(source.root)
    data,w,h=resize_blocks(layout,entry.width,entry.height,west,east,north,south,fill,capacity,border)
    changes,warnings=resize_plan(source.root,entry.name,entry.width,entry.height,w,h,west,north)
    if data!=layout:
        changes[entry.path]=(layout,data)
    return changes,warnings


def available_tilesets(source):
    result=[]
    constants=source.root/"constants/tileset_constants.asm"
    if constants.is_file():
        defined={m[1] for line in asm_lines(constants) if (m:=re.match(r"(?:const|const_export|DEF)\s+(\w+)\b",line))}
    else:
        defined=set()
        for entry in source.entries.values():
            try:
                defined.add(ConnectionHeader(entry.header).tileset)
            except (OSError,ValueError):
                pass
    for symbol in TILESET_IDS:
        if symbol not in defined:
            continue
        try:
            name=blockset_name(source.root,symbol)
            if source.block_count(SimpleNamespace(tileset=name)) and (source.root/"gfx/tilesets"/(name+".png")).is_file():
                result.append(symbol)
        except (OSError,ValueError,KeyError,IndexError):
            continue
    return result


def song_row(source,entry):
    path=source.root/"data/maps/songs.asm"
    raw=path.read_bytes()
    label=("Region2" if entry.group=="MAPGROUP_REGION_2" else "")+"MapSongBanks"
    lines=raw.decode().splitlines(keepends=True)
    starts=[i for i,l in enumerate(lines) if l.split(";",1)[0].strip().rstrip(":")==label]
    if len(starts)!=1:
        raise ValueError("Cannot identify music table.")
    rows=[]
    for i in range(starts[0]+1,len(lines)):
        code=lines[i].split(";",1)[0].strip()
        if not code or code.startswith("table_width "):
            continue
        if code.startswith("assert_table_length"):
            break
        m=re.fullmatch(r"db\s+(MUSIC_\w+\s*,\s*(?:BANK\(\w+\)|\w+|\$[0-9a-fA-F]+))",code)
        if not m:
            raise ValueError("Unsupported music table row or conditional.")
        rows.append((i,m[1]))
    index=map_ids(source.root)[entry.constant][1]
    if index>=len(rows):
        raise ValueError("Music row not found.")
    return path,raw,lines,*rows[index]


def border_row(entry):
    raw=entry.events.read_bytes()
    lines=raw.decode().splitlines(keepends=True)
    indices=[i for i,l in enumerate(lines) if l.split(";",1)[0].strip().rstrip(":")==entry.name+"_Object"]
    if len(indices)!=1:
        raise ValueError("Border block not found.")
    i=indices[0]+1
    m=re.match(r"^([ \t]*db[ \t]+)(\$[\da-fA-F]+|\d+)(?=\s*(?:;|$))",lines[i])
    if not m:
        raise ValueError("Unsupported border block.")
    return raw,lines,i,m


def properties_plan(source,entry,tileset,border,music):
    header=ConnectionHeader(entry.header)
    changes={}
    old_border,lines,i,m=border_row(entry)
    if tileset!=header.tileset:
        if tileset not in available_tilesets(source):
            raise ValueError("Unknown or missing tileset.")
        if header.connections:
            raise ValueError("Remove seamless connections before changing tileset.")
        refs={**source.layouts,**{e.name:e.path for e in source.entries.values()}}
        if any(name!=entry.name and p.resolve()==entry.path.resolve() for name,p in refs.items()):
            raise ValueError("Cannot change the tileset of a shared layout.")
        for other in entry.header.parent.glob("*.asm"):
            if other!=entry.header and re.search(r"(?m)^\s*connection\s+\w+\s*,\s*"+re.escape(entry.name)+r"\s*,",other.read_text()):
                raise ValueError("Remove incoming connections before changing tileset.")
        target=replace(entry,tileset=blockset_name(source.root,tileset))
        limit=source.block_count(target)
        if any(b>=limit for b in entry.path.read_bytes()):
            raise ValueError("Existing blocks are outside the new tileset.")
        hl=list(header.lines)
        hl[header.index]=re.sub(r"^(\s*map_header\s+\w+\s*,\s*\w+\s*,\s*)\w+",lambda m:m[1]+tileset,hl[header.index])
        changes[entry.header]=(header.raw,"".join(hl).encode())
    else:
        limit=source.block_count(entry)
    if not 0<=border<limit:
        raise ValueError("Border block outside the tileset.")
    if border!=int(m[2].replace("$","0x"),0):
        lines[i]=lines[i][:m.start(2)]+f"${border:02x}"+lines[i][m.end(2):]
        changes[entry.events]=(old_border,"".join(lines).encode())
    if music is not None:
        path,raw,sl,index,old=song_row(source,entry)
        if music!=old:
            if music not in map_music_choices(source.root):
                raise ValueError("Select music from the existing source table.")
            sl[index]=sl[index].replace(old,music,1)
            changes[path]=(raw,"".join(sl).encode())
    return changes


def warp_destination(source,entry,event_index):
    """Resolve only literal, unambiguous retail warp targets; never guess LAST_MAP."""
    if not isinstance(source,RetailMapSource):
        raise ValueError("Warp navigation is not verified for this engine.")
    events=literal_table(entry.events.read_bytes())
    if not 0<=event_index<len(events) or events[event_index][1]!="warp_event":
        raise ValueError("Select a warp.")
    args=events[event_index][3]
    if args[2] in ("LAST_MAP","-1"):
        raise ValueError("This entrance returns to the runtime LAST_MAP, not a fixed map.")
    group=args[4] if len(args)==5 else entry.group
    candidates=[e for e in source.entries.values() if e.constant==args[2] and e.group==group]
    if len(candidates)!=1:
        raise ValueError("Warp destination is not uniquely registered.")
    target=candidates[0]
    warps=[r for r in literal_table(target.events.read_bytes()) if r[1]=="warp_event"]
    ordinal=int(args[3].replace("$","0x"),0)
    if not 1<=ordinal<=len(warps):
        raise ValueError("Destination warp index is outside its literal table.")
    row=warps[ordinal-1]
    if not (0<=row[4]<target.width*2 and 0<=row[5]<target.height*2):
        raise ValueError("Destination warp is outside its map.")
    return target,row[4],row[5]


def connection_positions(source_size,target_size,direction,offset):
    """Return source and neighbour origins in block units using connection offset."""
    aw,ah=source_size
    bw,bh=target_size
    pos={"north":(offset,-bh),"south":(offset,ah),"west":(-bw,offset),"east":(aw,offset)}
    if direction not in pos or min(aw,ah,bw,bh)<=0:
        raise ValueError("Invalid connection geometry.")
    x,y=pos[direction]
    return (-min(0,x),-min(0,y)),(x-min(0,x),y-min(0,y))
