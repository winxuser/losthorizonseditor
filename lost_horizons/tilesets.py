"""Metatile documents, tileset IDs, and collision data."""

import os
import re
import shutil
import time

from PIL import Image, ImageDraw

from .source_io import asm_lines


NAMES = "overworld reds_house mart forest reds_house gym pokecenter gym house gate gate underground gate ship ship_port cemetery interior cavern lobby mansion lab club facility plateau trashedhouse old_city west_city_ts birdon_ts font_ts hightech_ts kanto_ts north_city_ts south_city_ts tower traditional_house beach_house".split()


TILESET_IDS = "OVERWORLD REDS_HOUSE_1 MART FOREST REDS_HOUSE_2 DOJO POKECENTER GYM HOUSE FOREST_GATE MUSEUM UNDERGROUND GATE SHIP SHIP_PORT CEMETERY INTERIOR CAVERN LOBBY MANSION LAB CLUB FACILITY PLATEAU TRASHEDHOUSE OLD_CITY_TS WEST_CITY_TS BIRDON_TS FONT_TS HIGH_TECH_TS KANTO_TS NORTH_CITY_TS SOUTH_CITY_TS TOWER TRADITIONAL_HOUSE BEACH_HOUSE".split()


def browser_layout(width, scale):
    size = 32 * scale
    pitch = size + 16
    row = size + 22
    return size, pitch, row, max(1, width // pitch)


def browser_index(x, y, pitch, row, cols, count):
    col = int(x // pitch)
    r = int(y // row)
    i = r * cols + col
    return i if x >= 0 and y >= 0 and col < cols and i < count else None


class Collision:
    """A single shared, source-backed collision list."""

    def __init__(self, root, name):
        folder = root / "data/tilesets"
        headers = [m[1] for line in asm_lines(folder / "tileset_headers.asm") if (m := re.match(r"tileset\s+(\w+)\s*,", line))]
        labels = {headers[i] + "_Coll" for i, n in enumerate(NAMES) if n == name and i < len(headers)}
        self.path = folder / "collision_tile_ids.asm"
        self.raw = self.path.read_bytes()
        self.lines = self.raw.decode().splitlines(keepends=True)
        pending = []
        matches = []
        for i, line in enumerate(self.lines):
            code = line.split(";", 1)[0].strip()
            m = re.fullmatch(r"(\w+)::?", code)
            if m:
                pending.append(m[1])
                continue
            m = re.fullmatch(r"coll_tiles(?:\s+(.*))?", code)
            if m:
                if labels.intersection(pending):
                    matches.append((i, pending[:], m[1]))
                pending = []
            elif code:
                pending = []
        if len(matches) != 1:
            raise ValueError("Cannot uniquely locate collision list for " + name)
        self.index, self.aliases, args = matches[0]
        self.tiles = set(int(v.strip().replace("$", "0x"), 0) for v in args.split(",")) if args else set()
        if any(not 0 <= v < 255 for v in self.tiles):
            raise ValueError("Invalid collision tile ID")

    def save(self, tiles):
        if self.path.read_bytes() != self.raw:
            raise ValueError("Collision file changed externally. Reopen editor.")
        if tiles == self.tiles:
            return
        if any(not 0 <= v < 255 for v in tiles):
            raise ValueError("Invalid collision tile ID")
        line = self.lines[self.index]
        body, sep, comment = line.rstrip("\r\n").partition(";")
        end = line[len(line.rstrip("\r\n")):]
        indent = re.match(r"\s*", body)[0]
        replacement = indent + "coll_tiles" + (" " + ", ".join(f"${v:02x}" for v in sorted(tiles)) if tiles else "")
        if sep:
            replacement += " ;" + comment
        lines = self.lines[:]
        lines[self.index] = replacement + end
        stamp = str(time.time_ns())
        backup = self.path.with_name(self.path.name + "." + stamp + ".bak")
        tmp = self.path.with_name(self.path.name + "." + stamp + ".tmp")
        shutil.copy2(self.path, backup)
        try:
            tmp.write_bytes("".join(lines).encode())
            shutil.copymode(self.path, tmp)
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)
        self.raw = self.path.read_bytes()
        self.lines = lines
        self.tiles = set(tiles)


def tile_at(blocks, width, height, tiles, x, y):
    if not (0 <= x < width * 4 and 0 <= y < height * 4):
        return None
    b = blocks[(y // 4) * width + x // 4]
    i = b * 16 + (y % 4) * 4 + x % 4
    return tiles[i] if i < len(tiles) else None


def walk_edge(blocks, width, height, tiles, allowed, x, y, dx, dy):
    pair = [tile_at(blocks, width, height, tiles, x + dx * k, y + dy * k) for k in (1, 2)]
    if None in pair:
        return None
    return all(t in allowed for t in pair)


def collision_tint(im, ids, allowed, scale):
    overlay = Image.new("RGBA", im.size)
    draw = ImageDraw.Draw(overlay)
    sz = 8 * scale
    for i, t in enumerate(ids):
        x = i % 4 * sz
        y = i // 4 * sz
        draw.rectangle((x, y, x + sz - 1, y + sz - 1), fill=(40, 200, 95, 100) if t in allowed else (225, 45, 55, 115))
    return Image.alpha_composite(im.convert("RGBA"), overlay).convert("RGB")


class Doc:

    def __init__(self, paths):
        self.paths = paths
        self.saved = tuple(p.read_bytes() for p in paths)
        if len(paths) == 1:
            self.saved += (bytes(len(self.saved[0])),)
        if not self.saved[0] or len(self.saved[0]) % 16 or len(self.saved[0]) != len(self.saved[1]):
            raise ValueError("BST and ATTR must have equal nonzero lengths divisible by 16")
        if len(self.saved[0]) > 4096:
            raise ValueError("Maximum 256 blocks")
        self.load(self.saved)
        self.undo = []
        self.redo = []

    def append(self, source=None):
        n = len(self.t) // 16
        if n >= 256:
            raise ValueError("All 256 block IDs are allocated")
        if source is not None and not 0 <= source < n:
            raise ValueError("Invalid source block")
        t, a = (bytes(16), bytes(16)) if source is None else (bytes(self.t[source * 16:source * 16 + 16]), bytes(self.a[source * 16:source * 16 + 16]))

        def fn():
            self.t.extend(t)
            self.a.extend(a)
        self.change(fn)
        return n

    def delete_last(self, block):
        if len(self.t) <= 16:
            raise ValueError("Keep at least one metatile.")
        if block != len(self.t) // 16 - 1:
            raise ValueError("Only the last block can be removed without changing other IDs.")

        def fn():
            del self.t[- 16:]
            del self.a[- 16:]
        self.change(fn)

    def clear_block(self, block):
        if not 0 <= block < len(self.t) // 16:
            raise ValueError("Invalid block ID")

        def fn():
            k = block * 16
            self.t[k:k + 16] = bytes(16)
            self.a[k:k + 16] = bytes(16)
        self.change(fn)

    def load(self, state):
        self.t, self.a = map(bytearray, state)

    def state(self):
        return bytes(self.t), bytes(self.a)

    def change(self, fn):
        old = self.state()
        fn()
        if old != self.state():
            self.undo.append(old)
            self.redo.clear()

    def history(self, redo):
        src, dst = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if src:
            dst.append(self.state())
            self.load(src.pop())

    def save(self):
        if len(self.paths) == 1 and any(self.a):
            raise ValueError("Attributes are not supported by this project")
        if tuple(p.read_bytes() for p in self.paths) != self.saved[:len(self.paths)]:
            raise ValueError("Files changed externally. Reopen first.")
        stamp = str(time.time_ns())
        backups = []
        temps = []
        try:
            for p, d in zip(self.paths, self.state()):
                b = p.with_name(p.name + "." + stamp + ".bak")
                shutil.copy2(p, b)
                backups.append(b)
                t = p.with_name(p.name + "." + stamp + ".tmp")
                temps.append(t)
                t.write_bytes(d)
                shutil.copymode(p, t)
            try:
                for t, p in zip(temps, self.paths):
                    os.replace(t, p)
            except OSError:
                for b, p in zip(backups, self.paths):
                    shutil.copy2(b, p)
                raise
            self.saved = self.state()
        finally:
            for t in temps:
                t.unlink(missing_ok=True)
