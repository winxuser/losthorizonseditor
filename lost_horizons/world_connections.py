"""Source-derived map coordinates. These are preview positions, not town-map coordinates."""
from collections import defaultdict, deque
from dataclasses import dataclass
import re

from .map_data import ConnectionHeader, OPPOSITE
from .map_workspace_tools import connection_positions


@dataclass(frozen=True)
class WorldEdge:
    source: str
    target: str
    direction: str
    offset: int


class WorldConnections:
    def __init__(self, entries):
        self.entries = entries
        self.headers = {}
        self.issues = defaultdict(list)
        self.edges = []
        self.graph = defaultdict(list)
        for name,entry in entries.items():
            try:
                header=ConnectionHeader(entry.header)
                if re.search(rb"(?mi)^\s*(?:IF|ELIF|ELSE|ENDC|INCLUDE|REPT|ENDR)\b",header.raw):
                    raise ValueError("Conditional or included connection header.")
                self.headers[name]=header
            except (OSError,ValueError,KeyError,IndexError) as exc:
                self.issues[name].append(str(exc))
        for name,header in self.headers.items():
            entry=entries[name]
            for direction,(target,constant,offset) in header.connections.items():
                other=entries.get(target)
                if (other is None or target not in self.headers or other.constant!=constant
                        or other.group!=entry.group or target==name):
                    self.issues[name].append(f"{direction}: unresolved target {target}.")
                    continue
                edge=WorldEdge(name,target,direction,offset)
                self.edges.append(edge)
                a,b=connection_positions((entry.width,entry.height),(other.width,other.height),direction,offset)
                dx,dy=b[0]-a[0],b[1]-a[1]
                self.graph[name].append((target,dx,dy))
                self.graph[target].append((name,-dx,-dy))
                if self.headers[target].connections.get(OPPOSITE[direction])!=(name,entry.constant,-offset):
                    self.issues[name].append(f"{direction}: {target} has no matching reciprocal connection.")
                if header.tileset!=self.headers[target].tileset:
                    self.issues[name].append(f"{direction}: tileset differs from {target}.")

    def layout(self,anchor):
        if anchor not in self.entries:
            raise ValueError("Map not registered.")
        positions={anchor:(0,0)}
        queue=deque([anchor])
        warnings=set()
        while queue:
            name=queue.popleft()
            x,y=positions[name]
            warnings.update(f"{name}: {msg}" for msg in self.issues[name])
            for target,dx,dy in self.graph[name]:
                proposed=(x+dx,y+dy)
                if target not in positions:
                    positions[target]=proposed
                    queue.append(target)
                elif positions[target]!=proposed:
                    warnings.add(f"{name} / {target}: conflicting geometry in connection cycle.")
        names=list(positions)
        for i,name in enumerate(names):
            x,y=positions[name]
            a=self.entries[name]
            for other in names[i+1:]:
                ox,oy=positions[other]
                b=self.entries[other]
                if max(x,ox)<min(x+a.width,ox+b.width) and max(y,oy)<min(y+a.height,oy+b.height):
                    warnings.add(f"{name} / {other}: map rectangles overlap.")
        return positions,sorted(warnings)
