"""Shared RGB and Super Game Boy palette source readers."""

import re

from .source_io import write_resize


class RGBPaletteSource:
    """Edit numeric RGB operands only, with byte-preserving source spans."""

    def __init__(self, path, kind):
        self.path = path
        self.raw = path.read_bytes()
        self.text = self.raw.decode()
        self.groups = []
        self.colors = []
        self.spans = []
        self.names = []
        group = []
        label = ""
        offset = 0
        table = {"sgb": "SuperPalettes", "cgb": "CGBBasePalettes"}.get(kind)
        inside = table is None
        size = 2 if kind == "roof" else 4
        for line in self.text.splitlines(keepends=True):
            code, _, comment = line.partition(";")
            m = re.fullmatch(r"\s*(\w+)::?\s*", code)
            if m:
                if table:
                    if m[1] == table:
                        inside = True
                    elif inside:
                        break
                elif kind == "roof":
                    label = m[1]
            if not inside:
                offset += len(line)
                continue
            cm = re.search(r"\bPAL_[A-Z0-9_]+\b", comment)
            if cm:
                label = cm[0]
            elif not group and kind == "map" and comment.strip() and not code.strip():
                label = comment.strip()
            m = re.fullmatch(
                r"\s*RGB\s+((?:[0-9]+|\$[0-9a-fA-F]+)(?:\s*,\s*(?:[0-9]+|\$[0-9a-fA-F]+))*)\s*",
                code,
                re.I
            )
            if m:
                tokens = list(re.finditer(r"\$[0-9a-fA-F]+|[0-9]+", m[1]))
                if len(tokens) % 3:
                    raise ValueError("Incomplete RGB triple")
                for i in range(0, len(tokens), 3):
                    trip = tokens[i:i + 3]
                    rgb = tuple(int(t[0][1:], 16) if t[0].startswith("$") else int(t[0], 10) for t in trip)
                    if any(v > 31 for v in rgb):
                        raise ValueError("RGB components must be 0–31")
                    self.spans.append(tuple((offset + m.start(1) + t.start(), offset + m.start(1) + t.end()) for t in trip))
                    group.append(len(self.colors))
                    self.colors.append(rgb)
                    if len(group) == size:
                        self.groups.append(group)
                        self.names.append(label or "")
                        group = []
                        label = ""
            elif re.match(r"\s*RGB\b", code, re.I):
                raise ValueError("Unsupported RGB expression")
            offset += len(line)
        if group or not self.groups:
            raise ValueError("Incomplete or empty palette table")
        self.original = self.colors[:]

    def replacement(self):
        out = self.text
        for i in reversed(range(len(self.colors))):
            rgb = self.colors[i]
            if rgb == self.original[i]:
                continue
            if len(rgb) != 3 or any(not isinstance(v, int) or not 0 <= v <= 31 for v in rgb):
                raise ValueError("Invalid RGB")
            for (a, b), v in reversed(list(zip(self.spans[i], rgb))):
                old = self.text[a:b]
                new = ("$" + format(v, "0" + str(len(old) - 1) + "X")) if old.startswith("$") else str(v).zfill(len(old)) if old.startswith("0") else str(v)
                out = out[:a] + new + out[b:]
        return out.encode()

    def save(self):
        new = self.replacement()
        if new != self.raw:
            write_resize({self.path: (self.raw, new)})


def rgb_sources(root, profile):
    if profile in ("vanilla", "yellow"):
        p = root / "data/sgb/sgb_palettes.asm"
        return [(p, "sgb")] if p.is_file() else []
    folder = root / "color/data"
    return [(p, "roof" if p.name.startswith("roofpalettes") else "map") for p in sorted(folder.glob("*.asm")) if p.name.startswith(("map_palettes", "roofpalettes"))]


def sgb_palette_entries(root, table="SuperPalettes"):
    preferred = root / "data/sgb/sgb_palettes.asm"
    candidates = [preferred] + [p for p in sorted((root / "data").rglob("*.asm")) if p != preferred and "sgb" in str(p.relative_to(root)).lower() and "pal" in p.name.lower()]
    for path in candidates:
        if not path.is_file():
            continue
        rows = []
        entries = []
        inside = False
        for line in path.read_text().splitlines():
            code, _, comment = line.partition(";")
            code = code.strip()
            if code.rstrip(":") == table:
                inside = True
                continue
            if not inside:
                continue
            if re.match(r"^\w+::?$", code):
                break
            m = re.fullmatch(r"RGB\s+(.+)", code, re.I)
            if not m:
                continue
            try:
                vals = [int(v.strip().replace("$", "0x"), 16 if v.strip().startswith("$") else 10) for v in m[1].split(",")]
            except ValueError:
                return []
            if len(vals) % 3 or any(not 0 <= v <= 31 for v in vals):
                return []
            rows.extend(tuple(v * 255 // 31 for v in vals[i:i + 3]) for i in range(0, len(vals), 3))
            label = re.search(r"\bPAL_[A-Z0-9_]+\b", comment)
            while len(rows) >= 4:
                entries.append((label[0] if label else "", rows[:4]))
                rows = rows[4:]
        if entries and not rows:
            return entries
    return []


def sgb_palettes(root):
    return [colors for _, colors in sgb_palette_entries(root)]


def gbc_preview_candidates(doc, group, indexes):
    battle, overworld = indexes
    name = doc.names[group]
    if doc.path.name == "sgb_palettes.asm":
        return battle.get(name, [])
    if doc.path.name == "spritepalettes.asm":
        offset = doc.spans[doc.groups[group][0]][0][0]
        sections = list(re.finditer(r"(?m)^(\w+)::?", doc.text[:offset]))
        section = sections[-1][1] if sections else ""
        if section not in ("SpritePalettes", "SpritePalettesNite", "SpritePalettesNight", "SpritePalettesPokecenter"):
            return []
        slot = name.removeprefix("PAL_OW_")
        if slot == "RED":
            slot = "ORANGE"
        # The Pokecenter healing machine replaces the purple slot; its
        # unlabeled row is not treated as a normal NPC palette.
        return overworld.get("SPR_PAL_"+slot, [])
    return []
