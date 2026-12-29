"""Native workspace map documents and read-only game-specific preview sources."""

from dataclasses import dataclass
from pathlib import Path
import re

from PIL import Image

from .graphics import source_tiles, read_sprite
from .map_data import ConnectionHeader, map_catalog, map_ids, map_layouts, resize_limits
from .map_palettes import DMG, render
from .palette_data import sgb_palette_entries
from .profiles import get_game
from .source_io import asm_lines, source_path, write_resize
from .tilesets import Doc


@dataclass(frozen=True)
class MapEntry:
    name: str
    path: Path
    width: int
    height: int
    tileset: str
    constant: str
    group: str | None
    category: str
    header: Path
    events: Path


@dataclass(frozen=True)
class MapEvent:
    kind: str
    x: int
    y: int
    text: str


def category(name, tileset):
    n = name.casefold()
    if n.startswith("route") and not any(t in n for t in ("gate", "house", "trade", "station")):
        return "Routes"
    if tileset in ("overworld","plateau","old_city","west_city_ts","birdon_ts","font_ts",
                   "hightech_ts","kanto_ts","north_city_ts","south_city_ts"):
        return "Towns & cities"
    if tileset in ("forest","cavern","cemetery","mansion","tower","underground"):
        return "Dungeons & special areas"
    return "Interiors"


def literal_events(path):
    if not path.is_file():
        return (), "No event source found."
    events, unsupported = [], 0
    for line in asm_lines(path):
        if not re.match(r"(?:warp_event|bg_event|object_event)\b",line):
            continue
        m = re.fullmatch(r"(warp_event|bg_event|object_event)\s+(\$[\da-fA-F]+|\d+)\s*,\s*(\$[\da-fA-F]+|\d+)\s*,\s*(.*)",line)
        if not m:
            unsupported += 1
            continue
        x,y = (int(v[1:],16) if v.startswith("$") else int(v) for v in m.groups()[1:3])
        events.append(MapEvent(m[1],x,y,m[4]))
    note = f"{unsupported} nonliteral event rows not shown." if unsupported else ""
    if any(re.match(r"(?i)IF\b",line) for line in asm_lines(path)):
        note = (note+" Conditional rows may be shown for more than one build.").strip()
    return tuple(events),note


class RetailMapSource:
    def __init__(self, root, profile):
        self.root = Path(root).resolve()
        self.profile = profile
        self.game = get_game(profile)
        self.features = self.game.FEATURES
        self.entries = {}
        self.palette_note = ""
        try:
            self.sgb = sgb_palette_entries(self.root) if not self.features.edit_rgb else []
        except (OSError,ValueError,KeyError) as exc:
            self.sgb = []
            self.palette_note = str(exc)
        self.refresh_catalog()

    def refresh_catalog(self):
        ids = map_ids(self.root)
        entries = {}
        for name,(path,w,h,tileset) in map_catalog(self.root).items():
            header = self.root/"data/maps/headers"/(name+".asm")
            match = next((m for line in asm_lines(header)
                          if (m := re.match(r"map_header\s+\w+\s*,\s*(\w+)\s*,",line))),None)
            if not match:
                continue
            constant = match[1]
            group = ids.get(constant,(None,0))[0]
            path = source_path(self.root,path)
            entries[name] = MapEntry(name,path,w,h,tileset,constant,group,
                                     category(name,tileset),header,
                                     self.root/"data/maps/objects"/(name+".asm"))
        self.entries = entries
        self.layouts = map_layouts(self.root)

    def block_document(self, entry):
        base = self.root/"gfx/blocksets"/entry.tileset
        return Doc(tuple(source_path(self.root,base.with_suffix(ext)) for ext in self.features.blockset_extensions))

    def block_count(self, entry):
        count = len(self.block_document(entry).t)//16
        if not 1 <= count <= 256:
            raise ValueError("Block table must contain 1–256 blocks for byte-based layouts.")
        return count

    def stages(self):
        return self.game.map_stages(self.root,self.sgb)

    def weather(self):
        fn = getattr(self.game,"weather_choices",None)
        try:
            return list(fn(self.root)) if fn else []
        except (OSError, ValueError, KeyError, IndexError):
            return []

    def blocks(self,entry,stage,weather,*,palette_override=None):
        doc = self.block_document(entry)
        tiles = [[],[]]
        reader = getattr(self.game,"read_tileset_bank",None)
        for bank in range(2 if self.features.tile_attributes else 1):
            path = self.root/"gfx/tilesets"/(entry.tileset+("_bank1" if bank else "")+".png")
            tiles[bank] = reader(self.root,entry.tileset,bank) if reader else source_tiles(path) if path.is_file() else []
        if not tiles[0]:
            raise ValueError("No bank 0 tileset graphics for "+entry.tileset)
        note = self.palette_note
        try:
            if palette_override is not None:
                if not self.features.tile_attributes:
                    raise ValueError("Explicit palette slots require per-tile attributes.")
                colors,description=palette_override
                attrs=[]
            else:
                colors,description,attrs,_ = self.game.preview_map_colors(self.root,entry.tileset,stage,entry.name,self.sgb)
            if weather!="Clear" and callable(getattr(self.game,"weather_colors",None)):
                colors,extra = self.game.weather_colors(self.root,entry.tileset,colors,weather,map_name=entry.name)
                description += " | "+extra if extra else ""
        except (OSError,ValueError,KeyError,IndexError) as exc:
            if palette_override is not None:
                raise
            colors,attrs,description = [DMG]*8,[],"Grayscale fallback: "+str(exc)
        blocks = []
        for b in range(len(doc.t)//16):
            image = Image.new("RGB",(32,32))
            for cell in range(16):
                k = b*16+cell
                t = doc.t[k]
                a = doc.a[k] if self.features.tile_attributes else attrs[t] if t<len(attrs) else 0
                image.paste(render(tiles,t,a,colors,1),(cell%4*8,cell//4*8))
            blocks.append(image)
        return blocks, " | ".join(filter(None,(description,note)))

    def metadata(self,entry):
        details = {}
        try:
            header = ConnectionHeader(entry.header)
            details["Tileset ID"] = header.tileset
            connections = {direction: value[0] for direction,value in header.connections.items()}
        except (OSError,ValueError,KeyError):
            connections = {}
        try:
            code = asm_lines(entry.events)
            i = next(i for i,line in enumerate(code) if line.rstrip(":")==entry.name+"_Object")
            match = re.fullmatch(r"db\s+(\$[\da-fA-F]+|\d+)",code[i+1])
            if match:
                details["Border block"] = match[1]
        except (OSError,StopIteration,IndexError):
            pass
        try:
            _,index = map_ids(self.root)[entry.constant]
            label = ("Region2" if entry.group=="MAPGROUP_REGION_2" else "")+"MapSongBanks"
            code = asm_lines(self.root/"data/maps/songs.asm")
            pos = next(i for i,line in enumerate(code) if line.rstrip(":")==label)
            rows = []
            for line in code[pos+1:]:
                if line.startswith("table_width "):
                    continue
                if not line.startswith("db "):
                    break
                rows.append(line[3:].split(",")[0].strip())
            details["Music"] = rows[index]
        except (OSError,StopIteration,IndexError,KeyError):
            pass
        try:
            limit,border = resize_limits(self.root)
            details["Map buffer"] = f"{(entry.width+2*border)*(entry.height+2*border):,} / {limit:,} bytes"
        except (OSError,ValueError):
            pass
        for key,symbol in (("Warps","MAX_WARP_EVENTS"),("Signs","MAX_BG_EVENTS"),("Objects","MAX_OBJECT_EVENTS")):
            from .capacity import named_constant
            try:
                details[key+" limit"] = named_constant(self.root/"constants/map_data_constants.asm",symbol)
            except (OSError,ValueError):
                pass
        return details,connections

    def npc_sprites(self,entry,stage,events):
        from .map_sprite_preview import npc_previews
        return npc_previews(self,entry,stage,events)

    def player(self,entry,stage):
        path = self.root/"gfx/sprites/red.png"
        w,h,pixels = read_sprite(path.read_bytes())
        if w!=16 or h not in (16,48,96):
            raise ValueError("Unsupported player sprite sheet dimensions")
        frame = pixels[:256]
        kwargs = dict(selected=False,assigned=None,overworld_edits={},overworld_colors={},overworld_choices={})
        if callable(getattr(self.game,"gbc_overworld_choices",None)):
            kwargs["overworld_choices"] = self.game.gbc_overworld_choices(self.root)
        colors,note = self.game.sprite_preview_colors(self.root,path,entry.name,entry.tileset,stage,self.sgb,**kwargs)
        image = Image.new("RGBA",(16,16))
        image.putdata([(0,0,0,0) if p==0 else (*colors[p],255) for p in frame])
        return image,note


def native_source(root,profile):
    game = get_game(profile)
    custom = getattr(game,"native_map_source",None)
    if callable(custom):
        return custom(root)
    if profile in ("vanilla","yellow","gbc","attributes"):
        return RetailMapSource(root,profile)
    return None


class MapDocument:
    """One layout, with independent history and an externally checked save baseline."""
    def __init__(self,source,entry):
        self.source,self.entry = source,entry
        self.saved = entry.path.read_bytes()
        if len(self.saved)!=entry.width*entry.height:
            raise ValueError("Map layout length does not match its dimensions.")
        self.data = bytearray(self.saved)
        self.undo,self.redo = [],[]
        self.stroke = None
        self.brush = 0
        self.count = source.block_count(entry)
        self.aliases = self.layout_aliases()
        self.read_only = not self.compatible_aliases(self.aliases)

    def layout_aliases(self):
        path = self.entry.path.resolve()
        layouts = {**getattr(self.source,"layouts",{}),
                   **{e.name:e.path for e in self.source.entries.values()}}
        return tuple(sorted(name for name,other in layouts.items()
                            if other.resolve()==path and name!=self.entry.name))

    def compatible_aliases(self,names):
        return all(name in self.source.entries
                   and self.source.entries[name].tileset==self.entry.tileset
                   and (self.source.entries[name].width,self.source.entries[name].height)==(self.entry.width,self.entry.height)
                   for name in names)

    @property
    def dirty(self):
        return bytes(self.data)!=self.saved

    def begin(self):
        if self.read_only:
            return False
        if self.stroke is None:
            self.stroke = bytes(self.data)
        return True

    def paint(self,x,y):
        if not self.begin() or not (0<=x<self.entry.width and 0<=y<self.entry.height and 0<=self.brush<self.count):
            return
        self.data[y*self.entry.width+x] = self.brush

    def brush_rectangle(self,x,y,size=1):
        """Paint a square clipped at map boundaries; one stroke keeps one undo."""
        if not 1<=size<=8 or not (0<=x<self.entry.width and 0<=y<self.entry.height and 0<=self.brush<self.count):
            return None
        if not self.begin():
            return None
        w,h=self.entry.width,self.entry.height
        x0,y0=max(0,x-(size-1)//2),max(0,y-(size-1)//2)
        x1,y1=min(w,x+size//2+1),min(h,y+size//2+1)
        for row in range(y0,y1):
            start=row*w+x0
            self.data[start:start+x1-x0]=bytes([self.brush])*(x1-x0)
        return x0,y0,x1-x0,y1-y0

    def replace_blocks(self,old,new,selection=None):
        """Replace matching block IDs in a map or selection as one undo operation."""
        if not 0<=old<=255 or not 0<=new<self.count:
            raise ValueError("Invalid source or replacement block ID.")
        x,y,w,h=selection or (0,0,self.entry.width,self.entry.height)
        self.copy_rectangle(x,y,w,h)  # validate bounds
        if not self.begin():
            raise ValueError("Map layout is read-only.")
        width=self.entry.width
        changed=0
        for dy in range(h):
            for dx in range(w):
                i=(y+dy)*width+x+dx
                if self.data[i]==old and old!=new:
                    self.data[i]=new
                    changed+=1
        self.finish()
        return changed

    def finish(self):
        if self.stroke is not None:
            if self.stroke!=self.data:
                self.undo.append(self.stroke)
                del self.undo[:-100]
                self.redo.clear()
            self.stroke = None

    def fill(self,x,y):
        if not (0<=x<self.entry.width and 0<=y<self.entry.height) or not self.begin() or not 0<=self.brush<self.count:
            return
        w,h = self.entry.width,self.entry.height
        old = self.data[y*w+x]
        if old!=self.brush:
            pending = [(x,y)]
            self.data[y*w+x] = self.brush
            while pending:
                px,py = pending.pop()
                for nx,ny in ((px+1,py),(px-1,py),(px,py+1),(px,py-1)):
                    if 0<=nx<w and 0<=ny<h and self.data[ny*w+nx]==old:
                        self.data[ny*w+nx] = self.brush
                        pending.append((nx,ny))
        self.finish()

    def copy_rectangle(self,x,y,w,h):
        if not (0<=x and 0<=y and w>0 and h>0 and x+w<=self.entry.width and y+h<=self.entry.height):
            raise ValueError("Select a rectangle inside the map.")
        width=self.entry.width
        return (self.entry.tileset,w,h,bytes(self.data[(y+dy)*width+x+dx] for dy in range(h) for dx in range(w)))

    def paste_rectangle(self,x,y,clip):
        tileset,w,h,data=clip
        if tileset!=self.entry.tileset or len(data)!=w*h or any(b>=self.count for b in data):
            raise ValueError("Clipboard blocks do not match this tileset.")
        if not (0<=x and 0<=y and w>0 and h>0 and x+w<=self.entry.width and y+h<=self.entry.height):
            raise ValueError("Paste would extend outside the map.")
        if not self.begin():
            raise ValueError("Map layout is read-only.")
        width=self.entry.width
        for dy in range(h):
            start=(y+dy)*width+x
            self.data[start:start+w]=data[dy*w:(dy+1)*w]
        self.finish()

    def history(self,redo=False):
        self.finish()
        src,dst = (self.redo,self.undo) if redo else (self.undo,self.redo)
        if src:
            dst.append(bytes(self.data))
            self.data[:] = src.pop()

    def changes(self):
        self.finish()
        if not self.dirty:
            return {}
        if self.read_only or self.source.entries.get(self.entry.name)!=self.entry:
            raise ValueError("Map registration or shared layout changed. Reopen the map.")
        # Compare against all owning maps, including new aliases.
        aliases = self.layout_aliases()
        if self.aliases!=aliases or not self.compatible_aliases(aliases):
            raise ValueError("Shared layout ownership changed. Reopen the map.")
        limit = self.source.block_count(self.entry)
        if len(self.data)!=self.entry.width*self.entry.height or any(b>=limit for b in self.data):
            raise ValueError("Map contains out-of-range block IDs. Repair the marked cells or refresh the tileset.")
        return {self.entry.path:(self.saved,bytes(self.data))}


def save_documents(source,documents):
    source.refresh_catalog()
    changes = {}
    for doc in documents:
        for path,change in doc.changes().items():
            if path in changes:
                raise ValueError("Two open maps refer to the same source layout.")
            changes[path] = change
    if changes:
        write_resize(changes)
        for doc in documents:
            if doc.entry.path in changes:
                doc.saved = bytes(doc.data)
    return bool(changes)
