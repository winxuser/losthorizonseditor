"""Outdoor sprite-set editing dialog."""

import re

from .source_io import write_resize


class OutdoorSpriteSets:
    def __init__(self, root):
        self.root = root
        self.path = root / "data/maps/sprite_sets.asm"
        self.raw = self.path.read_bytes()
        self.maps, self.splits, self.sets = {}, {}, {}
        section = current = None
        for match in re.finditer(rb"[^\r\n]+", self.raw):
            line = match[0].decode()
            code, _, comment = line.partition(";")
            code, comment = code.strip(), comment.strip()
            if re.fullmatch(r"\w+::?", code):
                section = code.rstrip(":")
            elif section == "SpriteSets" and not code and re.fullmatch(r"SPRITESET_\w+", comment):
                current = comment
                self.sets[current] = []
            elif code.startswith("db "):
                vals = [v.strip() for v in code[3:].split(",")]
                if section == "MapSpriteSets":
                    self.maps[comment] = vals[0]
                elif section == "SplitMapSpriteSets":
                    self.splits[comment] = tuple(vals)
                elif section == "SpriteSets" and current:
                    token = re.search(rb"\bSPRITE_\w+\b", match[0])
                    if len(vals) != 1 or token is None:
                        raise ValueError("Unsupported sprite set row.")
                    self.sets[current].append((vals[0], match.start()+token.start(), match.start()+token.end()))
        graphics = (root / "gfx/sprites.asm").read_text()
        labels = dict(re.findall(r'(?m)^(\w+)::?\s+INCBIN\s+"(gfx/sprites/[^"]+)\.2bpp"', graphics))
        self.sprites = {}
        for label, count, symbol in re.findall(r"(?m)^\s*overworld_sprite\s+(\w+),\s*(4|12)\s*;\s*(SPRITE_\w+)", (root / "data/sprites/sprites.asm").read_text()):
            self.sprites[symbol] = (int(count), root / (labels[label]+".png") if label in labels else None)
        if not self.maps or not self.sets or any(len(rows)!=11 for rows in self.sets.values()):
            raise ValueError("Unsupported outdoor sprite set layout.")
        for key, rows in self.sets.items():
            if any(self.sprites.get(row[0], (0,))[0] != (12 if i<9 else 4) for i,row in enumerate(rows)):
                raise ValueError("Unexpected sprite slot type in " + key)

    def map_sets(self, name):
        key = self.maps[name]
        return self.splits[key][2:] if key in self.splits else (key,)

    def affected(self, key):
        return [name for name in self.maps if key in self.map_sets(name)]

    def replace(self, key, slot, symbol):
        rows = self.sets[key]
        old, start, end = rows[slot]
        if old == symbol:
            return
        if self.sprites.get(symbol,(0,))[0] != (12 if slot<9 else 4) or symbol.startswith("SPRITE_UNUSED") or symbol == "SPRITE_RED":
            raise ValueError("Replacement must match the slot type.")
        if symbol in [r[0] for r in rows]:
            raise ValueError("This sprite is already in the set.")
        headers = {}
        for path in (self.root / "data/maps/headers").glob("*.asm"):
            m = re.search(r"(?m)^\s*map_header\s+\w+\s*,\s*(\w+)", path.read_text())
            if m:
                headers[m[1]] = path.stem
        blocked = []
        for name in self.affected(key):
            if name.startswith("UNUSED_MAP_"):
                continue
            stem = headers.get(name)
            if not stem:
                raise ValueError("Cannot verify map header for " + name)
            path = self.root / "data/maps/objects" / (stem+".asm")
            if not path.is_file():
                raise ValueError("Cannot verify objects for " + name)
            script = self.root / "scripts" / (stem+".asm")
            sources = [path] + ([script] if script.is_file() else [])
            if any(re.search(r"\b"+re.escape(old)+r"\b", line.split(";")[0])
                   for source in sources for line in source.read_text().splitlines()):
                blocked.append(name)
        if blocked:
            raise ValueError(old + " is still used by: " + ", ".join(blocked))
        if self.path.is_symlink() or not self.path.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("Unsafe sprite set path.")
        write_resize({self.path: (self.raw, self.raw[:start]+symbol.encode()+self.raw[end:])})
