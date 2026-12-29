"""Native map workspace source adapter for the 1997 prototype."""
import re
from pathlib import Path
from PIL import Image

from ...graphics import read_sprite
from ...map_palettes import DMG
from ...map_workspace_data import MapEntry, category
from ...source_io import asm_lines, incbin_labels, source_path
from .source import tilesets, map_records, block_bytes, tiles, block_image
from .adapter import pokemon_palette_choices


class PrototypeMapSource:
    profile = "spaceworld_97"

    def __init__(self,root):
        self.root = Path(root).resolve()
        self.colors = {"DMG grayscale":DMG}
        try:
            self.colors.update(pokemon_palette_choices(self.root))
        except (OSError, ValueError, KeyError):
            pass
        self.refresh_catalog()

    def refresh_catalog(self):
        self.sets = tilesets(self.root)
        maps = map_records(self.root)
        self.layouts = {name.removesuffix("_Blocks"):path for name,path in incbin_labels(self.root,"maps.asm").items()
                        if name.endswith("_Blocks") and path.suffix==".blk"}
        groups = {}
        group = None
        for line in asm_lines(self.root/"constants/map_constants.asm"):
            m = re.fullmatch(r"(?:newgroup|new_map_group)\s+(\w+)",line)
            if m:
                group = m[1]
            elif (m := re.match(r"map_const\s+(\w+)\s*,",line)):
                groups[m[1]] = group
        kinds = {"TOWN":"Towns & cities","CITY":"Towns & cities","ROUTE":"Routes",
                 "CAVE":"Dungeons & special areas","DUNGEON":"Dungeons & special areas"}
        self.entries = {}
        for name,row in maps.items():
            if row[3] not in self.sets:
                continue
            kind = kinds.get(row[6],category(name,"overworld" if self.sets[row[3]].exterior else ""))
            self.entries[name] = MapEntry(name,source_path(self.root,row[0]),row[1],row[2],row[3],row[5],
                                          groups.get(row[5]),kind,row[4],row[4])

    def block_count(self,entry):
        return len(block_bytes(self.sets[entry.tileset]))//16

    def stages(self):
        return list(self.colors)

    def weather(self):
        return []

    def blocks(self,entry,stage,weather):
        ts = self.sets[entry.tileset]
        graphics,data = tiles(self.root,ts),block_bytes(ts)
        return [block_image(graphics,data,b,self.colors.get(stage,DMG)) for b in range(len(data)//16)],stage+" | preview only"

    def metadata(self,entry):
        details = {"Tileset ID":entry.tileset}
        connections = {}
        for line in asm_lines(entry.header):
            m = re.match(r"connection\s+(north|south|east|west)\s*,\s*(\w+)",line,re.I)
            if m:
                connections[m[1].lower()] = m[2]
        from ...capacity import named_constant
        for key,symbol in (("Warps","MAX_NUM_WARP_EVENTS"),("Signs","MAX_NUM_BG_EVENTS"),("Objects","MAX_NUM_OBJECT_EVENTS")):
            try:
                details[key+" limit"] = named_constant(self.root/"constants/map_data_constants.asm",symbol)
            except (OSError,ValueError):
                pass
        return details,connections

    def player(self,entry,stage):
        colors = self.colors.get(stage,DMG)
        for path in (self.root/"gfx/sprites/red.png",self.root/"gfx/sprites/player.png"):
            if path.is_file():
                w,h,pixels = read_sprite(path.read_bytes())
                if w==16 and h>=16:
                    image = Image.new("RGBA",(16,16))
                    image.putdata([(0,0,0,0) if p==0 else (*colors[p],255) for p in pixels[:256]])
                    return image,stage+" | sample palette"
        raise ValueError("No recognised player sprite sheet found.")


def native_map_source(root):
    return PrototypeMapSource(root)
