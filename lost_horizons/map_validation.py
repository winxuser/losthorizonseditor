"""Read-only checks of registered map layouts and supported source tables."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import re

from .capacity import named_constant
from .map_data import ConnectionHeader, OPPOSITE, map_ids, resize_limits
from .map_workspace_data import RetailMapSource, literal_events
from .map_workspace_tools import border_row, literal_table
from .source_io import asm_lines


@dataclass(frozen=True)
class MapIssue:
    severity: str
    map_name: str
    check: str
    detail: str
    position: tuple[int, int] | None = None


ERRORS = (OSError, ValueError, KeyError, IndexError, TypeError, StopIteration)


def validate_maps(source):
    issues = []
    entries = source.entries
    retail = isinstance(source, RetailMapSource)
    tables, headers, counts = {}, {}, {}
    targets = defaultdict(list)
    ids = map_ids(source.root) if retail else {}
    limits = {}
    capacity = None

    def report(severity, name, check, detail, position=None):
        issues.append(MapIssue(severity, name, check, detail, position))

    if retail:
        try:
            capacity = resize_limits(source.root)
        except ERRORS:
            report("Unverified", "", "Map buffer", "Engine buffer limit could not be resolved.")
        for kind, symbol in (("warp_event", "MAX_WARP_EVENTS"), ("bg_event", "MAX_BG_EVENTS"),
                             ("object_event", "MAX_OBJECT_EVENTS")):
            try:
                limits[kind] = named_constant(source.root/"constants/map_data_constants.asm", symbol)
            except ERRORS:
                pass
        # The editor catalogue excludes headers with invalid or missing layouts.
        dimensions = {}
        for line in asm_lines(source.root/"constants/map_constants.asm"):
            m = re.match(r"map_const\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)\b",line)
            if m:
                dimensions[m[1]] = int(m[2]),int(m[3])
        for path in (source.root/"data/maps/headers").glob("*.asm"):
            for line in asm_lines(path):
                match = re.match(r"map_header\s+(\w+)\s*,\s*(\w+)\s*,",line)
                if not match or match[1] in entries:
                    continue
                name,constant = match.groups()
                layout = source.layouts.get(name, source.root/"maps"/(name+".blk"))
                if constant in dimensions and layout.is_file():
                    w,h = dimensions[constant]
                    actual = layout.stat().st_size
                    if actual != w*h or not w or not h:
                        report("Error",name,"Layout",f"{actual} bytes for declared {w} × {h} blocks.")
                        continue
                report("Unverified", name, "Registration", "Header not in the map catalogue; check dimensions, tileset and layout.")
    else:
        report("Unverified", "", "Source format", "This module supports layout and literal event-coordinate checks only; warp destinations and connections are not verified.")
    for e in entries.values():
        targets[(e.constant, e.group)].append(e)
        try:
            data = e.path.read_bytes()
            if len(data) != e.width*e.height:
                report("Error", e.name, "Layout", f"{len(data)} bytes; expected {e.width*e.height}.")
            if e.tileset not in counts:
                try:
                    counts[e.tileset] = source.block_count(e)
                except ERRORS as exc:
                    counts[e.tileset] = exc
            count = counts[e.tileset]
            if isinstance(count, Exception):
                report("Unverified", e.name, "Blockset", str(count))
            elif not 1 <= count <= 256:
                report("Error", e.name, "Blockset", f"Invalid block count: {count}.")
            else:
                bad = [i for i,b in enumerate(data) if b >= count]
                if bad:
                    i = bad[0]
                    report("Error", e.name, "Blocks", f"{len(bad)} invalid block references; first is ${data[i]:02X} (only {count} blocks).",
                           (i%e.width*2,i//e.width*2))
        except ERRORS as exc:
            report("Error", e.name, "Layout", str(exc))
        if capacity:
            limit,border = capacity
            size = (e.width+2*border)*(e.height+2*border)
            if size > limit:
                report("Error", e.name, "Map buffer", f"{size} padded bytes exceed {limit}.")
        if retail:
            try:
                headers[e.name] = ConnectionHeader(e.header)
            except ERRORS as exc:
                report("Unverified", e.name, "Connections", str(exc))
            try:
                raw,lines,i,m = border_row(e)
                border = int(m[2].replace("$","0x"),0)
                count = counts.get(e.tileset)
                if isinstance(count,int) and border >= count:
                    report("Error",e.name,"Border",f"Border block ${border:02X} is outside the blockset.")
            except ERRORS as exc:
                report("Unverified",e.name,"Border",str(exc))
            try:
                raw = e.events.read_bytes()
                if not all(re.search(rb"(?m)^\s*"+macro+rb"\b",raw)
                           for macro in (b"def_warp_events",b"def_bg_events",b"def_object_events")):
                    raise ValueError("Event table declarations not recognised.")
                rows = literal_table(raw)
                tables[e.name] = rows
                event_counts = Counter(r[1] for r in rows)
                for kind,count in event_counts.items():
                    if kind in limits and count > limits[kind]:
                        report("Error",e.name,"Event capacity",f"{kind}: {count} exceeds {limits[kind]}.")
                events = [(r[1],r[4],r[5]) for r in rows]
            except ERRORS as exc:
                report("Unverified", e.name, "Events", str(exc))
                continue
        else:
            try:
                found,note = literal_events(e.events)
                if note:
                    report("Unverified",e.name,"Events",note)
                events = [(v.kind,v.x,v.y) for v in found]
            except ERRORS as exc:
                report("Unverified",e.name,"Events",str(exc))
                continue
        for kind,x,y in events:
            if not 0 <= x < e.width*2 or not 0 <= y < e.height*2:
                report("Error", e.name, "Event coordinates", f"{kind} ({x}, {y}) is outside map.", (x,y))
        for (kind,x,y),count in Counter(events).items():
            if count > 1:
                report("Warning", e.name, "Event overlap", f"{count} {kind} rows share ({x}, {y}).", (x,y))

    for name,rows in tables.items():
        e = entries[name]
        for _,kind,_,args,x,y in rows:
            if kind != "warp_event" or args[2] in ("LAST_MAP","-1","$ff","$FF"):
                continue
            destination = targets[(args[2],args[4] if len(args)==5 else e.group)]
            if len(destination) != 1:
                severity = "Unverified" if args[2] in ids or destination else "Error"
                report(severity,name,"Warp",f"Cannot resolve destination {args[2]} in the specified map group.",(x,y))
                continue
            dest = destination[0]
            if dest.name not in tables:
                report("Unverified",name,"Warp",f"{dest.name}: destination events not verified.",(x,y))
                continue
            try:
                ordinal = int(args[3].replace("$","0x"),0)
            except ValueError:
                report("Unverified",name,"Warp",f"Nonliteral destination warp {args[3]}.",(x,y))
                continue
            # Some disassemblies use special sentinel warp indices.
            if ordinal in (-1,255):
                report("Unverified",name,"Warp","Runtime/sentinel warp destination.",(x,y))
                continue
            total = sum(r[1]=="warp_event" for r in tables[dest.name])
            if not 1 <= ordinal <= total:
                report("Error",name,"Warp",f"{dest.name} warp {ordinal} is out of range (1–{total}).",(x,y))

    for name,header in headers.items():
        e = entries[name]
        for direction,(target,constant,offset) in header.connections.items():
            other = entries.get(target)
            if other is None or target not in headers:
                report("Unverified",name,"Connection",f"{direction}: {target} header is not verified.")
                continue
            if other.constant != constant:
                report("Error",name,"Connection",f"{direction}: {target} has constant {other.constant}, not {constant}.")
            peer = headers[target]
            if peer.connections.get(OPPOSITE[direction]) != (name,e.constant,-offset):
                report("Warning",name,"Connection",f"{direction}: {target} has no matching reciprocal edge/offset.")
            if header.tileset != peer.tileset:
                report("Warning",name,"Connection",f"{direction}: tileset IDs differ.")
            if e.group != other.group:
                report("Warning",name,"Connection",f"{direction}: different map groups.")
            horizontal = direction in ("north","south")
            a,b = (e.width,other.width) if horizontal else (e.height,other.height)
            depth = min(e.height,other.height) if horizontal else min(e.width,other.width)
            if min(a,offset+b) <= max(0,offset) or depth < 3:
                report("Error",name,"Connection",f"{direction}: insufficient overlap or three-block border depth.")
    return len(entries), issues
